import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {generate} from './studio-optics-build.mjs';
import {measureView} from '../studio-optics.mjs';
import {sampleView,worldForMap} from '../pov-effects.mjs';
import {states} from '../studio-core.mjs';

const bytes=name=>readFileSync(new URL('../'+name,import.meta.url));
const {world}=worldForMap('de_inferno');
const smoke=[1000,2408,[790.84,2370.51,136.03]];
function at(x,y,z) {
  return {x,y,z,yaw:Math.atan2(smoke[2][1]-y,smoke[2][0]-x)*180/Math.PI,pitch:0,alive:true,duck:0};
}
const front=at(877.6,2662.25,140.08),wall=at(443.33,2468.13,202.47);
function compare(w,p,rows,tick) {
  const smokes=rows.map(([startTick,endTick,[x,y,z]])=>({startTick,endTick,endMeasured:endTick!=null,center:{x,y,z}}));
  const original=sampleView({world:w,eye:p,yaw:p.yaw,pitch:p.pitch,alive:p.alive,smokes,tick});
  const {center,periphery}=original.combined;
  assert.equal(periphery.samples,134);
  const result=measureView(w,p,rows,tick);
  assert.deepEqual(result,{
    center:center.transmittance,
    affected:periphery.solidAngleAffectedFraction,
    blocked:periphery.solidAngleBlockedFraction,
    active:original.smokes.filter(s=>s.exists).length,
    estimated:original.smokes.filter(s=>s.exists&&s.endKind==='fallback_estimate').length
  });
  return result;
}
test('generated numerical kernels reflect the current source files',()=>{
  assert.equal(bytes('studio-optics.mjs').toString().replace(/\r\n/g,'\n'),generate());
});
test('synthetic Inferno smoke in front reproduces THEORY.md to four decimals',()=>{
  const result=compare(world,front,[smoke],1640);
  assert.deepEqual(result,{center:.0036,affected:.5073,blocked:.4534,active:1,estimated:0});
});
test('wall, out of view, edge, crouch and fading match sampleView',()=>{
  for(const [p,tick] of [[wall,1640],[{...front,yaw:front.yaw+180},1640],
     [{...front,yaw:front.yaw+18},1640],[{...front,duck:1,pitch:3.5},1640],[front,2400]]) {
    compare(world,p,[smoke],tick);
  }
});
test('multilayer product, left-closed interval, fallback expiry after 22 s',()=>{
  const fallback=[1000,null,smoke[2]];
  assert.equal(measureView(world,front,[fallback],999).active,0);
  assert.equal(measureView(world,front,[fallback],1000).estimated,1);
  compare(world,front,[smoke,fallback,[2400,2700,smoke[2]]],1640);
  const empty={center:1,affected:0,blocked:0,active:0,estimated:0};
  assert.deepEqual(measureView(world,front,[fallback],2408),empty);
  assert.deepEqual(measureView(world,front,[],1400),empty);
});
test('missing pose, smoke source, bad active coordinates, and absent geometry fail explicitly',()=>{
  assert.throws(()=>measureView(world,null,[],0),/位置/);
  assert.throws(()=>measureView(world,{...front,yaw:null},[],0),/朝向/);
  assert.throws(()=>measureView(world,{...front,alive:false},[],0),/阵亡/);
  assert.throws(()=>measureView(null,front,[],0),/网格/);
  assert.throws(()=>measureView(world,front,null,0),/记录/);
  assert.throws(()=>measureView(world,front,[[6,null,null]],42),/落点/);
});
test('only the player pose is read. Future smoke locations are ignored',()=>{
  const guarded=new Proxy(front,{get(o,k){
    assert.ok(['x','y','z','yaw','pitch','duck','alive','action','fov'].includes(k));return o[k];
  }});
  const future=[2000,3500,null];
  Object.defineProperty(future,2,{get(){throw Error('future location should not be read')}});
  assert.deepEqual(measureView(world,guarded,[smoke,future],1640),measureView(world,front,[smoke],1640));
});
test('Mirage R1 / Atlas / tick 3325 from the packaged Studio sample',()=>{
  const sample=JSON.parse(gunzipSync(bytes('assets/studio.json.gz')));
  const p=states(sample.rounds[0],3325,sample.names).find(p=>p.id==='p2');
  const result=compare(worldForMap(sample.map).world,p,sample.training.rounds[1].smokes,3325);
  assert.equal(result.active,1);
  console.log('Atlas @ 3325',result);
});
