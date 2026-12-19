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
  const cloth = blue ? 0x425d76 : 0xa87d52;
  const panel = blue ? 0x263d52 : 0x70523f;
  const web = blue ? 0x53696f : 0x766549;
  const piping = blue ? 0x99b1bd : 0xc0a078;
  const stripe = SIDE_COLORS[side] || SIDE_COLORS.T;
  const rubber = 0x171c22, steel = 0x454e53, black = 0x202a31, suede = 0x443d36;
  const pos = [], normals = [], colors = [], joints = [], weights = [], indices = [];
  let joint = 0;
  const part = name => { joint = BONES.indexOf(name); };
  function add(geometry, color, x, y, z, rx = 0, ry = 0, rz = 0) {
    geometry.rotateX(rx).rotateY(ry).rotateZ(rz).translate(x, y, z);
    const base = pos.length / 3;
    const tint = new THREE.Color(color);
    const {position, normal} = geometry.attributes;
    for (let i = 0; i < position.count; i++) {
      pos.push(position.getX(i), position.getY(i), position.getZ(i));
      normals.push(normal.getX(i), normal.getY(i), normal.getZ(i));
      const shade=.94+.06*normal.getZ(i);
      colors.push(tint.r*shade, tint.g*shade, tint.b*shade);
      joints.push(joint, 0, 0, 0);
      weights.push(1, 0, 0, 0);
    }
    for (const i of geometry.index.array) indices.push(base + i);
    geometry.dispose();
  }
  const box = (c,x,y,z,w,d,h,...rot) => {
    // Narrow bevels catch the rim light on pack seams, boots and gun furniture.
    if (Math.min(w,d,h)<1.17) return add(new THREE.BoxGeometry(w,d,h),c,x,y,z,...rot);
    const g=new THREE.BoxGeometry(w,d,h,3,3,3);
    const {position,normal}=g.attributes;
    const radius=Math.min(.31,Math.min(w,d,h)*.17);
    const half=V(w,d,h).multiplyScalar(.5);
    const center=half.clone().subScalar(radius);
    const lo=center.clone().negate();
    const pos=V(),dir=V();
    for(let i=0;i<position.count;i++) {
      pos.fromBufferAttribute(position,i);
      for (const k of ['x','y','z']) {
        if (Math.abs(pos[k])<half[k]*.8) pos[k]=Math.sign(pos[k])*center[k];
      }
      dir.copy(pos).clamp(lo,center);
      dir.subVectors(pos,dir).normalize();
      pos.clamp(lo,center).addScaledVector(dir,radius);
      position.setXYZ(i,pos.x,pos.y,pos.z);
      normal.setXYZ(i,dir.x,dir.y,dir.z);
    }
    add(g,c,x,y,z,...rot);
  };
  const pad = (c,x,y,z,w,d,h,...rot) => add(
    new THREE.SphereGeometry(1,12,8).scale(w,d,h), c,x,y,z,...rot);
  const band = (c,x,y,z,r1,r2,h,scale=1,...rot) => add(
    new THREE.CylinderGeometry(r1,r2,h,12).rotateX(Math.PI/2).scale(scale,1,1), c,x,y,z,...rot);
  const tube = (c,x,y,z,length,r) => band(c,x,y,z,r,r,length,1,0,Math.PI/2);

  // Cloth under a contoured plate carrier. Origin = hip joint.
  part('vest');
  band(cloth,0,0,12,8.4,6.5,21,.62);
  pad(cloth,0,0,20,5.4,9.7,4.4);
  band(panel,0,0,13,9.3,8.0,16,.69);
  band(black,0,0,23.7,3.6,4.6,6.85,.94);
  box(panel,5.3,0,14,2.5,11.2,13);
  box(black,-6.1,0,13,4,11.5,15);
  box(web,-8.1,0,13,1.9,10.8,13.5);
  box(panel,-9,0,15.7,.9,9.5,6.1);
  box(stripe,-9.55,0,16.4,.22,6.1,1.45);
  for(let n=-1;n<=1;n++) box(black,-9.69,n*1.15,16.4,.12,.41,1.13,.39);
  for(const sign of [-1,1]) {
    box(rubber,-9.5,sign*4.15,12.9,.63,1.33,12.2);
    box(steel,-9.89,sign*4.15,12.1,.31,1.66,2.04);
    box(black,-10.07,sign*4.15,12.1,.18,1.18,1.03);
  }
  box(black,-9.5,0,13.4,.25,5.5,1.55);
  for (let j=0; j<4; j++) box(web,-9.27,0,7.4+j*1.4,.55,9.8,.58);
  for (const s of [-1,1]) {
    box(web,5.3,s*5.1,18.7,1.9,2.4,9, s*.11);
    box(steel,6.6,s*5.2,19.1,1,2.7,1.2);
    box(web,-4.1,s*4.9,20,3,2.3,7,s*.09,-.34);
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
  if (!blue) {
    band(0x725140,0,0,23,4.8,6.2,3.7,.94);
    band(0x907058,1,0,22.7,5,5.7,1.4,.94,0,.25);
  }

  part('belt');
  pad(panel,0,0,1,5,7.5,5);
  band(rubber,0,0,4,7.65,7.7,2.7,.72);
  box(steel,5.5,0,4,1,3.1,2.2);
  box(web,-5.7,0,3.3,3.1,6,4.9);
  for (const s of [-1,1]) {
    box(black,-2,s*7.4,2.8,3.4,2.5,4.7);
    box(web,-2,s*7.4,4.6,3.7,2.7,1.45);
  }
  // Eye-centred head pivot. Dark mask and wraparound visor preserve anonymity.
  part('head');
  pad(rubber,0,0,-.65,4.25,4.05,5.45);
  pad(black,1.7,0,-2.6,3.2,3.62,3.6);
  pad(0x141b20,2.6,0,.26,2.47,4.55,2.37);
  for (const s of [-1,1]) {
    pad(blue ? 0x397487 : 0x9b673d,4.19,s*1.84,.18,.91,2.07,1.19,0,.10,-s*.38);
    box(0xb2dadd,5.08,s*1.73,.81,.13,1.75,.18,0,.1,-s*.35);
    pad(steel,-.3,s*4.1,-.55,2.15,.91,2.95);
    pad(rubber,-.35,s*4.66,-.6,1.73,.78,2.32);
    box(web,-.7,s*4.54,1.82,1.42,.61,3.31);
  }
  for (let k=0;k<3;k++) box(steel,4.88,.1,-2.35-k*.61,.26,2.6,.25);
  if (blue) {
    pad(0x314657,-.45,0,2.37,5.23,5.04,4.3);
    band(black,-.48,0,1.9,5.03,5.08,.82,1.055);
    box(steel,4.74,0,3.6,1.37,2.1,2.45,0,-.25);
    box(black,5.39,0,3.7,.38,1.57,1.32);
    box(stripe,-5.58,0,3.2,.4,3.23,.84);
  } else {
    pad(0x4b3e30,-.48,0,2.76,4.95,4.66,3.59);
    band(0x5f5140,0,0,2,4.74,4.74,1.45,1.07);
    pad(0x60523d,4.03,0,2.04,3.93,4.38,.5,0,.11);
    box(stripe,-5.55,0,2.55,.35,2.61,.83);
    band(0x423527,-.26,0,2.24,4.96,4.89,1.33,1.06);
  }

  for (const sideName of ['L','R']) {
    const s=sideName==='L'?1:-1;
    // Segment axes run from the proximal pivot to the next joint along +Z.
    part('thigh'+sideName);
    band(cloth,0,0,8,3.7,4.54,16,1.06);
    band(cloth,0,0,10.6,4.09,4.14,1.21,1.1,.12,.06);
    band(cloth,0,0,14.27,3.91,3.94,1.63,1.11,-.15,-.12);
    pad(cloth,0,0,1,4.45,4.45,4.25);
    box(panel,.05,s*3.85,7,5.3,2.3,7.5);
    box(web,.05,s*4.12,4.85,5.6,2.65,2.3);
    band(black,0,0,12.8,3.97,4.08,1.5,1.09);
    part('knee'+sideName);
    pad(rubber,2.4,0,0,2.25,3.59,4.11);
    pad(web,3.53,0,.25,1.49,3.18,3.57);
    box(panel,4.8,0,.13,.76,3.44,1.08);
    part('shin'+sideName);
    pad(panel,0,0,0,3.9,3.6,3.9);
    band(cloth,0,0,7,2.83,3.61,14,1.04);
    band(black,0,0,3,3.7,3.8,1.15);
    band(suede,0,0,12.1,3.12,3.35,6,1.04);
    band(rubber,0,0,9.7,3.38,3.43,1.35,1.06);
    part('boot'+sideName);
    box(rubber,1.78,0,-3.22,10.37,5.64,1.56);
    pad(suede,1.87,0,-1.7,5.29,2.94,1.94);
    pad(rubber,4.83,0,-1.85,2.4,2.82,1.62);
    pad(suede,0,0,.14,3.15,2.93,3.62);
    for(let i=0;i<3;i++) box(black,2.37+i*.49,0,1.62-i*.72,.75,3.84,.52);
    part('sleeve'+sideName);
    pad(cloth,0,0,1.1,4.02,4.13,4.36);
    band(cloth,0,0,6.3,3,3.99,10.42);
    band(stripe,0,0,5.9,3.83,3.9,2.31);
    band(panel,0,0,7.46,3.6,3.7,.73);
    part('arm'+sideName);
    pad(black,0,0,.8,3.09,3.14,3.32);
    band(cloth,0,0,5.6,2.23,3.19,9.5);
    band(cloth,0,0,4.2,3.22,3.32,1.21,1.04,.18,-.09);
    band(cloth,0,0,6.37,2.86,2.91,1.46,1.03,-.21,.12);
    band(rubber,0,0,9.46,2.56,2.61,2.09);
    part('hand'+sideName);
    pad(rubber,0,0,0,2.92,2.35,2.43);
    box(steel,0,s*1.9,0,3.3,1.1,2.27);
    for(let i=0;i<3;i++) box(black,1.15-i*.81,0,-1.12,.54,3.89,1.43);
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
  tube(0x47858c,4.54,0,4.81,.15,.85);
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

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  geometry.setAttribute('normal',new THREE.Float32BufferAttribute(normals,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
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
  const lean = mix(.075+.13*duck+.078*stride+.065*pitch, -Math.PI/2, fall);
  const torso = new THREE.Quaternion().setFromAxisAngle(V(0,1,0),lean);
  const height = 1-.085*duck;
  const local = (x,y,z) => V(x,y,z*height).applyQuaternion(torso).add(hip);
  b.belt.position.copy(hip);
  b.belt.rotation.y = lean*.85;
  b.vest.position.copy(hip);
  b.vest.quaternion.copy(torso);
  b.vest.scale.z = height;
  b.head.position.copy(local(1,0,29.55));
  b.head.position.z = mix(eyeHeight(duck)+bob,b.head.position.z,fall);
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

// Use the collision mesh as-is. Projection in world units keeps the material
// consistent across map swaps without downloaded textures or a second mesh.
function architecture(cutPlane) {
  const material = new THREE.MeshStandardMaterial({
    color:0xffffff, roughness:.89, metalness:.015, flatShading:true,
    side:THREE.DoubleSide, clippingPlanes:[cutPlane],
  });
  material.onBeforeCompile = shader => {
    shader.vertexShader = 'varying vec3 stagePosition;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>', '#include <begin_vertex>\nstagePosition = position;');
    shader.fragmentShader = 'varying vec3 stagePosition;\n'+shader.fragmentShader.replace(
      '#include <color_fragment>', `
      #include <color_fragment>
      vec3 p = stagePosition;
      vec3 face = abs(normalize(cross(dFdx(p),dFdy(p))));
      vec2 wallUV = vec2(dot(p.xy, face.yx),p.z);
      float level = smoothstep(.52,.9,face.z);
      vec2 uv = mix(wallUV,p.xy,level);
      vec2 unit = mix(vec2(96.,48.),vec2(56.,38.),level);
      vec2 cell = uv/unit;
      vec2 edge = abs(fract(cell-.5)-.5);
      vec2 aa = max(fwidth(cell),vec2(.001));
      vec2 seam = 1.-smoothstep(vec2(0.),aa+vec2(.014),edge);
      float detail = 1.-smoothstep(.10,.62,max(aa.x,aa.y));
      float blocks = fract(sin(dot(floor(cell),vec2(17.42,9.73)))*29464.);
      float altitude = smoothstep(-180.,490.,p.z);
      vec3 paving = mix(vec3(.145,.201,.239),vec3(.305,.327,.319),altitude);
      vec3 stucco = mix(vec3(.235,.275,.293),vec3(.491,.401,.295),face.x);
      float plinth = 1.-smoothstep(14.,16.,mod(p.z+2.,128.));
      stucco *= 1.-plinth*.18*detail;
      vec3 surface = mix(stucco,paving,level);
      surface *= 1.+detail*((blocks-.5)*.08-max(seam.x,seam.y)*mix(.045,.16,level));
      diffuseColor.rgb = surface;
      `);
  };
  return material;
}

function fabricMaterial() {
  const material=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.79,metalness:.055});
  material.onBeforeCompile=shader=>{
    shader.vertexShader='varying vec3 clothPos;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\nclothPos=position;');
    shader.fragmentShader='varying vec3 clothPos;\n'+shader.fragmentShader.replace(
      '#include <color_fragment>',`
      #include <color_fragment>
      vec3 cloth=clothPos*vec3(1.1,.91,1.2);
      float weave=sin(cloth.z*18.+cloth.y*9.+cloth.x*13.)*.024;
      vec3 patternCell=floor(cloth*2.1)*.5;
      float camo=sin(patternCell.x*1.05+patternCell.y*.69)*cos(patternCell.z+patternCell.x*.93)
          +.46*sin(patternCell.y*2.4-patternCell.z*2.);
      float fade=1.-smoothstep(.09,.51,length(fwidth(cloth)));
      float mask=smoothstep(.045,.106,max(diffuseColor.r,diffuseColor.b))
        *(1.-smoothstep(.44,.68,max(diffuseColor.r,diffuseColor.b)));
      diffuseColor.rgb*=1.+mask*fade*(weave+.12*step(.34,camo)-.235*step(camo,-.24));
      `);
  };
  return material;
}

