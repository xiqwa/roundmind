import {strict as assert} from 'node:assert';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import * as THREE from '../collector/vendor/three/three.module.min.js';

// Exercise the browser module against the bundled Three.js implementation.
// Replace only the import map and OrbitControls, which needs an actual canvas.
const root=new URL('../collector/',import.meta.url);
const source=readFileSync(new URL('replay3d.mjs',root),'utf8')
  .replace("'three'",JSON.stringify(new URL('vendor/three/three.module.min.js',root).href))
  .replace("'./mirror.mjs'",JSON.stringify(new URL('mirror.mjs',root).href))
  .replace("import {OrbitControls} from '/vendor/three/OrbitControls.js';",'');
const {Replay3D}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const V=(x=0,y=0,z=0)=>new THREE.Vector3(x,y,z);
const rad=THREE.MathUtils.degToRad;
const sample=(id='a',x=0,yaw=0)=>[id,'CT',true,x,0,0,yaw,0,100,null,0];

function fixture(geometry=new THREE.BoxGeometry(800,800,2).translate(0,0,-5)) {
  const r=Object.create(Replay3D.prototype);
  const camera=new THREE.PerspectiveCamera(60,1.7,2,10000);
  camera.up.set(0,0,1);
  camera.position.set(0,-560,180);
  const bounds=new THREE.Box3(V(-400,-400,-4),V(400,400,240));
  Object.assign(r,{
    mode:'orbit',camera,followRay:new THREE.Ray(),worldMesh:new THREE.Mesh(geometry),
    bounds,boundsCenter:bounds.getCenter(V()),size:1000,controls:{target:V(),update(){}},
    markers:new Map(),kits:{CT:true,T:true},eventMarker:{},cutPlane:{},twinMarkers:new Map(),
    drawEffects(){}, drawRays(){}, _pose(){}, paint(){this.painted=this.cameraAvailable;},
  });
  return r;
}

function display(r,frames,opts={}) {
  r.frame({
    player:'a',mode:'follow',names:{},effects:[],lines:[],roundFrames:frames,roundMoments:[],
    states:frames[0][1],tick:frames[0][0],cut:900,...opts,
  });
  return r.camera.position.clone();
}

test('Camera ray and near-plane offsets remain ahead of a wall from multiple directions',()=>{
  const wall=new THREE.BoxGeometry(2,900,900).translate(-60,0,0);
  const r=fixture(wall);
  const visibility=new THREE.Raycaster();
  r.worldMesh.material.side=THREE.DoubleSide;
  for(let i=0;i<360;i+=6) {
    const origin=V(0,0,40);
    const pos=r.shoulderCamera(origin,rad(i),{tick:i,player:String(i)});
    assert.ok(pos.distanceTo(origin)>75);
    assert.ok(pos.x>-59);
    visibility.set(origin,pos.clone().sub(origin).normalize());
    visibility.far=pos.distanceTo(origin);
    assert.equal(visibility.intersectObject(r.worldMesh,false).length,0);
  }
});

test('Small motion around a doorway threshold does not flip shoulders',()=>{
  const r=fixture(new THREE.BoxGeometry(2,600,600).translate(-90,0,0));
  let before;
  for(let i=0;i<100;i++) {
    const origin=V(Math.sin(i*.8)*2,0,38);
    const p=r.shoulderCamera(origin,0,{player:'a',tick:i});
    if(before) assert.ok(before.distanceTo(p)<12);
    before=p;
  }
});

test('Wraparound, reverse, pause, long seek and switching subjects have bounded transitions',()=>{
  const r=fixture();
  const frames=[[100,[sample()]]];
  const draw=(tick,yaw,player='a')=>display(r,frames,{tick,player,states:[sample(player,0,yaw)]});
  const a=draw(100,179);
  const b=draw(101,-179);
  assert.ok(a.distanceTo(b)<3);
  assert.ok(b.distanceTo(draw(101,-179))<1e-7);
  assert.ok(b.distanceTo(draw(100,35))<10);
  const afterSeek=draw(700,10);
  assert.ok(afterSeek.distanceTo(display(fixture(),frames,{tick:700,states:[sample('a',0,10)]}))<1e-7);
  const other=draw(701,142,'b');
  assert.ok(other.distanceTo(display(fixture(),frames,{player:'b',tick:701,states:[sample('b',0,142)]}))<1e-7);
  assert.ok(near(r._follow.turn,rad(142)));
});

function near(a,b) {return Math.abs(a-b)<1e-7;}

test('Temporary loss, death and empty states never follow another player or blank a follow preview',()=>{
  const r=fixture();
  const frames=[[10,[sample()]]];
  display(r,frames);
  display(r,frames,{tick:12,states:[sample('other',150)]});
  assert.equal(r.painted,true);
  assert.equal(r._follow.player,'a');
  assert.equal(r._follow.target.x,0);
  assert.match(r.followNotice,/采样/);
  display(r,frames,{tick:14,states:[],roundMoments:[{kind:'kills',victim_id:'a',tick:13,victim_position:[7,4,0]}]});
  assert.equal(r.painted,true);
  assert.equal(r._follow.target.x,7);
  assert.match(r.followNotice,/阵亡/);
  display(r,frames,{tick:85,states:[]});
  assert.equal(r.painted,true);
  assert.match(r.followNotice,/全景/);
  display(r,frames,{tick:10,states:[sample()]});
  assert.equal(r.followNotice,'');
  assert.equal(r._follow.target.x,0);
  display(r,frames,{tick:85,states:[],mode:'pov'});
  assert.equal(r.painted,false);
});

test('A new round resets follow history, orbit restores manual framing, POV retains the measured eye',()=>{
  const r=fixture();
  const start=r.camera.position.clone();
  const frames=[[100,[sample('a',0,0)]]];
  display(r,frames);
  const other=[[100,[sample('a',0,150)]]];
  const p=display(r,other);
  assert.ok(p.distanceTo(display(fixture(),other))<1e-7);
  const eye=display(r,frames,{mode:'pov'});
  assert.ok(eye.distanceTo(V(0,0,64))<1e-7);
  assert.ok(start.distanceTo(display(r,frames,{mode:'orbit'}))<1e-7);
  assert.equal(r.camera.fov,60);
});

test('Changing shot distance at a paused tick updates framing without moving the sampled player',()=>{
  const r=fixture();
  const frames=[[88,[sample()]]];
  const positions=[];
  for(const lens of [87,148,247,87]) {
    r.lensRange=lens;
    const position=display(r,frames);
    assert.ok(near(position.distanceTo(r._follow.target),lens));
    assert.equal(r._follow.target.x,0);
    assert.equal(r._follow.target.y,0);
    assert.ok(position.x<0);
    positions.push(position);
  }
  assert.ok(positions[0].distanceTo(positions[3])<1e-7);
});

test('A long lens retracts behind the subject in a corridor instead of swinging in front',()=>{
  const r=fixture(new THREE.BoxGeometry(2,900,900).translate(-85,0,0));
  const frames=[[8,[sample()]]];
  r.lensRange=247;
  const p=display(r,frames);
  assert.ok(p.x<0 && p.x>-84);
  assert.ok(r._follow.range<247);
  assert.equal(r._follow.target.x,0);
});
