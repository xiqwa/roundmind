import test from 'node:test';
import assert from 'node:assert/strict';
import {Group} from '../vendor/three.module.min.js';
import {actorPose,figures,inspectPose} from '../studio-actors.mjs';
import {footAt} from '../studio-motion.mjs';
import {sceneCues,munitions} from '../studio-markers.mjs';

const p={id:'p',side:'CT',alive:true,x:0,y:0,z:0,yaw:0,pitch:0,at:130,weapon:'Flashbang',duck:0};
const f={tick:130,focusId:'p',cinematicMotion:true,tickRate:64,throws:[[138,'CT','flashbang','p']]};
test('only playback can pre-roll a throw, display does not mutate inspection evidence',()=>{
  const prep=actorPose(p,f);
  assert.ok(prep.windup>.96);
  assert.equal(prep.throwAge,Infinity);
  assert.equal(prep.throwing,0);
  assert.equal(inspectPose(p,f).action,'持道具');
  assert.equal(actorPose({...p,highRate:true,pin:0},f).windup,0);
  const swing=actorPose(p,{...f,tick:135});
  assert.ok(swing.swing>.5&&swing.windup<.5);
  const release=actorPose(p,{...f,tick:138});
  assert.equal(release.swing,1);
  assert.equal(release.windup,0);
  assert.equal(release.throwAge,0);
  assert.equal(release.throwing,1);
  assert.equal(actorPose(p,{...f,tick:179}).throwing,0);
  assert.equal(actorPose(p,{...f,tick:138,previewInspectIds:['p']}).throwAge,Infinity);
});
test('observation refuses replay, future throw details, full-tick camera, projected effects and previews',()=>{
  const forbidden=()=>{throw Error('read retrospective data');};
  const future=[138];Object.defineProperty(future,'3',{get:forbidden});
  const safe={...f,observation_mode:'player_observation',throws:[future],previewInspectIds:['p'],
    get replay(){return forbidden();},get tracks(){return forbidden();},get effects(){return forbidden();},
    get poseStates(){return forbidden();}};
  assert.equal(actorPose(p,safe).windup,0);
  assert.equal(inspectPose(p,safe).action,'持道具');
  assert.deepEqual(sceneCues(safe),{flying:[],bursts:[]});
});
test('a standing foot cancels translation and the displayed pose is seek stable',()=>{
  const replay={frames:Array.from({length:60},(_,i)=>[i,[['p','CT',true,i*3,0,0,0,0,100,'p250',0]]])};
  const at=t=>actorPose({...p,at:t,x:t*3},{tick:t,replay});
  const a=at(4);
  at(55);
  assert.deepEqual(at(4),a);
  let checks=0;
  for(let i=1;i<55;i++){
    for(const side of [-1,1]){
      const start=footAt(at(i),side),end=footAt(at(i+1),side);
      if(start.lift===0&&end.lift===0){
        assert.ok(Math.abs(start.adv-end.adv-3)<1e-7);checks++;
      }
    }
  }
  assert.ok(checks>25);
});
test('recoil returns after a burst, fractional time changes action without moving event onset',()=>{
  const gunfire=[100,106,113].map(t=>[t,'p','ak47']);
  const frame={tick:113,gunfire};
  const shot=actorPose(p,frame);
  assert.equal(shot.burst,3);assert.equal(shot.shotAge,0);
  assert.equal(shot.recoil,1);assert.equal(shot.flash,true);
  assert.ok(actorPose(p,{...frame,tick:121,visualTick:121.5}).recoil<actorPose(p,{...frame,tick:121}).recoil);
  assert.ok(actorPose(p,{...frame,tick:124}).recover>.8);
  assert.equal(actorPose(p,{...frame,tick:146}).shotAge,Infinity);
  assert.equal(actorPose(p,{...frame,tick:112,visualTick:112.98}).burst,2);
  assert.equal(actorPose(p,{...frame,focusId:'p',previewInspectIds:['p']}).shotAge,Infinity);
});
test('3D effects follow recorded spans, expire at detonation and release all instance pools',()=>{
  const tracks=[{id:1,kind:'hegrenade',points:[[120,1,2,3],[124,5,6,7],[137,15,16,17],[141,19,20,21]]}];
  const effects=[{type:'hegrenade',tick:139,position:[11,12,13],projectile_id:1}];
  const at=t=>({tick:t,tracks,effects});
  assert.deepEqual(sceneCues(at(122)).flying[0].pos,[3,4,5]);
  assert.equal(sceneCues(at(132)).flying.length,0);
  assert.equal(sceneCues(at(138)).bursts.length,0);
  assert.equal(sceneCues(at(139)).flying.length,0);
  assert.equal(sceneCues(at(139)).bursts.length,1);
  assert.equal(sceneCues(at(224)).bursts.length,0);
  const scene=new Group(),fx=munitions(scene);
  const draw=frame=>{fx.update(frame);return scene.children.flatMap(m=>[...m.instanceMatrix.array.slice(0,m.count*16)]);};
  const first=draw(at(123));assert.ok(first.length>0);
  assert.ok(draw(at(143)).every(Number.isFinite));
  assert.deepEqual(draw(at(123)),first);
  assert.deepEqual(draw({...at(139),observing:true}),[]);
  fx.destroy();assert.equal(scene.children.length,0);
});
test('reload boundaries follow the recorded interval and camera flags have priority',()=>{
  const frame={...f,tick:116,throws:[],poseStates:{p:[[100,0,4],[108,4,4],[116,4,4],[124,0,4]]}};
  assert.equal(actorPose(p,frame).reloadPhase,.5);
  assert.equal(actorPose({...p,highRate:true,action:{reload:false}},frame).reload,false);
  assert.equal(actorPose(p,{...frame,tick:124}).reload,false);
});
test('stair IK touches only the closeup actor and leaves raw track coordinates unchanged',()=>{
  const scene=new Group(),actors=figures(scene);
  let rays=0;
  const frame={...f,closeup:true,footWorld:{raycast:()=>{rays++;return 9;}}};
  actors.update([Object.freeze(p)],null,frame);
  assert.equal(rays,2);assert.equal(p.z,0);
  actors.update([p],null,{...frame,observing:true});assert.equal(rays,2);
  actors.destroy();assert.equal(scene.children.length,0);
});
