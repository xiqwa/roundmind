import * as THREE from 'three';
import {OrbitControls} from '/vendor/three/OrbitControls.js';
import {
  updateMirrorLine,
  computeMirrorPlane3D,
  reflectPoint3D,
  reflectYawRad,
} from './mirror.mjs';

const SIDE_COLORS = {T: 0xffc75f, CT: 0x60caff};
const RAY_COLORS = {clear: 0x54efa5, mixed: 0xffb75f, blocked: 0xff7f9e};
const MIRROR_MINT = 0x21e6aa;
const TWIN_AMBER = 0xffb870;
const EYE_HEIGHT = 64;
const CROUCH_DROP = 18; // eye height 46 when fully crouched
const eyeHeight = duck => EYE_HEIGHT - CROUCH_DROP * (Number.isFinite(duck) ? duck : 0);

function readMesh(buffer) {
  const header = new DataView(buffer);
  if (header.byteLength < 16 || header.getUint32(0, false) !== 0x41574d48 || header.getUint32(4, true) !== 1) {
    throw new Error('地图碰撞网格格式无效。');
  }
  const points = header.getUint32(8, true);
  const triangles = header.getUint32(12, true);
  if (!points || !triangles || 16 + 12 * (points + triangles) !== buffer.byteLength) {
    throw new Error('地图碰撞网格大小无效。');
  }
  const vertices = new Float32Array(buffer, 16, points * 3);
  const indices = new Uint32Array(buffer, 16 + points * 12, triangles * 3);
  if (!vertices.every(Number.isFinite) || !indices.every(index => index < points)) {
    throw new Error('地图碰撞网格包含无效坐标。');
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  return geometry;
}

function disposeObjects(group) {
  const geometries = new Set(), materials = new Set();
  group.traverse(item => {
    if (item.geometry) geometries.add(item.geometry);
    if (item.material) materials.add(item.material);
  });
  for (const geometry of geometries) geometry.dispose();
  for (const material of materials) {
    material.map?.dispose();
    material.dispose();
  }
  group.clear();
}


// Original procedural field kit. All parts are authored in their joint's local
// space and share one indexed, vertex-coloured skin per side. Rigid weights keep
// equipment rigid, while overlapping tapered sleeves hide the animated joints.
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const UP = V(0, 0, 1);
const radians = THREE.MathUtils.degToRad;
const clamp = THREE.MathUtils.clamp;
const mix = THREE.MathUtils.lerp;
const BONES = ['vest', 'head', 'belt', 'rifle', 'sidearm', 'tool', 'blade',
  'kneeL', 'thighL', 'shinL', 'bootL', 'sleeveL', 'armL', 'handL',
  'kneeR', 'thighR', 'shinR', 'bootR', 'sleeveR', 'armR', 'handR'];

export function fieldKit(side) {
  const blue = side === 'CT';
  const cloth = blue ? 0x40546a : 0x605b46;
  const panel = blue ? 0x293644 : 0x413d31;
  const web = blue ? 0x566470 : 0x816a4e;
  const piping = blue ? 0x8899a0 : 0xa68e6a;
  const stripe = blue ? 0x5599bf : 0xd09537;
  const rubber = 0x17191b, steel = 0x535961, black = 0x242728, suede = blue?0x3e474d:0x493d30;
  const shell = blue ? 0x34495c : 0x544f3e;
  const glass = blue ? 0x143349 : 0x372a24;
  const finish = [], trim = [];
  const pos = [], normals = [], colors = [], joints = [], weights = [], indices = [];
  let joint = 0;
  const part = name => { joint = BONES.indexOf(name); };
  function add(geometry, color, x, y, z, rx = 0, ry = 0, rz = 0) {
    geometry.rotateX(rx).rotateY(ry).rotateZ(rz).translate(x, y, z);
    const base = pos.length / 3;
    const tint = new THREE.Color(color);
    const surface = color===glass ? 3 : color===steel ? 2 : color===stripe ? 4 :
      (color===black || color===rubber || color===shell) ? 1 : 0;
    const {position, normal, stitch} = geometry.attributes;
    for (let i = 0; i < position.count; i++) {
      pos.push(position.getX(i), position.getY(i), position.getZ(i));
      normals.push(normal.getX(i), normal.getY(i), normal.getZ(i));
      const shade=.88+.12*normal.getZ(i);
      colors.push(tint.r*shade, tint.g*shade, tint.b*shade);
      finish.push(surface);
      trim.push(stitch ? stitch.getX(i) : 0,stitch ? stitch.getY(i) : 0);
      joints.push(joint, 0, 0, 0);
      weights.push(1, 0, 0, 0);
    }
    for (const i of geometry.index.array) indices.push(base + i);
    geometry.dispose();
  }
  const box = (c,x,y,z,w,d,h,...rot) => {
    // Narrow bevels catch the rim light on pack seams, boots and gun furniture.
    if (Math.min(w,d,h)<1.5) return add(new THREE.BoxGeometry(w,d,h),c,x,y,z,...rot);
    // Three vertices per corner, one on each inset rectangle. A single
    // bevel per edge costs 44 triangles instead of a subdivided box's 108.
    const g=new THREE.BufferGeometry(),points=[],ns=[],faces=[];
    const r=Math.min(.4,Math.min(w,d,h)*.2);
    const radii=[w*.5,d*.5,h*.5];
    const face=(a,b,c,d)=>{
      const p=points[a],q=points[b],t=points[c];
      const reverse=V().subVectors(q,p).cross(V().subVectors(t,p)).dot(p)<0;
      faces.push(a,reverse?c:b,reverse?b:c);
      if(d!==undefined)faces.push(a,reverse?d:c,reverse?c:d);
    };
    for(let k=0;k<8;k++)for(let a=0;a<3;a++){
      const sign=i=>(k&(1<<i))?1:-1;
      points.push(V(...radii.map((v,i)=>sign(i)*(v-(i===a?0:r)))));
      ns.push(...radii.map((v,i)=>i===a?sign(i):0));
    }
    for(let k=0;k<8;k++){
      face(3*k,3*k+1,3*k+2);
      for(let a=0;a<3;a++){
        if(k&(1<<a))continue;
        const l=k|(1<<a),b=(a+1)%3,d=(a+2)%3;
        face(3*k+b,3*k+d,3*l+d,3*l+b);
      }
    }
    for(let a=0;a<3;a++)for(const k of [0,1<<a]){
      const b=1<<((a+1)%3),d=1<<((a+2)%3);
      face(3*k+a,3*(k+b)+a,3*(k+b+d)+a,3*(k+d)+a);
    }
    g.setAttribute('position',new THREE.Float32BufferAttribute(points.flatMap(p=>p.toArray()),3));
    g.setAttribute('normal',new THREE.Float32BufferAttribute(ns,3));
    g.setIndex(faces);
    add(g,c,x,y,z,...rot);
  };
  const pad = (c,x,y,z,w,d,h,...rot) => add(
    new THREE.SphereGeometry(1,10,7).scale(w,d,h), c,x,y,z,...rot);
  const band = (c,x,y,z,r1,r2,h,scale=1,...rot) => add(
    new THREE.CylinderGeometry(r1,r2,h,r1<1.8?8:12).rotateX(Math.PI/2).scale(scale,1,1), c,x,y,z,...rot);
  const tube = (c,x,y,z,length,r) => band(c,x,y,z,r,r,length,1,0,Math.PI/2);

  // Tailored cross-sections in joint space. Off-centre, tilted rings make the
  // fabric bunch at cuffs, knees and elbows without adding new skin joints.
  function contour(color, sections, folds=0, sides=12, flatness=1) {
    const v=[], faces=[];
    sections.forEach(([z,rx,ry,offset=0,tilt=0,slope=0,arch=0],k)=>{
      for(let i=0;i<sides;i++){
        const a=i*2*Math.PI/sides;
        const r=1+folds*(.65*Math.sin(3*a+k*.8)+.35*Math.cos(5*a-k));
        const signedPower=x=>Math.sign(x)*Math.pow(Math.abs(x),flatness);
        v.push(offset+rx*r*signedPower(Math.cos(a)),ry*r*signedPower(Math.sin(a)),
          z+tilt*Math.sin(a)+slope*Math.cos(a)+arch*Math.sin(a)**4);
        if(k===0)continue;
        const p=(k-1)*sides+i,q=(k-1)*sides+(i+1)%sides;
        faces.push(p,q,q+sides,p,q+sides,p+sides);
      }
    });
    const end=(sections.length-1)*sides;
    for(let i=1;i<sides-1;i++)faces.push(0,i+1,i,end,end+i,end+i+1);
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute(v,3));
    g.setIndex(faces);
    g.computeVertexNormals();
    add(g,color,0,0,0);
  }

  // Woven straps turn over the shoulders and around the plate carrier.
  // Orient their cross sections along the path, including the thin edges.
  function ribbon(c,path,axis,width,depth){
    const points=[],norm=[],faces=[],stitch=[],g=new THREE.BufferGeometry();
    const center=path.map(p=>V(...p));
    let length=0;
    for(let i=0;i<center.length;i++){
      if(i) length+=center[i].distanceTo(center[i-1]);
      const tangent=V().subVectors(center[Math.min(i+1,center.length-1)],center[Math.max(i-1,0)]).normalize();
      const out=tangent.clone().cross(axis).normalize();
      const across=out.clone().cross(tangent).normalize();
      for(const [u,v] of [[-1,-1],[1,-1],[1,1],[-1,1]]){
        stitch.push(width>.66 ? u : 0,length);
        points.push(...center[i].clone().addScaledVector(across,u*width*.5).addScaledVector(out,v*depth*.5).toArray());
        norm.push(...out.clone().multiplyScalar(v).addScaledVector(across,u*.32).normalize().toArray());
      }
      if(i>0)for(let k=0;k<4;k++){
        const l=(i-1)*4+k,m=(i-1)*4+(k+1)%4;
        faces.push(l,m,m+4,l,m+4,l+4);
      }
    }
    const t=points.length/3-4;
    faces.push(0,2,1,0,3,2,t,t+1,t+2,t,t+2,t+3);
    g.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
    g.setAttribute('normal',new THREE.Float32BufferAttribute(norm,3));
    g.setAttribute('stitch',new THREE.Float32BufferAttribute(stitch,2));
    g.setIndex(faces);
    add(g,c,0,0,0);
  }
  // Cloth under a contoured plate carrier. Origin = hip joint.
  part('vest');
  contour(cloth,[[1,4.7,6.6],[4.3,5.1,7.2],[5.1,5.6,7.8],[6.1,5,7.3],
    [14,5.6,8.2],[17.7,5.55,10.2],[19.9,5.49,11.68],[21.4,5.32,11.73],
    [22.6,4.89,11.04],[23.71,4.68,8.5],[24.2,3.9,5.2]],.047,16,.8);
  contour(panel,[[5.7,5.15,7.6],[6.4,5.8,8.7],[12,6.2,9.4],
    [17,6.35,9.25],[20.3,5.9,7.1],[21,5.4,6.8]]);
  contour(black,[[20.5,5.1,5.5],[23.5,4.67,5.24],[26,4.26,4.58],[28.2,3.65,4.03]],.066);
  contour(panel,[[18.3,5.51,8.51,-1.15,.16],[21.9,6.28,8.37,-1.05,-.4],
    [23.6,6.73,7.59,-1.1,.34],[24.3,6.09,7.14,-1.13,-.3],[25.8,6.24,6.83,-.86,-.2],
    [26.41,5.48,6.2,-.6,.34],[26.65,4.65,5.38,-.44,.11],[26.45,3.72,4.39]],.052,16);
  contour(cloth,[[22.8,5.78,6.84,-.37],[23.8,6.2,7.07,-1.42,.54],[24.52,6.17,6.74,-1.31,.56],
    [24.81,5.74,6.24,-1.41,.46]],.069,16);
  box(panel,5.3,0,14,2.5,11.2,13);
  // Soft-sided pack with a raised lid, compression seams and broad yoke.
  contour(panel,[[4.8,1.83,4.56,-6.64],[5.3,2.54,5.49,-6.8],[7,2.86,6.36,-6.99],
    [16.5,2.51,6.52,-6.71],[18.5,2.83,6.24,-6.59],[20.25,2.35,5.64,-6.47],
    [21.26,1.31,4.18,-6.1]],.038,16,.49);
  contour(web,[[13.9,1.07,4.97,-8.45,.13],[14.29,1.45,5.71,-8.29],
    [17.5,1.51,5.91,-8.24],[18.05,1.32,5.72,-8.31],[18.52,1.5,5.78,-8.21],
    [19.87,1.21,5.33,-7.91],[20.36,.84,4.37,-7.61]],.024,16,.54);
  for(let j=0;j<3;j++){
    const z=15.21+j*1.42;
    ribbon(panel,[[-9.24,-4.69,z],[-9.91,-3.03,z],[-10.03,0,z-.14],[-9.87,3.04,z],[-9.51,4.62,z]],UP,.88,.16);
  }
  for(const sign of [-1,1]) {
    const strap=[[-9.46,4.48,5.78],[-10.6,4.18,8.39],[-10.58,4.17,12.15],[-10.18,4.01,15.66],
      [-9.91,3.89,18.48],[-9.12,3.82,20.14],[-7.55,4.16,21.14],[-5.63,4.66,21.56]];
    ribbon(panel,strap.map(([x,y,z])=>[x,y*sign,z]),V(0,1,0),1.38,.46);
    ribbon(web,strap.map(([x,y,z])=>[x-.23,y*sign,z+.08]),V(0,1,0),.96,.17);
    box(black,-10.93,sign*4.15,12.1,.51,1.97,2.35);
    box(steel,-11.22,sign*4.15,12.1,.21,1.61,1.75);
    box(rubber,-11.38,sign*4.15,12.1,.16,1.37,1.46);
    box(web,-11.41,sign*4.15,12.1,.23,1.09,.86);
    box(black,-10.44,sign*3.97,15.47,.32,1.7,.85);
    box(piping,-10.32,sign*3.38,17.3,.15,.095,2.87,sign*.053,.044);
  }
  box(black,-9.77,0,13.4,.25,5.5,.4);
  // Raised webbing loops, padded lumbar panel, narrow haul strap and buckles.
  contour(cloth,[[5.27,.53,3.08,-9.13],[6.42,1.18,4.35,-9.15],[8.4,1.41,4.62,-9.14],
    [10.18,1.34,4.56,-9.22],[11.63,1.08,4.21,-9.3],[12,.78,3.84,-9.23]],.024,14,.61);
  for(let j=0;j<3;j++){
    const z=6.74+j*1.83;
    ribbon(panel,[[-10.21,-3.72,z],[-10.74,-1.48,z+.14],[-10.91,.18,z+.11],
      [-10.66,1.72,z+.15],[-10.26,3.62,z-.08]],UP,1.06,.24);
  }
  ribbon(web,[[-10.67,0,5.81],[-11.12,0,7.47],[-11.19,0,10.24],[-10.96,0,11.31],
    [-10.14,0,12.15],[-9.49,0,12.52]],V(0,1,0),1.31,.26);
  box(black,-11.42,0,8.34,.63,1.88,2.19);
  box(steel,-11.79,0,8.24,.14,1.07,1.31);
  box(panel,-11.91,0,8.23,.13,.84,1.04);
  ribbon(black,[[-7.13,-3.21,19.73],[-7.29,-2.08,21.62],[-7.29,.03,21.95],
    [-7.16,2.1,21.63],[-7.24,3.3,19.76]],V(1,0,0),1.07,.46);
  for(const s of [-1,1]){
    box(panel,-6.4,s*6.14,11,3.5,2,7.4);
    box(web,-6.4,s*6.28,13,3.7,2.3,1.38);
    box(black,-6.39,s*7.39,11.8,1.16,.42,2.9);
    box(steel,-6.4,s*7.62,12.14,1.57,.21,.47);
    box(steel,-10.11,s*4.2,8.36,.4,1.53,1.32);
    box(black,-10.34,s*4.2,8.36,.16,.9,.61);
    box(web,-8.36,s*5.34,6.43,1.65,1.03,2.14,s*.22);
  }
  for (const s of [-1,1]) {
    box(web,5.3,s*5.1,18.7,1.9,2.4,9, s*.11);
    box(steel,6.6,s*5.2,19.1,1,2.7,1.2);
    const path=[[-7,5.45,16],[-6.94,5.61,19.6],[-6.02,5.95,21.96],[-4.86,6.08,23.53],
      [-2.98,6.15,24.49],[-1.13,6.17,24.9],[1.11,6.11,24.73],[3.4,5.8,23.85],
      [5.4,5.4,22.03],[6.3,5.26,19.02],[6.41,5.1,15.1]];
    const route=(offset,dy=0)=>path.map(([x,y,z])=>[x+offset*x*.16,s*(y+dy),z+offset*(z-16)*.12]);
    ribbon(black,route(0),V(0,1,0),3.34,1.19);
    ribbon(cloth,route(.55),V(0,1,0),3.06,.57);
    ribbon(web,route(.91),V(0,1,0),2.16,.4);
    for (const dy of [-1,1])ribbon(piping,route(1.14,dy*.87),V(0,1,0),.064,.035);
    const shoulder=route(1.18);
    for(let i=2;i<8;i++){
      const point=V(...shoulder[i]);
      const axis=V(...shoulder[i+1]).sub(V(...shoulder[i-1])).normalize();
      const normal=axis.clone().cross(V(0,1,0)).normalize();
      const loop=[[-1.44,-.43],[-1.27,.01],[-.97,.14],[0,.19],[.97,.14],[1.27,.01],[1.44,-.43]];
      ribbon(i===2?black:panel,loop.map(([dy,lift])=>point.clone()
        .add(V(0,dy,0)).addScaledVector(normal,lift).toArray()),axis,.94,.21);
    }
    for (const level of [10.4,15.1]){
      const bandPath=[[-9.9,4.51,level],[-9.18,6.03,level-.05],[-7.32,7.34,level-.3],
        [-5.09,8.12,level-.59],[-2.78,9.29,level-.92],[.14,9.3,level-.88],[3.71,8.2,level-1.1],[5.89,5.2,level-1.3]];
      ribbon(web,bandPath.map(([x,y,z])=>[x,s*y,z]),UP,1.61,.39);
      box(black,-4.02,s*8.74,level-.67,2.31,.82,2.22,0,.07,s*.42);
      box(steel,-4.12,s*9.13,level-.66,.43,.24,1.87,0,.07,s*.42);
    }
    box(panel,0,s*8.1,12,6.1,1.55,8);
    box(black,-1.5,s*8.5,11,3,1.5,6.3);
    box(web,-1.5,s*8.5,13.4,3.2,1.8,1.45);
  }
  for (const y of [-3.65,0,3.65]) {
    box(black,6.9,y,12,1.85,3.1,7.2);
    box(web,7.55,y,10.9,1.8,3.2,6.5);
    box(panel,8.5,y,12.8,.55,3.4,2.5);
    box(piping,8.8,y,12.4,.14,1.15,.45);
  }
  box(rubber,6.7,0,18.3,.8,7.3,2.3);
  box(stripe,7.15,0,18.3,.16,5,.65);
  box(steel,-5,6.7,18,2.8,2.2,6.5);
  band(rubber,-5,6.7,25,.19,.26,8);
  box(rubber,-5,6.7,21.4,1.9,1.9,1.6);
  box(black,-5.1,7.89,19.4,2.16,.5,2.36);
  box(0x6e8b8c,-5.1,8.19,19.83,1.55,.1,.85);
  for(let i=0;i<4;i++)box(black,-5.1,7.87,15.84+i*.48,2.14,.29,.23);
  if (!blue) {
    contour(0x565040,[[20.6,5.55,6.3,.7,.9],[21.87,6.15,6.67,0,.8],
      [22.53,5.55,6.21,-.1,.45],[23.9,5.9,6.4,0,-.53],[25.34,4.85,5.34,0,-.72]],.08);
  } else {
    box(shell,5.95,-4.4,20,2.52,3.18,3.85,-.16);
    for(let i=0;i<3;i++)box(rubber,7.28,-4.4,19.47+i*.53,.25,2.03,.22,-.16);
  }

  part('belt');
  pad(panel,0,0,1,5,7.5,5);
  band(rubber,0,0,4,7.65,7.7,2.7,.72);
  box(steel,5.5,0,4,1,3.1,2.2);
  box(panel,-5.7,0,3.3,3.1,6,4.9);
  box(cloth,-7.27,0,3.91,.82,5.77,1.93);
  box(black,-7.45,0,2.57,.92,1.46,2.58);
  box(steel,-7.92,0,2.57,.24,1.69,.68);
  for (const s of [-1,1]) {
    box(black,-2,s*7.4,2.8,3.4,2.5,4.7);
    box(panel,-2,s*7.4,4.39,3.65,2.81,1.56);
    ribbon(web,[[-3.78,s*7.41,1.81],[-3.92,s*7.41,4.57],[-3.43,s*7.41,5.2],
      [-.78,s*7.41,5.21],[-.2,s*7.41,4.76]],V(0,1,0),1.05,.19);
  }
  // Eye-centred head pivot. Dark mask and wraparound visor preserve anonymity.
  part('head');
  contour(rubber,[[-6.2,2.5,2.5,1.05],[-5.35,3.9,3.48,.45],[-3.4,4.57,3.98,.24],
    [-1.55,4.42,4.18,.05],[1.7,4.48,4.33,-.1],[3.5,3.98,3.88,-.34],[4.7,2.91,2.94,-.5]],.02,16);
  contour(black,[[-5.56,1.24,1.71,3.03],[-4.4,1.74,2.87,3.04],
    [-2.8,1.95,3.62,3],[-1.22,1.95,3.14,3.19],[.08,1.12,1.15,3.97]],0,12);
  // Wrap the visor around the face with a raised rubber gasket and a nose
  // cutout. The two continuous surfaces use the same batched draw as the skin.
  for(const gasket of [true,false]){
    const v=[],idx=[],steps=16;
    for(let i=0;i<=steps;i++){
      const a=(i/steps-.5)*(gasket?2.56:2.36);
      const w=Math.cos(a),edge=Math.abs(i/steps*2-1);
      const bridge=Math.exp(-a*a*19);
      for(const y of [0,.16,.82,1]){
        const bow=Math.sin(Math.PI*y);
        const r=(gasket?5.15:5.35)+.31*bow;
        const low=(gasket?-1.76:-1.41)+.76*bridge+.42*edge**3;
        const high=(gasket?1.89:1.61)-.55*edge**3;
        v.push(r*w,r*.947*Math.sin(a),mix(low,high,y));
      }
      if(i)for(let j=0;j<3;j++){
        const n=(i-1)*4+j;
        idx.push(n,n+4,n+5,n,n+5,n+1);
      }
    }
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute(v,3));
    g.setIndex(idx);
    g.computeVertexNormals();
    add(g,gasket?rubber:glass,0,0,0);
  }
  for (const s of [-1,1]) {
    pad(steel,-.3,s*4.1,-.55,2.15,.91,2.95);
    pad(rubber,-.35,s*4.66,-.6,1.73,.78,2.32);
    box(web,-.7,s*4.54,1.82,1.42,.61,3.31);
    pad(shell,-.34,s*5.17,-.61,1.51,.62,2.13);
    box(panel,-.58,s*5.72,-.7,1.62,.23,1.91);
    for(let k=0;k<3;k++)box(black,-.69,s*5.86,-1.14+k*.39,.89,.11,.17);
    box(steel,.66,s*5.43,-1.18,.38,.23,.53);
    box(rubber,2.16,s*4.42,.43,1.91,.52,1.18,0,-.08,-s*.26);
    box(web,-3.81,s*2.87,-1.19,.54,.68,3.8,0,-.36,s*.19);
  }
  box(rubber,2.61,-4.98,-2.09,4.97,.34,.33,0,.35,.21);
  box(rubber,4.99,-3.45,-3.03,.39,2.39,.32,0,0,-.31);
  pad(steel,5.29,-2.25,-2.94,.47,.92,.48);
  for(let k=0;k<3;k++)box(rubber,4.97-k*.035,0,-2.37-k*.55,.29,2.26-k*.17,.19);
  // A low occipital skirt lifts above the ears and clears the goggles.
  contour(shell,[[.45,5.7,5.24,-.48,0,1.55,1.24],[.83,5.87,5.47,-.44,0,1.59,1.21],
    [2.22,5.82,5.51,-.49,0,.85,.65],[3.66,5.54,5.36,-.5,0,.63,.38],
    [4.76,4.96,4.87,-.51,0,.36,.15],[5.75,3.76,3.94,-.41,0,.17],
    [6.44,2.39,2.67,-.39,0,.15],[6.64,1.11,1.29,-.33]],.012,24);
  contour(rubber,[[.19,5.67,5.22,-.48,0,1.5,1.24],[.4,5.81,5.41,-.47,0,1.5,1.24],
    [.65,5.83,5.47,-.45,0,1.5,1.22]],0,24);
  contour(panel,[[.63,5.86,5.51,-.46,0,1.51,1.22],[.93,5.91,5.59,-.45,0,1.52,1.17]],0,24);
  for(const s of [-1,1]){
    const rail=[[-5.23,3.26,.72],[-4.37,4.33,1.6],[-3,5,2.76],[-1.5,5.51,3.17],
      [.12,5.52,3.32],[1.74,5.16,3.25],[3.08,4.54,2.98]];
    ribbon(black,rail.map(([x,y,z])=>[x,s*y,z]),UP,1.11,.62);
    ribbon(shell,rail.map(([x,y,z])=>[x,s*(y+.31),z]),UP,.56,.19);
    for(let j=0;j<5;j++)box(steel,-2.35+j*.93,s*(5.93-.19*Math.abs(j-2)),3.31,.36,.33,.53);
    const cap=[[-6.03,1.62,-.11],[-5.98,1.67,1.8],[-5.41,1.7,3.1],[-4.83,1.75,4.23],
      [-3.65,1.76,5.64],[-2.26,1.7,6.27],[-.43,1.67,6.63],[1.71,1.65,6.36],[3.21,1.61,5.56],[4.58,1.74,4.26]];
    ribbon(panel,cap.map(([x,y,z])=>[x,s*y,z]),V(0,1,0),.89,.29);
    ribbon(web,cap.map(([x,y,z])=>[x,s*(y+.34),z+.12]),V(0,1,0),.09,.08);
    box(panel,-1.06,s*5.52,-.61,1.79,.4,2.22,0,-.28);
    box(web,-1.78,s*5.17,.88,.43,.51,3.7,0,-.23);
    box(steel,-1.37,s*5.79,-.97,.55,.25,.55);
  }
  box(black,-.54,0,6.61,3.21,2.33,.31);
  box(shell,-.61,0,6.77,2.61,2.21,.22);
  for(let i=0;i<3;i++){
    const z=1.52+i*.94;
    ribbon(panel,[[-5.34,-2.66,z],[-5.99,-1.56,z-.27],[-6.3,0,z-.33],
      [-6.04,1.56,z-.27],[-5.34,2.66,z]],UP,.63,.29);
  }
  if (blue) {
    box(steel,4.74,0,3.6,1.37,2.1,2.45,0,-.25);
    box(black,5.39,0,3.7,.38,1.57,1.32);
  } else {
    pad(panel,4.34,0,2.24,1.86,3.54,.43,0,.13);
    box(web,4.59,0,3.74,1,2.59,1.89,0,-.57);
    box(black,5.07,0,3.87,.36,1.69,.65,0,-.57);
  }

  for (const sideName of ['L','R']) {
    const s=sideName==='L'?1:-1;
    // Segment axes run from the proximal pivot to the next joint along +Z.
    part('thigh'+sideName);
    contour(cloth,[[-2,4.1,4.1],[.7,4.96,4.59],[4.8,5.1,4.72,.16,.22],
      [8.8,4.5,4.09,.04,-.26],[10.4,4.73,4.3,.1,.47],[11.36,4.2,3.99,.01,.55],
      [13.62,4.36,4.06,0,-.15],[14.67,4.15,3.99,-.08,-.43],[16.6,3.69,3.72]],.054);
    box(panel,.05,s*3.85,7,5.3,2.3,7.5);
    box(web,.05,s*4.12,4.85,5.6,2.65,2.3);
    band(black,0,0,12.8,4.15,4.29,1.5,1.105);
    box(black,.1,s*4.82,8.27,3.7,.47,2.77);
    box(web,.15,s*5.17,7.8,3.82,.35,1.71);
    box(rubber,.15,s*5.35,6.53,.86,.23,2.61);
    box(steel,.15,s*5.48,7.17,1.26,.19,.53);
    part('knee'+sideName);
    pad(rubber,2.4,0,0,2.25,3.59,4.11);
    pad(panel,3.53,0,.25,1.49,3.18,3.57);
    box(shell,4.8,0,.13,.76,3.46,2.96);
    for(let i=-1;i<=1;i++)box(rubber,5.2,0,.13+i*.82,.28,2.68,.37);
    part('shin'+sideName);
    pad(panel,0,0,0,3.9,3.6,3.9);
    contour(cloth,[[.1,3.38,3.34],[2.5,3.87,3.63],[4.3,4.02,3.7,.04,.27],[6.6,3.47,3.38],
      [7.43,3.25,3.08,0,-.39],[8.11,3.67,3.68,.11,-.46],[9.06,3.54,3.48,0,.19],[10.5,3.1,3.09]],.047);
    band(black,0,0,3,3.93,3.92,1.15,1.05);
    band(suede,0,0,12.1,3.12,3.35,6,1.04);
    band(rubber,0,0,9.7,3.38,3.43,1.35,1.06);
    part('boot'+sideName);
    box(rubber,1.78,0,-3.22,10.37,5.64,1.56);
    for(let k=0;k<5;k++)box(black,-2.14+k*1.97,0,-3.6,1.4,5.95,.79);
    pad(suede,1.87,0,-1.7,5.29,2.94,1.94);
    pad(rubber,4.83,0,-1.85,2.4,2.82,1.62);
    pad(suede,0,0,.14,3.15,2.93,3.62);
    for(let i=0;i<3;i++) box(black,2.37+i*.49,0,1.62-i*.72,.75,3.84,.52);
    part('sleeve'+sideName);
    contour(cloth,[[-2.76,2.41,2.63],[-1.78,3.66,3.44,.04,.31],[.31,4.05,3.98,-.17,.24],
      [1.99,4.07,4.01,-.21,-.19],[4.14,3.86,3.88,-.2,.4],[5.11,3.82,3.88,-.07,-.07],
      [6.16,3.53,3.65,-.02,-.45],[6.61,3.31,3.52,-.13,-.51],[7.23,3.63,3.74,-.03,-.37],
      [8.16,3.45,3.38,.08,.05],[8.85,3.2,3.09,.14,.47],[9.41,3.51,3.46,.06,.49],
      [10.17,3.14,3.01,0,.64],[12.1,2.9,3.02]],.069,14,.85);
    // A sewn insignia is the only saturated fabric accent.
    const patch=[[-2.56,3.16],[-2.04,3.62],[-1.07,4.01],[-.21,4.19],[.89,4.03],[1.8,3.67],[2.16,3.38]];
    ribbon(panel,patch.map(([x,y])=>[x,s*y,2.46]),UP,4.44,.51);
    ribbon(black,patch.map(([x,y])=>[x,s*(y+.27),2.46]),UP,4.15,.14);
    for(const k of [-1,1])for(const q of [-1,1]){
      ribbon(stripe,[[-.21+k*.22,s*4.59,2.46+q*.19],[-.21+k*.75,s*4.47,2.46+q*.67],
        [-.21+k*1.29,s*4.31,2.46+q*1.16]],V(.75*k,0,-.74*q),.66,.089);
    }
    part('arm'+sideName);
    pad(black,0,0,.8,3.09,3.14,3.32);
    contour(cloth,[[1.14,3.01,3.1],[2.65,3.54,3.55,.14,.37],[3.39,3.18,3.19,0,.23],
      [4.52,3.4,3.39,0,-.48],[5.27,2.94,3.07,.05,-.39],[7.16,3.02,3.07,0,.33],
      [8.24,2.49,2.42,0,.29],[9.8,2.28,2.42]],.052);
    band(rubber,0,0,9.46,2.56,2.61,2.09);
    band(web,0,0,8.94,2.74,2.81,.61);
    part('hand'+sideName);
    pad(rubber,0,0,0,2.92,2.35,2.43);
    box(steel,0,s*1.9,0,3.3,1.1,2.27);
    for(let i=0;i<4;i++){
      box(black,1.34-i*.91,0,-1.12,.71,3.89,1.43);
      box(panel,1.34-i*.91,s*1.76,.86,.69,.95,1.22);
    }
  }

  part('rifle');
  box(black,-5.1,0,1.24,9.5,2.03,2.62);
  box(rubber,-9.2,0,.64,1.47,2.45,4.6);
  box(steel,2.32,0,1.37,10.22,2.45,3.15);
  box(rubber,0,0,-.61,1.9,1.95,4.85,0,.32);
  box(black,4.34,0,-2.48,3.55,2.26,6.57,0,-.21);
  box(steel,5.08,0,-5.4,3.78,2.46,1.05,0,-.21);
  box(black,11.64,0,1.55,10.15,2.32,2.64);
  for (let k=0;k<8;k++) box(steel,8.1+k*1.05,0,2.97,.61,2.43,.44);
  tube(steel,20,0,1.79,7.54,.63);
  tube(black,23.19,0,1.79,3.95,.97);
  box(black,2,0,3.62,3.25,1.86,1.42);
  tube(rubber,2,0,4.81,5,1.19);
  tube(glass,4.54,0,4.81,.15,.85);
  tube(glass,-.54,0,4.81,.16,.78);
  tube(steel,24.96,0,1.79,.52,.99);
  tube(0x101317,25.26,0,1.79,.14,.69);
  for(const s of [-1,1]){
    box(steel,-5,s*.98,1.54,5.2,.26,.52);
    box(rubber,2.2,s*1.25,1.55,4.7,.18,1.18);
    box(steel,3.45,s*1.36,1.56,1.43,.11,.41);
    for(let i=0;i<5;i++)box(steel,10+i*1.41,s*1.16,1.64,.93,.16,.49);
  }
  part('sidearm');
  box(steel,2.85,0,1.71,8.7,1.83,2.19);
  box(rubber,0,0,-.31,2.18,1.84,4.75,0,.26);
  box(black,3.56,0,.18,5.4,1.72,.86);
  tube(rubber,7,0,1.71,1.18,.63);
  part('tool');
  band(web,0,0,.87,1.48,1.65,3.77);
  band(steel,0,0,3.07,.72,1.14,.98);

  part('blade');
  box(black,0,0,0,5,1.8,1.64);
  box(steel,2.55,0,0,1,1.4,3.31);
  box(0xaebac2,6.21,0,.31,7,.56,1.7,0,-.09);
  box(0x788389,10,0,.7,2,.35,.9,0,-.21);

  // Bake near-field occlusion once per team, not once per rendered actor.
  // Each rigid joint owns its own temporary layer. A helmet cannot occlude
  // a shoe just because both are authored at the origin of their local axes.
  const cavity=new Float32Array(pos.length/3).fill(1);
  const voxels=new Uint8Array(128**3);
  const voxel=(x,y,z)=>Math.floor(3*x+44)+128*Math.floor(3*y+64)+16384*Math.floor(3*z+30);
  const samples=Array.from({length:24},(_,i)=>{
    const z=1-(i+.5)/12, r=Math.sqrt(1-z*z), angle=i*2.39996323;
    return V(r*Math.cos(angle),r*Math.sin(angle),z);
  });
  const steps=[.45,.78,1.1,1.46,1.92,2.47,3.1];
  const a=V(),ab=V(),ac=V();
  for(let first=0,k=0;first<cavity.length;){
    const id=joints[first*4]+1;
    let end=first+1;
    while(end<cavity.length && joints[end*4]===id-1)end++;
    for(;k<indices.length && indices[k]<end;k+=3){
      a.fromArray(pos,3*indices[k]);
      ab.fromArray(pos,3*indices[k+1]).sub(a);
      ac.fromArray(pos,3*indices[k+2]).sub(a);
      const n=Math.max(1,Math.ceil(3.75*Math.max(ab.length(),ac.length())));
      for(let i=0;i<=n;i++){
        const x=a.x+i*ab.x/n,y=a.y+i*ab.y/n,z=a.z+i*ab.z/n;
        for(let j=0;j<=n-i;j++){
          voxels[voxel(x+j*ac.x/n,y+j*ac.y/n,z+j*ac.z/n)]=id;
        }
      }
    }
    for(let i=first;i<end;i++){
      a.fromArray(pos,i*3);
      ab.fromArray(normals,i*3);
      a.addScaledVector(ab,.25);
      let weight=0,blocked=0;
      for(const ray of samples){
        const cosine=ray.dot(ab);
        if(cosine<.12)continue;
        weight+=cosine;
        for(let j=0;j<steps.length;j++){
          const t=steps[j];
          if(voxels[voxel(a.x+t*ray.x,a.y+t*ray.y,a.z+t*ray.z)]===id){
            blocked+=cosine*(1-.18*t);
            break;
          }
        }
      }
      if(weight>0)cavity[i]=Math.max(.22,1-1.32*blocked/weight);
    }
    first=end;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  geometry.setAttribute('normal',new THREE.Float32BufferAttribute(normals,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  geometry.setAttribute('kitFinish',new THREE.Uint8BufferAttribute(finish,1));
  geometry.setAttribute('kitAO',new THREE.BufferAttribute(cavity,1));
  geometry.setAttribute('kitTrim',new THREE.Float32BufferAttribute(trim,2));
  geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(joints,4));
  geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(weights,4));
  geometry.setIndex(indices);
  return geometry;
}

