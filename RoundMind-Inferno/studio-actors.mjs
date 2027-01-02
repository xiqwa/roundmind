// RoundMind • compact articulated stand-ins. Event cues and gait are illustrative;
// they are never input to the observation pipeline, hit detection or statistics.
import * as T from './vendor/three.module.min.js';
import {sampleAt} from './studio-core.mjs';
import {bindRig} from './studio-rig.mjs';
import {viewAt} from './studio-camera.mjs';
import {cyclePhase,footAt,actionClock,impulse,envelope,ramp,viewTime} from './studio-motion.mjs';
export {parseRig} from './studio-rig.mjs';
const vec=(x=0,y=0,z=0)=>new T.Vector3(x,y,z), up=vec(0,0,1);
const {clamp}=T.MathUtils, rad=Math.PI/180, num=Number.isFinite;
const visible=p=>p&&p.alive===true&&[p.x,p.y,p.z,p.yaw].every(num);
function prior(p,f) {
  const at=num(p.at)?Math.min(f.tick,p.at):f.tick;
  // The restricted renderer receives only an already-filtered team snapshot.
  if(Array.isArray(f.previousPlayers))return f.previousPlayers.find(v=>v.id===p.id);
  if(p.highRate&&f.replay?.camera){
    const past=viewAt(f.replay,p.id,at-1);
    if(past)return {...past,side:p.side,alive:true};
  }
  if(!f.replay?.frames?.length)return;
  const i=sampleAt(f.replay,at-1);
  if(i<0)return;
  const [t,rows]=f.replay.frames[i],r=rows.find(r=>r[0]===p.id);
  if(r)return {x:r[3],y:r[4],z:r[5],yaw:r[6],alive:!!r[2],side:r[1],at:t};
}
function category(w){
  if(!w)return 'empty';
  if(/knife|bayonet|karambit|dagger/i.test(w))return 'blade';
  if(/c4/i.test(w))return 'pack';
  if(/smoke|grenade|flash|molotov|decoy|incendiary|fire/i.test(w))return 'utility';
  if(/usp|p250|glock|beretta|five.?seven|eagle|p2000|tec|cz75|revolver|elite/i.test(w))return 'pistol';
  if(/awp|ssg.?08|scar.?20|g3sg1/i.test(w))return 'scope';
  return 'rifle';
}
export function actorPose(p,f={}) {
  if(f.observing||f.observation_mode==='player_observation')f={
    tick:f.tick,visualTick:f.visualTick,tickRate:f.tickRate,observing:true,
    previousPlayers:f.previousPlayers??[],gunfire:f.gunfire,throws:f.throws
  };
  const tick=f.tick||0, hz=f.tickRate||64;
  const prev=prior(p,f);
  // A paused viewer may show the final recorded position for several ticks.
  // Reuse the sample interval until the display actually starts interpolating.
  let poseTime=viewTime(f);
  if(num(p.at)&&p.at<tick){
    if(Array.isArray(f.previousPlayers))poseTime=p.at;
    else if(f.replay?.frames?.length){
      const row=f.replay.frames[sampleAt(f.replay,p.at)]?.[1].find(r=>r[0]===p.id);
      if(row&&row[3]===p.x&&row[4]===p.y&&row[5]===p.z&&row[6]===p.yaw)poseTime=p.at;
    }
  }
  const dt=(poseTime-prev?.at)/hz;
  const focus=p.id===f.focusId&&!f.observing;
  const {flags,inspectPhase,reloadPhase}=actionClock(p,f);
  let x=0,y=0,dz=0,turn=0,angular=0,tracked=false;
  if(visible(prev)&&prev.side===p.side&&dt>0&&dt<=.25){
    const a=-p.yaw*rad,dx=p.x-prev.x,dy=p.y-prev.y;
    // Ignore respawns and jumps between unrelated records.
    if(Math.hypot(dx,dy,p.z-prev.z)<Math.max(16,dt*480)){
      x=(Math.cos(a)*dx-Math.sin(a)*dy)/dt;
      y=(Math.sin(a)*dx+Math.cos(a)*dy)/dt;
      dz=(p.z-prev.z)/dt;
      angular=((p.yaw-prev.yaw+540)%360-180)/dt;
      turn=clamp(angular/500,-1,1);tracked=true;
    }
  }
  const speed=Math.hypot(x,y), run=clamp(speed/205,0,1);
  const duck=clamp(num(p.duck)?p.duck:0,0,1);
  const moving=speed>6, ux=moving?x/speed:1,uy=moving?y/speed:0;
  const index=!Array.isArray(f.previousPlayers)&&f.replay?.frames?.length?sampleAt(f.replay,tick):-1;
  const phase=cyclePhase(p,f,index,speed,duck);
  const preview=!!(focus&&f.previewInspectIds?.includes(p.id));
  const motion=impulse(p,f,preview);
  const {recoil,throwing,windup,recover,shotAge,shotPower}=motion;
  const weapon=category(recoil?motion.shotName:p.weapon);
  const free=!preview&&!recoil&&!throwing&&!windup;
  const inspecting=preview||!!(free&&(flags.inspect===true||f.inspectIds?.includes(p.id)));
  const defuse=free&&!inspecting&&flags.defuse===true;
  const reload=free&&!inspecting&&!defuse&&flags.reload===true;
  const scoped=!preview&&!defuse&&!reload&&!throwing&&!inspecting&&flags.scoped===true;
  const air=flags.airborne===true?.98:flags.airborne===false?0:clamp((Math.abs(dz)-135)/140,0,1);
  const stride=moving?Math.min(14,speed/13)*(1-.44*duck)*(1-.7*air):0;
  const lean=clamp(x/230,-1,1);
  const bob=run*(1.08*Math.cos((phase-.48)*2)-1.85)*(1-air);
  const inspect=preview?(num(f.inspectProgress)?clamp(f.inspectProgress,0,1):.36):
    flags.inspect?inspectPhase:inspecting?.38:0;
  return {speed,duck,turn,run,ux,uy,phase,...motion,weapon,air,stride,lean,bob,
    inspectPhase:inspecting?inspect:0,reloadPhase:reload?reloadPhase:0,
    inspecting,preview,defuse,reload,scoped,tracked,dz,angular,walk:flags.walk===true,
    prevTick:tracked?prev.at:null,
    flash:recoil>0&&shotAge<.052,elevation:clamp(-(p.pitch||0),-65,65)*rad+
      (recoil*.16-recover*.027)*shotPower*(weapon==='pistol'?1.33:1)};
}

