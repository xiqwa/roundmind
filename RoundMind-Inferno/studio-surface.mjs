// Procedural, world-space finishes over the recorded collision surface. These
// materials introduce no geometry, occlusion, navigable openings or HUD labels.
import * as T from './vendor/three.module.min.js';

export function finishes(map){
  // Stable, small mipmapped grain. The 3D surfaces share a single local texture.
  const size=256,pixels=new Uint8Array(size*size*4);
  let seed=68207;
  for(let i=0;i<pixels.length;i++){
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;pixels[i]=seed>>>24;
  }
  const grain=new T.DataTexture(pixels,size,size,T.RGBAFormat);
  grain.wrapS=grain.wrapT=T.RepeatWrapping;
  grain.generateMipmaps=true;
  grain.magFilter=T.LinearFilter;grain.minFilter=T.LinearMipMapLinearFilter;
  grain.needsUpdate=true;
  const region={de_mirage:0,de_inferno:1,de_dust2:2,de_nuke:3}[map]??0;
  return {uniforms:{patina:{value:grain},region:{value:region}},dispose:()=>grain.dispose()};
}

// A neutral, original equipment silhouette. The camera-space mesh never enters
// the collision scene or the observer pass. One draw call per active view.
const kitVertex=[
  'varying vec3 surface, normalEye, pos;',
  'attribute vec3 paint;',
  'void main(){',
  ' surface=paint; normalEye=normalMatrix*normal;',
  ' pos=(modelViewMatrix*vec4(position,1.)).xyz;',
  ' gl_Position=projectionMatrix*vec4(pos,1.);',
  '}'
].join('\n');
const kitFragment=[
  'varying vec3 surface,normalEye,pos;',
  'uniform vec3 team;',
  'void main(){',
  ' vec3 albedo=surface.r<0.?team:surface;',
  ' vec3 n=normalize(normalEye),v=normalize(-pos);',
  ' vec3 l=normalize(vec3(-.7,.8,-.45));',
  ' float rv=clamp(dot(n,v),0.,1.);',
  ' float edge=pow(1.-rv,3.);',
  ' float spec=pow(max(0.,dot(normalize(v+l),n)),26.);',
  ' vec3 c=albedo*(.87+.27*n.y+.49*max(0.,dot(n,l)));',
  ' c+=vec3(.29,.237,.19)*spec+vec3(.125,.168,.205)*edge;',
  ' float grain=fract(sin(dot(floor(gl_FragCoord.xy),vec2(.781,18.671)))*1351.);',
  ' gl_FragColor=vec4(c+vec3(grain-.5)*.023,1.);',
  '}'
].join('\n');