const IDENTITY = new THREE.Matrix4();

export function makeFieldRig(geometry, material, shared = null) {
  // The skeleton lives entirely in model space. Reflections reuse its evaluated
  // pose, with the lateral axis flipped so handedness and equipment mirror too.
  const skeleton = shared || new THREE.Skeleton(BONES.map(name => {
    const joint = new THREE.Bone();
    joint.name = name;
    return joint;
  }));
  const mesh = new THREE.SkinnedMesh(geometry, material);
  mesh.bindMode = THREE.DetachedBindMode;
  mesh.bind(skeleton, IDENTITY);
  mesh.boundingSphere = new THREE.Sphere(V(0,0,29),78);
  return {mesh, skeleton, joints: Object.fromEntries(skeleton.bones.map(b => [b.name,b]))};
}

function segment(bone, start, end, size) {
  const delta = end.clone().sub(start);
  bone.position.copy(start);
  bone.scale.set(1,1,delta.length()/size);
  bone.quaternion.setFromUnitVectors(UP, delta.normalize());
}

// Solve a two-link chain in a specified bend plane. Poles keep joints facing
// consistently on both sides of an animation reversal. No simulation history.
function limb(a,b,origin,target,pole,upper,lower) {
  const axis = target.clone().sub(origin);
  const distance = Math.max(.01,axis.length());
  axis.normalize();
  const d = clamp((upper*upper-lower*lower+distance*distance)/(2*distance),0,distance);
  const offset = Math.sqrt(Math.max(0,upper*upper-d*d));
  pole.addScaledVector(axis,-pole.dot(axis)).normalize();
  const joint = origin.clone().addScaledVector(axis,d).addScaledVector(pole,offset);
  segment(a,origin,joint,upper);
  segment(b,joint,target,lower);
}

