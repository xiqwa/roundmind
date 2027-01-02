// Local GLB skin adapter. No resource resolution, executable material definitions,
// decoder plug-ins, texture loading, URL fetching or animation playback.
import * as T from './vendor/three.module.min.js';
const V=(x=0,y=0,z=0)=>new T.Vector3(x,y,z);
const M=()=>new T.Matrix4();
const finite=Number.isFinite;
function requireThat(ok,reason='GLB 数据不完整或格式不支持。'){
  if(!ok)throw new Error(reason);
}
const natural=n=>Number.isSafeInteger(n)&&n>=0;
const list=(arr,limit)=>Array.isArray(arr)&&arr.length>0&&arr.length<=limit;
const keys=['pelvis','spine','neck','head',...['L','R'].flatMap(s=>
  ['shoulder','elbow','hand','hip','knee','foot'].map(j=>s+j))];
const children={pelvis:'spine',spine:'neck',neck:'head',Lshoulder:'Lelbow',Rshoulder:'Relbow',
  Lelbow:'Lhand',Relbow:'Rhand',Lhip:'Lknee',Rhip:'Rknee',Lknee:'Lfoot',Rknee:'Rfoot'};
const slots=new Map(keys.map((k,i)=>[k,i]));
const aliases=new Map();
for(const [k,names] of Object.entries({
  pelvis:'pelvis hips hip',spine:'spine chest upperchest spine0 spine1 spine2 spine3 spine4',
  neck:'neck neck0 neck1',head:'head head0 head1'
}))for(const n of names.split(' '))aliases.set(n,k);
for(const side of ['L','R']){
  for(const [k,names] of Object.entries({
    shoulder:'upperarm armupper arm humerus', elbow:'forearm lowerarm armlower elbow',
    hand:'hand wrist',hip:'upleg upperleg legupper thigh hip', knee:'lowerleg leglower calf shin leg knee',
    foot:'foot ankle'
  }))for(const n of names.split(' '))for(const label of [side.toLowerCase(),side==='L'?'left':'right']){
    aliases.set(label+n,side+k);
    aliases.set(n+label,side+k);
  }
}
function jointName(name){
  // Match whole names only. Avoid mapping twist bones, finger joints and helpers.
  const s=String(name??'').toLowerCase().split(':').pop().replace(/[^a-z0-9]/g,'')
    .replace(/^(?:valvebiped|mixamorig\d*|jbip|bip\d*|armature)+/,'');
  return aliases.get(s);
}
function chunks(bytes){
  requireThat(bytes instanceof ArrayBuffer&&bytes.byteLength>=36&&bytes.byteLength<=48*1024*1024,
    '请选择 48 MiB 以内的本地 .glb 文件。');
  const view=new DataView(bytes);
  const u32=offset=>view.getUint32(offset,true);
  requireThat(u32(0)===0x46546c67&&u32(4)===2&&u32(8)===bytes.byteLength,
    '需要带蒙皮的 GLB 2.0 文件，不能直接读取游戏资源包。');
  const length=u32(12),bin=20+length;
  requireThat(u32(16)===0x4e4f534a&&length%4===0&&length<=6*1024*1024&&bin+8<=bytes.byteLength);
  requireThat(u32(bin+4)===0x004e4942&&u32(bin)+bin+8===bytes.byteLength,'请把几何和骨骼数据内嵌到一个 GLB。');
  let doc;
  try{doc=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(new Uint8Array(bytes,20,length)));}
  catch{throw new Error('GLB 头部描述无效。');}
  requireThat(doc?.asset?.version==='2.0'&&list(doc.buffers,1)&&natural(doc.buffers[0]?.byteLength)&&
    doc.buffers[0].byteLength<=u32(bin)&&doc.buffers[0].uri===undefined&&
    (!doc.images||Array.isArray(doc.images)&&doc.images.every(i=>i?.uri===undefined)),
    '仅支持单文件内嵌模型，外部资源不会读取。');
  requireThat(list(doc.skins,64)&&list(doc.nodes,4096)&&list(doc.meshes,256),'未找到可用的皮肤、骨架和网格。');
  requireThat(list(doc.accessors,8192)&&list(doc.bufferViews,8192),'缺少 GLB 几何数据。');
  requireThat(!doc.extensionsRequired?.some(k=>/meshopt|draco/i.test(k)),'请导出未压缩的骨骼网格。');
  const binView=new DataView(bytes,bin+8,doc.buffers[0].byteLength);
  function read(index,shape,types,limit){
    const a=doc.accessors[index],v=doc.bufferViews[a?.bufferView];
    requireThat(natural(index)&&a&&!a.sparse&&v&&v.buffer===0&&natural(a.bufferView)&&
      !v.extensions?.EXT_meshopt_compression&&!v.extensions?.KHR_meshopt_compression&&
      (a.type===shape||shape==='COLOR'&&['VEC3','VEC4'].includes(a.type))&&types.includes(a.componentType)&&
      natural(a.count)&&a.count>0&&a.count<=limit,'不支持的顶点或骨骼数据，请使用未压缩的 GLB。');
    const count=a.count, lanes={SCALAR:1,VEC3:3,VEC4:4,MAT4:16}[a.type],type=a.componentType;
    const size=type===5121?1:type===5123?2:4;
    const offset=v.byteOffset??0,skip=a.byteOffset??0,stride=v.byteStride??lanes*size;
    requireThat([offset,skip,stride,v.byteLength].every(natural)&&stride>=lanes*size&&stride<=252&&
      skip+(count-1)*stride+lanes*size<=v.byteLength&&offset+v.byteLength<=binView.byteLength,
      'GLB 的数据范围无效。');
    const fn=type===5121?'getUint8':type===5123?'getUint16':type===5125?'getUint32':'getFloat32';
    const norm=a.normalized&&type!==5126?1/(2**(size*8)-1):1;
    return {count,lanes,normalized:a.normalized,get:(i,j=0)=>binView[fn](offset+skip+i*stride+j*size,true)*norm};
  }
  return {doc,read};
}
function parentsFor(nodes){
  const parent=new Int32Array(nodes.length).fill(-1);
  for(let i=0;i<nodes.length;i++){
    const node=nodes[i];
    requireThat(node&&(!node.children||Array.isArray(node.children)&&node.children.length<=nodes.length));
    for(const j of node.children||[]){
      requireThat(natural(j)&&j<nodes.length&&i!==j&&parent[j]===-1,'骨骼层级无效。');
      parent[j]=i;
    }
  }
  for(let i=0;i<parent.length;i++){
    let count=0;
    for(let j=i;j>=0;j=parent[j])requireThat(++count<=192,'骨骼层级循环或过深。');
  }
  return parent;
}
function worldTransform(id,nodes,parent){
  const world=M();
  for(let j=id;j>=0;j=parent[j]){
    const n=nodes[j];
    const local=n.matrix?M().fromArray(n.matrix):M().compose(
      V().fromArray(n.translation||[0,0,0]),new T.Quaternion().fromArray(n.rotation||[0,0,0,1]),
      V().fromArray(n.scale||[1,1,1]));
    world.premultiply(local);
  }
  return world;
}
function analyseSkin(doc,read,skin,parent){
  const joints=skin?.joints;
  requireThat(list(joints,512)&&new Set(joints).size===joints.length,'支持 1–512 根骨骼，不能重复。');
  const bindings=new Map(),rest={},map=[];
  const ibm=skin.inverseBindMatrices;
  const mat=ibm===undefined?null:read(ibm,'MAT4',[5126],512);
  requireThat(!mat||mat.count===joints.length,'逆绑定矩阵数量与骨骼不符。');
  for(const [i,id] of joints.entries()){
    requireThat(natural(id)&&id<doc.nodes.length);
    const name=jointName(doc.nodes[id].name);
    if(!name)continue;
    const transform=mat?M().fromArray(Array.from({length:16},(_,j)=>mat.get(i,j))).invert():
      worldTransform(id,doc.nodes,parent);
    requireThat(transform.elements.every(finite)&&Math.abs(transform.elements[15])>.0001,'绑定姿态矩阵无效。');
    bindings.set(id,name);
    if(!rest[name])rest[name]=V().setFromMatrixPosition(transform);
  }
  const matched=Object.keys(rest).length;
  const missing=keys.filter(k=>!rest[k]&&k!=='spine'&&k!=='neck');
  requireThat(!missing.length,'未匹配必要关节 '+missing.slice(0,4).join('、')+'。请检查 Valve 或 Mixamo 人形骨骼命名。');
  for(const id of joints){
    let b=id;
    while(b>=0&&!bindings.has(b))b=parent[b];
    map.push(slots.get(bindings.get(b)??'pelvis'));
  }
  // Reduce auxiliary joints to the nearest semantic parent, preserving skin weights.
  // Retarget through the bind pose rather than assuming a specific exporter up-axis.
  const origin=rest.pelvis.clone();
  const up=rest.head.clone().sub(origin).normalize();
  const left=rest.Lhip.clone().sub(rest.Rhip);
  left.addScaledVector(up,-left.dot(up)).normalize();
  const ahead=left.clone().cross(up);
  const h=rest.head.clone().sub(rest.Lfoot.clone().lerp(rest.Rfoot,.5)).dot(up);
  requireThat(ahead.length()>.95&&h>1e-5&&h<1e6,'请使用直立的 T 或 A 字绑定姿态。');
  const scale=56/h;
  const canonical=M().makeTranslation(0,0,34).multiply(M().makeScale(scale,scale,scale))
    .multiply(M().makeBasis(ahead,left,up).transpose()).multiply(M().makeTranslation(-origin.x,-origin.y,-origin.z));
  for(const p of Object.values(rest))p.applyMatrix4(canonical);
  // Several Valve exporters put spine_0 exactly at the pelvis. Use a mid-torso
  // anchor when that pivot is degenerate or when no spine pivot was exported.
  if(!rest.neck||rest.neck.distanceTo(rest.head)<1)rest.neck=rest.Lshoulder.clone().lerp(rest.Rshoulder,.5);
  if(!rest.neck||rest.neck.distanceTo(rest.head)<1)rest.neck=rest.pelvis.clone().lerp(rest.head,.83);
  if(!rest.spine||rest.spine.distanceTo(rest.pelvis)<4||rest.spine.distanceTo(rest.neck)<3)
    rest.spine=rest.pelvis.clone().lerp(rest.neck,.45);
  for(const [k,j] of Object.entries(children)){
    const length=rest[k].distanceTo(rest[j]);
    requireThat(finite(length)&&length>.3&&length<65,'未找到合理的直立绑定姿态，请检查躯干和四肢关节。');
  }
  return {canonical,map,rest,matched,jointCount:joints.length};
}
export function parseRig(bytes){
  const {doc,read}=chunks(bytes),parent=parentsFor(doc.nodes);
  const meshes=doc.nodes.filter(n=>natural(n.skin)&&natural(n.mesh));
  requireThat(list(meshes,128)&&meshes.every(n=>n.skin===meshes[0].skin),'只支持一套共用的人形骨架，网格须已蒙皮。');
  const {canonical,map,rest,matched,jointCount}=analyseSkin(doc,read,doc.skins[meshes[0].skin],parent);
  const parts=[];
  let vertices=0,count=0;
  for(const n of meshes){
    const primitives=doc.meshes[n.mesh]?.primitives;
    requireThat(list(primitives,128),'网格分组过多。');
    for(const prim of primitives){
      requireThat(parts.length<128&&(prim.mode??4)===4&&!prim.extensions?.KHR_draco_mesh_compression,
        '只支持未压缩三角网格，分组上限 128。');
      const a=prim.attributes??{};
      const p=read(a.POSITION,'VEC3',[5126],300000);
      const j=read(a.JOINTS_0,'VEC4',[5121,5123],300000);
      const w=read(a.WEIGHTS_0,'VEC4',[5126,5121,5123],300000);
      const extra=a.JOINTS_1!==undefined||a.WEIGHTS_1!==undefined;
      const j2=extra?read(a.JOINTS_1,'VEC4',[5121,5123],300000):null;
      const w2=extra?read(a.WEIGHTS_1,'VEC4',[5126,5121,5123],300000):null;
      requireThat(a.JOINTS_2===undefined&&a.WEIGHTS_2===undefined&&
        (!extra||!j2.normalized&&j2.count===p.count&&w2.count===p.count),'每顶点最多支持 8 项骨骼权重。');
      const c=a.COLOR_0===undefined?null:read(a.COLOR_0,'COLOR',[5126,5121,5123],300000);
      const index=prim.indices===undefined?null:read(prim.indices,'SCALAR',[5121,5123,5125],1200000);
      const size=index?.count??p.count;
      requireThat(!j.normalized&&!index?.normalized&&size%3===0&&j.count===p.count&&w.count===p.count&&
        (!c||c.count===p.count),'三角形、关节和权重数量不匹配。');
      const tint=doc.materials?.[prim.material]?.pbrMetallicRoughness?.baseColorFactor??[.35,.46,.52,1];
      requireThat(Array.isArray(tint)&&tint.length===4&&tint.every(finite));
      parts.push({p,j,w,j2,w2,c,index,tint,size});
      vertices+=p.count;count+=size;
      requireThat(vertices<=300000&&count<=1200000,'模型过大，请精简到 30 万顶点、40 万三角形以内。');
    }
  }
  const position=new Float32Array(3*vertices),color=new Float32Array(3*vertices),
    skinIndex=new Uint16Array(4*vertices),skinWeight=new Float32Array(4*vertices),
    indices=new Uint32Array(count);
  let base=0,cursor=0;
  const point=V(),weighted=new Set();
  const influence=new Float64Array(keys.length);
  for(const {p,j,w,j2,w2,c,index,tint,size} of parts){
    for(let k=0;k<p.count;k++){
      const q=k+base;
      point.set(p.get(k,0),p.get(k,1),p.get(k,2)).applyMatrix4(canonical);
      requireThat(point.length()<360,'顶点相对骨架的位置异常。');
      point.toArray(position,q*3);
      for(let d=0;d<3;d++){
        const rgb=tint[d]*(c?c.get(k,d):1);
        requireThat(finite(rgb));
        color[q*3+d]=Math.sqrt(T.MathUtils.clamp(rgb,0,1));
      }
      let total=0;
      if(j2)influence.fill(0);
      for(let l=0;l<(j2?8:4);l++){
        const weight=(l<4?w:w2).get(k,l%4),joint=(l<4?j:j2).get(k,l%4);
        requireThat(finite(weight)&&weight>=0&&(weight===0||natural(joint)&&joint<map.length),'发现无效蒙皮权重。');
        if(j2){if(weight>0)influence[map[joint]]+=weight;continue;}
        if(weight>0)weighted.add(map[joint]);
        skinIndex[q*4+l]=map[joint]??0;
        skinWeight[q*4+l]=weight;
        total+=weight;
      }
      if(j2){
        // Merge fingers/twist helpers before retaining the four strongest
        // semantic weights supported by the viewer's GPU skinning pass.
        for(let l=0;l<4;l++){
          let best=0;
          for(let n=1;n<influence.length;n++)if(influence[n]>influence[best])best=n;
          if(!influence[best])break;
          weighted.add(best);skinIndex[q*4+l]=best;skinWeight[q*4+l]=influence[best];
          total+=influence[best];influence[best]=0;
        }
      }
      requireThat(total>1e-6&&total<1e5,'模型存在无权重顶点。');
      for(let l=0;l<4;l++)skinWeight[q*4+l]/=total;
    }
    for(let i=0;i<size;i++){
      const value=index?index.get(i):i;
      requireThat(natural(value)&&value<p.count,'网格索引超出顶点范围。');
      indices[cursor++]=base+value;
    }
    base+=p.count;
  }
  requireThat(weighted.size>=3,'模型没有足够的有效关节权重。');
  return {rest,position,color,skinIndex,skinWeight,indices,jointCount,matched,meshCount:meshes.length,
    triangles:count/3,weighted:weighted.size};
}