function equipGeometry(kind){
  const pos=[],normal=[],color=[];
  const graphite='#182634',glove='#263444',cloth='#33465b',steel='#526277',silver='#94a3a7',seam='#0e1721';
  const V=(x=0,y=0,z=0)=>new T.Vector3(x,y,z);
  const q=new T.Quaternion(),p=V();
  function add(g,c,x,y,z){
    const tint=c==='team'?[-1,0,0]:new T.Color(c).convertLinearToSRGB().toArray();
    const a=g.attributes.position,b=g.attributes.normal;
    for(let i=0;i<(g.index?.count??a.count);i++){
      const k=g.index?g.index.getX(i):i;
      pos.push(a.getX(k)+x,a.getY(k)+y,a.getZ(k)+z);
      normal.push(b.getX(k),b.getY(k),b.getZ(k));color.push(...tint);
    }
    g.dispose();
  }
  function box(c,x,y,z,w,h,d,rz=0){
    add(new T.BoxGeometry(w,h,d).rotateZ(rz),c,x,y,z);
  }
  function pad(c,x,y,z,w,h,d,rz=0){
    add(new T.SphereGeometry(1,12,8).scale(w*.5,h*.5,d*.5).rotateZ(rz),c,x,y,z);
  }
  function link(c,a,b,w,h=w){
    const d=V(...b).sub(V(...a)),length=d.length();
    q.setFromUnitVectors(V(0,1,0),d.normalize());p.copy(V(...a)).lerp(V(...b),.5);
    add(new T.CylinderGeometry(h*.5,w*.5,length,12).applyQuaternion(q),c,p.x,p.y,p.z);
  }
  const long=kind==='scope'||kind==='rifle';
  function hand(s=1,dx=0,dy=0,dz=0){
    const foot=(x,y,z)=>[dx+s*x,dy+y,dz+z];
    link(cloth,foot(19,-20,21),foot(3,-6,3),14,8.8);
    link(seam,foot(8,-10,9),foot(2,-5,2),10,8.4);
    link(steel,foot(6.7,-9.2,7.4),foot(5.8,-8.35,6.43),10.35);
    link('team',foot(5.6,-8.1,6.2),foot(5.25,-7.78,5.8),10.2);
    pad(glove,...foot(1.5,-4.6,.8),8.7,10.6,11,-s*.55);
    for(let i=0;i<4;i++){
      const y=-1.9-1.65*i;
      pad(i%2===0?graphite:glove,...foot(-.29,y,-2.1),8.5-i*.38,2.36,4.6-i*.32,s*.12);
      pad(steel,...foot(2.4-i*.12,y+.4,-2.4),2.8,1.3,3.3);
    }
    pad(seam,...foot(-2.29,-2.92,.61),4.2,5.4,9.5,-s*.5);
    pad(glove,...foot(-2.6,-2.47,.48),3.8,4.3,9.3,-s*.55);
  }
  hand();
  if(long){
    hand(-1,-1.2,-2,-17);
    box(graphite,0,1,-7.8,6.4,6.2,19);
    box(seam,0,1.25,-20,5.9,5.3,14);
    box(cloth,0,4.17,-9,5,.65,21);
    box(glove,0,.5,6.3,5.1,5.4,10);
    for(let i=0;i<11;i++)box(graphite,0,4.6,-i*1.81,4.5,.35,1.1);
    for(let i=0;i<7;i++)box(steel,-2.99,1.75,-14.7-i*1.7,.35,2.5,.74);
    box(steel,-3.18,1.6,-6.8,.32,1.55,7.5);
    box(seam,-3.35,1.6,-6.8,.14,.96,6.7);
    link(steel,[0,2,-26],[0,2,-43],2.3);
    link(seam,[0,2,-41],[0,2,-47],3.2);
    if(kind==='scope'){
      box(graphite,0,5.4,-9,3.5,2.1,7.6);
      link(seam,[0,8,-19],[0,8,.3],5);
      link(glove,[0,8,-20],[0,8,-16],7);
      link(steel,[0,8,-3],[0,8,.7],6.7);
      link(seam,[0,8,0],[0,8,1.35],6.6);
      link('#365c70',[0,8,1.34],[0,8,1.5],5);
      pad('#739aa7',-.85,9,1.49,1.3,.9,.14);
    }else box(graphite,0,5,-26,1.1,4.1,1.8);
    box('team',-3.28,2.4,-1,.16,1.1,2.35);
  }else if(kind==='pistol'){
    box(graphite,0,1.47,-3.1,4.7,6.5,16.5);
    box(steel,0,3.52,-3.2,5.1,3.17,17.4);
    box(cloth,0,5.14,-3.2,4.2,.24,17.4);
    box(seam,0,3.5,5.53,3.7,2.3,.28);
    box(graphite,0,5.77,3.6,4.6,1.2,1.95);
    for(const side of [-1,1]){
      box('team',side*1.45,5.95,4.61,.59,.5,.13);
      for(let k=0;k<7;k++)box(cloth,side*2.58,3.36,3.85-k*.8,.18,2.53,.32);
    }
    box(seam,0,5.74,-10.56,1,1.19,1.46);
    box('team',0,6.32,-10.58,.57,.32,1.5);
    box(silver,-2.55,3.39,-7.29,.14,.55,4.27);
    box(seam,-2.38,1,-2,.29,.6,4.6);
    box(steel,-2.56,1,-1.91,.45,.41,2.82);
  }else if(kind==='blade'){
    const bar=new T.ConeGeometry(2.9,23,4).scale(.4,1,1).rotateX(-.74);
    add(bar,silver,0,8.9,-8.2);
    box(graphite,0,0,-1,7.7,1.5,6);
    box('team',-2.4,.85,0,1,.57,1);
  }else if(kind==='utility'){
    link(steel,[0,-2,-1],[0,6,-1],6.6);
    link('team',[0,3,-1],[0,4.6,-1],6.7);
    box(graphite,0,6.9,-1,4.7,2,4.7);
    box(cloth,1.6,8,.7,1.5,1,6);
  }else box(glove,0,1,-1,13,12,7);
  const g=new T.BufferGeometry();
  for(const [n,a] of [['position',pos],['normal',normal],['paint',color]])
    g.setAttribute(n,new T.Float32BufferAttribute(a,3));
  return g;
}