function equipment(value) {
  if (!value) return null;
  const name = String(value).toLowerCase().replace(/[^a-z0-9]/g,'');
  if (/knife|bayonet|karambit|kukri|dagger/.test(name)) return 'blade';
  if (/glock|usp|deagle|deserteagle|p250|p2000|fiveseven|tec9|cz75|elite|beretta|revolver|hkp2000/.test(name)) return 'sidearm';
  if (/grenade|smoke|flashbang|molotov|decoy|incendiary/.test(name)) return 'tool';
  if (/ak47|m4a|awp|scout|ssg|scar|sg55|aug|famas|galil|mp[579]|ump|mac10|p90|bizon|negev|m249|nova|mag7|sawedoff|xm1014|g3sg1/.test(name)) return 'rifle';
  return null;
}

export function poseFieldRig(rig, row, motion = {}) {
  const {joints:b,mesh} = rig;
  const yaw = Number.isFinite(row[6]) ? radians(row[6]) : 0;
  const pitch = Number.isFinite(row[7]) ? radians(clamp(row[7],-89,89)) : 0;
  const duck = Number.isFinite(row[10]) ? clamp(row[10],0,1) : 0;
  const fall = clamp(motion.fall || 0,0,1);
  const speed = Math.hypot(motion.vx || 0, motion.vy || 0);
  const stride = clamp(speed/160,0,1)*(1-fall)*(1-.45*duck);
  const phase = (motion.distance || 0)*Math.PI/34;
  const forward = speed ? (motion.vx*Math.cos(yaw) + motion.vy*Math.sin(yaw))/speed : 0;
  const lateral = speed ? (-motion.vx*Math.sin(yaw) + motion.vy*Math.cos(yaw))/speed : 0;
  const bob = -.85*stride*Math.sin(phase)**2;
  const recoil = clamp(motion.recoil || 0,0,1)*(1-fall);
  const gear = Number.isFinite(row[6]) && Number.isFinite(row[7]) ? equipment(row[9]) : null;
  mesh.rotation.z = yaw;
  const hip = V(-4*duck*(1-fall),.8*stride*Math.cos(phase),mix(34.5-15.6*duck+bob,9.65,fall));
  const upright = .17+.13*duck+.078*stride+.065*pitch;
  const lean = mix(upright, -Math.PI/2, fall);
  const torso = new THREE.Quaternion().setFromAxisAngle(V(0,1,0),lean);
  const height = 1-.085*duck;
  const local = (x,y,z) => V(x,y,z*height).applyQuaternion(torso).add(hip);
  b.belt.position.copy(hip);
  b.belt.rotation.y = lean*.85;
  b.vest.position.copy(hip);
  b.vest.quaternion.copy(torso);
  b.vest.scale.z = height;
  b.head.position.copy(local(1,0,29.55));
  // Preserve recorded eye height while upright. During a fall rotate only
  // the small eye-to-neck correction with the spine, never the world height.
  if (fall===0) {
    b.head.position.z=eyeHeight(duck)+bob;
  } else {
    const restHeight=34.5-15.6*duck+29.55*height*Math.cos(upright)-Math.sin(upright);
    const offset=(eyeHeight(duck)-restHeight)*(1-fall);
    b.head.position.x+=offset*Math.sin(lean-upright);
    b.head.position.z+=offset*Math.cos(lean-upright);
  }
  b.head.rotation.set(.18*fall,mix(.67*pitch,-1.36,fall),.19*fall);
  const aim = mix(pitch-.045*recoil,-.19,fall);
  const aimAxis = new THREE.Quaternion().setFromAxisAngle(V(0,1,0),aim);
  const anchor = local(1.1,-4.25,21.3);
  const trigger = V(10.65-recoil*1.06,.5,-.35).applyQuaternion(aimAxis).add(anchor);
  if (gear==='sidearm') trigger.add(V(4.2,2.4,0).applyQuaternion(aimAxis));
  if (!gear || gear==='blade' || gear==='tool') trigger.z -= 4*(1-fall);
  trigger.lerp(V(6,-12,5),fall);
  const support = gear==='rifle' ? V(8.82,.66,.07).applyQuaternion(aimAxis).add(trigger)
    : gear==='sidearm' ? trigger.clone().add(V(-.85,2.57,-.3))
    : local(10.5,8.5,10);
  support.lerp(V(-10,16,4),fall);
  for (const type of ['rifle','sidearm','tool','blade']) {
    const bone = b[type];
    bone.position.copy(trigger);
    bone.quaternion.copy(aimAxis);
    bone.scale.setScalar(Number(type===gear && fall<.5));
  }
  for (const key of ['L','R']) {
    const s = key==='L' ? 1 : -1;
    const shift = -s*stride*Math.sin(phase);
    const lift = Math.max(0,s*Math.cos(phase))*stride;
    const ankle = V(mix(s*(3.85+duck*1.3)+shift*9.7*forward,29+s*2,fall),
      s*(5.13+1.5*duck)+shift*4.35*lateral,4+4.2*lift);
    const socket = hip.clone().add(V(0,s*3.95,0));
    limb(b['thigh'+key],b['shin'+key],socket,ankle,V(1,s*(.24+duck*.27),.25),16.75,15.95);
    b['knee'+key].position.copy(b['shin'+key].position);
    b['knee'+key].rotation.z=s*(.11+.42*duck);
    const boot = b['boot'+key];
    boot.position.copy(ankle);
    boot.rotation.set(0,-.16*lift,s*(.09+duck*.17+fall*.38));
    const shoulder = local(0,s*8.35,20.45);
    const glove = b['hand'+key];
    const hand = s===1 ? support : trigger;
    limb(b['sleeve'+key],b['arm'+key],shoulder,hand,V(-.25,s*.79,-1),12.25,10.9);
    glove.position.copy(hand);
    glove.quaternion.copy(aimAxis);
  }
  for (const bone of rig.skeleton.bones) bone.updateMatrixWorld();
  return {gear, trigger, aim, yaw, fall, recoil, eye: eyeHeight(duck)};
}

