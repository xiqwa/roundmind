import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {CollisionWorld,decodeMesh} from '../collision.mjs';
import {shotAudit} from '../studio-discipline.mjs';

const open={raycast:()=>Infinity};
function track(...positions){
  const bytes=Buffer.alloc(26*positions.length);
  for(const [i,p] of positions.entries()){
    const off=i*26;
    bytes.writeUInt16LE(p.t??99,off);
    for(const [axis,k] of ['x','y','z'].entries())bytes.writeInt32LE((p[k]??0)*32,off+2+axis*4);
    bytes.writeInt16LE((p.yaw??0)*128,off+14);
    bytes.writeInt16LE((p.pitch??0)*128,off+16);
    bytes[off+18]=p.duck??0;bytes[off+19]=100;
    bytes[off+22]=p.fov??90;bytes[off+23]=(p.air?32:0)|(p.scope?2:0);
    bytes[off+24]=p.known??127;
  }
  return bytes.toString('base64');
}
function fixture({pre={},fire={},target={x:500},speeds,gun='ak47',hits=[],data={}}={}){
  const values=speeds??[...Array(14).fill(200),73,60,5];
  const s={id:'a',t:100,w:gun,v:values.at(-1),hits,motion:values.map((v,i)=>[84+i,v,0])};
  const rd={first:[s],live:0,flashes:[],flashCoverage:true,smokes:[],...data};
  const actors={a:track(pre,{...fire,t:100}),b:track(target)};
  const frames=[[98,[['a','T',true],['b','CT',true]]]];
  const r={n:1,start:0,end:160,frames,camera:{v:1,actors,guns:[]}};
  const match={rounds:[r],training:{gap:16,rounds:{1:rd}},rate:64};
  return {match,r,s,rd,read:(world=open)=>shotAudit({match,id:'a',world})[0]};
}

test('requires 16 preceding contiguous speeds with a high before the shot',()=>{
  const a=fixture().read();
  assert.deepEqual([a.stop,a.steady,a.crossing,a.ms],[true,false,98,31]);
  const row=(...tail)=>fixture({speeds:[...Array(17-tail.length).fill(5),...tail]}).read();
  assert.equal(row(75).steady,true);
  assert.equal(row(75).stop,null);
  assert.equal(row(76).kind,'accelerating');
  assert.equal(row(76).stop,null);
  assert.equal(row(76,76).stop,false);
  assert.equal(row(76,75).stop,true);
  assert.equal(row(76,75).ms,0);
  assert.equal(row(200,20,150,70,10).ms,16);
  const raw=fixture({speeds:[...Array(16).fill(110),75]});
  Object.assign(raw.s,{v:75,low:false,limit:75}); // event speed rounded down for display
  assert.equal(raw.read().stop,false);
});

test('partial crouch, air, incomplete velocity and unknown pose are separate from success',()=>{
  for(const [fire,kind] of [[{duck:1},'duck'],[{duck:255},'duck'],[{air:true},'air'],[{known:0},'missing']]){
    const p=fixture({fire}).read();
    assert.deepEqual([p.kind,p.stop,p.ms,p.steady],[kind,null,null,false]);
  }
  for(const edit of [
    ({s})=>s.motion.splice(9,1),
    ({s})=>s.motion.push(s.motion[3]),
    ({s})=>s.v=0,
    ({s})=>s.v=null,
    ({r})=>delete r.camera,
    ({rd})=>rd.live=85
  ]){
    const ctx=fixture();edit(ctx);
    assert.equal(ctx.read().kind,'missing');
    assert.equal(ctx.read().stop,null);
  }
  const future=fixture();future.s.motion.push([101,245,0]);
  assert.deepEqual(future.read(),fixture().read());
  assert.deepEqual(shotAudit({match:{rounds:[]},id:'a'}),[]);
});

test('families and historical event gaps retain all hit groups and isolate first-shot outcomes',()=>{
  for(const [gun,family,limit] of [['ak47','rifle',75],['scar20','sniper',55],['glock','pistol',95],
     ['mp5sd','smg',95],['nova','other',95]]){
    const p=fixture({gun}).read();
    assert.deepEqual([p.family,p.limit],[family,limit]);
    assert.equal(p.sequenceKnown,false);
  }
  const hits=[['b','head',10,'exact'],['c','chest',25,'exact']];
  const p=fixture({data:{gunEvents:[['a',115,'ak47',21,hits],['a',100,'ak47',5,[]],
    ['a',131,'ak47',36,[]],['c',102,'ak47',1,[]],['a',102,'usp_silencer',3,[]]]}}).read();
  assert.equal(p.sequenceKnown,true);
  assert.deepEqual(p.hits,[]);
  assert.deepEqual(p.shots,[{t:100,v:5,hits:[]},{t:115,v:21,hits}]);
});

