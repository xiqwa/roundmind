import test from 'node:test';
import assert from 'node:assert/strict';
import {queryObservation,queryFlashEffect,throwWindow} from '../studio-observation.mjs';
import {bearing,cellName,coarseSignals,inferredAreas,loudnessBand} from '../studio-info-model.mjs';
import {describe} from '../studio-evidence.mjs';
import {classifyQuestion} from '../studio-intent.mjs';
import {renderInfoReview,reviewAt} from '../studio-info-review.mjs';
import {info} from '../studio-info.mjs';

const world={raycast:()=>Infinity,blocked:()=>false,floorAt:()=>0};
const actor=(id,x,y,side='CT')=>[id,side,true,x,y,0,0,0,100,'knife',0];
const guarded=(a,key)=>Object.defineProperty(a,key,{get(){throw Error('unauthorized access '+key)}});
const cues=[
  [160,'gun',0,80,0,'S(-9,9)','gunshot'],[164,'gun',0,80,0,'S(-9,9)','gunshot'],
  [172,'step',4,30,1,'S(-9,9)','step'],[180,'throw',6,35,1,'S(-9,9)','pin_pull'],
  [188,'bounce',4,80,0,'S(-4,1)','bounce'],[193,'blast',1,97,0,'S(4,2)','detonate']
];
function opts(){
  const rd={smokes:[],flashes:[],throws:[[180,'CT','hegrenade','p1'],[181,'CT','flashbang','p1'],
    [181,'CT','flashbang','p2'],[181,'T','fire','p8']],channels:{p1:{cues:cues.slice(),half:8,tier:'half_buy'}}};
  const replay={n:1,start:90,frames:[
    [92,[actor('p1',300,300),actor('p2',-2300,800),actor('p8',-100,500,'T')]],
    ...[160,168,176,184].map(t=>[t,[actor('p1',300,300),actor('p2',-2300,800),actor('p8',-100,500,'T')]]),
    [192,[actor('p1',300,300),actor('p2',-2300,800),actor('p8',750,325,'T')]],
    [196,[actor('p1',300,300),['p2','CT',false],actor('p8',750,325,'T')]],
    guarded([204],1)
  ]};
  return {datasetId:'test',mapId:'de_mirage',focusId:'p1',round:1,tick:200,hz:64,world,replay,
    data:{hz:64,rounds:{1:rd}},rd,stamp:String,who:id=>id,me:{id:'p1',side:'CT'}};
}
const area=e=>inferredAreas(e.record,e.estimates.sounds);
const ask=async(q,o=opts())=>describe((await classifyQuestion(q)).kind,queryObservation(o),q);
const review=o=>reviewAt({...o,data:{training:o.data,rate:o.hz,map:o.mapId}});

test('V3 direct origins only: impact and bounce locations remain sounds but never a people estimate',()=>{
  const o=opts(),e=queryObservation(o);
  assert.equal(e.estimates.sounds.signals.length,6);
  assert.deepEqual(e.estimates.sounds.signals.map(s=>s.range_u),[2000,900,650,1100,2400,2400]);
  assert.deepEqual(e.estimates.sounds.signals.slice(0,2).map(s=>s.origin),['utility_effect','utility_effect']);
  const before=area(e);
  assert.deepEqual(before.map(s=>s.sector).sort(),['S(-1,0)','S(0,1)','S(1,0)']);
  o.rd.channels.p1.cues=cues.slice(0,-2);
  assert.deepEqual(area(queryObservation(o)),before);
  o.rd.channels.p1.cues=cues.slice(-2);
  assert.deepEqual(area(queryObservation(o)),[]);
  assert.match(info(o,{infoPage:'areas'}),/无法估计人数/);
});

test('constant bearing rotates with observer yaw; original cue relative direction stays fixed',()=>{
  assert.equal(bearing('S(1,0)',[325,325,0],0),0);
  assert.equal(bearing('S(1,0)',[325,325,0],90),2);
  assert.equal(bearing('S(0,0)',[325,325,0],90),-1);
  assert.equal(bearing('S(1,0)',null,0),null);
  assert.equal(cellName('de_mirage','S(-4,0)'),'B 包点');
  const o=opts(),e=queryObservation(o);
  o.replay.frames.at(-2)[1][0][6]=90;
  assert.deepEqual(queryObservation(o).estimates.sounds,e.estimates.sounds);
});

test('replay and review never access the legacy true cell, even on an otherwise valid cue',()=>{
  const o=opts(),prior=queryObservation(o),before=review(o);
  const rows=o.rd.channels.p1.cues;
  o.rd.channels.p1.cues=rows.map(c=>guarded(c.slice(),5));
  assert.deepEqual(queryObservation(o),prior);
  assert.deepEqual(review(o),before);
  assert.doesNotMatch(JSON.stringify(prior),/S\(-9,9\)/);
  assert.deepEqual([0,20,29,45,81,96,null].map(loudnessBand),[0,22,30,45,68,94,null]);
  const gun=prior.estimates.sounds.signals.find(c=>c.t===164);
  assert.deepEqual([gun.sector,gun.listener_tick],['S(1,0)',160]);
  o.replay.frames.find(f=>f[0]===160)[1][0][6]=90;
  assert.equal(queryObservation(o).estimates.sounds.signals.find(c=>c.t===164).sector,'S(0,1)');
  o.replay.frames=o.replay.frames.filter(f=>f[0]!==160);
  const stale=queryObservation(o).estimates.sounds.signals.find(c=>c.t===164);
  assert.deepEqual([stale.sector,stale.listener_tick],[null,null]);
});

