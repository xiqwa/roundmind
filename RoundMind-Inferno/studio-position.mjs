// Post-match only. The rates below keep their own event denominators.
// No hidden opponent data is used by the personal information panel.
import {shotAudit} from './studio-discipline.mjs';
import {entry,canonicalTrades,crossfire,exchangeLead} from './studio-aim.mjs';
import {viewAt} from './studio-camera.mjs';

const finite=Number.isFinite;
const names={
  stop:['急停','移动后首枪速度达标 / 有完整速度窗且站立落地的移动首枪。'],
  opening:['首发','关联对敌伤害的分段首枪 / 全部分段首枪。含穿烟及预开枪。'],
  spray:['连发','三发及以上同枪连发段中，关联伤害的发数 / 连发总发数。'],
  hit:['有效弹','关联至少一次对敌枪伤的发数 / 本类全部开火。每发最多计一次。'],
  aim:['预瞄','开火前一刻，候选对手眼位与准星方向夹角不超过 2° 的比例。2° 为本地复盘参考。'],
  first:['先手','首伤前一刻双方均持枪的对位中，本人先造成伤害的比例。按本人枪种筛选，同刻或持物不明不计。'],
  scope:['开镜首发','首枪前一刻确认开镜的分段中，首枪关联伤害的比例。开镜占比另列。'],
  far:['远距','候选枪线距离至少 1,000 u 的首枪中，对该候选造成伤害的比例。'],
  hold:['架点','前 0.25 秒持续低速且站立落地的分段首枪中，关联伤害的比例。'],
  alive:['击后存活','本类武器造成击杀后 3 秒内未阵亡的比例。提前结束的回合不计。'],
  space:['跟进','参与首杀或首死后，队友在 4 秒内跟进越线的比例。属于配合线索。'],
  win:['首战','参与首杀或首死时，本人取得首杀的比例。首战不等同于全部突破。'],
  traded:['补回','队友阵亡时本人在 950 u 内，5 秒内反杀同一对手的比例。重复补回归最近一次阵亡。同刻、回合提前结束且无人补回不计。'],
  double:['双线','交叉枪线候选中，两人朝向、遮挡与烟闪均符合当前枪线条件的比例。'],
  clutch:['残局','成为最后一人后，至少一次造成对敌枪伤的残局比例。']
};
export const profiles={
 rifle:['步枪手','只看步枪。移动后首枪与连续火力分开核对。',['stop','opening','spray','aim','first','hit'],[23,22,18,14,13,10]],
 sniper:['狙击手','只看狙击枪。开镜时机、架点与远距首发优先，压枪和爆头不加权。',['scope','hold','far','opening','alive','stop'],[24,18,17,16,14,11]],
 entry:['突破手','全武器。首战、后续跟进和对位先手优先，单看首死会漏掉换出的空间。',['win','space','first','stop','opening','spray'],[22,21,18,16,13,10]],
 second:['补枪手','全武器。回看可支援范围、补回与双线，距离近不代表一定有枪线。',['traded','double','first','opening','stop','hit'],[26,18,18,15,13,10]],
 anchor:['守点手','全武器。架点首枪、交叉枪线与对位为主，可单独筛选防守侧。',['hold','double','first','alive','aim','clutch'],[25,20,18,15,12,10]],
 all:['综合','全武器。适合混用步枪、狙和手枪的选手。',['stop','opening','hit','aim','first','alive'],[20,20,17,15,15,13]]
};
const median=a=>{const n=a.length;if(!n)return null;const x=[...a].sort((a,b)=>a-b);return (x[n>>1]+x[(n-1)>>1])/2;};
const ratio=a=>{const used=a.filter(x=>typeof x.yes==='boolean'),yes=used.filter(x=>x.yes).length,n=used.length;
 return {yes,n,value:n?yes/n:null,refs:a};};