// Inspection numbers come from actual historical samples, never the display
// interpolation. The same sampled pose is used when the viewer pauses.
export function inspectPose(p,f={}){
  if(!visible(p))return null;
  const observing=f.observing||f.observation_mode==='player_observation';
  let at=num(p.at)?p.at:f.tick;
  if(!observing&&!Array.isArray(f.previousPlayers)&&f.replay?.frames?.length){
    const i=sampleAt(f.replay,f.tick);
    const frame=f.replay.frames[i],r=frame?.[1].find(r=>r[0]===p.id);
    if(!r?.[2])return null;
    at=frame[0];
    p={id:p.id,side:r[1],alive:true,x:r[3],y:r[4],z:r[5],yaw:r[6],pitch:r[7],
      weapon:r[9],duck:r[10],at};
    if(!visible(p))return null;
  }
  if(at>f.tick)return null;
  const safe=observing?{observing:true,previousPlayers:f.previousPlayers??[],gunfire:f.gunfire,
    throws:f.throws,tick:f.tick,tickRate:f.tickRate}:{...f,cinematicMotion:false,visualTick:undefined};
  const s=actorPose(p,{...safe,focusId:p.id,tick:at,gunfire:[],throws:[]});
  const a=actorPose(p,{...safe,focusId:p.id});
  const motion=!s.tracked?'位移待采样':s.speed<6?'静止':s.walk?'慢走':
    Math.abs(s.uy)>.70?s.uy>0?'左移':'右移':s.ux>=0?'前移':'后撤';
  const stance=safe.actionState?.airborne===true?'腾空':s.duck>.8?'蹲姿':s.duck>.1?'屈膝':'';
  const action=a.preview?'手动检视示意':a.inspecting?'武器检视':a.recoil?'开火':a.throwing?'投掷':
    a.defuse?'拆包':a.reload?'换弹':a.scoped?'开镜':a.weapon==='empty'?'持物未知':
    a.weapon==='pack'?'持包':a.weapon==='utility'?'持道具':a.weapon==='blade'?'持刀':'持枪';
  return {motion:stance?stance+' · '+motion:motion,action,speed:s.tracked?s.speed:null,duck:num(p.duck)?s.duck:null,
    yaw:p.yaw,pitch:num(p.pitch)?p.pitch:null,weapon:p.weapon??null,sourceTick:at,prevTick:s.prevTick,
    shotTick:a.shotTick,throwTick:a.throwTick,stride:s.stride,turn:s.tracked?s.angular:null,
    vertical:s.tracked?s.dz:null,inspecting:a.inspecting,preview:a.preview};
}

