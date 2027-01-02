import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {buildSummary} from '../studio-summary.mjs';

const load=name=>JSON.parse(gunzipSync(readFileSync(new URL('../assets/'+name+'.json.gz',import.meta.url))));
const sample=load('studio'),pro=load('pro');
const sum=(rows,key)=>rows.reduce((a,v)=>a+v[key],0);
const compact=({kills,deaths,firstShots,firstHits,trades,tradedDeaths,flashes,openings,headshots,damage})=>
  [kills,deaths,firstShots,firstHits,trades,tradedDeaths,flashes,openings,headshots,damage];
const shot=(id,t,hits)=>({id,t,w:'p250',hits,v:75});
function fixture(kills=[],details={}) {
  return {
    source:'local',rate:64,names:{a:'A',b:'B',c:'C',d:'D',e:'E'},
    rounds:[{n:1,start:0,end:1000,frames:[[0,[['a','T'],['b','CT'],['c','CT'],['d','CT'],['e','T']]]],kills}],
    training:{rounds:{1:details}}
  };
}

test('Mirage sample matches profiles and evidence per player',()=>{
  const result=buildSummary(sample);
  assert.deepEqual(compact(result.totals),[62,62,375,56,9,9,72,9,34,6822]);
  assert.equal(result.totals.firstAlias,9);
  assert.equal(result.events.length,515);
  assert.equal(result.totals.rounds,9);
  for(const p of result.players){
    const profile=sample.training.profiles[p.id];
    assert.equal(p.kills,profile.kda.kills);
    assert.equal(p.deaths,profile.kda.deaths);
    assert.equal(p.damage,profile.kda.damage_dealt);
    assert.equal(p.headshots,profile.mechanics.headshot_kills);
    assert.equal(p.openings,profile.opening.kills);
    assert.equal(p.rounds,profile.rounds);
  }
  for(const key of ['kills','deaths','firstShots','firstHits','firstAlias','trades','tradedDeaths','flashes','openings','headshots']){
    assert.equal(result.totals[key],sum(result.players,key));
    assert.equal(result.totals[key],sum(result.rounds,key));
  }
  if(sample.training.rounds[1].damage){
    assert.equal(sum(result.rounds,'damage'),result.totals.damage);
    for(const r of result.rounds)assert.equal(r.damage,sum(r.players,'damage'));
  }else assert.ok(result.rounds.every(r=>r.damage===null&&r.players.every(p=>p.damage===null)));
});

test('round winner and explicit damage never replace the full-match profile',()=>{
  const d=fixture([],{damage:{a:40,b:0,c:20,d:0,e:10}});
  d.rounds[0].winner='T';
  const s=buildSummary(d);
  assert.equal(s.rounds[0].winner,'T');
  assert.equal(s.rounds[0].damage,70);
  assert.equal(s.rounds[0].players.find(p=>p.id==='b').damage,0);
  assert.equal(s.totals.damage,null);
  delete d.training.rounds[1].damage.a;
  delete d.rounds[0].winner;
  const partial=buildSummary(d).rounds[0];
  assert.equal(partial.winner,null);
  assert.equal(partial.damage,null);
  assert.equal(partial.players.find(p=>p.id==='a').damage,null);
});

test('Inferno excerpt separates two team deaths and two C4 deaths and preserves unknown channels',()=>{
  const s=buildSummary(pro);
  assert.deepEqual(compact(s.totals),[131,135,null,null,32,40,null,21,null,null]);
  assert.equal(s.totals.teamDeaths,2);
  assert.equal(s.totals.environmentDeaths,2);
  assert.equal(s.totals.unknownDeaths,0);
  assert.equal(s.events.filter(e=>e.kind==='kill').length,131);
  assert.equal(s.events.filter(e=>e.kind==='kill'&&e.trade).length,32);
  assert.equal(s.players.find(p=>p.name==='NiKo').kills,18);
  assert.ok(s.players.every(p=>p.damage===null&&p.firstHits===null&&p.flashes===null));
  assert.equal(s.rounds.find(r=>r.n===13).environmentDeaths,2);
  assert.equal(s.rounds.find(r=>r.n===5).teamDeaths,1);
  assert.equal(s.rounds.find(r=>r.n===12).teamDeaths,1);
  assert.ok(s.rounds.every(r=>r.opening?.opening&&r.opening.id));
});