test('short automatic bursts pool their strongest signal; faint and stale cues cannot require occupancy',()=>{
  const shots=Array.from({length:24},(_,i)=>({kind:'gun',faint:false,t:200-i,sector:'S(1,1)',strength:75}));
  const [g]=coarseSignals(shots,[],200);
  assert.equal(g.samples,24);
  assert.equal(g.weight,.75);
  assert.equal(g.high,1);
  assert.equal(g.low,1);
  assert.equal(coarseSignals(shots,[],265)[0].low,0);
  assert.equal(coarseSignals([{...shots[0],faint:true}],[],200)[0].low,0);
  assert.deepEqual(coarseSignals(shots,[],1161),[]);
});

test('coincident throws, per-kind peak, retrospective pre-throw and unknown thrower excluded',()=>{
  const o=opts();
  o.rd.throws.push([190,'CT','bad','p8'],guarded([202],1));
  const r=queryObservation(o).record;
  assert.deepEqual(r.throws.map(s=>s.player_id),['p1','p2','p1']);
  const w=throwWindow(o.rd.throws.slice(0,4),'CT',200);
  assert.equal(w.concurrent,2);
  assert.equal(w.peak_tick,181);
  assert.deepEqual(w.same,{kind:'flashbang',total:2,t:181});
  const html=info(o,{infoPage:'throw'});
  assert.match(html,/同刻同类最多/);
  assert.match(html,/回看前摇 #165/);
  assert.doesNotMatch(html,/bad|p8|#205/);
});

test('malformed flash does not erase a valid current event; latest incomplete event is retained otherwise',()=>{
  const a=[['p1',10,null],['p1',25,210],['p1',30,null]];
  assert.equal(queryFlashEffect(a,'p1',200).remaining_s,10/64);
  assert.equal(queryFlashEffect(a,'p1',211).source_tick,30);
  assert.equal(queryFlashEffect(a,'p1',211).duration_s,null);
});

test('historical teammate sight fan ends before death, no post-death sweep',()=>{
  const o=opts(),e=queryObservation(o);
  const x=e.estimates.sight.history.find(s=>s.last_alive);
  assert.equal(x.source_tick,192);
  assert.ok(x.uncovered.length>0);
  assert.equal(e.estimates.sight.rows.find(x=>x.id==='p2').reason,'dead');
  assert.match(info(o,{infoPage:'team'}),/阵亡前/);
});

test('no hidden data in any subpanel, at any future offset; independent post-match comparison changes',()=>{
  const o=opts();
  const before=review(o);
  const html=()=>['view','areas','throw','sound','team'].map(infoPage=>info(o,{infoPage,audio:'all'}));
  const rendered=html(),serialized=JSON.stringify(queryObservation(o));
  o.replay.frames.at(-2)[1][2]=actor('other',-1e3,-999,'T');
  o.replay.frames.at(-2)[1].push(actor('p9',-200,0,'T'));
  o.rd.channels.p1.cues.push(guarded([201],1));
  o.rd.throws.push(guarded([201],1));
  o.rd.flashes.push(guarded([null,201],0));
  o.rd.smokes.push(guarded([201],2));
  o.replay.kills=guarded([],0);
  o.replay.winner='T';
  assert.deepEqual(html(),rendered);
  assert.equal(JSON.stringify(queryObservation(o)),serialized);
  assert.doesNotMatch(serialized,/other|p8|p9|"miss"|"high"|"low"/);
  const after=review(o);
  assert.notDeepEqual(after,before);
  assert.deepEqual(after.compared.map(x=>x.weight),before.compared.map(x=>x.weight));
  assert.equal(after.at,196);
  assert.equal(before.compared[0].miss,0);
  assert.equal(after.compared[0].miss,1);
  assert.equal(after.absent.length,1);
  assert.doesNotMatch(rendered.join(''),/赛后对照|实录人数|info-review/);
  assert.match(renderInfoReview({...o,data:{training:o.data,rate:64,map:o.mapId}}),/id="info-review"/);
});

test('queries respect subtype filters and do not claim a blast identifies a player',async()=>{
  assert.match((await ask('哪里人多，哪里人少')).lines.join(''),/独立估计/);
  assert.match((await ask('爆点有人吗')).lines.join(''),/不能说明/);
  assert.match((await ask('落地声来自哪边')).lines.join(''),/第三次/);
  assert.match((await ask('这颗闪有没有帮队友进入香蕉道？')).lines.join(''),/不能确认对手受闪/);
  assert.equal((await ask('最近的脚步声从哪传来')).refs[0].tick,172);
  assert.match((await ask('我们丢了几颗闪')).lines.join(''),/2 次闪光弹/);
  assert.match((await ask('最近的掩体')).lines.join(''),/眼高/);
  assert.match((await ask('队友阵亡前的视野')).lines.join(''),/192/);
});