function lastAt(values,tick) {
  let lo=0, hi=values.length;
  while(lo<hi) {
    const mid = (lo+hi) >>> 1;
    if (values[mid].tick <= tick) lo=mid+1;
    else hi=mid;
  }
  return lo-1;
}

// Sampled positions remain authoritative. Only the limb cycle is inferred from
// measured travel, so pause, scrubbing and reverse produce identical poses.
export function motionTracks(frames=[],events=[]) {
  const tracks = new Map();
  for (const [tick,rows] of frames || []) {
    for (const row of rows) {
      if (!row[2] || !row.slice(3,6).every(Number.isFinite)) continue;
      const id = row[0];
      if (!tracks.has(id)) tracks.set(id,{samples:[],shots:[],deaths:[]});
      const {samples} = tracks.get(id);
      const prev = samples.at(-1);
      const point = {tick,row,distance:prev?.distance || 0,vx:0,vy:0};
      if (prev) {
        const dt=tick-prev.tick, dx=row[3]-prev.row[3], dy=row[4]-prev.row[4];
        if (dt>0 && dt<=16 && Math.hypot(dx,dy)<=dt*10 && Math.abs(row[5]-prev.row[5])<100) {
          point.distance+=Math.hypot(dx,dy);
          prev.vx=dx*64/dt;
          prev.vy=dy*64/dt;
        }
      }
      samples.push(point);
    }
  }
  for (const event of events || []) {
    if (!Number.isFinite(event.tick)) continue;
    if (event.kind==='shots') tracks.get(event.actor_id)?.shots.push(event);
    if (event.kind==='kills') tracks.get(event.victim_id)?.deaths.push(event);
  }
  for (const track of tracks.values()) {
    track.shots.sort((a,b) => a.tick-b.tick);
    track.deaths.sort((a,b) => a.tick-b.tick);
  }
  return tracks;
}

export function motionAt(track,tick) {
  if (!track) return {};
  const {samples,shots} = track;
  const i=lastAt(samples,tick);
  const a=samples[i], b=samples[i+1] || a;
  if (!a) return {};
  const phase=clamp((tick-a.tick)/Math.max(1,b.tick-a.tick),0,1);
  const shot=shots[lastAt(shots,tick)];
  const age=shot ? tick-shot.tick : Infinity;
  return {distance:mix(a.distance,b.distance,phase),
    vx:mix(a.vx,b.vx,phase), vy:mix(a.vy,b.vy,phase),
    recoil:age<8 ? Math.exp(-age/2.8) : 0, flash:age<3};
}

export function fallenAt(track,tick) {
  const event=track.deaths[lastAt(track.deaths,tick)];
  if (!event) return null;
  const sample=track.samples[lastAt(track.samples,event.tick)];
  if (!sample || event.tick-sample.tick>16) return null;
  const row=sample.row.slice();
  if (event.victim_position?.length===3 && event.victim_position.every(Number.isFinite)) {
    row.splice(3,3,...event.victim_position);
  }
  const t=clamp((tick-event.tick)/32,0,1);
  return {row,fall:t*t*(3-2*t)};
}

// Tileable plaster aggregate. Three scales of seeded value noise share one
// mipmapped texture, so glancing views and the tactical overview stay quiet.
function aggregateTexture() {
  const size=256, data=new Uint8Array(size*size*4);
  let seed=1977;
  const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)>>>8)/16777216;
  const noise=n=>{
    const lattice=Float32Array.from({length:n*n},random);
    return (x,y)=>{
      x*=n/size; y*=n/size;
      const a=x|0,b=y|0,c=(a+1)%n,d=(b+1)%n;
      x-=a; y-=b;
      const u=x*x*(3-2*x), v=y*y*(3-2*y);
      return mix(mix(lattice[a+b*n],lattice[c+b*n],u),mix(lattice[a+d*n],lattice[c+d*n],u),v);
    };
  };
  const [large,mid,fine,grain]=[4,13,48,112].map(noise);
  for(let y=0,i=0;y<size;y++)for(let x=0;x<size;x++){
    const l=large(x,y),m=mid(x,y),f=fine(x,y),g=grain(x,y);
    data[i++]=255*(.48*l+.29*m+.16*f+.07*g);
    data[i++]=255*(.4*m+.38*f+.22*g);
    data[i++]=255*(.34*f+.24*g+.42*random());
    data[i++]=255;
  }
  const t=new THREE.DataTexture(data,size,size);
  t.wrapS=t.wrapT=THREE.RepeatWrapping;
  t.minFilter=THREE.LinearMipmapLinearFilter;
  t.magFilter=THREE.LinearFilter;
  t.generateMipmaps=true;
  t.needsUpdate=true;
  return t;
}

// Projection uses the collision mesh in world units. The materials are a
// visualization layer only, with no changes to collision or visibility tests.
function architecture(cutPlane,repaint,bounds) {
  const material=new THREE.MeshStandardMaterial({
    color:0xffffff,roughness:.85,metalness:.015,flatShading:true,
    side:THREE.DoubleSide,clippingPlanes:[cutPlane],
  });
  const maps={stageSurface:{value:aggregateTexture()},loadedStone:{value:0},
    roofLine:{value:bounds.min.z+(bounds.max.z-bounds.min.z)*.34}};
  const loader=new THREE.TextureLoader();
  const names=['plaster','pavers','clay','rock','lime'];
  const assets=[];
  let disposeWait;
  material.userData.ready = new Promise(resolve=>{ disposeWait=resolve; });
  let disposed=false;
  for (const [id,name] of names.entries()) {
    for (const kind of id<3 ? ['Diffuse','nor_gl','arm'] : ['Diffuse']) {
      const key=name+(kind==='Diffuse'?'Color':kind==='arm'?'Surface':'Bump');
      const path='/assets/stone'+id+'-'+kind+'.jpg';
      const tex=loader.load(path,()=>{
        if (disposed) { tex.dispose(); return; }
        if (assets.every(entry=>entry.image)) {
          maps.loadedStone.value=1;
          disposeWait();
          repaint();
        }
      },undefined,()=>disposeWait());
      assets.push(tex);
      tex.wrapS=tex.wrapT=THREE.RepeatWrapping;
      tex.anisotropy=4;
      if (kind==='Diffuse') tex.colorSpace=THREE.SRGBColorSpace;
      maps[key]={value:tex};
    }
  }
  material.addEventListener('dispose',()=>{
    disposed=true;
    disposeWait();
    assets.forEach(tex=>tex.dispose());
    maps.stageSurface.value.dispose();
  });
  material.onBeforeCompile=shader=>{
    Object.assign(shader.uniforms,maps);
    const surface=Object.keys(maps).map(k=>'uniform '+(maps[k].value?.isTexture?'sampler2D':'float')+' '+k+';').join('\n');
    shader.vertexShader = 'varying vec3 stagePosition;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>', '#include <begin_vertex>\nstagePosition = position;');
    shader.fragmentShader='varying vec3 stagePosition;\n'+surface+'\n'+shader.fragmentShader.replace(
      '#include <color_fragment>', `
      #include <color_fragment>
      vec3 p=stagePosition;
      vec3 face=normalize(cross(dFdx(p),dFdy(p)));
      bool east=abs(face.x)>abs(face.y);
      vec2 wallUV=vec2(east?p.y:p.x,p.z);
      float ground=step(.69,abs(face.z));
      float tiles=step(roofLine,p.z)*step(.46,face.z)*(1.-step(.987,face.z));
      vec2 uv=mix(wallUV,p.xy,ground);
      vec3 noiseA=texture2D(stageSurface,uv/384.).rgb;
      vec3 noiseB=texture2D(stageSurface,uv/77.).rgb;
      vec3 sand=vec3(.41,.326,.24);
      vec3 painted=mix(sand,vec3(.70,.54,.39),noiseA.r);
      vec3 stone=mix(painted,vec3(.27,.245,.21),ground);
      float gloss=.83;
      float occlusion=.98;
      vec3 b=vec3(0.,0.,1.);
      if (loadedStone>.5) {
        // Three coherent world-space projections. The projected axes only
        // depend on the triangle plane, never on the direction of travel.
        vec2 wall=wallUV/161.;
        vec2 road=p.xy/131.;
        vec2 roof=(east?p.yx:p.xy)/166.;
        vec3 concrete=texture2D(plasterColor,wall).rgb;
        vec3 stones=texture2D(rockColor,wallUV/154.).rgb;
        vec3 lime=texture2D(limeColor,wallUV/212.).rgb;
        vec3 bricks=texture2D(paversColor,road).rgb;
        vec3 terra=texture2D(clayColor,roof).rgb;
        float weather=smoothstep(.32,.67,noiseA.r*.8+noiseB.r*.2);
        float variation=texture2D(stageSurface,vec2((east?p.x:p.y)/730.,.43)).g;
        vec3 patina=mix(vec3(1.22,1.06,.98),vec3(1.04,1.025,1.035),smoothstep(.37,.65,variation));
        // Vary the limewash per facade, using a stable coordinate for the
        // building rather than per-frame noise. Keep masonry in the chips.
        float paint=smoothstep(.24,.60,variation+.16*noiseA.r);
        float lev=dot(lime,vec3(.3,.56,.14));
        float soft=dot(concrete,vec3(.3,.56,.14));
        vec3 wash=mix(vec3(1.05,.97,.87),vec3(1.,1.005,1.03),paint)
          *(.25+.65*lev+.38*soft);
        concrete=mix(concrete,wash,.38+.43*paint-.14*weather)*patina;
        float eroded=smoothstep(.53,.68,noiseA.r-.15*noiseB.g+.11*(1.-smoothstep(0.,175.,p.z)));
        concrete=mix(concrete,stones*vec3(1.2,.99,.89),eroded);
        stone=mix(mix(concrete,bricks*vec3(.98,1.025,1.13),ground),terra,tiles);
        vec3 arm=mix(mix(texture2D(plasterSurface,wall).rgb,texture2D(paversSurface,road).rgb,ground),
          texture2D(claySurface,roof).rgb,tiles);
        b=mix(mix(texture2D(plasterBump,wall).xyz,texture2D(paversBump,road).xyz,ground),
          texture2D(clayBump,roof).xyz,tiles)*2.-1.;
        gloss=clamp(arm.g,.46,.98);
        occlusion=mix(1.,arm.r,.86);
      }
      float damp=ground*(1.-tiles)*smoothstep(.53,.64,noiseA.r+noiseB.g*.075);
      float closeWeight=1.-smoothstep(1300.,2700.,length(vViewPosition));
      float edgeShade=.8+.2*smoothstep(-60.,325.,p.z);
      // Dappled skylight only in the upper streets. Project across adjacent
      // planes in the sun direction to keep the pattern continuous.
      vec2 shadowUV=(p.xy+p.z*vec2(.2195,.3354));
      vec3 leaf=texture2D(stageSurface,shadowUV/136.).rgb;
      float branch=texture2D(stageSurface,shadowUV/625.).r;
      float shade=smoothstep(.46,.69,leaf.r*.65+leaf.g*.35)
        * smoothstep(.42,.61,branch)*smoothstep(10.,185.,p.z);
      stone*=mix(vec3(1.07,1.04,1.),vec3(.69,.72,.79),shade);
      diffuseColor.rgb=stone*occlusion*edgeShade*(.88+.23*noiseA.g)*(1.-.29*damp);
      `).replace('#include <roughnessmap_fragment>',`
      #include <roughnessmap_fragment>
      roughnessFactor=mix(gloss,.22,damp*closeWeight);
      `).replace('#include <normal_fragment_maps>',`
      #include <normal_fragment_maps>
      // Transform world-space map axes to the camera basis, including side
      // flips. Microrelief fades with distance; albedo stays at all distances.
      vec3 tx=mix(east?vec3(0.,1.,0.):vec3(1.,0.,0.),vec3(1.,0.,0.),ground);
      vec3 ty=mix(vec3(0.,0.,1.),vec3(0.,1.,0.),ground);
      if (tiles>.5 && east) {tx=vec3(0.,1.,0.);ty=vec3(1.,0.,0.);}
      vec3 dn=mat3(viewMatrix)*(tx*b.x+ty*b.y);
      normal=normalize(normal+(dn-normal*dot(dn,normal))*closeWeight*.83);
      `);
  };
  return material;
}


