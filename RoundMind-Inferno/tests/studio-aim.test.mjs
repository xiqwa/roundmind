import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {CollisionWorld,decodeMesh} from '../collision.mjs';
import {entry,crossfire,response,canonicalTrades,clearing,roles,progression,motionEvidence,fireSequence,exchangeLead,line} from '../studio-aim.mjs';
import {flashAt,smokeOnLine,sniperProfile} from '../studio-mechanics.mjs';
import {states} from '../studio-core.mjs';
import {renderTraining} from '../training.mjs';
const read=name=>readFileSync(new URL('../assets/'+name,import.meta.url));
const match=JSON.parse(gunzipSync(read('studio.json.gz')));
const buf=read('de_mirage.mesh');
const {vertices,indices}=decodeMesh(buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.byteLength));
const world=new CollisionWorld(vertices,indices);
function context(n,id){
 const replay=match.rounds.find(r=>r.n===n),tick=replay.start;
 const players=states(replay,tick,match.names);
 return {replay,names:match.names,players,match,tick,data:match.training,round:n,focusId:id,tab:'aim',
   mapId:match.map,hz:match.rate,rd:match.training.rounds[n],me:players.find(p=>p.id===id),getWorld:()=>world};
}
test('R6 record separates unblocked response from the initially closed line',()=>{
 const ctx=context(6,'p1'),e=ctx.rd.trades.find(e=>e.tick===36633);
 const r=response(ctx,e);
 assert.equal(r.status,'延迟补回');
 assert.equal(r.start.blocked,9);assert.equal(r.finish.blocked,0);
 assert.equal(r.start.t,36629);assert.equal(r.finish.t,36869);
 assert.equal(r.dmg.damage,100);assert.deepEqual(r.after,[3,1]);
 assert.equal(e.avenged_by.tick,36871);
 assert.equal(r.lane.through.t,36837);
 assert.equal(r.lane.blocked,29);
 assert.equal(r.lane.elapsed,204/64);
 assert.equal(r.lane.remaining,34/64);
 assert.equal(response({...ctx,getWorld:()=>null},e).lane.through,null);
});
test('a low event speed can follow a reversal or pre-existing low speed',()=>{
 const c=context(1,'p8');
 const s=c.rd.first.find(x=>x.t===3086&&x.id==='p8');
 const m=motionEvidence(s);
 assert.equal(m.kind,'reverse');
 assert.equal(m.ms,109);
 assert.deepEqual([m.peak.t,m.floor.t,m.end.t],[3074,3082,3086]);
 assert.equal(m.floor.v.toFixed(1),'10.0');
 const steady=s.motion.map(([t])=>[t,s.v,0]);
 assert.equal(motionEvidence({...s,motion:steady}).kind,'steady');
 assert.equal(motionEvidence({...s,motion:steady.slice(1)}).kind,'partial');
 assert.equal(motionEvidence({...s,v:0}).kind,'missing');
 assert.equal(motionEvidence({...s,motion:undefined}).kind,'missing');
 assert.deepEqual(motionEvidence({...s,motion:[...s.motion,[s.t+1,250,0]]}),m);
});
test('split a weapon sequence on gaps, keep multiple targets and reject ambiguous starts',()=>{
 const s={id:'p1',t:80,w:'ak47'},hit=[['p3','head',99],['p4','chest',25]];
 const a=['p1',80,'ak47',20,[]],b=['p1',95,'ak47',5,hit],c=['p1',111,'ak47',12,[]];
 const x=fireSequence({gunEvents:[c,['p2',90,'ak47',50,[]],a,['p1',85,'awp',5,[]],b]},s);
 assert.equal(x.length,2);assert.deepEqual(x[1].hits,hit);
 assert.equal(fireSequence({gunEvents:[a,a,b]},s),null);
 assert.equal(fireSequence({},s),null);
});
test('only pre-contact readings contribute to both 3D angular traces',()=>{
 const c=context(1,'p8'),d=c.rd.duels.find(x=>x.t===3086);
 const xs=exchangeLead(c,d),a=xs.find(x=>x.id==='p8'),b=xs.find(x=>x.id==='p6');
 assert.equal(a.tied,true);
 assert.equal(a.points.length,32);
 assert.equal(a.last.t,3085);
 assert.equal(a.last.angle,.17);assert.equal(b.last.angle,.90);
 assert.equal(a.first.blocked,9);assert.equal(a.last.blocked,3);
 assert.deepEqual(exchangeLead(c,{...d,lead:[...d.lead,[3086,...d.lead[0].slice(1)]]}),xs);
 const gap=exchangeLead(c,{...d,lead:d.lead.slice(2)});
 assert.equal(gap[0].tied,false);
 assert.equal(exchangeLead({...c,getWorld:()=>null},d)[0].clear,0);
});
test('a flash overlap never alone proves blocked or clear lanes',()=>{
 const self={id:'a',x:0,y:0,z:0,yaw:0,alive:true},foe={...self,id:'b',x:100};
 const rd={smokes:[],flashCoverage:true,flashes:[['a',90,99,.13]]};
 const ctx={rd,getWorld:()=>({raycast:()=>Infinity}),hz:64};
 const resolve=t=>line(ctx,[self,foe],'a','b',t).clear;
 assert.equal(resolve(89),true);assert.equal(resolve(98),null);assert.equal(resolve(99),true);
 rd.flashes=[['a',90,345,3.99]];
 assert.equal(resolve(98),null);
 rd.flashes=[['a',90,345,null]];
 assert.equal(resolve(98),null);
});
test('all real sequences reconcile with the original gunfire and fall strictly inside their rounds',()=>{
 let n=0,used=0,duels=0;
 for(const r of match.rounds){
   const c=context(r.n,'p8');
   const rows=c.rd.first.flatMap(s=>fireSequence(c.rd,s,c.data.gap).map(b=>[b.t,s.id,s.w]));
   const sorted=x=>x.map(e=>e.join(':')).sort();
   assert.deepEqual(sorted(rows),sorted(c.rd.gunfire));
   n+=rows.length;
   for(const s of c.rd.first){
     const m=motionEvidence(s);
     assert.notEqual(m.kind,'missing');
     assert.ok(m.rows.every(p=>p.t>=r.start&&p.t<=s.t));
     used+=m.rows.length;
   }
   for(const d of c.rd.duels){
     assert.ok(exchangeLead(c,d).every(x=>x.tied&&x.last.t===d.t-1));duels++;
   }
 }
 assert.deepEqual([n,used,duels],[1162,6373,84]);
});
test('short blind events remain distinct from objective assist events',()=>{
 const rows=Object.values(match.training.rounds).flatMap(rd=>rd.utilityActions);
 const flashes=rows.filter(a=>a.kind==='enemy_flash');
 assert.equal(flashes.length,30);
 assert.deepEqual(flashes.filter(e=>e.blind_seconds<.6).map(e=>e.tick),[33535,47237]);
 assert.ok(flashes.every(e=>!('value' in e)));
 assert.equal(rows.filter(a=>a.kind==='flash_assist').length,1);
});
test('R4 gunfire during a flash does not imply a hit or incapacity',()=>{
 const c=context(4,'p6'),s=c.rd.first.find(s=>s.id==='p6'&&s.t===23936);
 const burst=fireSequence(c.rd,s);
 assert.equal(burst.length,13);
 const overlap=burst.filter(b=>flashAt(c.rd,'p6',b.t)===true);
 assert.equal(overlap.length,7);
 assert.equal(overlap[0].t,24004);
 assert.ok(overlap.every(b=>!b.hits.length));
});
test('the first-shot information jump requests only the prior tick in the same round',()=>{
 const c=context(1,'p8'),calls=[];
 const box={contains:()=>false,querySelector:()=>null,scrollTop:0};
 const old=globalThis.document;
 try{
  globalThis.document={activeElement:null};
  renderTraining(box,{...c,tick:3086,inspectInfo:(...a)=>calls.push(a)});
 }finally{if(old===undefined)delete globalThis.document;else globalThis.document=old;}
 assert.match(box.innerHTML,/data-inspect-info="3085"/);
 box.onclick({target:{closest:()=>({dataset:{inspectInfo:'3085'}})}});
 assert.deepEqual(calls,[[3085,1]]);
});
test('one avenger kill contributes once, same tick order remains unknown',()=>{
 const e=tick=>({tick,avenged_by:{tick:90,kill_id:1}});
 assert.deepEqual(canonicalTrades({trades:[e(75),e(88),e(90)]}),[e(88)]);
});
test('R5 follow crosses actual contact plane; mere teammate proximity in R1 does not suffice',()=>{
 const ctx=context(5,'p4'),a=entry(ctx,ctx.rd.entries[0]);
 assert.equal(a.follow.t,29528);assert.equal(a.follow.id,'p3');
 assert.equal(a.follow.gain,175);
 const one=context(1,'p8');
 assert.equal(entry(one,one.rd.entries[0]).follow,null);
});
test('all archived crossfire candidates reviewed against geometry, smoke and flash',()=>{
 const results=match.rounds.flatMap(r=>{
   const c=context(r.n,'p8');
   return c.rd.cross.map(e=>crossfire(c,e));
 });
 assert.equal(results.length,16);assert.equal(results.filter(r=>r.status==='双线覆盖候选').length,2);
 const ctx=context(4,'p8');
 assert.equal(crossfire({...ctx,getWorld:()=>null},ctx.rd.cross[0]).status,'射界证据不全');
});
test('clutch bearing samples are tick-addressable and use actual prior pitch and yaw',()=>{
 const ctx=context(3,'p6'),start=ctx.rd.clutch[0].start_tick;
 const a=clearing(ctx,start,ctx.replay.end);
 assert.ok(a.list.length);assert.ok(a.list.every(e=>e.tick>=start));
 assert.ok(a.list.some(e=>e.offset!=null&&e.tick<a.d.t));
 assert.ok(a.list.every(e=>e.sector?.length===2));
});
test('missing smoke end or blind duration never infers clear sight',()=>{
 const a={x:0,y:0,z:0},b={x:200,y:0,z:0};
 assert.equal(smokeOnLine([[90,null,[100,0,0]]],100,a,b),null);
 assert.equal(flashAt({flashCoverage:true,flashes:[['p1',90,null]]},'p1',100),null);
 assert.equal(flashAt({flashCoverage:true,flashes:[['p1',101,110]]},'p1',100),false);
});
test('AWP motion and throw adjacency drive observed tags independently of raw kill total',()=>{
 const s=sniperProfile(match,'p8');
 assert.equal(s.style,'机动换位');assert.equal(s.shift,700);assert.equal(s.forward,1916);
 assert.equal(s.support,3);assert.equal(s.count,4);
 assert.equal(sniperProfile(match,'p2').style,'样本不足');
});
test('no role total, no invented missing axis or half, evidence links point to real rounds',()=>{
 const c=context(1,'p8'),r=roles(c);
 assert.ok(!('role_rating' in c.data.profiles.p8));
 assert.equal(r.role,'狙击');assert.equal(r.axes[5].ratio,null);
 assert.equal(roles(c,'CT').n,0);assert.equal(progression(c).at(-1).period,1);
 assert.equal(r.axes.reduce((s,a)=>s+a.weight,0),100);
 for(const a of r.axes)for(const ref of a.refs){
   const replay=match.rounds.find(r=>r.n===ref.n);
   assert.ok(ref.t>=replay.start&&ref.t<=replay.end);
 }
});
test('all ten players in all rounds render without missing fields or phantom jumps',()=>{
 const old=globalThis.document;
 try{
 globalThis.document={activeElement:null};
 for(const r of match.rounds)for(const id of Object.keys(match.names)){
   const ctx=context(r.n,id);
   const box={contains:()=>false,querySelector:()=>null,scrollTop:0};
   renderTraining(box,ctx);
   for(const val of ['first','duels','trade','context','entry','sniper','tools','clutch','role','all']){
     const opt=['entry','sniper','tools','clutch'].includes(val)?'scene':'view';
     box.onclick({target:{closest:()=>({dataset:{opt,val}})}});
     assert.doesNotMatch(box.innerHTML,/undefined|NaN|role_rating|overall_100/);
     for(const [,t,n] of box.innerHTML.matchAll(/data-go="([0-9]+)" data-r="([0-9]*)"/g)){
       const target=match.rounds.find(q=>q.n===(Number(n)||r.n));
       assert.ok(+t>=target.start&&+t<=target.end,[val,id,n,t].join('/'));
     }
   }
 }
 }finally{if(old===undefined)delete globalThis.document;else globalThis.document=old;}
});