export function handsView(){
  const materials=new T.ShaderMaterial({vertexShader:kitVertex,fragmentShader:kitFragment,
    uniforms:{team:{value:new T.Color()}}});
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(56,1,.15,220),models=new Map();
  let active;
  return {
    draw(renderer,aspect,pose,p,tick,rate){
      if(pose.weapon==='empty'||pose.defuse||pose.throwing)return;
      if(!models.has(pose.weapon)){
        const m=new T.Mesh(equipGeometry(pose.weapon),materials);
        models.set(pose.weapon,m);scene.add(m);
      }
      if(active)active.visible=false;
      active=models.get(pose.weapon);active.visible=true;
      materials.uniforms.team.value.set(p.side==='CT'?'#53e6cf':'#ff975f').convertLinearToSRGB();
      camera.aspect=aspect;camera.updateProjectionMatrix();
      const t=tick/rate,step=pose.run*Math.sin(pose.phase),inspect=pose.inspecting?.88+.12*Math.sin(t*4.5):0;
      const arm=pose.weapon==='rifle'||pose.weapon==='scope';
      const offset=Math.min(1,aspect/1.18);
      active.scale.setScalar(.83*offset+.17);
      active.position.set((arm?13.9:11.8)*offset+step*.79-inspect*4*offset,
        (arm?-20.9:-16.5)+pose.recoil*.86+pose.bob*.5+inspect*3.6,-46+pose.recoil*2.8);
      active.rotation.set(.027+.145*pose.recoil+.22*Number(pose.reload),.22+.38*inspect,.036-.85*inspect+.49*Number(pose.reload),'YXZ');
      const old=renderer.autoClear;renderer.autoClear=false;
      renderer.clearDepth();renderer.render(scene,camera);renderer.autoClear=old;
    },
    dispose(){
      for(const m of models.values())m.geometry.dispose();
      materials.dispose();models.clear();scene.clear();
    }
  };
}

