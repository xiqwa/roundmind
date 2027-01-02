import assert from 'node:assert/strict';
import test from 'node:test';
import {Group,Vector3} from '../vendor/three.module.min.js';
import {figures,inspectPose,parseRig} from '../studio-actors.mjs';

const player={id:'p2',side:'CT',alive:true,x:98,y:0,z:25,yaw:0,pitch:0,at:102,weapon:'AWP',duck:0};
const old={...player,x:85,at:94};
const frame={tick:102,tickRate:64,focusId:'p2',previousPlayers:[old],closeup:true};
const word=x=>{const b=Buffer.alloc(4);b.writeUInt32LE(x);return b;};
// Standalone, tiny humanoid fixture. Its skin, triangles and event data contain
// no game assets, no commercial characters, no URLs and no user information.
function sample(style='source2',mutate=()=>{}){
  const table=[
    ['pelvis','Pelvis','Hips',0,0,34],
    ['spine_0','Spine','Spine',0,0,44],
    ['neck_0','Neck1','Neck',0,0,55],
    ['head_0','Head1','Head',0,0,60]];
  for(const side of ['L','R']){
    const n=side==='L'?1:-1,mix=n>0?'Left':'Right';
    for(const [key,cs,m,y,z] of [['arm_upper','UpperArm','Arm',10,53],
      ['arm_lower','Forearm','ForeArm',24,53],['hand','Hand','Hand',38,53],
      ['leg_upper','Thigh','UpLeg',5,34],['leg_lower','Calf','Leg',5,19],['ankle','Foot','Foot',5,4]]){
      table.push([key+'_'+side,side+'_'+cs,mix+m,0,y*n,z]);
    }
  }
  const nodes=table.map(([name,source,mix,x,y,z])=>({
    name:style==='valve'?'ValveBiped.Bip01_'+source:style==='mixamo'?'mixamorig:'+mix:name,
    translation:[y,z,x]
  }));
  const count=nodes.length;
  const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:Array.from({length:count+1},(_,i)=>i)}],
    meshes:[{primitives:[]}],nodes,skins:[{joints:nodes.map((_,i)=>i)}],buffers:[{}],bufferViews:[],accessors:[]};
  const pos=[],joints=[],weights=[];
  for(let k=0;k<count;k++){
    const [y,z,x]=nodes[k].translation;
    for(const dy of [0,.2,-.1]){
      pos.push(y+dy,z+dy*dy,x);
      joints.push(k,0,0,0);weights.push(255,0,0,0);
    }
  }
  let data=Buffer.alloc(0);
  function field(buffer,type,componentType,options={}){
    const id=doc.bufferViews.push({buffer:0,byteOffset:data.length,byteLength:buffer.byteLength})-1;
    data=Buffer.concat([data,Buffer.from(buffer.buffer)]);
    return doc.accessors.push({count:count*3,type,componentType,bufferView:id,...options})-1;
  }
  const attributes={POSITION:field(new Float32Array(pos),'VEC3',5126),JOINTS_0:field(new Uint8Array(joints),'VEC4',5121),
    WEIGHTS_0:field(new Uint8Array(weights),'VEC4',5121,{normalized:true})};
  doc.meshes[0].primitives.push({attributes});
  nodes.push({mesh:0,skin:0});
  doc.buffers[0].byteLength=data.length;
  mutate(doc,data);
  const raw=JSON.stringify(doc),json=Buffer.from(raw.padEnd(Math.ceil(Buffer.byteLength(raw)/4)*4));
  const file=Buffer.concat([Buffer.from('glTF'),word(2),word(28+json.length+data.length),
    word(json.length),Buffer.from('JSON'),json,word(data.length),Buffer.from('BIN\0'),data]);
  return file.buffer.slice(file.byteOffset,file.byteOffset+file.byteLength);
}
test('GLB single-file Valve / Mixamo names, centimetre basis, byte weights, no material required',()=>{
  for(const style of ['source2','valve','mixamo']){
    const rig=parseRig(sample(style));
    assert.equal(rig.matched,16);assert.equal(rig.weighted,16);
    assert.equal(rig.triangles,16);assert.equal(rig.meshCount,1);
    assert.equal(rig.skinWeight[0],1);
    assert.deepEqual(rig.rest.Lshoulder.toArray(),[0,10,53]);
    assert.deepEqual(rig.rest.Rhip.toArray(),[0,-5,34]);
    assert.deepEqual(rig.rest.head.toArray(),[0,0,60]);
  }
});
test('two sets of skin weights are collapsed by semantic joint before GPU reduction',()=>{
  const model=parseRig(sample('mixamo',doc=>{
    const a=doc.meshes[0].primitives[0].attributes;
    a.JOINTS_1=a.JOINTS_0;a.WEIGHTS_1=a.WEIGHTS_0;
  }));
  for(let i=0;i<model.skinWeight.length;i+=4){
    assert.equal(model.skinWeight[i],1);
    assert.equal(model.skinWeight[i+1],0);
  }
});
test('unsupported GLB and malformed / external data are rejected without following resources',()=>{
  assert.throws(()=>parseRig(new ArrayBuffer(10)));
  assert.throws(()=>parseRig(new ArrayBuffer(256)));
  for(const mutate of [
    d=>d.images=[{uri:'external.jpg'}],d=>d.buffers[0].uri='external.bin',
    d=>d.skins=[],d=>d.nodes[0].children=[0],
    d=>d.nodes[3].name='nose',d=>d.extensionsRequired=['KHR_draco_mesh_compression'],
    d=>d.bufferViews[0].byteLength=4,d=>d.accessors[0].count=2000000,d=>d.accessors[0].sparse={},
    d=>d.nodes[15].translation=d.nodes[14].translation,(d,data)=>data.fill(0,d.bufferViews[2].byteOffset),
    (d,data)=>data.writeFloatLE(NaN,0),(d,data)=>{data[d.bufferViews[1].byteOffset]=255;}
  ]){
    assert.throws(()=>parseRig(sample('source2',mutate)),mutate.toString());
  }
  // Neck can be inferred from the shoulders.
  assert.equal(parseRig(sample('source2',d=>{d.nodes[2].name='unmapped';})).matched,15);
});
test('close-up retarget deforms weighed geometry and skin survives deterministic seek',()=>{
  const rig=parseRig(sample()),scene=new Group(),actors=figures(scene);
  const run=(opts={},hidden=null)=>{
    actors.update([player],hidden,{...frame,...opts,rig,bones:true});scene.updateMatrixWorld(true);
    const mesh=scene.children.find(m=>m.isSkinnedMesh);assert.ok(mesh);
    const point=new Vector3().fromBufferAttribute(mesh.geometry.getAttribute('position'),3*12);
    return {mesh,hand:mesh.applyBoneTransform(3*12,point).toArray()};
  };
  const start=run();assert.ok(start.hand.every(Number.isFinite));
  assert.ok(start.hand[0]>10&&start.hand[0]<25);
  assert.equal(start.mesh.skeleton.bones.length,16);
  assert.equal(scene.children.filter(m=>m.visible&&m.renderOrder>=40).length,4);
  assert.notDeepEqual(run({actionState:{inspect:true}}).hand,start.hand);
  assert.deepEqual(run().hand,start.hand);
  assert.ok(!run({observing:true}).mesh.visible);
  assert.ok(!scene.children.some(m=>m.visible&&m.renderOrder>=40));
  assert.ok(!run({closeup:false}).mesh.visible);
  assert.ok(!run({},'p2').mesh.visible);
  let released=false;
  start.mesh.geometry.addEventListener('dispose',()=>{released=true;});
  actors.update([player],null,frame);assert.ok(released);
  assert.ok(!scene.children.some(m=>m.isSkinnedMesh));
  actors.destroy();assert.equal(scene.children.length,0);
});
test('manual inspect is explicitly labelled, takes visual priority, and never changes replay records',()=>{
  const gunfire=Object.freeze([Object.freeze([102,'p2','AWP'])]);
  const shoot={...frame,gunfire,actionState:{scoped:true}};
  assert.equal(inspectPose(player,shoot).action,'开火');
  const demo=inspectPose(player,{...shoot,previewInspectIds:['p2']});
  assert.equal(demo.action,'手动检视示意');assert.ok(demo.preview);assert.equal(demo.shotTick,null);
  assert.equal(inspectPose(player,shoot).shotTick,102);
  for(const [k,word] of Object.entries({reload:'换弹',scoped:'开镜',defuse:'拆包',inspect:'武器检视'}))
    assert.equal(inspectPose(player,{...frame,actionState:{[k]:true}}).action,word);
  assert.equal(inspectPose(player,{...frame,actionState:{airborne:true}}).motion,'腾空 · 前移');
  assert.equal(inspectPose(player,{...frame,actionState:{walk:true}}).motion,'慢走');
  assert.equal(inspectPose(player,{...frame,inspectIds:['p2']}).action,'武器检视');
  assert.equal(inspectPose(player,{...frame,throws:[[102,'CT','smoke','p2']]}).throwTick,102);
  assert.equal(inspectPose(player,{...frame,observing:true,previewInspectIds:['p2'],get replay(){throw Error('full frame');}}).action,'持枪');
});
test('proof panel uses raw sample instead of interpolated speed and orientation, excludes future or absent players',()=>{
  const row=(x,yaw)=>['p2','CT',true,x,0,25,yaw,0,100,'P250',.25];
  const f={tick:104,focusId:'p2',replay:{frames:[[94,[row(85,179)]],[102,[row(98,-179)]],[110,[row(115,20)]]]}};
  const item=inspectPose({...player,x:108,yaw:-165},f);
  assert.equal(item.sourceTick,102);assert.equal(item.prevTick,94);
  assert.ok(Math.abs(item.speed-104)<1e-8);assert.equal(item.turn,16);assert.equal(item.weapon,'P250');
  assert.equal(item.yaw,-179);assert.equal(item.duck,.25);assert.equal(item.visible,undefined);
  assert.equal(inspectPose(player,{...f,tick:94}).speed,null);
  assert.equal(inspectPose(player,{...f,tick:82}),null);
  assert.equal(inspectPose({...player,alive:false},f),null);
});