function fabricMaterial() {
  const material=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.79,metalness:.055});
  const fibre=aggregateTexture();
  material.addEventListener('dispose',()=>fibre.dispose());
  material.onBeforeCompile=shader=>{
    shader.uniforms.fibre={value:fibre};
    const varyings='varying float cavity;\nvarying vec4 clothPos;\nvarying vec2 thread;\n';
    shader.vertexShader='attribute float kitAO;\nattribute float kitFinish;\nattribute vec2 kitTrim;\n'+varyings+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\nclothPos=vec4(position,kitFinish);cavity=kitAO;thread=kitTrim;');
    shader.fragmentShader=varyings+'uniform sampler2D fibre;\n'+shader.fragmentShader.replace(
      '#include <color_fragment>',`
      #include <color_fragment>
      vec3 cloth=clothPos.xyz*vec3(1.1,.91,1.2);
      float textile=1.-step(.5,clothPos.w);
      float hardware=1.-step(.45,abs(clothPos.w-2.));
      float optic=1.-step(.45,abs(clothPos.w-3.));
      float stripeMask=step(3.5,clothPos.w);
      float pixelSize=length(fwidth(cloth));
      float fade=1.-smoothstep(.14,.59,pixelSize);
      float weave=(sin(cloth.z*28.+cloth.x*17.)+sin(cloth.y*34.-cloth.x*18.))*.062*(1.-smoothstep(.025,.11,pixelSize));
      // Project fibre and dust in bind space so the grain follows every joint.
      vec2 bias=cloth.yz+cloth.x*vec2(.42,-.31);
      vec3 dust=texture2D(fibre,bias/14.8).rgb;
      vec3 grit=texture2D(fibre,(cloth.xz+cloth.y*vec2(.71,.18))/6.9).rgb;
      vec3 warp=texture2D(fibre,(cloth.xy-cloth.z*vec2(.16,.7))/9.1).rgb;
      float scratch=(dust.g-.5)*.56+(dust.b-.5)*.73+(grit.b-.5)*.64+(warp.b-.5)*.55;
      float weather=fade*(1.-optic)*(1.-stripeMask);
      float worn=smoothstep(.6,.8,.49*grit.g+.32*warp.g+.19*dust.b);
      diffuseColor.rgb*=1.+weather*scratch+textile*fade*(weave+.52*(dust.r-.51));
      diffuseColor.rgb+=weather*worn*(.33+.67*textile)*vec3(.072,.054,.036);
      float widthCoord=abs(thread.x);
      float tolerance=max(.018,fwidth(widthCoord)*.67);
      float edge=1.-smoothstep(.019,.054+tolerance,abs(widthCoord-.91));
      float stitch=1.-smoothstep(.012,.031+tolerance,abs(widthCoord-.76));
      float knots=.5+.5*cos(thread.y*17.8);
      float fine=1.-smoothstep(.07,.23,tolerance);
      diffuseColor.rgb*=1.+fine*textile*(-.53*edge+.69*stitch*knots);
      diffuseColor.rgb*=cavity;
      `).replace('#include <normal_fragment_maps>',`
      #include <normal_fragment_maps>
      normal=normalize(normal+weather*vec3(dFdx(scratch),dFdy(scratch),0.)*.27);
      `).replace('#include <roughnessmap_fragment>',`
      #include <roughnessmap_fragment>
      roughnessFactor=mix(.63,.84,textile)-hardware*.25-optic*.43-.13*weather*worn;
      `).replace('#include <metalnessmap_fragment>',`
      #include <metalnessmap_fragment>
      metalnessFactor=.035+hardware*.48+optic*.32;
      `).replace('#include <emissivemap_fragment>',`
      #include <emissivemap_fragment>
      vec3 eyeVec=normalize(vViewPosition);
      vec3 reflected=inverseTransformDirection(reflect(-eyeVec,normal),viewMatrix);
      float fresnel=pow(1.-clamp(dot(eyeVec,normal),0.,1.),3.);
      float sky=smoothstep(-.15,.2,reflected.z);
      float streak=1.-smoothstep(.008,.058,abs(reflected.z-.28));
      totalEmissiveRadiance+=optic*(diffuseColor.rgb*(.08+.61*sky)+vec3(.68,.81,.91)*(.18*streak+.23*fresnel));
      // A soft camera-relative fill keeps dark gear legible in covered areas.
      float shoulderKey=max(0.,dot(normal,normalize(vec3(-.59,.76,.28))));
      float edgeLight=max(0.,dot(normal,normalize(vec3(.78,.58,-.21))));
      totalEmissiveRadiance+=diffuseColor.rgb*(.021+vec3(.92,.72,.51)*shoulderKey*shoulderKey+.18*edgeLight);
      totalEmissiveRadiance+=vec3(.93,.87,.78)*cavity*(fresnel*(.021+.054*hardware)+.041*edgeLight*edgeLight);
      `);
  };
  return material;
}

function contactMaterial() {
  // One small quad for each actor. Soft occlusion follows the current feet,
  // fades as a foot lifts and stretches under the torso during a fall.
  return new THREE.ShaderMaterial({
    uniforms:{left:{value:V()},right:{value:V()},fall:{value:0}},
    transparent:true, depthWrite:false, side:THREE.DoubleSide,
    polygonOffset:true, polygonOffsetFactor:-1,
    vertexShader:`
      varying vec2 ground;
      void main(){
        ground=position.xy;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec2 ground;
      uniform vec3 left,right;
      uniform float fall;
      float ellipse(vec2 offset,vec2 size){
        vec2 v=offset/size;
        float a=max(0.,1.-dot(v,v));
        return a*a;
      }
      float boot(vec3 foot){
        vec2 d=ground-foot.xy-vec2(1.4,0.);
        return ellipse(d,vec2(9.,5.6))*(1.-.84*smoothstep(4.,8.2,foot.z));
      }
      void main(){
        float body=ellipse(ground-vec2(-2.2,0.),vec2(mix(21.,38.,fall),16.));
        float weight=max(boot(left),boot(right));
        gl_FragColor=vec4(.016,.023,.031,.39*body+.53*weight);
        #include <colorspace_fragment>
      }`,
  });
}

function playerLabel(name,side) {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  const text = Array.from(String(name)).slice(0, 20).join('');
  const font = '600 25px system-ui';
  context.font = font;
  canvas.width = Math.ceil(context.measureText(text).width) + 37;
  canvas.height = 44;
  context.font = font;
  context.fillStyle = '#08111de5';
  context.beginPath();
  context.roundRect(0,0,canvas.width,canvas.height,10);
  context.fill();
  context.fillStyle = side==='CT'?'#7fcfff':'#ffbe63';
  context.fillRect(7,8,5,28);
  context.fillStyle = '#f6fbff';
  context.textBaseline = 'middle';
  context.fillText(text,21,21);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const label = new THREE.Sprite(new THREE.SpriteMaterial({
    map:texture, depthWrite:false, sizeAttenuation:false,
  }));
  label.scale.set(canvas.width*.00083,.0365,1);
  return label;
}

function addHorizon(scene, bounds, size, mapName) {
  // Only the untouched far-depth pixels receive scenery. The view ray samples
  // world-space cylindrical layers, so the town and hills have distinct parallax.
  const arid = /dust|mirage|anubis/i.test(mapName || '');
  const village = !mapName || /inferno|italy|tuscan/i.test(mapName);
  let seed = 78474;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const pixels = new Uint8Array(256 * 256);
  for (let i = 0; i < pixels.length; ++i) pixels[i] = random() * 256;
  const grain = new THREE.DataTexture(pixels, 256, 256, THREE.RedFormat);
  grain.wrapS = grain.wrapT = THREE.RepeatWrapping;
  grain.magFilter = grain.minFilter = THREE.LinearFilter;
  grain.needsUpdate = true;

  // A seamless, seeded panorama of plaster walls, eaves, shutters and trees.
  const canvas = document.createElement('canvas');
  const W = canvas.width = 6144, H = canvas.height = 320;
  const c = canvas.getContext('2d');
  function rect(x,y,w,h,color) {
    c.fillStyle=color; c.fillRect(x,y,w,h);
  }
  function polygon(points,color) {
    c.fillStyle=color;
    c.beginPath();
    for (const [x,y] of points) c.lineTo(x,y);
    c.closePath(); c.fill();
  }
  function tree(x,y,h,thin) {
    const w = h * (thin ? .092 : .47);
    rect(x-.8,y-h*.63,1.6,h*.63,'#504739');
    const shade = arid ? '#777357' : thin ? '#3d4b42' : '#596044';
    const hi = arid ? '#b2a070' : thin ? '#79805a' : '#969359';
    const gradient = c.createLinearGradient(x-w,y,x+w,y);
    gradient.addColorStop(0, shade);
    gradient.addColorStop(.55, shade);
    gradient.addColorStop(1, hi);
    c.fillStyle=gradient;
    for (let i=0; i<38; i++) {
      const t = i/38, r = w * (thin ? .10+Math.pow(Math.sin(t*Math.PI),.55)*(1.28-.85*t) : Math.sqrt(1-(t*2-1)**2));
      const yy = y-h*(.12+.86*t);
      c.fillRect(x-r*(.7+random()*.45),yy, r*(1.55+random()*.6),h*.042);
      c.fillStyle=random()<.4 ? hi : shade;
      c.fillRect(x+r*(random()*2.6-1.15),yy,1+random()*1.4,1+random()*1.7);
      c.fillStyle=gradient;
    }
  }
  function house(x,y,w,h,tower) {
    const front=['#c0aba0','#d6c2ab','#c3af90','#bf9e80','#d4b398'][Math.floor(random()*5)];
    rect(x,y-h,w,h,front);
    rect(x,y-h,w*.31,h,'#877d77');
    rect(x,y-h,w,3,'rgba(58,42,31,.36)');
    const top=y-h;
    if(tower) {
      const cx=x+w*.65;
      for (const yy of [top+2,top+w,top+w+3,top+h*.63]) rect(x-1,yy,w+2,1.5,'#ead7b9');
      rect(cx-w*.18,top+w*.42,w*.36,w*.52,'#554f4a');
      c.beginPath(); c.arc(cx,top+w*.42,w*.18,Math.PI,Math.PI*2); c.fill();
      rect(cx-1,top+w*1.55,2,6,'#736259');
      if (village) {
        rect(x+w*.5-.55,top-w*.65-9,1,w*.65+10,'#605445');
        rect(x+w*.5-3,top-w*.65-5,6,1,'#605445');
      }
    } else {
      for(let j=8;j<h-3;j+=12) for(let k=4;k<w-2;k+=8) {
        rect(x+k,top+j,3,5,'#5a5651');
        rect(x+k-1,top+j+5,5,1,'#ecdbc0');
      }
      if(random()<.38) rect(x+w*.76,top-10,3,11,'#a2806a');
    }
    if(arid) {
      rect(x-1,top-1,w+2,2,'#ecd8b1');
      return;
    }
    const ridge=top-w*(tower?.65:.19);
    polygon([[x-2,top],[x+w*(tower?.5:.23),ridge],[x+w*(tower?.5:.82),ridge],[x+w+2,top]],'#885b4d');
    polygon([[x+w*.34,top],[x+w*(tower?.5:.23),ridge],[x+w*(tower?.5:.82),ridge],[x+w+2,top]],'#c3896b');
    for(let k=0;k<9;k++) {
      const t=k/9;
      c.strokeStyle='rgba(255,216,167,.53)'; c.lineWidth=.8;
      c.beginPath(); c.moveTo(x+w*(.34+.67*t),top);
      c.lineTo(x+w*(tower?.5:.23+.59*t),ridge); c.stroke();
    }
    rect(x-2,top,w+4,1.4,'#664837');
  }
  for (let layer=0; layer<3; layer++) {
    const base = x => {
      const t=x/W*Math.PI*2;
      return 187+layer*24+14*Math.sin(7*t+layer)+8*Math.sin(15*t+layer)+3*Math.cos(33*t);
    };
    for(let x=0;x<W;x+=3) rect(x,base(x),3,H,['#828568','#717755','#64694a'][layer]);
    for(let i=0;i<310;i++) {
      const x=10+random()*(W-65), y=base(x)+6;
      if(layer===1 && random()<.48) house(x,y,14+random()*33,16+random()*29,false);
      else tree(x,y,11+random()*(layer===2?34:23),false);
    }
    if (!layer && (arid || village)) for(let k=0;k<6;k++){
      const x=(k+.25+random()*.5)*W/6;
      house(x,base(x)+7,16+random()*8,73+random()*33,true);
    }
    if (!arid && layer<2) for(let i=0; i<65;i++) {
      const x=12+random()*(W-24);
      tree(x,base(x)+4,39+random()*59,true);
    }
  }
  const town = new THREE.CanvasTexture(canvas);
  town.wrapS = THREE.RepeatWrapping;
  const origin=bounds.getCenter(V());
  origin.z=bounds.min.z+(bounds.max.z-bounds.min.z)*.29;
  const material = new THREE.ShaderMaterial({
    depthWrite:false, toneMapped:false,
    uniforms:{
      scatter:{value:grain}, skyline:{value:town}, origin:{value:origin},
      invSize:{value:1/size}, dry:{value:arid?1:0},
    },
    vertexShader:`
      varying vec3 ray;
      void main(){
        ray=vec3(position.x/projectionMatrix[0][0],position.y/projectionMatrix[1][1],-1.)*mat3(viewMatrix);
        gl_Position=vec4(position.xy,1.,1.);
      }`,
    fragmentShader:`
      varying vec3 ray;
      uniform sampler2D scatter,skyline;
      uniform vec3 origin;
      uniform float invSize,dry;
      float n(vec2 p){
        vec2 f=fract(p);
        return textureLod(scatter,(floor(p)+f*f*(3.-2.*f)+.5)/256.,0.).r;
      }
      float fractal(vec2 p){
        mat2 m=mat2(1.61,1.27,-1.27,1.61);
        float a=.52, v=0.;
        for(int i=0;i<5;++i){ v+=a*n(p); p=m*p+19.4; a*=.5; }
        return v;
      }
      vec3 cylinder(vec3 eye,vec3 d,float r){
        float b=dot(eye.xy,d.xy),a=max(dot(d.xy,d.xy),.00001);
        float t=(sqrt(max(0.,b*b+a*(r*r-dot(eye.xy,eye.xy))))-b)/a;
        return (eye+max(0.,t)*d)/r;
      }
      vec3 rangeColor(vec3 bg,vec3 p,float farLayer){
        vec2 q=p.xy*(6.+3.*farLayer)+farLayer*24.;
        float h=.004+.067*farLayer+.224*fractal(q)+.007*n(q*123.);
        float cover=1.-smoothstep(h-.0015,h+.0015,p.z);
        if(cover<.001) return bg;
        vec2 uv=q*4.+p.z*vec2(11.,-22.);
        float fine=fractal(uv*3.);
        float cliff=smoothstep(.51,.72,fine+.38*(p.z-h)+.09*n(uv*33.));
        float light=fractal(uv+fine*.72);
        vec3 trees=mix(vec3(.239,.30,.265),vec3(.50,.39,.315),dry);
        vec3 rock=mix(trees,vec3(.69,.59,.49),cliff);
        rock*=.50+.80*light+.28*n(uv*17.);
        float haze=clamp(.24+.31*farLayer+(h-p.z)*1.48,.0,.84);
        return mix(bg,mix(rock,vec3(.76,.815,.90),haze),cover);
      }
      void main(){
        vec3 d=normalize(ray), eye=(cameraPosition-origin)*invSize;
        vec3 sun=normalize(vec3(-.36,-.55,1.64));
        float alignment=max(dot(d,sun),0.);
        vec3 col=mix(vec3(.944,.952,.97),vec3(.35,.585,.865),pow(max(d.z,0.),.52));
        col+=vec3(.36,.285,.19)*pow(alignment,9.)+.6*pow(alignment,500.);
        if(d.z>.025){
          vec2 p=d.xy*2.45/(d.z+.12);
          float cl=fractal(p);
          float density=smoothstep(.56,.74,cl)*smoothstep(.03,.22,d.z);
          vec3 cloud=mix(vec3(.81,.843,.897),vec3(1.,.995,.986),smoothstep(.59,.78,cl+.05*n(p*12.)));
          col=mix(col,cloud,density);
        }
        if(d.z<.52){
          vec3 distant=cylinder(eye,d,3.9);
          vec3 nearHill=cylinder(eye,d,2.22);
          vec3 local=cylinder(eye,d,1.15);
          col=rangeColor(col,distant,1.);
          col=rangeColor(col,nearHill,0.);
          vec2 uv=vec2(.5+atan(local.y,local.x+.000001)/6.2831853,.39+local.z*3.05577);
          vec4 tile=texture2D(skyline,uv);
          float fog=smoothstep(.16,.84,abs(eye.z))+.85*smoothstep(.56,1.13,length(eye.xy));
          vec3 distantTown=mix(tile.rgb,vec3(.81,.85,.91),.255);
          float body=tile.a*(1.-smoothstep(.96,1.,uv.y))*(1.-clamp(fog,0.,1.));
          col=mix(col,distantTown,body);
          float under=1.-smoothstep(-.16,.009,nearHill.z);
          if(under>.0){
            vec2 land=eye.xy+d.xy*(eye.z+.25)/max(.12,-d.z);
            float pattern=fractal(land*5.7);
            vec3 field=mix(vec3(.305,.355,.32),vec3(.631,.56,.43),pattern+dry*.28);
            field+=.064*n(land*286.);
            col=mix(col,mix(field,vec3(.655,.74,.81),.35),under);
          }
        }
        gl_FragColor=vec4(pow(clamp(col,0.,1.),vec3(2.2)),1.);
        #include <colorspace_fragment>
      }`
  });
  material.addEventListener('dispose',()=>{ grain.dispose(); town.dispose(); });
  const sky=new THREE.Mesh(new THREE.PlaneGeometry(2,2),material);
  sky.name='Distant landscape';
  sky.frustumCulled=false;
  sky.renderOrder=100000;
  sky.raycast=()=>{};
  scene.add(sky);
  return sky;
}