function contactMaterial() {
  const data = new Uint8Array(64*64*4);
  for(let i=0;i<4096;i++) {
    const radius = Math.hypot(i%64-31.5,Math.floor(i/64)-31.5)/32;
    data[4*i+3] = Math.round(165*Math.max(0,1-radius*radius)**2.8);
  }
  const map = new THREE.DataTexture(data,64,64);
  map.magFilter=THREE.LinearFilter;
  map.needsUpdate=true;
  return new THREE.MeshBasicMaterial({map, transparent:true, depthWrite:false,
    side:THREE.DoubleSide, polygonOffset:true, polygonOffsetFactor:-1});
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

export class Replay3D {
  constructor(host, buffer) {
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
    this.scene.background = new THREE.Color(0x14212e);
    this.bounds = geometry.boundingBox;
    this.boundsCenter = this.bounds.getCenter(new THREE.Vector3());
    this.size = Math.max(300, this.bounds.getSize(new THREE.Vector3()).length());
    this.cutPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), this.bounds.max.z + 1);
    this.worldMesh = new THREE.Mesh(geometry,architecture(this.cutPlane));
    this.scene.add(this.worldMesh);
    this.scene.fog = new THREE.FogExp2(0x263d51,.54/this.size);
    this.scene.add(new THREE.HemisphereLight(0xf1f7ff,0x8e8f99,1.72));
    const light = new THREE.DirectionalLight(0xffeed4,2.18);
    light.position.set(-1100, -2000, 4000);
    this.scene.add(light);
    const rim = new THREE.DirectionalLight(0xc3ebff,1.35);
    rim.position.set(1400,1800,800);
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
    this.shadowMaterial=contactMaterial();
    this.shadowGeo=new THREE.PlaneGeometry(38,34);
    this.footRing=new THREE.RingGeometry(13.3,14.45,40);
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
    if (mode !== undefined) this.mirrorMode = mode;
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
    this.camera.position.copy(target).add(new THREE.Vector3(0.215, -0.31, 0.495).multiplyScalar(this.size));
    this.controls.update();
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

  shoulderCamera(target,turn) {
    // Build a coarse spatial index on first use. Each triangle goes into just
    // one cell. Expanded cell bounds include all three vertices at seams.
    const geometry=this.worldMesh.geometry;
    const indices=geometry.index.array, coords=geometry.attributes.position.array;
    if (!this.cells) {
      const cells=new Map();
      const vertex=V();
      for (let i=0;i<indices.length;i+=3) {
        const v=indices[i]*3;
        const key=Math.floor(coords[v]/224)+65536*Math.floor(coords[v+1]/224);
        let cell=cells.get(key);
        if (!cell) {
          cell={bounds:new THREE.Box3(),faces:[]};
          cells.set(key,cell);
        }
        cell.faces.push(i);
        for (let j=0;j<3;j++) cell.bounds.expandByPoint(vertex.fromArray(coords,3*indices[i+j]));
      }
      this.cells=Array.from(cells.values());
    }
    const a=V(),b=V(),c=V(),hit=V(),best=V();
    const ray=this.followRay;
    let farthest=-1;
    for (const [dx,dy,dz] of [[-129,-45,47],[-111,62,49],[-48,-94,44],[-31,101,44],[19,8,99]]) {
      const dir=V(dx,dy,dz).applyAxisAngle(UP,turn);
      let range=dir.length();
      ray.set(target,dir.normalize());
      for (const {bounds,faces} of this.cells) {
        if (bounds.distanceToPoint(target)>range || !ray.intersectsBox(bounds)) continue;
        for (const i of faces) {
          a.fromArray(coords,3*indices[i]);
          b.fromArray(coords,3*indices[i+1]);
          c.fromArray(coords,3*indices[i+2]);
          if (ray.intersectTriangle(a,b,c,false,hit)) range=Math.min(range,hit.distanceTo(target));
        }
      }
      if (range>farthest) {
        farthest=range;
        best.copy(target).addScaledVector(dir,Math.max(1,range-4));
      }
      if (farthest>99) break;
    }
    return best;
  }

  marker(id, side, name) {
    if (!this.markers.has(id)) {
      const group = new THREE.Group();
      const rig = makeFieldRig(this.kits[side], this.fieldMaterial);
      const flash = new THREE.Mesh(this.flashRing, this.flashMaterial);
      const label = playerLabel(name,side);
      const shade = new THREE.Mesh(this.shadowGeo,this.shadowMaterial);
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
    item.foot.visible=!fallen;
    item.foot.scale.setScalar(focus?1.18:1);
    item.label.visible=!fallen && this.mode!=='pov';
    item.label.position.z=eye+18;
    item.shade.rotation.z=yaw;
    item.shade.scale.set(1+1.2*fall,1,1);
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
      this.camera.position.set(cx, cy, cz);
      this.camera.lookAt(tx, ty, tz);
    }
  }

  frame({mode, player, states, names, effects, lines, cut, eventPosition,
         roundFrames = null, tick = 0, activeEvent = null, roundMoments = []}) {
    states=states.filter(row=>row[2] && this.kits[row[1]] && [row[3],row[4],row[5]].every(Number.isFinite));
    const focused = states.find(row => row[0] === player);
    const changed = this.mode !== mode;
    this.mode = mode;
    this.cameraAvailable = mode === 'orbit' || Boolean(focused);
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
    if (mode === 'orbit') {
      if (changed) this.reset();
      if (!this.mirrorCamera) this._unmirroredCamPos = this.camera.position.clone();
      else if (this._unmirroredCamPos) this.camera.position.copy(this._unmirroredCamPos);
      lookTarget = this.controls.target.clone();
    } else if (focused) {
      const [, , , x, y, z, yaw, pitch, , , duck] = focused;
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
        const turn=Number.isFinite(yaw)?radians(yaw):0;
        lookTarget=V(x,y,z+eye-15);
        this.camera.position.copy(this.shoulderCamera(lookTarget,turn));
        this.camera.lookAt(lookTarget);
        this._unmirroredCamPos = this.camera.position.clone();
      }
    }
    this._updateMirrorScene({player, states, roundFrames, tick, activeEvent, lookTarget});
    this.paint();
    return this.cameraAvailable;
  }

  dispose() {
    this.observer.disconnect();
    this.controls.dispose();
    disposeObjects(this.scene);
    for (const {rig} of this.markers.values()) rig.skeleton.dispose();
    for (const kit of Object.values(this.kits)) kit.dispose();
    this.fieldMaterial.dispose();
    this.shadowMaterial.map.dispose();
    this.shadowMaterial.dispose();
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