const vertexShader=[
  '#include <skinning_pars_vertex>',
  'attribute vec3 baseTone;',
  'varying vec3 wp, surface;',
  'void main() {',
  ' vec3 transformed = position;',
  ' #include <skinbase_vertex>',
  ' #include <skinning_vertex>',
  ' vec4 world = modelMatrix*vec4(transformed, 1.);',
  ' wp = world.xyz; surface = baseTone;',
  ' gl_Position = projectionMatrix*viewMatrix*world;',
  '}'
].join('\n');
const fragmentShader=[
  'varying vec3 wp,surface;',
  'uniform vec3 team;',
  'void main() {',
  ' vec3 n=normalize(cross(dFdx(wp),dFdy(wp)));',
  ' vec3 eye=normalize(cameraPosition-wp);',
  ' float rim=pow(1.-clamp(dot(eye,n),0.,1.),2.);',
  ' float key=max(0.,dot(n,normalize(vec3(-.4,-.7,.9))));',
  ' float fill=max(0.,dot(n,normalize(vec3(.8,.2,.5))));',
  ' vec3 base=surface*mix(vec3(1.),team,.21);',
  ' float highlight=pow(max(0.,dot(n,normalize(eye+vec3(-.4,-.7,.9)))),25.);',
  ' float grain=fract(sin(dot(floor(gl_FragCoord.xy),vec2(13.02,17.14)))*1895.1)-.5;',
  ' gl_FragColor=vec4(base*(.50+key*.43+fill*.29)+team*rim*.19+vec3(.09*highlight+grain*.013),1.);',
  '}'
].join('\n');