export const facadeGLSL=`
uniform sampler2D patina;
uniform float region;
float grainAt(vec2 uv){return texture2D(patina,uv/256.).r;}
float strip(float d,float width,float aa){
  return 1.-smoothstep(max(0.,width-aa),width+aa,d);
}
float paintBand(float z,float lo,float hi,float aa){
  return smoothstep(lo-aa,lo+aa,z)-smoothstep(hi-aa,hi+aa,z);
}
vec3 street(vec3 p,vec3 n,float sunAmount,float lit,float floorWeight){
  vec3 an=abs(n);
  float side=step(an.x,an.y);
  float wall=1.-smoothstep(.48,.85,an.z);
  vec2 uv=mix(p.xy,vec2(mix(p.y,p.x,side),p.z),wall);
  float plane=mix(p.x,p.y,side);
  float patchId=floor(plane/262.+.25);
  float facade=fract(patchId*.6180339+.707);
  float orthogonal=smoothstep(.985,.9998,max(an.x,an.y));
  float unitPx=length(fwidth(uv));
  float aa=clamp(unitPx*.75,.12,7.);
  float textureWeight=1.-smoothstep(2.,14.,unitPx);
  float broad=grainAt(uv/74.);
  float med=grainAt(uv/14.);
  float chalk=grainAt(uv/3.2);
  float grit=grainAt(uv*1.78);
  float noise=(broad-.5)*.31+(med-.5)*.21+(chalk-.5)*.14+(grit-.5)*.27;
  float z=p.z+276.;
  vec3 limestone=vec3(.87,.776,.622);
  vec3 stucco=vec3(.948,.821,.66);
  vec3 accent=vec3(.368,.608,.706);
  vec3 earth=vec3(.921,.583,.417);
  vec3 accent2=vec3(.21,.385,.49);
  if(region>2.5){
    z=p.z+415.;limestone=vec3(.65,.702,.733);stucco=vec3(.792,.86,.90);
    accent=vec3(.234,.51,.72);earth=vec3(.94,.70,.32);accent2=vec3(.24,.362,.456);
  }else if(region>1.5){
    z=p.z+126.;limestone=vec3(.92,.797,.60);stucco=vec3(.967,.816,.616);
    accent=vec3(.79,.685,.588);earth=vec3(.86,.58,.367);
  }else if(region>.5){
    z=p.z+24.;limestone=vec3(.824,.76,.67);stucco=vec3(.914,.814,.663);
    accent=vec3(.71,.764,.60);earth=vec3(.86,.458,.337);accent2=vec3(.44,.334,.287);
  }
  vec3 paint=mix(stucco,earth,step(.50,facade)*orthogonal);
  paint=mix(paint,accent,step(.813,facade)*orthogonal);
  if(region<.5){
    // Warm southern courtyards, water-blue alleys to the north.
    float lagoon=smoothstep(-470.,270.,p.y+22.*broad);
    paint=mix(paint,accent,lagoon*.64);
    paint=mix(paint,vec3(.959,.685,.485),smoothstep(990.,1580.,-p.y)*.63);
    // Mid-arch arcade. Keep the internal steps and soffits in the stone family.
    float arcade=step(-1125.,p.y)*step(p.y,-735.)*step(-916.,p.x)*step(p.x,-355.);
    paint=mix(paint,mix(limestone,earth,smoothstep(-858.,-785.,p.y)*an.y),arcade*orthogonal);
  }
  float wallLevel=mod(z+8.,208.);
  float wear=grainAt(vec2(uv.x/5.,uv.y/21.))*.32+med*.22+chalk*.26+grit*.20;
  float chip=smoothstep(.695,.855,wear+.04*broad);
  float base=1.-smoothstep(33.+noise*15.,42.+noise*15.,wallLevel);
  float band=paintBand(wallLevel,39.,44.,aa)+paintBand(wallLevel,48.,49.1,aa);
  float decorative=1.-smoothstep(3.,8.,unitPx);
  float worn=smoothstep(.64,.83,wear+base*.088);
  paint=mix(paint,accent2,base*.38+band*.69*decorative);
  paint=mix(paint,limestone,(worn*.77+chip*.23)*textureWeight);
  paint*=1.-.17*base*(1.-wallLevel/55.)-.11*paintBand(wallLevel,44.,46.,aa)*decorative;
  // Irregular running-bond stone, seams filtered at steep perspectives.
  vec2 size=mix(vec2(45.,32.),vec2(30.,14.),wall);
  if(region>2.5)size=mix(vec2(84.,84.),vec2(16.,260.),wall);
  vec2 st=uv+vec2(1.,.5)*(.25*chalk+.46*med);
  st.x+=floor(st.y/size.y)*.5*size.x;
  vec2 tile=floor(st/size);
  float tone=textureLod(patina,(tile+.5)/256.,0.).g;
  vec2 edge=(.5-abs(fract(st/size)-.5))*size;
  float joint=min(edge.x,edge.y);
  float mortar=strip(joint,.39,aa);
  float bevel=strip(abs(joint-.95),.55,aa);
  float sep=1.-smoothstep(1.,4.5,unitPx);
  float relief=(.095*bevel-.265*mortar)*sep;
  vec3 pave=limestone*(.887+.17*(tone-.5)*textureWeight+relief);
  vec3 rock=limestone*(.863+.217*(tone-.5)+relief);
  if(region>2.5){
    paint=mix(paint,accent2,.23*strip(edge.x,1.,aa)*sep);
    paint=mix(paint,earth,.75*paintBand(wallLevel,40.,48.,aa));
  }else paint=mix(paint,rock,clamp(.58*base+chip*.58*textureWeight+.8*(1.-orthogonal),0.,1.));
  vec3 color=mix(pave,paint,wall);
  color*=1.+noise*(.48+textureWeight*.46);
  // Cool shadow fill and warm direct light. Do not read visibility records.
  float sky=.5+.5*n.z;
  vec3 fill=mix(vec3(.318,.338,.395),vec3(.70,.771,.902),sky);
  vec3 light=fill+vec3(.599,.466,.313)*sunAmount*(.21+.79*lit);
  light+=vec3(.053,.037,.032)*(1.-sky)+vec3(.038,.032,.023)*n.x;
  vec3 outColor=color*light;
  float fresnel=pow(1.-max(0.,dot(n,normalize(cameraPosition-p))),4.);
  outColor+=vec3(.09,.113,.126)*fresnel*(.35+.65*sunAmount);
  return min(outColor,vec3(.989,.973,.964));
}
`;

export const skyGLSL=`
uniform mat3 skyFrame;
uniform vec2 skyScale;
uniform vec3 sunDir;
vec3 daylight(vec2 uv){
  vec3 d=normalize(skyFrame*vec3((uv*2.-1.)*skyScale,-1.));
  float elevation=max(0.,d.z);
  float angle=max(0.,dot(d,sunDir));
  vec3 sky=mix(vec3(.91,.889,.797),vec3(.266,.584,.822),smoothstep(-.045,.5,elevation));
  sky=mix(sky,vec3(.122,.35,.663),smoothstep(.36,1.,elevation)*.68);
  sky+=vec3(.48,.369,.194)*pow(angle,11.)+vec3(.69,.61,.32)*pow(angle,305.);
  sky+=vec3(.63,.53,.39)*smoothstep(.99964,.99997,angle);
  return sky;
}
`;
