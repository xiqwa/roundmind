import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as THREE from '../collector/vendor/three/three.module.min.js';

// The renderer's import map lives in the host page. Exercise its rig with the
// same bundled Three.js library and no WebGL context or external libraries.
const path = new URL('../collector/replay3d.mjs', import.meta.url);
const code = readFileSync(path, 'utf8');
const source = `import * as THREE from '${new URL('./vendor/three/three.module.min.js',path).href}';\n` +
  code.slice(code.indexOf('const SIDE_COLORS'));
const {fieldKit,makeFieldRig,poseFieldRig,motionTracks,motionAt,fallenAt,Replay3D} =
  await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const origin=['p','CT',true,9,18,3,90,15,100,'weapon_m4a1_silencer',0];
const row=(x,duck=0)=>origin.map((v,i)=>i===3?x:i===10?duck:v);
const frames=[[100,[row(0)]],[108,[row(8)]],[116,[row(16)]],[124,[row(600)]]];

test('Field kit has one indexed skin, finite geometry and valid joint weights per side',()=>{
  for (const side of ['T','CT']) {
    const geometry=fieldKit(side);
    const rig=makeFieldRig(geometry,new THREE.MeshStandardMaterial());
    assert.ok(rig.mesh.isSkinnedMesh);
    assert.equal(geometry.groups.length,0);
    assert.ok(geometry.index.count/3<16000);
    for (const attr of Object.values(geometry.attributes)) assert.ok(attr.array.every(Number.isFinite));
    const {skinWeight,skinIndex}=geometry.attributes;
    for (let i=0;i<skinWeight.count;i++) {
      assert.equal(skinWeight.getX(i),1);
      assert.ok(skinIndex.getX(i)<rig.skeleton.bones.length);
    }
  }
});

test('Weapon and eyes follow recorded yaw, pitch and crouch without changing the root',()=>{
  const rig=makeFieldRig(fieldKit('CT'),new THREE.MeshStandardMaterial());
  for (const duck of [0,.5,1]) {
    const input=row(15,duck);
    const pose=poseFieldRig(rig,input);
    assert.equal(pose.gear,'rifle');
    assert.equal(rig.mesh.rotation.z,Math.PI/2);
    assert.ok(Math.abs(rig.joints.rifle.rotation.y-Math.PI/12)<1e-8);
    assert.equal(rig.joints.head.position.z,64-18*duck);
    assert.equal(rig.joints.bootL.position.z,4);
    assert.equal(rig.joints.bootR.position.z,4);
    assert.equal(rig.joints.handR.position.distanceTo(rig.joints.rifle.position),0);
    assert.deepEqual(input,row(15,duck));
    for(const joint of rig.skeleton.bones) assert.ok(joint.matrixWorld.elements.every(Number.isFinite));
  }
  const incomplete=row(8);
  incomplete[6]=null;
  assert.equal(poseFieldRig(rig,incomplete).gear,null);
  assert.equal(rig.joints.rifle.scale.x,0);
  const twin=makeFieldRig(rig.mesh.geometry,new THREE.MeshBasicMaterial(),rig.skeleton);
  assert.equal(twin.skeleton,rig.skeleton);
});

test('Gait and weapon flash are seek-stable and do not infer shots or teleport strides',()=>{
  const events=[{kind:'shots',actor_id:'p',tick:111}];
  const track=motionTracks(frames,events).get('p');
  const a=motionAt(track,112);
  assert.equal(a.distance,12);
  assert.equal(a.flash,true);
  assert.equal(motionAt(track,124).distance,16);
  assert.equal(motionAt(track,110).flash,false);
  assert.equal(motionAt(track,114).flash,false);
  assert.equal(motionAt(motionTracks(frames).get('p'),112).flash,false);
  assert.deepEqual(motionAt(track,112),a);
});

test('Only an explicit kill can create a fallen pose, anchored to the event or last valid sample',()=>{
  const event={kind:'kills',victim_id:'p',tick:120,victim_position:[55,66,77]};
  const track=motionTracks(frames,[event]).get('p');
  assert.equal(fallenAt(track,119),null);
  assert.equal(fallenAt(motionTracks(frames).get('p'),150),null);
  assert.equal(fallenAt(track,136).fall,.5);
  assert.equal(fallenAt(track,152).fall,1);
  assert.deepEqual(fallenAt(track,152).row.slice(3,6),[55,66,77]);
  assert.deepEqual(frames[2][1][0].slice(3,6),[16,18,3]);
});

test('Head follows the neck through every stage of a standing or crouched fall',()=>{
  const rig=makeFieldRig(fieldKit('T'),new THREE.MeshStandardMaterial());
  const {vest,head}=rig.joints;
  for(const duck of [0,.5,1]) for(const pitch of [-89,0,89]){
    const input=row(20,duck);
    input[7]=pitch;
    let previous;
    for(let i=0;i<=64;i++){
      poseFieldRig(rig,input,{fall:i/64});
      const neck=new THREE.Vector3(0,0,28.2*vest.scale.z)
        .applyQuaternion(vest.quaternion).add(vest.position);
      assert.ok(head.position.distanceTo(neck)<5);
      if(i===0) assert.equal(head.position.z,64-18*duck);
      if(previous) assert.ok(head.position.distanceTo(previous)<1.7);
      previous=head.position.clone();
    }
  }
});

test('Wall between shoulder and camera forces another camera angle',()=>{
  const replay=Object.create(Replay3D.prototype);
  replay.followRay=new THREE.Ray();
  replay.worldMesh=new THREE.Mesh(new THREE.BoxGeometry(2,400,400).translate(-60,0,0));
  const camera=replay.shoulderCamera(new THREE.Vector3(),0);
  assert.ok(camera.x>-59);
  assert.ok(camera.length()>80);
});
