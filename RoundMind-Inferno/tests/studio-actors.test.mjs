import test from 'node:test';
import assert from 'node:assert/strict';
import {Group} from '../vendor/three.module.min.js';
import {figures,actorPose} from '../studio-actors.mjs';

const p={id:'p2',side:'T',alive:true,x:20,y:0,z:0,yaw:0,pitch:0,at:90,weapon:'AWP',duck:1};
const old={...p,x:0,at:82};
const base={tick:90,previousPlayers:[old],gunfire:[[91,'p2','awp']],throws:[[92,'T','fire','p2']]};
test('pose uses only authorized history and visible events',()=>{
 const a=actorPose(p,base);
 assert.equal(a.speed,160);assert.equal(a.duck,1);assert.equal(a.weapon,'scope');
 assert.ok(a.stride>0);assert.equal(a.throwing,0);assert.equal(a.recoil,0);
 assert.deepEqual(a,actorPose(p,{tick:90,previousPlayers:[old],get replay(){throw Error('global frame read');}}));
 assert.equal(actorPose(p,{...base,previousPlayers:[]}).speed,0);
 assert.equal(actorPose(p,{...base,tick:91}).recoil,1);
 assert.equal(actorPose(p,{...base,tick:92}).throwing,1);
 assert.equal(actorPose(p,{...base,tick:128}).throwing,0);
});
test('replay rejects future, stale, opposite-side and dead prior poses',()=>{
 const row=['p2','T',true,0,0,0,0,0];
 const speed=(tick,r)=>actorPose(p,{tick:90,replay:{frames:[[tick,r?[r]:[]]]}}).speed;
 assert.equal(speed(82,row),160);
 for(const t of [10,90,100])assert.equal(speed(t,row),0);
 assert.equal(speed(82,['p2','CT',true,...row.slice(3)]),0);
 assert.equal(speed(82,['p2','T',false,...row.slice(3)]),0);
});
test('draw matrices are tick deterministic after scrub, hidden actors vanish and resources detach',()=>{
 const scene=new Group(),rig=figures(scene);
 const render=t=>{rig.update([p],null,{...base,tick:t});return scene.children.flatMap(m=>[...m.instanceMatrix.array.slice(0,16*m.count)]);};
 const snapshot=render(90);assert.ok(snapshot.length>500&&snapshot.every(Number.isFinite));
 assert.notDeepEqual(render(92),snapshot);assert.deepEqual(render(90),snapshot);
 rig.update([p],p.id,base);assert.ok(scene.children.every(m=>!m.count));
 rig.destroy();assert.equal(scene.children.length,0);
});