// Fit two equal-length limb segments into the plane defined by the bend pole.
function joint(a,b,pole,len) {
  const axis=b.clone().sub(a),d=axis.length();
  axis.normalize();pole.addScaledVector(axis,-axis.dot(pole)).normalize();
  return a.clone().lerp(b,.5).addScaledVector(pole,Math.sqrt(Math.max(0,len*len-d*d/4)));
}
const vertexShader=[
  'varying vec3 hue,wp;',
  'void main(){',
  '  vec4 v=modelMatrix*instanceMatrix*vec4(position,1.);',
  '  hue=instanceColor; wp=v.xyz; gl_Position=projectionMatrix*viewMatrix*v;',
  '}'
].join('\n');
const fragmentShader=[
  'varying vec3 hue,wp;',
  'void main(){',
  ' vec3 n=normalize(cross(dFdx(wp),dFdy(wp)));',
  ' vec3 light=normalize(vec3(-.6,-.35,.9));',
  ' float rim=pow(1.-clamp(dot(n,normalize(cameraPosition-wp)),0.,1.),2.);',
  ' float v=.57+.14*n.z+.45*max(0.,dot(n,light));',
  ' vec3 vdir=normalize(cameraPosition-wp);',
  ' float spec=pow(max(0.,dot(normalize(vdir+light),n)),22.);',
  ' float grain=fract(sin(dot(floor(gl_FragCoord.xy),vec2(36.32,17.83)))*1255.13)-.5;',
  ' gl_FragColor=vec4(hue*v+rim*vec3(.12,.139,.151)+vec3(.083*spec+.012*grain),1.);',
  '}'
].join('\n');
export function figures(scene){
  const material=new T.ShaderMaterial({vertexShader,fragmentShader});
  // Three opaque pools plus one impulse pool shared by the whole roster.
  function pool(geometry,capacity,shader=material){
    const m=new T.InstancedMesh(geometry,shader,capacity);
    m.setColorAt(0,new T.Color(1,1,1));
    m.instanceMatrix.setUsage(T.DynamicDrawUsage);
    m.instanceColor.setUsage(T.DynamicDrawUsage);
    m.frustumCulled=false;m.count=0;scene.add(m);return m;
  }
  const box=pool(new T.BoxGeometry(),1536);
  const orb=pool(new T.SphereGeometry(.5,10,7),640);
  const limb=pool(new T.CylinderGeometry(.47,.5,1,8).rotateX(Math.PI/2),896);
  const flareMat=new T.ShaderMaterial({
    vertexShader:vertexShader.replace('varying vec3 hue,wp;','varying vec3 hue,wp,dir;')
      .replace('hue=instanceColor;', 'mat3 a=mat3(instanceMatrix);dir=normalize(a*(normal/vec3(dot(a[0],a[0]),dot(a[1],a[1]),dot(a[2],a[2])))); hue=instanceColor;'),
    fragmentShader:
    'varying vec3 hue,wp,dir; void main(){float g=max(0.,dot(dir,normalize(cameraPosition-wp)));gl_FragColor=vec4(hue,g*g);}',
    transparent:true,depthWrite:false,blending:T.AdditiveBlending});
  const flare=pool(new T.SphereGeometry(.5,19,16),96,flareMat);
  flare.renderOrder=4;
  const pools=[box,orb,limb,flare],palette=new Map();
  const model=new T.Matrix4(),part=new T.Matrix4(),rotation=new T.Quaternion(),identity=new T.Quaternion();
  const dark='#27394b',vest='#182939',black='#0f1c29',slate='#56687a',silver='#9fbdc6',glass='#91def0';
  let rig=null,replaceBody=false,overlay=null;
  function piece(m,color,point,w,h,d,q=identity){
    if(replaceBody||m.count>=m.instanceMatrix.count)return;
    if(!palette.has(color))palette.set(color,new T.Color(color).convertLinearToSRGB());
    part.compose(point,q,vec(w,h,d)).premultiply(model);
    m.setMatrixAt(m.count,part);m.setColorAt(m.count++,palette.get(color));
  }
  const oval=(color,point,w,h=w,d=w)=>piece(orb,color,point,w,h,d);
  function bone(color,a,b,width,m=limb){
    const dir=b.clone().sub(a),length=dir.length();
    if(length<.01)return;
    rotation.setFromUnitVectors(up,dir.normalize());
    piece(m,color,a.clone().lerp(b,.5),width,width,length,rotation);
  }
  function showJoints(j){
    if(!overlay){
      const shader=new T.ShaderMaterial({vertexShader,
        fragmentShader:'varying vec3 hue,wp; void main(){gl_FragColor=vec4(hue,1.);}',
        transparent:true,depthTest:false,depthWrite:false});
      const shapes=()=>[pool(new T.CylinderGeometry(.5,.5,1,8).rotateX(Math.PI/2),24,shader),
        pool(new T.SphereGeometry(.5,8,6),24,shader)];
      overlay=[...shapes(),...shapes()];
      overlay.forEach((m,i)=>{m.renderOrder=40+i;pools.push(m);});
    }
    const [outline,rings,bars,dots]=overlay;
    const parts=[['pelvis','spine','neck','head'],...['L','R'].flatMap(s=>[
      ['neck',s+'shoulder',s+'elbow',s+'hand'],['pelvis',s+'hip',s+'knee',s+'foot']])];
    for(const chain of parts)for(let i=1;i<chain.length;i++){
      const a=j[chain[i-1]],b=j[chain[i]],k=chain[i][0];
      bone('#081825',a,b,1.52,outline);
      bone(k==='L'?'#4af9d5':k==='R'?'#ffb174':'#dcf1ff',a,b,.78,bars);
    }
    for(const [name,v] of Object.entries(j)){
      piece(rings,'#081825',v,3.1,3.1,3.1);
      piece(dots,name[0]==='L'?'#78f5df':name[0]==='R'?'#ffcb9b':'#f2ffff',v,1.98,1.98,1.98);
    }
  }
  function build(p,frame){
    const s=actorPose(p,frame),tint=p.side==='CT'?'#51efd1':'#ff985d';
    const detail=frame.closeup&&!frame.observing&&p.id===frame.focusId;
    const joints=detail&&(frame.bones||rig)?{}:null;
    replaceBody=!!(detail&&rig);
    model.makeRotationZ(p.yaw*rad).setPosition(p.x,p.y,p.z);
    // Pelvis and shoulders absorb a shot in sequence. The throwing shoulder
    // goes from a coiled position behind the hip to a follow-through across it.
    const kick=(s.recoil*2.9-s.recover*.42)*s.shotPower;
    const absorb=(envelope(s.shotAge,0,.046,.061,.216)-.19*envelope(s.shotAge,.18,.23,.24,.32))*s.shotPower;
    const throwAge=s.throwAge;
    const reach=s.swing*(num(throwAge)?1-ramp(throwAge,.05,.34):1);
    const follow=envelope(throwAge,.01,.115,.134,.48);
    const coil=s.windup;
    const inspect=s.inspectPhase,load=s.reloadPhase;
    const study=envelope(inspect,.0,.22,.76,1);
    const exchange=envelope(load,.0,.16,.76,1);
    const shift=2.2*follow+1.4*reach-.87*coil-.42*absorb;
    const z=34-17.5*s.duck+s.bob-.62*absorb-.84*follow+.5*coil,x=-3*s.duck-1.1*s.lean+shift;
    const sway=s.run*Math.cos(s.phase+.28)*1.03+.35*coil-.61*follow;
    const torso=vec(x,sway,z);
    const twist=.106*Math.sin(s.phase)*s.run-.43*coil+.28*reach+.27*follow-.046*absorb+.16*study-.12*exchange;
    const neck=vec(2+s.lean*2+s.duck*3+(s.defuse?7:s.scoped?2:0)-absorb*2.1-kick*.15+shift*1.6,
      sway+s.turn*1.2-(s.scoped?2:0)+.61*follow,z+(s.defuse?15:21)-follow*1.4-.66*exchange);
    if(joints){joints.pelvis=torso;joints.spine=torso.clone().lerp(neck,.45);joints.neck=neck;}
    for(const side of [-1,1]){
      const foot=footAt(s,side);
      const hip=torso.clone().add(vec(0,side*5,0));
      const ankle=vec(foot.adv,foot.out,4+foot.lift+s.air*(6+side*3));
      if(detail&&frame.footWorld?.raycast&&s.air<.15){
        // Only align the visible soles to nearby stair treads. Offsets
        // never move the replay root or alter a reported position.
        const start=vec(ankle.x,ankle.y,13).applyMatrix4(model);
        const d=frame.footWorld.raycast(start,vec(0,0,-1),27);
        if(num(d)&&d>0&&d<27)ankle.z+=clamp(13-d,-9,9)*(1-.6*ramp(foot.lift,0,8));
      }
      const knee=joint(hip,ankle,vec(1,side*(.23+s.duck*.22),0),16.45);
      const anklePose=new T.Quaternion().setFromEuler(new T.Euler(0,-foot.roll,.09*side+.12*s.uy*s.run));
      if(joints){
        const prefix=side===1?'L':'R';joints[prefix+'hip']=hip;joints[prefix+'knee']=knee;joints[prefix+'foot']=ankle;
        ankle.orientation=anklePose;
      }
      bone(dark,hip,knee,10.4);bone(vest,knee,ankle,8.3);
      oval(slate,knee,10,9,10);piece(box,black,ankle.clone().add(vec(2,0,-1.1)),13,8,5.8,anklePose);
      piece(box,tint,knee.clone().add(vec(4,0,1)),2.5,6,2);
    }
    const chest=torso.clone().lerp(neck,.64);
    piece(box,black,torso,15,20,6);
    rotation.setFromUnitVectors(up,neck.clone().sub(torso).normalize());
    rotation.multiply(new T.Quaternion().setFromAxisAngle(up,twist));
    piece(box,slate,chest,15,20,19,rotation);
    piece(box,tint,chest.clone().add(vec(7.45,0,3).applyQuaternion(rotation)),1.6,14,2.8,rotation);
    piece(box,vest,chest.clone().add(vec(-6,0,-1)),9,18,19,rotation);
    piece(box,tint,chest.clone().add(vec(-10,0,2)),2.4,14,10,rotation);
    for(const y of [-6,0,6])piece(box,dark,chest.clone().add(vec(8,y,-4)),5,5,10,rotation);
    const head=neck.clone().add(vec((s.scoped?2:1)+.62*study-.43*absorb,s.scoped?-1:0,(s.scoped?5.6:7)-.58*study));
    if(joints)joints.head=head;
    const tilt=new T.Quaternion().setFromEuler(new T.Euler(.057*study,s.defuse?.57:.25*study+.18*exchange-s.elevation*.64*(1-study),-.115*study));
    const fromHead=(x,y,z)=>vec(x,y,z).applyQuaternion(tilt).add(head);
    piece(orb,dark,head,14.5,15,17,tilt);
    piece(orb,tint,fromHead(0,0,3.3),17,17.5,12,tilt);
    piece(box,tint,fromHead(7,0,2.8),9,15,2.2,tilt);
    piece(box,black,fromHead(6.7,0,.1),4,15,5,tilt);
    piece(box,glass,fromHead(8.8,0,.3),1,12,2,tilt);
    for(const side of [-1,1])oval(black,fromHead(0,side*7.4,.4),7,3.4,8);
    const long=s.weapon==='rifle'||s.weapon==='scope';
    const aim=new T.Quaternion().setFromEuler(new T.Euler(-.02*kick,-s.elevation,.012*kick*Math.sin(s.shotTick||0),'ZYX'));
    const origin=neck.clone().add(vec(s.scoped?-2:0,s.scoped?-1.5:-4,s.scoped?-1:-2));
    let wrist=null;
    if(study||exchange){
      const shift=ramp(inspect,.34,.61);
      const roll=study*(-1.18+shift*2.14)+exchange*(.58+.22*Math.sin(6.28*load));
      const yaw=study*(.95-.37*shift)+exchange*.28;
      const pitch=(.23-.10*shift)*study+(.32+.09*Math.sin(load*10))*exchange;
      aim.setFromEuler(new T.Euler(roll,-pitch-s.elevation*(1-study-exchange),yaw,'ZYX'));
      wrist=new T.Quaternion().setFromAxisAngle(vec(Math.cos(yaw),Math.sin(yaw),0),roll);
      const pivot=neck.clone().add(vec(s.inspecting?13+shift:12,s.inspecting?-6+shift*3:-7,s.inspecting?-4-.7*shift:-7));
      origin.lerp(pivot.sub(vec(long?14:20,0,-1.8).applyQuaternion(aim)),study+exchange);
    }
    const grip=(x,y,z)=>vec(x,y,z).applyQuaternion(aim).add(origin);
    const right=grip((long?14:20)-kick,0,-1.8);
    const left=grip((long?24:18)-kick,3,-1.8);
    if(['empty','utility','blade','pack'].includes(s.weapon)){
      right.lerp(vec(15+s.run*5*Math.sin(s.phase),-9,z+10),1-study);
      left.lerp(vec(14-s.run*5*Math.sin(s.phase),9,z+10),1-study);
    }
    if(coil||s.swing){
      // Arc above the shoulder at release, relaxed return past the opposite hip.
      const arc=Math.sin(s.swing*Math.PI);
      const arm=neck.clone().add(vec(-14*coil+20*reach+15*follow+arc*3,
        -12*coil-6*reach+3*follow,-3+13*coil+14*reach-16*follow+arc*8));
      const draw=clamp(coil+reach+follow,0,1)*(num(throwAge)?1-ramp(throwAge,.31,.51):1);
      right.lerp(arm,draw);
      left.lerp(neck.clone().add(vec(18*coil+4*reach-8*follow,11,-3*coil-14*reach-16*follow)),draw);
    }
    const magDrop=envelope(load,.18,.35,.54,.69)*(long?10:7.8);
    if(s.defuse){
      right.set(20,-4,Math.max(z-5,5));left.set(19,4,Math.max(z-4,6));
    }else if(s.reload){
      left.lerp(grip(long?17:20,2,-6-magDrop),envelope(load,.025,.18,.67,.89));
      left.lerp(grip(long?14:19,2,4.5),envelope(load,.67,.78,.81,.94));
    }else if(s.inspecting&&!long){
      left.lerp(neck.clone().add(vec(10,8,-12)),.84*study);
    }
    for(const side of [-1,1]){
      const shoulder=neck.clone().add(vec(-1-side*10*Math.sin(twist),side*10*Math.cos(twist),-2-side*(coil*1.5+reach*1.2)));
      const hand=side===1?left:right;
      const elbow=joint(shoulder,hand,vec(-.5,side*(.63+coil),-1+(side<0?1.35*coil:0)),14.1);
      if(joints){
        const prefix=side===1?'L':'R';
        joints[prefix+'shoulder']=shoulder;joints[prefix+'elbow']=elbow;joints[prefix+'hand']=hand;
      }
      bone(tint,shoulder,elbow,9.2);oval(tint,shoulder,10.5);
      oval(vest,elbow,8.5);bone(slate,elbow,hand,7.5);oval(black,hand,8);
      bone(tint,elbow.clone().lerp(hand,.67),elbow.clone().lerp(hand,.77),8.1);
    }
    if(replaceBody){rig.update(joints,model,tint,tilt,wrist,twist);rig.mesh.visible=true;replaceBody=false;}
    if(joints&&frame.bones)showJoints(joints);
    if(s.throwing||s.weapon==='utility'&&s.throwAge<.56||s.defuse)return;
    const item=(c,x,y,z,w,h,d)=>piece(box,c,grip(x-kick,y,z),w,h,d,aim);
    const rod=(c,x1,x2,y,z,w)=>bone(c,grip(x1-kick,y,z),grip(x2-kick,y,z),w);
    let muzzle;
    if(long){
      const scoped=s.weapon==='scope';
      item(black,6,0,.25,10,3.4,4.1);item(dark,19,0,2,18,4.4,5.5);
      item(slate,7,0,2.7,9,3.7,1.65);item(black,1.7,0,.2,1.6,3.8,6.1);
      item(slate,17,0,-4-magDrop,3.9,2.8,7.6);
      item(black,17,0,-7.35-magDrop,4.3,3.1,1.4);
      item(black,24,0,2.95,12,4.65,3.4);
      item(slate,19,0,4.94,15,3.55,.8);
      if(detail){
        for(const side of [-1,1]){
          item(slate,15,side*2.25,2.8,5.6,.31,1.3);
          item(black,15,side*2.43,2.8,4.6,.2,.65);
          item(tint,8,side*1.9,2.65,2.1,.23,.8);
          item(black,17,side*1.47,-3.8-magDrop,1.1,.21,4.2);
          for(let i=0;i<5;i++)item(slate,22+i*1.52,side*2.39,2.6,.7,.23,2.5);
        }
        for(let i=0;i<6;i++)item(black,12+i*2.2,0,5.4,1.25,3.15,.4);
      }
      const tip=scoped?45:38;
      rod(slate,28,tip,0,3,1.9);rod(black,tip-4,tip+.2,0,3,2.65);
      rod(silver,tip-3.9,tip-3.3,0,3,2.8);
      if(scoped){
        rod(black,11,25,0,7.8,3.7);
        rod(slate,11,13.6,0,7.8,4.55);rod(slate,21.8,25.7,0,7.8,5);
        rod(glass,25.7,25.9,0,7.8,3.9);rod(black,17,19,0,7.8,4.55);
        item(slate,18,0,10.4,1.7,1.7,1.1);
        item(black,18,0,5.75,5.6,2.1,1.52);
      }else{
        item(black,15,0,6.1,3.6,2.9,1.85);
        item(black,29,0,5,1.1,1.1,3.6);
        item(tint,29,0,6.8,1.2,1.21,.41);
      }
      muzzle=grip(tip+1-kick,0,3);
    }else if(s.weapon==='pistol'){
      item(black,20,0,-.4,4,3,8);item(slate,23,0,3.8,12,3.2,2.8);
      item(black,20,0,-4.6-magDrop,4.3,3.1,1.41);
      item(silver,23,0,5.2,11.9,2.5,.42);
      item(black,23,0,1.8,11,3.2,1.5);
      if(detail){
        for(const side of [-1,1]){
          for(let i=0;i<4;i++)item(black,18+i*.81,side*1.64,3.7,.36,.24,2.1);
          item(silver,24,side*1.68,3.88,3.9,.23,.46);
        }
        item(black,18,0,5.7,1,2.8,.72);item(tint,28,0,5.72,.67,1.25,.69);
        rod(black,28.8,29.5,0,3.9,1.55);
      }
      muzzle=grip(30-kick,0,3.8);
    }else if(s.weapon==='blade'){
      const blade=s.inspecting?aim:identity;
      piece(box,silver,right.clone().add(vec(7,0,2).applyQuaternion(blade)),13,1.5,3,blade);
      piece(box,black,right.clone().add(vec(3,0,2).applyQuaternion(blade)),2,4,7,blade);
    }else if(s.weapon==='utility'){
      const c=/smoke/i.test(p.weapon)?'#62dfd1':/flash/i.test(p.weapon)?'#e1edff':'#f19948';
      const rot=new T.Quaternion().setFromEuler(new T.Euler(-.22*coil-study,-.5*coil,study*.54));
      const at=(x,y,z)=>vec(x,y,z).applyQuaternion(rot).add(right);
      piece(limb,vest,at(.2,0,3.45),5,5,6.9,rot);
      piece(limb,c,at(.2,0,4.55),5.09,5.09,.85,rot);
      piece(limb,slate,at(.2,0,7),2.8,2.8,.72,rot);
      piece(box,silver,at(.82,0,7.54),4.7,1.28,.58,rot);
      piece(box,slate,at(2.88,0,5.52),.57,1.28,4.2,rot);
      piece(limb,black,at(.2,0,1),5.05,5.05,.45,rot);
    }else if(s.weapon==='pack')piece(box,slate,vec(15,0,z+12),7,15,11);
    if(muzzle&&s.shotAge<.35){
      const t=s.shotAge,seed=(s.shotTick??frame.tick)*.38;
      const suppressed=/silencer/i.test(s.shotName);
      if(s.flash){
        const heat=(1-ramp(t,.008,.052))*s.shotPower*(suppressed?.32:1);
        const spread=(x,y,z)=>muzzle.clone().add(vec(x*heat,y*heat,z*heat).applyQuaternion(aim));
        const axis=new T.Quaternion().setFromAxisAngle(vec(0,1,0),Math.PI/2);
        piece(flare,'#f7691e',spread(5,0,0),15*heat,15*heat,28*heat,aim.clone().multiply(axis));
        piece(flare,'#ffe386',spread(3,0,0),7*heat,7*heat,16*heat,aim.clone().multiply(axis));
        for(let i=0;i<6;i++){
          const a=i*1.0472+seed,r=5+3.2*Math.cos(i*7.4+seed);
          bone(i%2?'#ffd266':'#ff9f36',muzzle,spread(13+4*Math.sin(a),r*Math.cos(a),r*Math.sin(a)),1.45*heat,flare);
        }
      }
      if(!s.scoped&&s.weapon!=='scope'&&t>.022){
        const u=t-.022;
        const side=(13*Math.sin(seed)-9)*u;
        const casing=grip((long?15:22)+side,-2.4-83*u,4+48*u-294*u*u);
        piece(limb,'#e0a35a',casing,.87,.87,long?2.2:1.1,
          new T.Quaternion().setFromEuler(new T.Euler(seed+39*u,22*u,78*u)));
      }
    }
  }
  return {
    update(players,hidden,frame={}){
      for(const m of pools)m.count=0;
      if(rig&&rig.rig!==frame.rig){rig.destroy();rig=null;}
      if(!rig&&frame.rig&&frame.closeup&&!frame.observing){rig=bindRig(frame.rig);scene.add(rig.mesh);}
      if(rig)rig.mesh.visible=false;
      for(const p of players)if(visible(p)&&p.id!==hidden)build(p,frame);
      for(const m of pools){
        m.visible=m.count>0;
        m.instanceMatrix.needsUpdate=true;m.instanceColor.needsUpdate=true;
      }
    },
    destroy(){
      for(const m of pools){scene.remove(m);m.geometry.dispose();m.dispose();}
      overlay?.[0].material.dispose();rig?.destroy();
      material.dispose();flareMat.dispose();palette.clear();
    }
  };
}