test('prior-tick angle includes height, pitch and zoom, independently of hit results',()=>{
  const a=fixture({target:{x:500,z:500},pre:{pitch:-45},fire:{yaw:180}}).read();
  assert.deepEqual([a.sightTick,a.clear,a.distance,a.angle,a.target],[99,true,707,0,'b']);
  const behind=fixture({pre:{yaw:180},hits:[['b','head',90,'exact']]}).read();
  assert.deepEqual([behind.angle,behind.clear,behind.stop],[180,false,true]);
  const zoom=fixture({pre:{scope:true,fov:10},target:{x:500,y:50}}).read();
  assert.deepEqual([zoom.scoped,zoom.scopedAtFire,zoom.angle,zoom.clear],[true,false,5.71,false]);
  const missing=fixture({target:{x:500,t:100}}).read();
  assert.deepEqual([missing.clear,missing.angle,missing.target,missing.stop],[null,null,null,true]);
});

test('prefers nearest feasible line even when a blocked rival was hit, never selects an ally',()=>{
  const ctx=fixture({hits:[['b','head',100,'exact']]});
  ctx.r.frames[0][1].push(['c','CT',true],['d','T',true],['e','CT',true]);
  Object.assign(ctx.r.camera.actors,{c:track({x:500,y:50}),d:track({x:500,y:25}),e:track({x:470,y:70})});
  const p=ctx.read({raycast:(o,dir)=>dir.y<.04?100:Infinity});
  assert.deepEqual([p.clear,p.angle,p.target],[true,5.71,'c']);
  assert.equal(ctx.read().target,'b');
  assert.equal(ctx.read({raycast:()=>100}).clear,false);
});

test('smoke, walls, uncertain flash strength and missing data never imply clear sight',()=>{
  assert.equal(fixture({data:{smokes:[[90,101,[200,0,0]]]}}).read().clear,false);
  assert.equal(fixture({data:{smokes:[[90,null,[200,0,0]]]}}).read().clear,null);
  assert.equal(fixture({data:{flashes:[['a',99,100,.01]]}}).read().clear,null);
  assert.equal(fixture({data:{flashes:[['a',98,99,.01]]}}).read().clear,true);
  assert.equal(fixture({data:{flashes:[['b',98,103,.1]]}}).read().clear,true);
  assert.equal(fixture({data:{flashes:[['a',100,120,.3]]}}).read().clear,true);
  assert.equal(fixture({data:{flashCoverage:false}}).read().clear,null);
  assert.equal(fixture().read({raycast:()=>NaN}).clear,null);
  assert.equal(fixture().read({raycast:()=>{throw new Error('no mesh');}}).clear,null);
});

test('cached side filters reuse geometry; a newly loaded mesh invalidates an unknown lane',()=>{
  const {match}=fixture();
  const cfg={match,id:'a'};
  assert.equal(shotAudit(cfg)[0].clear,null);
  let rays=0;
  cfg.world={raycast(){rays++;return Infinity;}};
  const all=shotAudit(cfg);
  assert.equal(all[0].clear,true);
  assert.equal(shotAudit(cfg),all);
  assert.equal(shotAudit({...cfg,side:'T'})[0],all[0]);
  assert.deepEqual(shotAudit({...cfg,side:'CT'}),[]);
  assert.equal(rays,9);
});

test('Mirage reconciles all 1162 events and separates ground speed from clear-contact opportunities',()=>{
  const asset=file=>readFileSync(new URL('../assets/'+file,import.meta.url));
  const match=JSON.parse(gunzipSync(asset('studio.json.gz')));
  const buf=asset('de_mirage.mesh');
  const {vertices,indices}=decodeMesh(buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.byteLength));
  const world=new CollisionWorld(vertices,indices);
  const all=Object.keys(match.names).flatMap(id=>shotAudit({match,id,world}));
  const count=xs=>[xs.length,xs.filter(x=>x.stop).length,xs.filter(x=>x.stop!=null).length];
  assert.deepEqual(count(all),[375,103,198]);
  assert.deepEqual(count(all.filter(p=>p.clear)),[178,61,110]);
  assert.equal(all.flatMap(p=>p.shots).length,1162);
  assert.ok(all.every(p=>p.sequenceKnown&&p.shots[0].t===p.t&&p.sightTick===p.t-1));
  assert.equal(all.filter(p=>p.clear&&p.shots.every(q=>!q.hits.length)).length,84);
  assert.equal(all.filter(p=>p.family==='sniper'&&p.scoped&&!p.scopedAtFire).length,35);
  const p8=shotAudit({match,id:'p8',world});
  assert.deepEqual(count(p8),[23,5,10]);
  assert.deepEqual(count(p8.filter(p=>p.clear)),[15,5,9]);
  const p=p8.find(p=>p.n===1&&p.t===3086);
  assert.deepEqual([p.target,p.angle,p.distance,p.blocked,p.ms,p.clear],['p6',.18,1986,3,109,true]);
});