test('indexes are in canonical round/tick order and point to replayable timestamps',()=>{
  for(const data of [sample,pro]){
    const s=buildSummary(data);
    assert.deepEqual(s.events,s.rounds.flatMap(r=>r.events));
    for(const r of s.rounds){
      let prev=-Infinity;
      for(const e of r.events){
        assert.ok(e.tick>=prev&&e.tick>=r.start&&e.tick<=r.end);
        assert.equal(e.round,r.n);
        if(e.kind!=='plant')assert.ok(Object.hasOwn(data.names,e.id));
        prev=e.tick;
      }
    }
  }
  const s=buildSummary(sample);
  const trade=s.events.find(e=>e.tick===36871&&e.kind==='kill');
  assert.deepEqual([trade.id,trade.victim,trade.trade,trade.tradeTick,trade.tradeDelay,trade.tradeVictim],['p1','p7',true,36633,3.72,'p8']);
  const first=s.events.find(e=>e.kind==='first'&&e.tick===3086);
  assert.deepEqual([first.id,first.speed,first.hit,first.damage],['p8',66.41,true,100]);
  const flash=s.events.find(e=>e.kind==='flash'&&e.tick===4213&&e.id==='p8');
  const raw=sample.training.rounds[1].flashes.find(r=>r[1]===4213&&r[0]==='p8');
  assert.equal(flash.duration,raw[3]??17/64);
});

test('one shot linked to multiple exact injuries counts once, aliases and unlinked rows stay separate',()=>{
  const data=fixture([],{
    first:[shot('a',21,[['b','head',51,'exact'],['c','chest',30,'exact']]),
      shot('a',80,[['b','chest',9,'alias']]),shot('a',130,[])],
    flashes:[['b',12,76],['b',22,null]]
  });
  const before=structuredClone(data);
  const s=buildSummary(data);
  const shots=s.events.filter(e=>e.kind==='first');
  assert.deepEqual([s.totals.firstShots,s.totals.firstHits,s.totals.firstAlias],[3,1,1]);
  assert.deepEqual(shots.map(e=>e.hit),[true,null,null]);
  assert.deepEqual(shots.map(e=>e.damage),[81,null,null]);
  assert.equal(shots[0].victim,null);
  assert.deepEqual(shots[0].victims,['b','c']);
  assert.equal(s.totals.damage,null);
  assert.deepEqual(s.events.filter(e=>e.kind==='flash').map(e=>e.duration),[1,null]);
  assert.deepEqual(data,before);
});

test('5 s endpoint included, non-trades excluded and multiple avenged deaths only credit one kill',()=>{
  const data=fixture([[420,'d','a','ak47',false],[100,'a','b','usp',true],[250,'a','c','usp',false]]);
  const s=buildSummary(data);
  assert.equal(s.totals.trades,1);
  assert.equal(s.totals.tradedDeaths,2);
  const trade=s.events.at(-1);
  assert.equal(trade.tradeTick,250);
  assert.equal(trade.tradeCount,2);
  assert.equal(trade.tradeVictim,'c');
  assert.equal(s.rounds[0].opening.tick,100);
  assert.equal(s.players.find(p=>p.id==='d').trades,1);
  const counts=rows=>buildSummary(fixture(rows)).totals.trades;
  assert.equal(counts([[100,'a','b'],[421,'c','a']]),0);
  assert.equal(counts([[100,'a','b'],[150,'b','a']]),0);
  assert.equal(counts([[100,'a','b'],[150,'e','a']]),0);
  assert.equal(counts([[100,'a','b'],[100,'c','a']]),0);
});

test('ambiguous opening, missing evidence, unknown side and self-kills remain explicit',()=>{
  const s=buildSummary(fixture([[100,'a','b'],[100,'e','c'],[102,'d','d']]));
  assert.equal(s.totals.openings,null);
  assert.equal(s.rounds[0].opening,null);
  assert.equal(s.totals.selfDeaths,1);
  assert.equal(s.totals.deaths,3);
  assert.equal(s.totals.kills,2);
  const unclear=buildSummary(fixture([[100,'z','b']]));
  assert.equal(unclear.totals.unknownDeaths,1);
  assert.equal(unclear.totals.trades,null);
  assert.equal(unclear.totals.deaths,1);
  const d=fixture();
  delete d.rounds[0].kills;
  assert.deepEqual(compact(buildSummary(d).totals),Array(10).fill(null));
  assert.deepEqual(compact(buildSummary({rounds:[]}).totals),Array(10).fill(null));
});

test('absent and empty event streams are distinct and a partial match is never silently completed',()=>{
  const data=fixture([], {first:[],flashes:[]});
  const a=buildSummary(data);
  assert.equal(a.totals.firstShots,0);
  assert.equal(a.totals.flashes,0);
  data.rounds.push({...data.rounds[0],n:2});
  const b=buildSummary(data);
  assert.equal(b.totals.firstShots,null);
  assert.equal(b.totals.flashes,null);
  assert.ok(b.players.every(p=>p.firstShots===null&&p.flashes===null));
  assert.equal(b.totals.deaths,0);
});
