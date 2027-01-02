// RoundMind | a single pass over replay rosters followed by an event index.
// The input is the compact bundle emitted by studio_build.py. buildSummary is
// pure, owns no frame arrays and does not issue any network or DOM operations.
// Count only recorded evidence. Missing event channels stay null.

const fields = [
  'kills','deaths','damage','firstShots','firstHits','firstAlias',
  'trades','tradedDeaths','flashes','openings','headshots'
];
const nonEnemy = ['teamDeaths','selfDeaths','environmentDeaths','unknownDeaths'];
const finite=Number.isFinite;
const validCount=value=>finite(value)&&value>=0;
const present=id=>(typeof id==='string'&&id.length>0)||finite(id);
const keyOf=id=>present(id)?String(id):null;
const team=side=>side==='CT'||side==='T';
const read=(obj,key)=>obj&&Object.hasOwn(obj,key)?obj[key]:undefined;
const sum=(a,b)=>finite(a)&&finite(b)?a+b:null;
const rounded=v=>Math.round(v*100)/100;
const rank={kill:0,first:1,flash:2,plant:3};
const event=(kind,round,tick,id,more)=>({
  kind,round,tick,id,victim:null,weapon:null,headshot:null,
  opening:false,trade:false,hit:null,damage:null,...more
});
const counts=(keys,value=0)=>Object.fromEntries(keys.map(k=>[k,value]));
const killKey=(tick,id,victim)=>JSON.stringify([tick,id,victim]);
function addCounts(target,source,keys) {
  for(const k of keys)target[k]=sum(target[k],source[k]);
}

// A player may join during a round. Never use the side from some other
// round to classify a kill. Conflicting sides need explicit M1 evidence.
function rosterOf(replay) {
  const sides=new Map();
  for(const frame of replay.frames||[]){
    if(!Array.isArray(frame?.[1]))continue;
    for(const row of frame[1]){
      const id=keyOf(row?.[0]), side=row?.[1];
      if(id===null||!team(side))continue;
      if(!sides.has(id))sides.set(id,side);
      else if(sides.get(id)!==side)sides.set(id,null);
    }
  }
  return sides;
}