// A small flat bone palette carries the solved pose. The player is the root,
// so replay yaw and position are applied once after local joint deformation.
export function bindRig(rig){
  const g=new T.BufferGeometry();
  for(const [n,data,channels] of [['position',rig.position,3],['baseTone',rig.color,3],
    ['skinIndex',rig.skinIndex,4],['skinWeight',rig.skinWeight,4]]){
    g.setAttribute(n,new T.BufferAttribute(data,channels));
  }
  g.setIndex(new T.BufferAttribute(rig.indices,1));
  const mat=new T.ShaderMaterial({vertexShader,fragmentShader,side:T.DoubleSide,
    uniforms:{team:{value:new T.Color()}}});
  const mesh=new T.SkinnedMesh(g,mat);
  const bones=keys.map(name=>{
    const b=new T.Bone();b.name=name;b.matrixAutoUpdate=false;mesh.add(b);return b;
  });
  const skeleton=new T.Skeleton(bones,keys.map(k=>M().makeTranslation(...rig.rest[k].clone().negate().toArray())));
  mesh.bind(skeleton,M());mesh.frustumCulled=false;mesh.matrixAutoUpdate=false;
  const rotation=new T.Quaternion(),stretch=M();
  function update(points,transform,team,head,wrist,twist=0){
    mesh.matrix.copy(transform);mesh.matrixWorldNeedsUpdate=true;
    mat.uniforms.team.value.set(team).convertLinearToSRGB();
    for(const [i,key] of keys.entries()){
      const bone=bones[i],next=children[key];
      const m=bone.matrix;
      if(next){
        const a=rig.rest[next].clone().sub(rig.rest[key]),b=points[next].clone().sub(points[key]);
        const delta=T.MathUtils.clamp(b.length()/a.length(),.56,1.85)-1;
        a.normalize();b.normalize();
        rotation.setFromUnitVectors(a,b);
        // Only length changes, maintaining the limb thickness during a stride.
        const {x,y,z}=a,s=delta;
        stretch.set(1+s*x*x,s*x*y,s*x*z,0, s*y*x,1+s*y*y,s*y*z,0,
          s*z*x,s*z*y,1+s*z*z,0, 0,0,0,1);
        m.makeRotationFromQuaternion(rotation).multiply(stretch);
        if(key==='spine'||key==='neck')m.multiply(stretch.makeRotationZ(twist*(key==='spine'?.72:1)));
      }else if(key==='head')m.makeRotationFromQuaternion(head);
      else if(key.endsWith('foot')&&points[key].orientation)m.makeRotationFromQuaternion(points[key].orientation);
      else if(key.endsWith('hand')){
        m.extractRotation(bones[slots.get(key[0]+'elbow')].matrix);
        if(key==='Rhand'&&wrist)m.premultiply(M().makeRotationFromQuaternion(wrist));
      }else m.identity();
      m.setPosition(points[key]);bone.matrixWorldNeedsUpdate=true;
    }
  }
  return {mesh,rig,update,destroy(){mesh.removeFromParent();skeleton.dispose();g.dispose();mat.dispose();}};
}