export class Replay3D {
  constructor(host, buffer, mapName = "") {
    this.host = host;
    const geometry = readMesh(buffer);
    try {
      this.renderer = new THREE.WebGLRenderer({antialias: true});
    } catch (error) {
      geometry.dispose();
      throw new Error('浏览器当前无法启用 WebGL 2。');
    }
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    this.renderer.localClippingEnabled = true;
    this.renderer.domElement.setAttribute('aria-label', 'CS2 碰撞地图与玩家录像重建');
    host.prepend(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xaed4fb);
    this.bounds = geometry.boundingBox;
    this.boundsCenter = this.bounds.getCenter(new THREE.Vector3());
    this.size = Math.max(300, this.bounds.getSize(new THREE.Vector3()).length());
    this.cutPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), this.bounds.max.z + 1);
    this.worldMesh = new THREE.Mesh(geometry,architecture(this.cutPlane,()=>this.paint(),this.bounds));
    this.scene.add(this.worldMesh);
    addHorizon(this.scene,this.bounds,this.size,mapName);
    this.surfacesReady=this.worldMesh.material.userData.ready;
    this.scene.fog = new THREE.FogExp2(0xb4d3ec,.76/this.size);
    const fill=new THREE.HemisphereLight(0xdceaff,0xc5ab94,1.74);
    fill.position.set(0,0,1);
    this.scene.add(fill);
    const light = this.sun = new THREE.DirectionalLight(0xffe5c2,5.48);
    light.target.position.copy(this.boundsCenter);
    light.position.set(-.36,-.55,1.64).normalize().multiplyScalar(this.size).add(this.boundsCenter);
    this.scene.add(light,light.target);
    // A single static shadow atlas for buildings. Players have independent
    // animated contact shadows, so scrubbing never rerenders the whole atlas.
    const span=this.size*.49;
    const extent=Math.min(this.renderer.capabilities.maxTextureSize, (navigator.deviceMemory || 8)>=8 ? 4096 : 2048);
    light.shadow.mapSize.set(extent,extent);
    Object.assign(light.shadow.camera,{
      left:-span,right:span,top:span,bottom:-span,near:this.size*.42,far:this.size*1.58,
    });
    light.shadow.camera.updateProjectionMatrix();
    light.shadow.bias=-.00013;
    light.shadow.normalBias=1.1;
    light.shadow.radius=1.6;
    light.shadow.intensity=.8;
    light.shadow.autoUpdate=false;
    light.shadow.needsUpdate=true;
    this.renderer.shadowMap.enabled=true;
    this.renderer.shadowMap.type=THREE.PCFShadowMap;
    this.worldMesh.castShadow=light.castShadow=true;
    this.worldMesh.receiveShadow=true;
    const rim = new THREE.DirectionalLight(0xc7e3ff,1.3);
    rim.position.set(1800,2150,1050);
    this.scene.add(rim);
    this.followRay=new THREE.Ray();
    this.camera = new THREE.PerspectiveCamera(60, 1, 2, this.size * 5);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.maxDistance = this.size * 2;
    this.controls.minDistance = 30;
    this.controls.addEventListener('change', () => this.paint());
    this.players = new THREE.Group();
    this.effects = new THREE.Group();
    this.rays = new THREE.Group();
    this.scene.add(this.players, this.effects, this.rays);
    this.eventMarker = new THREE.Mesh(new THREE.SphereGeometry(14, 12, 8),
      new THREE.MeshBasicMaterial({color: 0xff7997, transparent: true, opacity: 0.8}));
    this.scene.add(this.eventMarker);
    this.markers = new Map();
    this.kits = {T:fieldKit('T'),CT:fieldKit('CT')};
    this.fieldMaterial=fabricMaterial();
    this.shadowGeo=new THREE.PlaneGeometry(82,44);
    this.footRing=new THREE.RingGeometry(13.5,14.26,56);
    this.muzzleGeo=new THREE.OctahedronGeometry(1);
    this.muzzleMaterial=new THREE.MeshBasicMaterial({color:0xffdd92,transparent:true,
      blending:THREE.AdditiveBlending,depthWrite:false});
    this.flashRing = new THREE.RingGeometry(16, 20, 20);
    this.flashMaterial = new THREE.MeshBasicMaterial({color: 0xffffdf, side: THREE.DoubleSide});
    this.sideMaterials = Object.fromEntries(Object.entries(SIDE_COLORS).map(([side, color]) =>
      [side, new THREE.MeshBasicMaterial({color})]));

    // Optional spatial comparison overlay.
    this.mirrorEnabled = false;
    this.mirrorMode = 'duel-axis';
    this.mirrorCamera = false;
    this.currentPlane = computeMirrorPlane3D({
      mode: this.mirrorMode,
      boundsCenter: [this.boundsCenter.x, this.boundsCenter.y, this.bounds.min.z + 64],
    });
    this._initMirrorLayer();

    this.mode = 'orbit';
    this.cameraAvailable = true;
    this.reset();
    this.observer = new ResizeObserver(() => this.paint());
    this.observer.observe(host);
  }

  _initMirrorLayer() {
    this.mirrorGroup = new THREE.Group();
    this.mirrorGroup.visible = false;
    this.scene.add(this.mirrorGroup);

    this.mirrorPlaneGroup = new THREE.Group();
    const width = 820, height = 280;
    const planeMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(width, height),
      new THREE.MeshBasicMaterial({
        color: MIRROR_MINT, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false,
      })
    );
    planeMesh.position.y = height * 0.42;
    const border = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.PlaneGeometry(width, height)),
      new THREE.LineBasicMaterial({color: MIRROR_MINT, transparent: true, opacity: 0.78})
    );
    border.position.copy(planeMesh.position);
    const crossGeo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(-width * 0.5, height * 0.42, 0),
      new THREE.Vector3(width * 0.5, height * 0.42, 0),
      new THREE.Vector3(0, -height * 0.08, 0),
      new THREE.Vector3(0, height * 0.92, 0),
    ]);
    const cross = new THREE.LineSegments(
      crossGeo,
      new THREE.LineBasicMaterial({color: 0xc9fff0, transparent: true, opacity: 0.45})
    );
    this.mirrorPlaneGroup.add(planeMesh, border, cross);
    this.mirrorGroup.add(this.mirrorPlaneGroup);

    this.twinFrustumGeo = new THREE.ConeGeometry(26, 170, 4, 1, true);
    this.twinFrustumGeo.rotateZ(Math.PI / 2);
    this.twinFrustumGeo.rotateX(Math.PI / 4);
    this.twinFrustumGeo.translate(90, 0, 0);

    this.twinMaterials = Object.fromEntries(Object.entries(SIDE_COLORS).map(([side, color]) => [
      side,
      new THREE.MeshLambertMaterial({color, transparent:true, opacity:.36, depthWrite:false}),
    ]));
    this.twinFrustumMaterials = Object.fromEntries(Object.entries(SIDE_COLORS).map(([side, color]) => [
      side,
      new THREE.MeshBasicMaterial({
        color, transparent: true, opacity: 0.2, side: THREE.DoubleSide, depthWrite: false, wireframe: true,
      }),
    ]));
    this.twinMarkers = new Map();
    this.twinsContainer = new THREE.Group();

    this.realPathGeo = new THREE.BufferGeometry();
    this.twinPathGeo = new THREE.BufferGeometry();
    this.chordGeo = new THREE.BufferGeometry();
    this.realPathLine = new THREE.Line(this.realPathGeo, new THREE.LineBasicMaterial({color: MIRROR_MINT}));
    this.twinPathLine = new THREE.Line(this.twinPathGeo, new THREE.LineBasicMaterial({color: TWIN_AMBER}));
    this.symmetryChord = new THREE.Line(
      this.chordGeo,
      new THREE.LineBasicMaterial({color: 0xeafff9, transparent: true, opacity: 0.72})
    );

    this.mirrorGroup.add(this.twinsContainer, this.realPathLine, this.twinPathLine, this.symmetryChord);
  }

  twinMarker(id, side) {
    if (!this.twinMarkers.has(id)) {
      const group = new THREE.Group();
      const rig = makeFieldRig(this.kits[side], this.twinMaterials[side],
        this.markers.get(id).rig.skeleton);
      rig.mesh.scale.y=-1;
      const frustum = new THREE.Mesh(this.twinFrustumGeo, this.twinFrustumMaterials[side]);
      group.add(rig.mesh,frustum);
      this.twinsContainer.add(group);
      this.twinMarkers.set(id,{group,rig,frustum});
    }
    return this.twinMarkers.get(id);
  }

  setMirrorConfig({enabled, mode, mirrorCamera} = {}) {
    const wasMirrored = this.mirrorCamera;
    if (enabled !== undefined) {
      this.mirrorEnabled = Boolean(enabled);
      this.mirrorGroup.visible = this.mirrorEnabled;
      if (!this.mirrorEnabled) this.mirrorCamera = false;
    }
    if (mode !== undefined && mode !== this.mirrorMode) {
      this.mirrorMode = mode;
      this._reflectedFollow = null;
    }
    if (mirrorCamera !== undefined) this.mirrorCamera = Boolean(mirrorCamera) && this.mirrorEnabled;
    if (wasMirrored && !this.mirrorCamera && this.mode === 'orbit' && this._unmirroredCamPos) {
      this.camera.position.copy(this._unmirroredCamPos);
      this.camera.lookAt(this.controls.target);
    }
    this.controls.enabled = this.mode === 'orbit' && !this.mirrorCamera;
  }

  describeMirrorPlane() {
    return this.currentPlane.peekAsymmetryText;
  }

  reset() {
    const target = this.bounds.getCenter(new THREE.Vector3());
    this.controls.target.copy(target);
    this.camera.position.copy(target).add(new THREE.Vector3(0.196, -0.267, 0.399).multiplyScalar(this.size));
    this.controls.update();
    this._overviewPosition = this.camera.position.clone();
    this._unmirroredCamPos = this.camera.position.clone();
  }

  paint() {
    const {clientWidth: width, clientHeight: height} = this.host;
    if (!width || !height) return;
    const canvas = this.renderer.domElement;
    const ratio = this.renderer.getPixelRatio();
    if (canvas.width !== Math.floor(width * ratio) || canvas.height !== Math.floor(height * ratio)) {
      this.renderer.setSize(width, height, false);
      this.camera.aspect = width / height;
      this.camera.updateProjectionMatrix();
    }
    if (this.cameraAvailable) {
      // In wide overhead views keep the tactical name layer legible over roofs.
      // In player views walls still occlude all player graphics.
      const overview=this.mode==='orbit' && this.controls.target.distanceTo(this.camera.position)>900;
      const boxes=[];
      // Reduce the washout in the tactical overview without flattening
      // distant silhouettes in the first-person view.
      this.scene.fog.density=(overview ? .32 : .81)/this.size;
      this.camera.updateMatrixWorld();
      for (const item of this.markers.values()) {
        if (!item.group.visible || !item.label.visible) continue;
        const label=item.label;
        label.material.depthTest=!overview;
        label.renderOrder=overview?20:0;
        label.center.y=.5;
        if (!overview) continue;
        const projected=item.group.position.clone().add(label.position).project(this.camera);
        const w=label.scale.x*height*.87+4;
        const h=label.scale.y*height*.87+2;
        const x=projected.x*width/2;
        let y=projected.y*height/2;
        for (let n=0;n<boxes.length;n++) {
          if (!boxes.some(b=>Math.abs(b.x-x)<(b.w+w)/2 && Math.abs(b.y-y)<h)) break;
          y+=h;
          label.center.y-=1.09;
        }
        boxes.push({x,y,w});
      }
      this.renderer.render(this.scene, this.camera);
    }
    else this.renderer.clear();
  }

  _prepareFollowIndex() {
    const geometry = this.worldMesh.geometry;
    if (this._followIndex?.geometry === geometry) return this._followIndex;
    // Two spatial scales keep repeated clearance tests local. Assign each
    // triangle once, then expand the cell bounds over all three vertices.
    const indices = geometry.index.array, coords = geometry.attributes.position.array;
    const roots = new Map();
    const a = V(), b = V(), c = V();
    const key = (x,y,z) => x + 32768*y + 1073741824*z;
    for (let i=0; i<indices.length; i+=3) {
      a.fromArray(coords,3*indices[i]);
      b.fromArray(coords,3*indices[i+1]);
      c.fromArray(coords,3*indices[i+2]);
      const x=Math.floor((a.x+b.x+c.x)/96);
      const y=Math.floor((a.y+b.y+c.y)/96);
      const z=Math.floor((a.z+b.z+c.z)/96);
      const outer=key(x>>3,y>>3,z>>3);
      let root=roots.get(outer);
      if (!root) {
        root={bounds:new THREE.Box3(),cells:new Map()};
        roots.set(outer,root);
      }
      const inner=key(x,y,z);
      let leaf=root.cells.get(inner);
      if (!leaf) {
        leaf={bounds:new THREE.Box3(),faces:[]};
        root.cells.set(inner,leaf);
      }
      leaf.bounds.expandByPoint(a).expandByPoint(b).expandByPoint(c);
      leaf.faces.push(i);
    }
    for (const root of roots.values()) {
      root.cells=Array.from(root.cells.values());
      for (const leaf of root.cells) root.bounds.union(leaf.bounds);
    }
    this._followIndex={geometry,indices,coords,roots:Array.from(roots.values()),a,b,c,hit:V()};
    return this._followIndex;
  }

  _followClearance(origin,direction,limit) {
    const {indices,coords,roots,a,b,c,hit}=this._prepareFollowIndex();
    const ray=this.followRay;
    ray.set(origin,direction);
    let distance=limit;
    for (const root of roots) {
      if (root.bounds.distanceToPoint(origin)>distance || !ray.intersectsBox(root.bounds)) continue;
      for (const {bounds,faces} of root.cells) {
        if (bounds.distanceToPoint(origin)>distance || !ray.intersectsBox(bounds)) continue;
        for (const i of faces) {
          a.fromArray(coords,3*indices[i]);
          b.fromArray(coords,3*indices[i+1]);
          c.fromArray(coords,3*indices[i+2]);
          if (ray.intersectTriangle(a,b,c,false,hit)) distance=Math.min(distance,hit.distanceTo(origin));
        }
      }
    }
    return distance;
  }

  shoulderCamera(target,turn,{player,tick,frames,mirror=false,preferred=null}={}) {
    const key=mirror?'_reflectedFollow':'_follow';
    const previous=this[key];
    const dt=previous ? Math.abs(tick-previous.tick) : Infinity;
    // Tick time works in both directions and does not advance on resize,
    // annotation changes or repeated paints of the same paused sample.
    const continuous=previous && previous.player===player && previous.frames===frames && previous.lensRange===(this.lensRange||87) &&
      dt<=16 && previous.target.distanceTo(target)<=Math.max(10,dt*9);
    const prior=continuous ? previous : null;
    const desired=preferred || V(-81,-28,mix(12,40,clamp(((this.lensRange||87)-87)/160,0,1))).applyAxisAngle(UP,turn);
    const yaw=Math.atan2(desired.y,desired.x);
    const pitch=Math.atan2(desired.z,Math.hypot(desired.x,desired.y));
    const distance=this.lensRange || 87;
    const maxRange=preferred ? Math.min(distance,desired.length()) : distance;
    const angle=a=>Math.atan2(Math.sin(a),Math.cos(a));
    const speed=prior ? 1-Math.exp(-dt/8) : 1;
    const step=prior ? radians(3.4)*dt : Math.PI;
    const approach=(from,to)=>from+clamp(angle(to-from)*speed,-step,step);
    const side=V(),probe=V();
    // Include the edges of the near plane. A single centre ray can skim
    // a door frame and leave the lens partially inside a wall.
    const radius=clamp((this.camera?.aspect || 1.7)*1.4,2.4,4.5);
    const probeArm=(az,el,edges=true)=>{
      const direction=V(Math.cos(az)*Math.cos(el),Math.sin(az)*Math.cos(el),Math.sin(el));
      let room=this._followClearance(target,direction,maxRange+5);
      if (edges) {
        side.set(-Math.sin(az),Math.cos(az),0);
        for (const sign of [-1,1]) {
          probe.copy(target).addScaledVector(side,sign*radius);
          room=Math.min(room,this._followClearance(probe,direction,room));
        }
        probe.copy(target).addScaledVector(UP,radius);
        room=Math.min(room,this._followClearance(probe,direction,room));
      }
      return {az,el,direction,range:Math.max(.05,room-5)};
    };
    let chosen;
    if (prior) {
      const nextAz=approach(prior.az,yaw), nextEl=approach(prior.el,pitch);
      chosen=probeArm(nextAz,nextEl);
      // Stay on the current shoulder while it is clear. If sliding back to
      // centre would cut through a pillar, hold the angle instead.
      if (dt>0 && (chosen.range<Math.min(68,prior.range+6) || chosen.range<prior.range-10)) {
        const hold=probeArm(prior.az,prior.el);
        if (hold.range>chosen.range+2) {
          // Retract along the safe direction before finishing the turn.
          // This also prevents locking indefinitely on the old shoulder.
          const desiredRange=chosen.range;
          chosen=hold;
          chosen.range=Math.min(hold.range,Math.max(55,desiredRange,prior.range-dt*6));
        }
      }
      if ((chosen.range<57 || chosen.range<prior.range-18) && dt>0) {
        const span=Math.min(step,radians(20));
        const candidates=[[span,0],[-span,0],[0,span],[span,span],[-span,span],[0,-span]];
        let bestScore=chosen.range;
        for (const [da,de] of candidates) {
          const az=prior.az+da, el=clamp(prior.el+de,.09,1.24);
          const trial=probeArm(az,el,false);
          const score=trial.range-3-3*Math.abs(angle(az-yaw))-5*Math.abs(el-pitch);
          if (score<=bestScore) continue;
          const full=probeArm(az,el);
          if (full.range>chosen.range+2) {
            chosen=full;
            bestScore=score-(trial.range-full.range);
          }
        }
      }
    }
    // Only select an entirely new shoulder on a cut, or if a wall would
    // otherwise put the camera inside the character. Score all viable angles.
    if (!prior || (dt>0 && chosen.range<34)) {
      let best=-Infinity;
      for (const [offset,el] of [[0,pitch],[-.63,.36],[.76,.39],[-1.46,.42],[1.38,.44],
                                  [0,.86],[-.8,.94],[.8,.94],[-2.06,.49],[2.06,.49],[0,1.22]]) {
        // Recover in small arcs instead of jumping to a distant shoulder.
        const limit=radians(12)*dt;
        const test=prior
          ? probeArm(prior.az+clamp(angle(yaw+offset-prior.az),-limit,limit),
                     prior.el+clamp(el-prior.el,-limit,limit))
          : probeArm(yaw+offset,el);
        // A longer lens may retract in cramped corridors. Extra distance
        // must not make the front of a player outrank a clear rear view.
        const reach=Math.max(0,maxRange-87);
        const cost=Math.abs(offset)*(12+reach)+Math.abs(el-pitch)*(30+1.3*reach)+
          (prior ? Math.abs(angle(test.az-prior.az))*16 : 0);
        const score=Math.min(test.range,maxRange-3)-cost-(test.range<76 ? 24 : 0);
        if (score>best) {
          best=score;
          chosen=test;
        }
        if (score>maxRange-7) break;
      }
    }
    // Retract immediately for collision safety, extend gradually when the
    // obstacle clears. Never interpolate camera positions through a corner.
    if (prior && dt>0 && dt<=4 && chosen.range>52) {
      // Anticipate door edges using only the measured camera motion. No
      // future player samples are read, including during reverse playback.
      const advance=target.clone().sub(prior.target).multiplyScalar(1/dt);
      const spin=angle(chosen.az-prior.az)/dt;
      const rise=(chosen.el-prior.el)/dt;
      if (advance.lengthSq()>.01 || Math.abs(spin)+Math.abs(rise)>.001) {
        let limit=chosen.range;
        for (const lead of [2,5,9]) {
          const az=chosen.az+spin*lead, el=chosen.el+rise*lead;
          const dir=V(Math.cos(az)*Math.cos(el),Math.sin(az)*Math.cos(el),Math.sin(el));
          probe.copy(target).addScaledVector(advance,lead);
          const room=this._followClearance(probe,dir,chosen.range+5);
          limit=Math.min(limit,room-5+lead*4);
        }
        chosen.range=Math.min(chosen.range,Math.max(49,prior.range-dt*6,limit));
      }
    }
    if (prior && chosen.range>prior.range) {
      chosen.range=Math.min(chosen.range,prior.range+dt*3.5);
    }
    this[key]={player,tick,frames,lensRange:distance,target:target.clone(),az:chosen.az,el:chosen.el,range:chosen.range,turn};
    return target.clone().addScaledVector(chosen.direction,chosen.range);
  }

  marker(id, side, name) {
    if (!this.markers.has(id)) {
      const group = new THREE.Group();
      const rig = makeFieldRig(this.kits[side], this.fieldMaterial);
      rig.mesh.receiveShadow=true;
      const flash = new THREE.Mesh(this.flashRing, this.flashMaterial);
      const label = playerLabel(name,side);
      const shade = new THREE.Mesh(this.shadowGeo,contactMaterial());
      const foot = new THREE.Mesh(this.footRing,this.sideMaterials[side]);
      const muzzle = new THREE.Mesh(this.muzzleGeo,this.muzzleMaterial);
      shade.position.z=.37;
      foot.position.z=.61;
      flash.position.z=1;
      group.add(shade,foot,rig.mesh,muzzle,flash,label);
      this.players.add(group);
      this.markers.set(id,{group,rig,flash,label,shade,foot,muzzle,side});
    }
    const item=this.markers.get(id);
    if (item.side!==side) {
      item.rig.mesh.geometry=this.kits[side];
      item.foot.material=this.sideMaterials[side];
      item.group.remove(item.label);
      item.label.material.map.dispose();
      item.label.material.dispose();
      item.label=playerLabel(name,side);
      item.group.add(item.label);
      item.side=side;
    }
    return item;
  }

  _pose(row, name, motion, fallen, flashed, focus) {
    const [id,side,,x,y,z] = row;
    const item=this.marker(id,side,name);
    const {gear,trigger,yaw,aim,fall,recoil,eye}=poseFieldRig(item.rig,row,motion);
    item.group.position.set(x,y,z);
    item.group.visible=this.mode!=='pov' || !focus || this.mirrorCamera;
    item.flash.visible=!fallen && flashed;
    item.foot.visible=!fallen && this.mode==='orbit';
    item.foot.scale.setScalar(focus?1.18:1);
    item.label.visible=!fallen && this.mode!=='pov' && !(focus && this.mode==='follow');
    item.label.position.z=eye+18;
    item.shade.rotation.z=yaw;
    const contact=item.shade.material.uniforms;
    contact.left.value.copy(item.rig.joints.bootL.position);
    contact.right.value.copy(item.rig.joints.bootR.position);
    contact.fall.value=fall;
    item.muzzle.visible=Boolean(!fallen && motion.flash && (gear==='rifle'||gear==='sidearm'));
    if (item.muzzle.visible) {
      const offset=V(gear==='rifle'?26.8:9.2,0,1.73).applyAxisAngle(V(0,1,0),aim);
      item.muzzle.position.copy(offset.add(trigger).applyAxisAngle(UP,yaw));
      item.muzzle.rotation.set(0,aim,yaw,'ZYX');
      item.muzzle.scale.set(4*recoil,1.9*recoil,1.9*recoil);
    }
  }

  drawEffects(effects) {
    const key = effects.map(effect => effect.id).join(',');
    if (key === this.effectsKey) return;
    this.effectsKey = key;
    disposeObjects(this.effects);
    for (const effect of effects) {
      if (effect.action === 'blind' || !effect.position?.every(Number.isFinite)) continue;
      const activeZone = effect.radius && effect.end_tick != null;
      const smoke = effect.type === 'smokegrenade';
      const geometry = activeZone ? (smoke ? new THREE.SphereGeometry(effect.radius, 16, 12)
        : new THREE.CircleGeometry(effect.radius, 24)) : new THREE.SphereGeometry(12, 8, 6);
      const color = smoke ? 0xb7cad8 : effect.type === 'fire' ? 0xff9a51 : 0xffe36c;
      const marker = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        color, transparent: true, opacity: activeZone ? 0.28 : 0.9, depthWrite: false, side: THREE.DoubleSide
      }));
      marker.position.fromArray(effect.position);
      marker.position.z += activeZone && smoke ? effect.center_height : 3;
      this.effects.add(marker);
    }
  }

  drawRays(lines) {
    const key = lines.map(line => [line.kind, line.source_id, line.target_id, line.state,
      ...line.source, ...line.target].join(':')).join(',');
    if (key === this.raysKey) return;
    this.raysKey = key;
    disposeObjects(this.rays);
    for (const line of lines) {
      if (!RAY_COLORS[line.state]) continue;
      const points = [line.source, line.target].map(([x, y, z]) => new THREE.Vector3(x, y, z + 46));
      this.rays.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineBasicMaterial({color: RAY_COLORS[line.state]})));
    }
  }

  _updateMirrorScene({player, states, roundFrames, tick, activeEvent, lookTarget}) {
    for (const item of this.twinMarkers.values()) item.group.visible = false;
    if (!this.mirrorEnabled) return;

    const focusId = player || activeEvent?.actor_id || activeEvent?.victim_id || states[0]?.[0] || '';
    const focusRow = states.find(r => r[0] === focusId);
    const focusPose = focusRow ? {
      id: focusRow[0],
      side: focusRow[1],
      x: focusRow[3],
      y: focusRow[4],
      z: focusRow[5],
      yawDeg: Number.isFinite(focusRow[6]) ? focusRow[6] : null,
      duck: Number.isFinite(focusRow[10]) ? focusRow[10] : 0,
    } : null;

    let opponentPose = null;
    if (focusPose && activeEvent && (activeEvent.kind === 'kills' || activeEvent.kind === 'damage') &&
        [activeEvent.actor_id, activeEvent.victim_id].includes(focusPose.id) && activeEvent.enemy !== false) {
      const oppId = focusPose?.id === activeEvent.actor_id ? activeEvent.victim_id : activeEvent.actor_id;
      const oppRow = states.find(r => r[0] === oppId && r[1] !== focusPose.side);
      if (oppRow) {
        opponentPose = {x: oppRow[3], y: oppRow[4], z: oppRow[5]};
      } else if (focusPose?.id === activeEvent.actor_id && activeEvent.victim_position?.every(Number.isFinite)) {
        opponentPose = {
          x: activeEvent.victim_position[0],
          y: activeEvent.victim_position[1],
          z: activeEvent.victim_position[2],
        };
      }
    }
    if (!opponentPose && focusPose) {
      let bestDist = Infinity;
      for (const [id, side, , x, y, z] of states) {
        if (id === focusPose.id || side === focusPose.side) continue;
        const d = Math.hypot(x - focusPose.x, y - focusPose.y);
        if (d < bestDist) {
          bestDist = d;
          opponentPose = {x, y, z};
        }
      }
    }

    const plane = computeMirrorPlane3D({
      mode: this.mirrorMode,
      focusedPose: focusPose,
      opponentPose,
      boundsCenter: [this.boundsCenter.x, this.boundsCenter.y, this.bounds.min.z + 64],
    });
    this.currentPlane = plane;

    // Position 3D mirror plane
    this.mirrorPlaneGroup.position.set(plane.point[0], plane.point[1], plane.point[2]);
    const basis = new THREE.Matrix4().makeBasis(
      new THREE.Vector3(plane.tangent[0], plane.tangent[1], 0),
      new THREE.Vector3(0, 0, 1),
      new THREE.Vector3(plane.normal[0], plane.normal[1], plane.normal[2])
    );
    this.mirrorPlaneGroup.quaternion.setFromRotationMatrix(basis);

    // Reflect the same evaluated skeleton, including handedness, not a second
    // independent reconstruction. Never feed a fallen pose into tactical data.
    for (const [id,side,,x,y,z,yaw,pitch,,,duck] of [...states, ...this.fallenRows]) {
      const twin=this.twinMarker(id,side);
      const [mx,my,mz]=reflectPoint3D(plane,[x,y,z]);
      twin.group.position.set(mx,my,mz);
      twin.group.visible=!(this.mode==='pov' && id===player && this.mirrorCamera);
      twin.rig.mesh.geometry=this.kits[side];
      twin.rig.mesh.material=this.twinMaterials[side];
      twin.frustum.material=this.twinFrustumMaterials[side];
      const angle=reflectYawRad(plane,Number.isFinite(yaw)?radians(yaw):0);
      twin.rig.mesh.rotation.z=angle;
      twin.frustum.visible=Number.isFinite(yaw) && Number.isFinite(pitch)
        && !this.fallenRows.some(row => row[0]===id);
      if (twin.frustum.visible) {
        twin.frustum.rotation.set(0,radians(pitch),angle,'ZYX');
        twin.frustum.position.z=eyeHeight(duck);
      }
    }

    // Symmetry chord & round trajectory ribbons
    if (focusPose) {
      const ez = focusPose.z + eyeHeight(focusPose.duck);
      const [mx, my, mz] = reflectPoint3D(plane, [focusPose.x, focusPose.y, ez]);
      updateMirrorLine(this.chordGeo, [
        new THREE.Vector3(focusPose.x, focusPose.y, ez),
        new THREE.Vector3(mx, my, mz),
      ]);
      this.symmetryChord.visible = true;
    } else {
      this.symmetryChord.visible = false;
    }

    const realPts = [];
    const twinPts = [];
    if (roundFrames?.length && focusPose && Number.isFinite(tick)) {
      for (const [fTick, rows] of roundFrames) {
        if (fTick < tick - 256 || fTick > tick + 64) continue;
        const row = rows.find(r => r[0] === focusPose.id && r[2] && [r[3], r[4], r[5]].every(Number.isFinite));
        if (!row) continue;
        const pz = row[5] + 36;
        realPts.push(new THREE.Vector3(row[3], row[4], pz));
        const [mx, my, mz] = reflectPoint3D(plane, [row[3], row[4], pz]);
        twinPts.push(new THREE.Vector3(mx, my, mz));
      }
    }
    this.realPathLine.visible = realPts.length >= 2;
    this.twinPathLine.visible = twinPts.length >= 2;
    if (realPts.length >= 2) {
      updateMirrorLine(this.realPathGeo, realPts);
      updateMirrorLine(this.twinPathGeo, twinPts);
    }

    if (this.mirrorCamera && this.cameraAvailable && lookTarget) {
      const basePos = this._unmirroredCamPos ?? this.camera.position.clone();
      const [cx, cy, cz] = reflectPoint3D(plane, [basePos.x, basePos.y, basePos.z]);
      const [tx, ty, tz] = reflectPoint3D(plane, [lookTarget.x, lookTarget.y, lookTarget.z]);
      if (this.mode==='follow' && this._follow) {
        const pivot=V(tx,ty,tz);
        const preferred=V(cx,cy,cz).sub(pivot);
        this.camera.position.copy(this.shoulderCamera(pivot,0,{
          player,tick,frames:roundFrames,mirror:true,preferred,
        }));
      } else {
        this.camera.position.set(cx, cy, cz);
      }
      this.camera.lookAt(tx, ty, tz);
    }
  }

  frame({mode, player, states, names, effects, lines, cut, eventPosition,
         roundFrames = null, tick = 0, activeEvent = null, roundMoments = []}) {
    states=states.filter(row=>row[2] && this.kits[row[1]] && [row[3],row[4],row[5]].every(Number.isFinite));
    const focused = states.find(row => row[0] === player);
    const changed = this.mode !== mode;
    if (changed && this.mode==='orbit') {
      const original=this.mirrorCamera && this._unmirroredCamPos ? this._unmirroredCamPos : this.camera.position;
      this._savedOrbit={position:original.clone(), target:this.controls.target.clone()};
    }
    this.mode = mode;
    this.followNotice='';
    if (changed || mode!=='follow' || this._follow?.player!==player ||
        this._follow?.frames!==roundFrames) {
      this._follow=null;
      this._reflectedFollow=null;
    }
    if (!this.mirrorCamera) this._reflectedFollow=null;
    this.cameraAvailable = mode === 'orbit' || mode === 'follow' || Boolean(focused);
    this.controls.enabled = mode === 'orbit' && !this.mirrorCamera;
    this.cutPlane.constant = mode === 'pov' ? this.bounds.max.z + 1 : cut;
    for (const item of this.markers.values()) item.group.visible = false;
    const flashed = new Set(effects.filter(effect => effect.action === 'blind').map(effect => effect.victim_id));
    if (this._motionFrames!==roundFrames || this._motionEvents!==roundMoments) {
      this._motionFrames=roundFrames;
      this._motionEvents=roundMoments;
      this.tracks=motionTracks(roundFrames,roundMoments);
    }
    const live=new Set();
    this.fallenRows=[];
    for (const row of states) {
      const id=row[0];
      live.add(id);
      this._pose(row,names[id] || id,motionAt(this.tracks.get(id),tick),false,flashed.has(id),id===player);
    }
    for (const [id,track] of this.tracks) {
      if (live.has(id)) continue;
      const death=fallenAt(track,tick);
      if (!death) continue;
      this.fallenRows.push(death.row);
      this._pose(death.row,names[id] || id,death,true,false,id===player);
    }
    this.drawEffects(effects);
    this.drawRays(lines);
    this.eventMarker.visible = Boolean(eventPosition?.every(Number.isFinite));
    if (this.eventMarker.visible) {
      this.eventMarker.position.fromArray(eventPosition);
      this.eventMarker.position.z += 16;
    }
    let lookTarget = this.controls.target.clone();
    let targetRow=focused;
    let collapse=0;
    if (mode==='follow' && !focused) {
      const track=this.tracks.get(player);
      const death=track && fallenAt(track,tick);
      const last=track && track.samples[lastAt(track.samples,tick)];
      if (death) {
        targetRow=death.row;
        collapse=death.fall;
        this.followNotice='选手已阵亡，镜头停留在阵亡位置。';
      } else if (last && tick-last.tick<=24) {
        targetRow=last.row;
        this.followNotice='当前缺少位置采样，暂时保留上一处位置。';
      } else {
        this.followNotice=player?'当前缺少选手位置，暂时显示全景。':'请选择要跟随的选手，当前显示全景。';
        if (changed || this._follow || !this._overviewPosition) this.reset();
        this._follow=null;
        this._reflectedFollow=null;
        this.camera.position.copy(this._overviewPosition);
        lookTarget.copy(this.controls.target);
        this.camera.lookAt(lookTarget);
        this._unmirroredCamPos=this.camera.position.clone();
      }
    }
    if (mode === 'orbit') {
      if (changed && this._savedOrbit) {
        this.camera.position.copy(this._savedOrbit.position);
        this.controls.target.copy(this._savedOrbit.target);
        this.camera.lookAt(this.controls.target);
        this._unmirroredCamPos=this.camera.position.clone();
      } else if (changed) this.reset();
      if (!this.mirrorCamera) this._unmirroredCamPos = this.camera.position.clone();
      else if (this._unmirroredCamPos) this.camera.position.copy(this._unmirroredCamPos);
      lookTarget = this.controls.target.clone();
    } else if (targetRow) {
      const [, , , x, y, z, yaw, pitch, , , duck] = targetRow;
      const eye = eyeHeight(duck);
      if (mode === 'pov' && (!Number.isFinite(yaw) || !Number.isFinite(pitch))) {
        this.cameraAvailable = false;
      } else if (mode === 'pov') {
        const heading = THREE.MathUtils.degToRad(yaw);
        const tilt = THREE.MathUtils.degToRad(pitch);
        this.camera.position.set(x, y, z + eye);
        lookTarget = new THREE.Vector3(
          x + Math.cos(heading) * Math.cos(tilt) * 100,
          y + Math.sin(heading) * Math.cos(tilt) * 100,
          z + eye - Math.sin(tilt) * 100
        );
        this.camera.lookAt(lookTarget);
        this._unmirroredCamPos = this.camera.position.clone();
      } else {
        // Shoulder camera remains outside the collision surface. Only the
        // camera retracts near a wall, never the sampled player position.
        const turn=Number.isFinite(yaw)?radians(yaw):(this._follow?.turn ?? 0);
        lookTarget=V(x,y,z+mix(eye-7,16,collapse));
        const last=this._follow;
        const dt=last ? Math.abs(tick-last.tick) : Infinity;
        if (dt>0 && dt<=8 && last.target.distanceTo(lookTarget)<64) {
          // Smooth only vertical aim transitions. The collision ray starts
          // at the player's measured horizontal position.
          const dz=lookTarget.z-last.target.z;
          lookTarget.z-=clamp(dz*Math.exp(-dt/3),-4,4);
        } else if (last && dt===0 && last.target.distanceTo(lookTarget)<5) {
          lookTarget.copy(last.target);
        }
        this.camera.position.copy(this.shoulderCamera(lookTarget,turn,{player,tick,frames:roundFrames}));
        this.camera.lookAt(lookTarget);
        this._unmirroredCamPos = this.camera.position.clone();
      }
    }
    this._updateMirrorScene({player, states, roundFrames, tick, activeEvent, lookTarget});
    const arm=this.mirrorCamera?this._reflectedFollow:this._follow;
    const fov=mode==='follow' && arm ? clamp(36+Math.max(0,87-arm.range)*.76+Math.max(0,arm.range-87)*.14,36,88) : 60;
    if (this.camera.fov!==fov) {
      this.camera.fov=fov;
      this.camera.updateProjectionMatrix();
    }
    if (mode==='follow' && arm && !this.mirrorCamera && targetRow) {
      // Pan about the tested camera position. Moving the lens itself would
      // bypass the wall check. Keep space to the right for the line of sight.
      const aspect=Math.min(this.camera.aspect,2.2);
      const shoulder=Math.sin(arm.az-arm.turn-Math.PI);
      const offset=arm.range*Math.tan(radians(fov)/2)*aspect*clamp(shoulder*1.27,-.42,.42)
        *clamp(87/arm.range,.26,1);
      const bias=clamp((arm.range-25)/45,0,1) * (targetRow[2] ? 1 : 0);
      const side=V(Math.sin(arm.az+Math.PI),-Math.cos(arm.az+Math.PI),0);
      this.camera.lookAt(lookTarget.clone().addScaledVector(side,bias*offset));
    }
    if (mode==='follow' && arm?.range<25) {
      // A tight enclosure may have no third-person camera volume. Hide the
      // local body only while the lens would otherwise sit inside its mesh.
      const subject=(this.mirrorCamera?this.twinMarkers:this.markers).get(player);
      if (subject) subject.group.visible=false;
    }
    this.paint();
    return this.cameraAvailable;
  }

  dispose() {
    this.observer.disconnect();
    this.controls.dispose();
    this.sun.shadow.dispose();
    disposeObjects(this.scene);
    for (const {rig} of this.markers.values()) rig.skeleton.dispose();
    for (const kit of Object.values(this.kits)) kit.dispose();
    this.fieldMaterial.dispose();
    this.shadowGeo.dispose();
    this.footRing.dispose();
    this.muzzleGeo.dispose();
    this.muzzleMaterial.dispose();
    this.flashRing.dispose();
    this.twinFrustumGeo.dispose();
    this.flashMaterial.dispose();
    for (const material of Object.values(this.sideMaterials)) material.dispose();
    for (const material of Object.values(this.twinMaterials)) material.dispose();
    for (const material of Object.values(this.twinFrustumMaterials)) material.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