function readRound(data,replay,hz,hasHeadshot) {
  const n=replay.n, source=read(data.training?.rounds,n);
  const sides=rosterOf(replay), roster=new Map();
  const hasDeaths=Array.isArray(replay.kills);
  const hasFirst=Array.isArray(source?.first);
  const hasFlash=Array.isArray(source?.flashes);
  const flags=counts(fields);
  flags.damage=null;
  if(!hasDeaths)for(const k of ['kills','deaths','openings','trades','tradedDeaths','headshots'])flags[k]=null;
  if(!hasHeadshot)flags.headshots=null;
  if(!hasFirst)flags.firstShots=flags.firstHits=flags.firstAlias=null;
  if(!hasFlash)flags.flashes=null;
  const round={n,start:replay.start,end:replay.end,winner:team(replay.winner)?replay.winner:null,...flags,...counts(nonEnemy,hasDeaths?0:null),
    opening:null,players:[],events:[]};
  const lookup=id=>{
    if(id===null)return null;
    if(!roster.has(id))roster.set(id,{id,name:read(data.names,id)||id,side:sides.get(id)??null,rounds:1,...flags});
    return roster.get(id);
  };
  for(const id of sides.keys())lookup(id);
  const count=(field,id,amount=1)=>{
    round[field]=sum(round[field],amount);
    const player=lookup(id);
    if(player)player[field]=sum(player[field],amount);
  };
  const unavailable=new Set();
  function invalidate(...keys){for(const k of keys)unavailable.add(k);}

  // M1 records are positive evidence of an enemy kill. The professional
  // excerpt lacks this channel, so it uses the observed round roster.
  const facts=new Map();
  for(const f of source?.trades||[]){
    if(finite(f?.tick)&&present(f.killer_id)&&present(f.victim_id)){
      facts.set(killKey(f.tick,keyOf(f.killer_id),keyOf(f.victim_id)),f);
    }
  }
  const kills=[];
  let firstUnresolved=Infinity;
  if(hasDeaths)for(const row of replay.kills){
    if(!Array.isArray(row)||!finite(row[0])){
      invalidate('kills','deaths','trades','tradedDeaths','openings','headshots',...nonEnemy);
      continue;
    }
    const tick=row[0], id=keyOf(row[1]), victim=keyOf(row[2]);
    const weapon=typeof row[3]==='string'?row[3]:null;
    const headshot=typeof row[4]==='boolean'?row[4]:null;
    count('deaths',victim);
    const fact=facts.get(killKey(tick,id,victim));
    if(id!==null&&id===victim){round.selfDeaths++;continue;}
    if(!id&&/^(planted_c4|world|worldspawn|fall|trigger_hurt)$/i.test(weapon||'')){
      round.environmentDeaths++;continue;
    }
    if(id===null||victim===null||(!fact&&(!sides.get(id)||!sides.get(victim)))){
      round.unknownDeaths++;
      firstUnresolved=Math.min(tick,firstUnresolved);
      continue;
    }
    if(!fact&&sides.get(id)===sides.get(victim)){round.teamDeaths++;continue;}
    count('kills',id);
    if(headshot===null)count('headshots',id,null);
    else if(headshot)count('headshots',id);
    kills.push(event('kill',n,tick,id,{
      victim,weapon,headshot,tradeTick:null,tradeDelay:null,tradeVictim:null,tradeCount:0
    }));
  }
  kills.sort((a,b)=>a.tick-b.tick);
  const earliest=kills[0];
  if(earliest&&earliest.tick<firstUnresolved){
    const tied=kills.filter(k=>k.tick===earliest.tick);
    const chosen=tied.length===1?tied:tied.filter(k=>facts.get(killKey(k.tick,k.id,k.victim))?.opening===true);
    if(chosen.length===1){
      round.opening=chosen[0];round.opening.opening=true;
      count('openings',round.opening.id);
    }else invalidate('openings');
  }else if(firstUnresolved!==Infinity)invalidate('openings');

  // 5 s after a teammate's death, same round, distinct avenger. One kill
  // can avenge several deaths. Credit one trade kill, and keep each death.
  if(firstUnresolved!==Infinity||!hz)invalidate('trades','tradedDeaths');
  if(hz)for(let i=0;i<kills.length;i++){
    const death=kills[i], proof=facts.get(killKey(death.tick,death.id,death.victim));
    const avenger=proof?.avenged_by;
    if(proof?.response==='traded'&&!avenger)invalidate('trades','tradedDeaths');
    if(proof&&proof.response&&proof.response!=='traded'&&!avenger)continue;
    let paired=false;
    for(let j=i+1;j<kills.length;j++){
      const k=kills[j], delta=k.tick-death.tick;
      if(delta>5*hz)break;
      if(k.victim!==death.id||k.id===death.victim)continue;
      if(avenger&&(keyOf(avenger.player_id)!==k.id||avenger.tick!==k.tick))continue;
      if(!delta&&!avenger)continue; // no ordering evidence within this tick
      if(!k.trade)count('trades',k.id);
      k.trade=true;
      k.tradeCount++;
      k.tradeTick=death.tick;
      k.tradeVictim=death.victim;
      k.tradeDelay=rounded(delta/hz);
      death.avengedBy=k.id;
      death.avengedAt=k.tick;
      count('tradedDeaths',death.victim);
      paired=true;
      break;
    }
    if(avenger&&!paired)invalidate('trades','tradedDeaths');
  }
  round.events.push(...kills);

  // The parser's first[] already applies the same-weapon 16 tick gap
  // and same-tick ambiguity rules. Empty links are not evidence of a miss.
  if(hasFirst)for(const s of source.first){
    const id=keyOf(s?.id);
    if(id===null||!finite(s.t)){
      invalidate('firstShots','firstHits','firstAlias');
      continue;
    }
    count('firstShots',id);
    const exact=[],alias=[];
    if(!Array.isArray(s.hits)){
      count('firstHits',id,null);count('firstAlias',id,null);
    }else for(const h of s.hits){
      if(!Array.isArray(h)||!present(h[0])||!validCount(h[2])||h[2]===0||
         !['exact','alias'].includes(h[3])){
        count('firstHits',id,null);count('firstAlias',id,null);continue;
      }
      (h[3]==='exact'?exact:alias).push(h);
    }
    if(exact.length)count('firstHits',id);
    else if(alias.length)count('firstAlias',id);
    const victims=[...new Set(exact.map(h=>keyOf(h[0])))];
    round.events.push(event('first',n,s.t,id,{
      weapon:s.w??null,speed:validCount(s.v)?s.v:null,
      hit:exact.length?true:null,link:exact.length?'exact':alias.length?'alias':null,
      damage:exact.length?exact.reduce((v,h)=>v+h[2],0):null,
      victim:victims.length===1?victims[0]:null,victims
    }));
  }
  if(hasFlash)for(const row of source.flashes){
    if(!Array.isArray(row)||!finite(row[1])||!present(row[0])){invalidate('flashes');continue;}
    const id=keyOf(row[0]),tick=row[1],end=row[2];
    count('flashes',id);
    round.events.push(event('flash',n,tick,id,{
      victim:id,duration:row.length>3?(finite(row[3])&&row[3]>=0?row[3]:null):hz&&finite(end)&&end>=tick?(end-tick)/hz:null
    }));
  }
  if(finite(replay.plant))round.events.push(event('plant',n,replay.plant,null));
  round.events.sort((a,b)=>a.tick-b.tick||rank[a.kind]-rank[b.kind]);
  if(source?.damage&&typeof source.damage==='object'&&!Array.isArray(source.damage)){
    for(const id of Object.keys(source.damage))lookup(id);
    round.damage=roster.size?0:null;
    for(const p of roster.values()){
      const hp=read(source.damage,p.id);
      p.damage=validCount(hp)?hp:null;
      round.damage=sum(round.damage,p.damage);
    }
  }
  round.players=[...roster.values()];
  for(const field of unavailable){
    round[field]=null;
    if(field in flags)for(const p of round.players)p[field]=null;
  }
  if(unavailable.has('openings'))round.opening=null;
  return round;
}