export function stopSummary(all){
  const count=kind=>all.filter(s=>s.kind===kind).length;
  const eligible=all.filter(x=>typeof x.stop==='boolean');
  const rate=rows=>ratio(rows.map(s=>({...s,yes:s.stop})));
  return {...rate(all),clear:rate(eligible.filter(s=>s.clear===true)),steady:count('steady'),air:count('air'),duck:count('duck'),
    missing:count('missing'),accelerating:count('accelerating'),time:median(eligible.filter(s=>s.stop&&finite(s.ms)).map(s=>s.ms))};
}
function reference(n,t,yes,desc){return {n,t,yes,desc};}
const fmt=(x,n=1)=>finite(x)?x.toFixed(n):'—';
const describe=s=>s.w.toUpperCase()+' · '+fmt(s.v)+' u/s';
// Camera tracks use display names, the event stream uses internal weapon IDs.
// A knife, utility, a planted device or an absent track is not a verified gun.
const heldGuns=new Map();
for(const [family,names] of Object.entries({
  rifle:'ak47 aug famas galilar galil m4a1 m4a4 m4a1s m4a1silencer m4a1silenceroff sg553 sg556',
  sniper:'awp g3sg1 scar20 ssg08',
  other:'bizon ppbizon pp19bizon cz75a cz75auto deagle deserteagle dualberettas elite fiveseven glock glock18 hkp2000 p2000 m249 mac10 mag7 mp5sd mp5 mp7 mp9 negev nova p250 p90 revolver r8revolver sawedoff tec9 ump45 usps uspsilencer uspsilenceroff xm1014'
}))for(const key of names.split(' '))heldGuns.set(key,family);
const heldFamily=w=>heldGuns.get(String(w??'').toLowerCase().replace(/^weapon_/,'').replace(/[^a-z0-9]/g,''));
const cache=new WeakMap();
export function positionProfile(match,id,side='all',requested='auto',world=null){
  let by=cache.get(match);
  if(!by||by.world!==world){by={world,rows:new Map()};cache.set(match,by);}
  const key=[id,side,requested].join(':');
  if(by.rows.has(key))return by.rows.get(key);
  const all=shotAudit({match,id,side,world});
  const rifles=all.filter(s=>s.family==='rifle').length,snipers=all.filter(s=>s.family==='sniper').length;
  const preferred=snipers>rifles&&snipers>=3?'sniper':rifles>=3?'rifle':'all';
  const role=Object.hasOwn(profiles,requested)?requested:preferred;
  const [label,advice,axis,weights]=profiles[role];
  const restricted=role==='rifle'||role==='sniper';
  const list=all.filter(s=>!restricted||s.family===role);
  const groups=Object.fromEntries(Object.keys(names).map(n=>[n,[]]));
  const add=(k,...args)=>groups[k].push(reference(...args));
  const rows=[],head=[],opportunity=[],zoom=[],lead=[],closeTimes=[],unscoped=[];
  const selected=w=>!restricted||heldFamily(w)===role;
  let zoomOn=0;
  for(const s of list){
    const {n,t,w,hits,stop,angle,scoped,distance,target}=s;
    const scored=hits.length>0;
    const name=w.toUpperCase(),why=describe(s);
    add('stop',n,t,stop,why+' · '+s.reason);
    add('opening',n,t,scored,why);
    if(s.steady)add('hold',n,t,scored,why);
    if(scoped===true)add('scope',n,t,scored,why);
    if(s.family==='sniper'&&scoped===false)unscoped.push(s);
    if(s.family==='sniper'&&scoped===true){
      zoomOn++;
      const round=match.rounds.find(r=>r.n===n);
      // Only a recorded unscoped tick establishes the start. A gap or the
      // start of the round censors duration without losing the known state.
      for(let tick=t-2;tick>=round.start;tick--){
        const active=viewAt(round,id,tick)?.action.scoped;
        if(active===true)continue;
        if(active===false)zoom.push(1000*(t-1-tick)/match.rate);
        break;
      }
    }
    if(s.clear===true&&finite(angle)){
      opportunity.push(s);
      add('aim',n,t,angle<=2,name+' · '+fmt(angle,2)+'° · '+Math.round(distance)+' u');
      if(distance>=1000)add('far',n,t,hits.some(h=>h[0]===target),name+' · '+Math.round(distance)+' u');
    }
    if(s.sequenceKnown===false)continue;
    for(const a of s.shots){
      const ok=!!a.hits?.length;
      add('hit',n,a.t,ok,name+' · '+(ok?'关联伤害':'未关联伤害'));
      if(s.shots.length>=3)add('spray',n,a.t,ok,name+' · '+s.shots.length+' 连发');
      for(const h of a.hits)if(h[1])head.push(h[1]==='head');
    }
  }
  for(const r of match.rounds){
    const rd=match.training?.rounds?.[r.n];
    const team=r.frames[0]?.[1].find(p=>p[0]===id)?.[1];
    if(!rd||!team||side!=='all'&&team!==side)continue;
    const n=r.n,ctx={match,me:{id},rd,replay:r,hz:match.rate,mapId:match.map,names:match.names,getWorld:()=>world};
    rows.push(n);
    for(const d of rd.duels||[]){
      const actor=d.roles?.find(x=>x.id===id);
      if(!actor)continue;
      const foe=d.pair.find(p=>p!==id);
      const wel=rd.impacts?.find(e=>e.actor_id===id&&e.victim_id===foe&&e.gun&&e.tick>=d.t&&e.tick<=d.end);
      const family=heldFamily(viewAt(r,id,d.t-1)?.weapon);
      if(!family||!heldFamily(viewAt(r,foe,d.t-1)?.weapon)||restricted&&family!==role)continue;
      const result=actor.opening==='first_dealt'?true:actor.opening==='first_received'?false:null;
      add('first',n,d.t,result,(finite(d.dist)?Math.round(d.dist)+' u':'距离未知')+' · '+(result===null?'同刻或未知':result?'先造成伤害':'先受伤'));
      if(!world||result!==true)continue;
      const seq=exchangeLead(ctx,d).find(x=>x.id===id);
      if(!seq?.tied)continue;
      const i=seq.points.findIndex(p=>p.reason==='有射线通过'&&p.angle!=null&&p.angle<=30);
      if(i>0&&seq.points[i-1].reason!=='受闪程度未知'&&seq.points[i-1].reason!=='证据不全'&&wel&&wel.tick===d.t){
        const at=seq.points[i].t;
        if(seq.points.slice(i).every(p=>p.reason==='有射线通过'&&p.angle!=null&&p.angle<=30))lead.push((d.t-at)*1000/match.rate);
      }
    }
    for(const e of rd.trades||[]){
      if(e.killer_id!==id||!selected(e.weapon)||!rd.impacts?.some(a=>a.gun&&a.actor_id===id&&a.tick===e.tick&&a.victim_id===e.victim_id))continue;
      const stop=e.tick+3*match.rate;
      const death=r.kills.find(([t,,victim])=>victim===id&&t>=e.tick&&t<=stop);
      add('alive',n,e.tick,death?false:stop<=r.end?true:null,e.weapon.toUpperCase()+' · '+(death?'3 秒内阵亡':stop<=r.end?'3 秒存活':'回合结束'));
    }
    if(restricted)continue;
    for(const e of rd.entries||[])if(e.player_id===id){
      const q=entry(ctx,e);
      add('win',n,e.tick,e.role==='killer',e.role==='killer'?'首杀':'首死');
      add('space',n,e.tick,q.follow?true:q.at==null||r.end<e.tick+4*match.rate?null:false,q.status);
    }
    const inWindow=e=>e.avenged_by?.tick>e.tick&&e.avenged_by.tick<=Math.min(e.tick+5*match.rate,r.end);
    const unique=canonicalTrades({trades:(rd.trades??[]).filter(inWindow)});
    for(const e of rd.trades||[]){
      if(e.victim_side!==team||e.victim_id===id||!e.frame_available||
         !e.in_range_teammates?.some(m=>m.player_id===id&&finite(m.distance)&&m.distance>=0&&m.distance<=950))continue;
      const same=e.avenged_by?.tick===e.tick;
      const resolved=unique.includes(e);
      const partial=!resolved&&e.tick+5*match.rate>r.end;
      const yes=same||partial?null:resolved&&e.avenged_by.player_id===id;
      const t=yes?e.avenged_by.tick:e.tick,duration=(t-e.tick)/match.rate;
      if(yes)closeTimes.push(duration);
      add('traded',n,t,yes,yes?'补回 · '+fmt(duration,2)+' 秒':
        same?'同刻先后未知':partial?'回合不足 5 秒':'近距队友阵亡');
    }
    for(const c of rd.cross||[])if(c.player_id===id||c.teammate_id===id){
      const cf=crossfire(ctx,c),paths=cf.paths.map(p=>p.path?.clear);
      add('double',n,c.tick,paths.includes(false)?false:paths.every(x=>x===true)?true:null,cf.status);
    }
    for(const c of rd.clutch||[])if(c.player_id===id)
      add('clutch',n,c.start_tick,rd.impacts?.some(x=>x.actor_id===id&&x.gun&&x.tick>=c.start_tick)??null,'一打'+c.opponents);
  }
  const axes=axis.map((k,i)=>({key:k,name:names[k][0],note:names[k][1],weight:weights[i],...ratio(groups[k])}));
  // Only describe profiles with broad coverage. The figure is an event index, not a percentile.
  const valid=axes.filter(a=>a.n>=3),coverage=valid.reduce((v,a)=>v+a.weight,0);
  const usedRounds=new Set(valid.flatMap(a=>a.refs.filter(f=>f.yes!=null).map(f=>f.n))).size;
  const index=valid.length>=4&&coverage>=65&&usedRounds>=3?
    Math.round(100*valid.reduce((v,a)=>v+a.value*a.weight,0)/coverage):null;
  const out={role,label,advice,preferred,all,list,axes,index,coverage,usedRounds,rifles,snipers,rounds:rows.length,
    stop:stopSummary(list),first:ratio(groups.opening),hit:ratio(groups.hit),spray:ratio(groups.spray),hold:ratio(groups.hold),
    head:ratio(head.map(yes=>({yes}))),aimMedian:median(opportunity.map(s=>s.angle)),time:median(lead),timed:lead.length,
    zoom:median(zoom),zoomCount:zoom.length,zoomKnown:zoomOn+unscoped.length,zoomOn,
    offscope:unscoped.length,tradeTime:median(closeTimes),contested:opportunity.length};
  by.rows.set(key,out);return out;
}