/**
 * Build once when a replay is loaded. Event rows share references with
 * their round indexes; no source objects are modified or returned.
 * Round damage uses explicit round totals. Match damage uses M1 profiles.
 * First-shot damage is a subset. It must not be summed to reconstruct ADR.
 */
export function buildSummary(data) {
  const source=Array.isArray(data?.rounds)?data.rounds:[];
  const hz=finite(data?.rate)&&data.rate>0?data.rate:null;
  const headshot=source.some(r=>Array.isArray(r.kills)&&r.kills.some(k=>typeof k?.[4]==='boolean'));
  const rounds=source.map(r=>readRound(data,r,hz,headshot)).sort((a,b)=>a.n-b.n);
  const totals={rounds:rounds.length,...counts(fields,rounds.length?0:null),...counts(nonEnemy,rounds.length?0:null)};
  const playersById=new Map();
  const events=[];
  for(const round of rounds){
    addCounts(totals,round,fields);addCounts(totals,round,nonEnemy);
    for(const e of round.events)events.push(e);
    for(const row of round.players){
      if(!playersById.has(row.id))playersById.set(row.id,{id:row.id,name:row.name,rounds:0,...counts(fields)});
      const p=playersById.get(row.id);
      p.rounds++;addCounts(p,row,fields);
    }
  }
  const players=[...playersById.values()];
  totals.damage=players.length?0:null;
  for(const p of players){
    const profile=read(data.training?.profiles,p.id);
    const damage=profile?.kda?.damage_dealt;
    p.damage=validCount(damage)&&(!finite(profile.rounds)||profile.rounds===p.rounds)?damage:null;
    totals.damage=sum(totals.damage,p.damage);
  }
  return {totals,rounds,players,events};
}
