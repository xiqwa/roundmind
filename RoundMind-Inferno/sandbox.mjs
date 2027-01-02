import {drawUtility,actorRadius,munitions} from './studio-markers.mjs';
import {figures,actorPose} from './studio-actors.mjs';
import {finishes,facadeGLSL,skyGLSL} from './studio-surface.mjs';
import {handsView} from './studio-hands.mjs';
import {scopeFov} from './studio-camera.mjs';
// RoundMind | local, coordinate-preserving cutaway viewer.
// All vectors use the demo's native right-handed XYZ coordinate system (Z up).
import * as T from './vendor/three.module.min.js';
import {decodeMesh, CollisionWorld} from './collision.mjs';

const MAPS = {
  de_inferno: {center:[600,1120,105], cut:310, distance:5650},
  de_mirage: {center:[-520,-620,-130], cut:70, distance:5650},
  de_dust2: {center:[-340,1030,16], cut:252, distance:5950},
  de_nuke: {center:[570,-1120,-405], cut:-152, distance:5400}
};
const rad = Math.PI/180, clamp = T.MathUtils.clamp;
const P = (x,y,z) => new T.Vector3(x,y,z);
const color = p => p.side === 'CT' ? '#51efd1' : '#ff985d';
const vector = (p,h=0) => P(p.x,p.y,p.z+h);
const valid = p => p && p.alive !== false && [p.x,p.y,p.z].every(Number.isFinite);
const axis = P(0,0,1);
const aim = p => {
  const a = (p.yaw||0)*rad, b = clamp(p.pitch||0,-89,89)*rad;
  return P(Math.cos(a)*Math.cos(b),Math.sin(a)*Math.cos(b),-Math.sin(b));
};
const eyeHeight = p => 64 - 18*clamp(p.duck||0,0,1);

const vertexShader = `
varying vec3 wp;
attribute vec4 coat;
varying vec4 panel;
void main(){
  panel=coat;
  wp = (modelMatrix*vec4(position,1.)).xyz;
  gl_Position = projectionMatrix*viewMatrix*vec4(wp,1.);
}`;
const fragmentShader = `
varying vec3 wp;
uniform float cut, range, pov, aperture, falloff;
uniform vec3 mapCenter;
uniform sampler2D sunDepth;
uniform vec3 sun, pivot;
uniform mat4 lightTransform;
uniform float classic,nearView;
uniform vec4 focal;
${facadeGLSL}
float grid(vec2 uv){
  vec2 v = abs(fract(uv-.5)-.5)/max(fwidth(uv),vec2(.0001));
  return 1.-min(min(v.x,v.y),1.);
}
float shade(vec3 pos){
  vec3 q = (lightTransform*vec4(pos,1.)).xyz*.5+.5;
  if (min(q.x,q.y)<0.||max(q.x,q.y)>1.)return .5;
  float v = 0.;
  if(classic<.5){
    // Quadratic B-spline PCF. Interpolate the visibility tests rather than
    // filtering raw depths, retaining a stable penumbra across texel edges.
    vec2 xy=q.xy*2048.,s=floor(xy)+.5,f=xy-s;
    vec2 wm=.5*(.5-f)*(.5-f),wc=.75-f*f,wp1=.5*(.5+f)*(.5+f);
    vec3 wx=vec3(wm.x,wc.x,wp1.x),wy=vec3(wm.y,wc.y,wp1.y);
    for(int i=0;i<3;i++)for(int j=0;j<3;j++){
      float z=textureLod(sunDepth,(s+vec2(i-1,j-1))/2048.,0.).x;
      v+=wx[i]*wy[j]*smoothstep(-.00035,.00035,z-q.z+.00041);
    }
    return v;
  }
  for(int i=-1;i<=1;i++) for(int j=-1;j<=1;j++){
    float z = textureLod(sunDepth,q.xy+vec2(i,j)/2048.,0.).x;
    v += smoothstep(-.00045,.00045,z-q.z+.00057);
  }
  return v/9.;
}
void main(){
  if (wp.z>cut) discard;
  vec3 n = normalize(cross(dFdx(wp),dFdy(wp)));
  if(aperture>0.){
    vec3 ahead=normalize(cameraPosition-pivot);
    vec3 local=wp-pivot;
    float towards=dot(local,ahead);
    float radius=length(local-ahead*towards);
    if(classic>.5||aperture>90.){
      if(towards>26. && radius<aperture)discard;
    }else if(towards> -4. && radius<aperture && (local.z> -31.85||abs(n.z)<.55))discard;
  }
  float light = max(0.,dot(n,sun));
  float up = smoothstep(.5,.92,n.z);
  float shadow = shade(wp+2.*n);
  float k = clamp(.35+.28*n.z+.12*n.y+.12*n.x,0.,1.);
  vec3 stone = mix(vec3(.09,.17,.22),vec3(.51,.55,.57),k);
  stone += vec3(.49,.382,.24)*shadow*(.075+.925*light);
  stone *= .84+.16*smoothstep(-125.,80.,wp.z-pivot.z);
  float tile = grid(wp.xy/128.);
  stone += (up*.043)*tile;
  stone += (.026*fract(sin(dot(floor(gl_FragCoord.xy),vec2(12.9898,78.233)))*43758.5453)-.013);
  stone += vec3(.19,.225,.21)*(1.-smoothstep(0.,4.,cut-wp.z));
  float fog = smoothstep(.19,1.,length(wp.xy-pivot.xy)/range);
  if(falloff>0.){
    float radius=length(wp.xy-mapCenter.xy)/falloff;
    if(radius>=1.)discard;
    fog=max(fog,smoothstep(.53,1.,radius));
  }
  if(classic<.5){
    vec3 finish=street(wp,n,shadow,light,up);
    if(focal.w>0.&&up>.1&&abs(wp.z-focal.z)<12.){
      vec2 foot=wp.xy-focal.xy;
      float base=max(0.,1.-abs(wp.z-focal.z)/12.);
      vec2 drift=-sun.xy/sun.z*focal.w;
      float t=clamp(dot(drift,foot)/max(1.,dot(drift,drift)),0.,1.);
      float width=mix(7.,11.,smoothstep(.08,.61,t));
      float soft=1.-smoothstep(3.,width+2.8,length(foot-t*drift));
      float contact=1.-smoothstep(3.,19.,length(foot));
      finish*=1.-up*base*(contact*.46+soft*shadow*.285);
    }
    finish+=vec3(.20,.179,.125)*(1.-smoothstep(0.,4.,cut-wp.z));
    float clarity=smoothstep(0.,1.,nearView);
    vec3 haze=mix(vec3(.079,.12,.166),vec3(.904,.867,.782),clarity);
    float aerial=1.-exp(-max(0.,length(cameraPosition-wp)-90.)*.000465);
    finish*=mix(.83+.17*smoothstep(-155.,60.,wp.z-pivot.z),1.,clarity);
    finish=mix(finish,haze,mix(fog*.87,min(.68,.56*aerial+.10*fog),clarity));
    gl_FragColor=vec4(finish,1.);
  }else gl_FragColor = vec4(mix(stone,vec3(.042,.071,.10),fog*.93),1.);
}`;
// Screen-space depth contrast and contact shadows. Distances in world units.
const postShader = `
varying vec2 tex;
uniform sampler2D base, depth, volume;
uniform float znear, zfar, withSmoke, pov;
uniform vec2 pixel;
uniform float classic,nearView;
${skyGLSL}
float metric(vec2 uv) {
  float z = textureLod(depth,uv,0.).x;
  return (znear*zfar)/(zfar-z*(zfar-znear));
}
vec3 eyePoint(vec2 uv,float d){
  return vec3((uv*2.-1.)*skyScale,-1.)*d;
}
vec3 neighbor(vec2 uv){return eyePoint(uv,metric(uv));}
vec3 deltaFor(vec3 p,vec2 stepPx){
  // Prefer the shallow side at discontinuities. This avoids dark halos on
  // the leading edge of a player silhouette or at the top of a stair.
  vec3 a=neighbor(tex+stepPx)-p,b=p-neighbor(tex-stepPx);
  return abs(a.z)<abs(b.z)?a:b;
}
float cover(vec3 p,vec3 n,vec2 offset){
  vec3 q=neighbor(tex+round(offset)*pixel)-p;
  float r2=max(.00001,dot(q,q));
  return max(0.,dot(n,q)*inversesqrt(r2)-.076)*(1.-smoothstep(64.,2880.,r2));
}
float contactShade(float depthEye){
  vec3 p=eyePoint(tex,depthEye);
  vec3 n=cross(deltaFor(p,vec2(pixel.x,0.)),deltaFor(p,vec2(0.,pixel.y)));
  n*=inversesqrt(max(1.e-15,dot(n,n)));
  float extent=clamp(14./(depthEye*pixel.y*skyScale.y),5.,66.);
  float sum=0.;
  vec2 dir=vec2(.966,.259);
  for(int i=0;i<6;i++){
    vec2 outer=vec2(.866*dir.x-.5*dir.y,.5*dir.x+.866*dir.y);
    float a=cover(p,n,dir*max(2.,.17*extent));
    float b=cover(p,n,outer*extent*(.56+.094*float(i)));
    sum+=.58*a+.42*b;
    dir=vec2(.5*dir.x-.866*dir.y,.866*dir.x+.5*dir.y);
  }
  return min(.43,.197*sum);
}
void main(){
  float d = metric(tex);
  vec3 c = texture2D(base,tex).rgb;
  float occ = 0., rim = 0.;
  if(d < zfar*.98){
    if(classic<.5&&nearView>.5){
      c*=1.-contactShade(d);
      c+=.158*c*(1.-c)*(2.*c-1.);
      c+=vec3(.002,.009,.021)*(1.-c);
    }else{
      vec2 r = vec2(.866,.5);
      for(int i=0;i<8;i++){
        float edge = d-metric(tex+r*pixel*1.25);
        float gap = d-metric(tex+r*pixel*(3.+float(i)));
        float thick = max(2.,d*pixel.y*1.4);
        occ += smoothstep(thick,5.*thick,gap)*(1.-smoothstep(80.,280.,gap));
        rim += smoothstep(3.*thick,12.*thick,abs(edge));
        r = vec2(.707*(r.x-r.y),.707*(r.x+r.y));
      }
      c *= 1.-mix(.055,.070,classic)*occ-mix(.029,.043,classic)*rim;
    }
    vec3 sampleA = texture2D(base,tex+pixel*vec2(.53,.53)).rgb;
    vec3 sampleB = texture2D(base,tex-pixel*vec2(.53,.53)).rgb;
    c = mix(c,(sampleA+sampleB)*.5,classic<.5&&nearView>.5?.18:.26);
  }else{
    vec2 grid = abs(fract(gl_FragCoord.xy/48.-.5)-.5)*48.;
    float lines = (1.-smoothstep(.0,1.,min(grid.x,grid.y))) * .042;
    float dots = (1.-smoothstep(.4,1.4,length(grid))) * .14;
    c = vec3(.042,.072,.106)+.041*(1.-tex.y)+lines+dots;
    if(pov>.5)c = mix(vec3(.84,.83,.73),vec3(.46,.63,.76),tex.y);
    if(classic<.5&&nearView>.5)c=mix(c,daylight(tex),max(pov,smoothstep(.32,.86,tex.y)));
  }
  if(withSmoke>.5){
    vec4 s = texture2D(volume,tex);
    c = c*(1.-s.a)+pow(max(s.rgb/max(.002,s.a),vec3(0.)),vec3(.455))*s.a;
  }
  float vig = dot(tex-.5,tex-.5);
  c *= 1.-vig*mix(.345,.6,classic);
  gl_FragColor=vec4(c,1.);
}`;
function surface(w,h,depth=true) {
  const t = new T.WebGLRenderTarget(w,h,{depthBuffer:depth});
  if (depth) t.depthTexture = new T.DepthTexture(w,h,T.UnsignedIntType);
  return t;
}

export async function mountSandbox(container, {map='de_inferno', onSelect=()=>{}, onStatus=()=>{}, pixelBudget=2457600}={}) {
  if(!Object.hasOwn(MAPS,map)) throw new Error('当前地图没有可用的碰撞网格');
  const preset=MAPS[map];
  onStatus('读取地图网格…');
  const file=await fetch(new URL('./assets/'+map+'.mesh',import.meta.url));
  if(!file.ok)throw new Error('地图网格载入失败：'+file.status);
  const {vertices,indices}=decodeMesh(await file.arrayBuffer());
  let world, clouds, hands, disposed=false;
  const getWorld=()=>world??=new CollisionWorld(vertices,indices);
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(44,1,8,18000);
  camera.up.copy(axis);
  const renderer = new T.WebGLRenderer({alpha:false,antialias:false,powerPreference:'high-performance'});
  const canvas = renderer.domElement, hud=document.createElement('canvas'), cx=hud.getContext('2d');
  canvas.style.cssText=hud.style.cssText='position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none';
  canvas.style.cursor='grab';hud.style.pointerEvents='none';
  canvas.setAttribute('aria-label','三维沙盘。拖动旋转，右键拖动平移，滚轮缩放，点选队员。');
  const original=container.style.position;
  if(getComputedStyle(container).position==='static')container.style.position='relative';
  container.append(canvas,hud);

  const sun=P(-.58,-.36,.86).normalize(), light=new T.OrthographicCamera(-4500,4500,4500,-4500,1,16000);
  light.up.copy(axis);
  const center=P(...preset.center);
  light.position.copy(center).addScaledVector(sun,8000);light.lookAt(center);light.updateMatrixWorld();
  const sunTarget=surface(2048,2048), buffer=surface(1,1), smokeBuffer=surface(1,1,false);
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.BufferAttribute(vertices,3));
  geo.setIndex(new T.BufferAttribute(indices,1));
  const cut={value:preset.cut}, pov={value:0};
  const classic={value:0},nearView={value:0},finish=finishes(map,vertices,indices);
  geo.setAttribute('coat',new T.BufferAttribute(finish.panels,4,true));
  const stone=new T.ShaderMaterial({
    uniforms:{cut,sun:{value:sun},range:{value:4500},pivot:{value:center.clone()},pov,aperture:{value:0},
      falloff:{value:0},mapCenter:{value:center.clone()},classic,nearView,...finish.uniforms,focal:{value:new T.Vector4(0,0,0,0)},
      sunDepth:{value:sunTarget.depthTexture}, lightTransform:{value:new T.Matrix4().multiplyMatrices(light.projectionMatrix,light.matrixWorldInverse)}},
    vertexShader,fragmentShader,side:T.DoubleSide
  });
  const depthOnly=new T.ShaderMaterial({
    vertexShader,fragmentShader:'varying vec3 wp; uniform float cut; void main(){ if(wp.z>cut)discard;gl_FragColor=vec4(1.); }',
    uniforms:{cut},side:T.DoubleSide
  });
  const ground=new T.Mesh(geo,stone);scene.add(ground);
  const actors=new T.Group();scene.add(actors);
  const markers=figures(actors),fx=munitions(actors);
  const composite=new T.Scene(), screen=new T.OrthographicCamera(-1,1,1,-1,0,1);
  const post=new T.ShaderMaterial({
    uniforms:{base:{value:buffer.texture},depth:{value:buffer.depthTexture},volume:{value:smokeBuffer.texture},
      withSmoke:{value:0},pixel:{value:new T.Vector2()},znear:{value:8},zfar:{value:18000},pov,classic,nearView,
      patina:finish.uniforms.patina,region:finish.uniforms.region,
      skyFrame:{value:new T.Matrix3()},skyScale:{value:new T.Vector2()},sunDir:{value:sun}},
    vertexShader:'varying vec2 tex; void main(){ tex=uv;gl_Position=vec4(position.xy,0.,1.); }',
    fragmentShader:postShader,depthTest:false,depthWrite:false
  });
  const quad=new T.Mesh(new T.PlaneGeometry(2,2),post);composite.add(quad);
  let frame={players:[],trails:{},smokes:[]}, mode='orbit';
  const view={azimuth:26,elevation:52,distance:2220,target:null,cut:null,falloff:0};
  let shadowCut=NaN, W=1,H=1,request=0, hits=[], drag=null, showLabels=true;
  function cursor(){
    canvas.style.cursor=mode==='pov'?'default':mode==='follow'?'pointer':'grab';
  }
  let wedgeKey='', wedge;
  function wedgeFor(p){
    const key=[p.x,p.y,p.z,p.yaw,p.pitch,p.duck,camera.aspect].join(':');
    if(key===wedgeKey)return wedge;
    wedgeKey=key;
    const eye=vector(p,eyeHeight(p)), forward=aim(p);
    const right=P(Math.sin((p.yaw||0)*rad),-Math.cos((p.yaw||0)*rad),0);
    const world=getWorld(), span=.75*camera.aspect;
    // A horizontal slice through the camera's central scanline. Intersect
    // with the full (unclipped) world. Smoke is a separate volumetric layer.
    wedge=Array.from({length:65},(_,i)=>{
      const ray=forward.clone().addScaledVector(right,(i/32-1)*span).normalize();
      const max=i===32?2250:690;
      const length=Math.min(max,world.raycast(eye,ray,max));
      return eye.clone().addScaledVector(ray,length);
    });
    return wedge;
  }
  const focus=()=>frame.players.find(p=>p.id===frame.focusId&&valid(p));
  let scope=null;
  function configure(){
    const p=focus(), first=p&&mode==='pov', following=p&&mode==='follow', top=mode==='top';
    const target=view.target?P(...view.target):p?vector(p,35):center.clone();
    let distance=view.distance;
    if(!p&&!view.target)distance=clamp(distance*preset.distance/2220,180,9500);
    pov.value=first?1:0;
    scope=first&&frame.inspectProgress==null?scopeFov(p):null;
    camera.near=first?1:Math.min(15,distance*.015);camera.fov=first?(scope??73.739795):following?58:top?27:44;
    camera.updateProjectionMatrix();
    post.uniforms.znear.value=camera.near;
    if(first){
      camera.position.copy(vector(p,eyeHeight(p)));
      camera.lookAt(camera.position.clone().add(aim(p)));
    }else if(following){
      const a=(p.yaw||0)*rad;
      const t=vector(p,44);
      camera.position.copy(t).add(P(-Math.cos(a)*340,-Math.sin(a)*340,320));
      camera.lookAt(t.add(P(Math.cos(a)*100,Math.sin(a)*100,0)));
    }else{
      const a=(top?0:view.azimuth)*rad, b=(top?89.995:view.elevation)*rad;
      camera.position.copy(target).addScaledVector(P(Math.sin(a)*Math.cos(b),-Math.cos(a)*Math.cos(b),Math.sin(b)),distance*(top?1.7:1));
      camera.lookAt(target);
    }
    camera.updateMatrixWorld();
    classic.value=frame.classic===true?1:0;
    nearView.value=first||following||frame.closeup&&mode==='orbit'?1:0;
    const shadow=stone.uniforms.focal.value;
    if(p&&nearView.value&&!first&&!frame.observing&&!frame.actionState?.airborne)
      shadow.set(p.x,p.y,p.z,eyeHeight(p));
    else shadow.w=0;
    post.uniforms.skyFrame.value.setFromMatrix4(camera.matrixWorld);
    post.uniforms.skyScale.value.set(camera.aspect,1).multiplyScalar(Math.tan(camera.fov*rad*.5));
    stone.uniforms.pivot.value.copy(target);
    stone.uniforms.aperture.value=following?92:frame.closeup&&mode==='orbit'?84:0;
    stone.uniforms.falloff.value=mode==='orbit'?view.falloff:0;
    stone.uniforms.range.value=first?3300:following?1550:Math.max(990,distance*1.18);
    // Quantize the section plane to avoid invalidating the shadow texture for
    // every sub-unit step on slopes. Disable sectioning in first person.
    cut.value=first?2300:(view.cut??(p?Math.round((p.z+(following?89:148))/12)*12:preset.cut));
    markers.update(frame.players, first?p.id:null,frame.closeup&&!frame.observing?{...frame,footWorld:getWorld()}:frame);
    fx.update(frame);
    if(shadowCut!==cut.value){
      ground.material=depthOnly;actors.visible=false;
      renderer.setRenderTarget(sunTarget);renderer.render(scene,light);
      shadowCut=cut.value;
      ground.material=stone;actors.visible=true;
    }
  }
  const project=v=>{
    v.project(camera);
    return v.z>1||v.z< -1?null:[(v.x+1)*W/2,(1-v.y)*H/2];
  };
  function stroke(points,tint,width,alpha,fill=false){
    if(!points.length||points.some(p=>!p))return;
    cx.globalAlpha=alpha;cx.strokeStyle=cx.fillStyle=tint;cx.lineWidth=width;
    cx.beginPath();cx.moveTo(...points[0]);for(let i=1;i<points.length;i++)cx.lineTo(...points[i]);
    if(fill)cx.fill();else cx.stroke();
    cx.globalAlpha=1;
  }
  function circle(x,y,r,tint,lineWidth=1,fill=false){
    cx.lineWidth=lineWidth;cx.fillStyle=cx.strokeStyle=tint;
    cx.beginPath();cx.arc(x,y,r,0,2*Math.PI);
    if(fill)cx.fill();else cx.stroke();
  }
  function overlay(){
    cx.clearRect(0,0,W,H);cx.lineJoin='round';cx.lineCap='round';
    hits=[];
    const f=focus();
    if(mode==='pov'&&!f){
      cx.fillStyle='#08131b';cx.fillRect(0,0,W,H);
      cx.fillStyle='#b8c8d3';cx.font='500 14px "Segoe UI","Microsoft YaHei",sans-serif';
      cx.textAlign='center';cx.fillText('该时刻没有在场视角',W/2,H/2);cx.textAlign='start';
      return;
    }
    if(mode==='pov'&&f){
      if(scope){
        const x=W/2,y=H/2,r=Math.min(x,y)*.965;
        cx.save();
        cx.beginPath();cx.rect(0,0,W,H);cx.arc(x,y,r,0,Math.PI*2,true);
        cx.fillStyle='#030506';cx.fill('evenodd');
        const glass=cx.createRadialGradient(x,y,r*.68,x,y,r);
        glass.addColorStop(0,'#0000');glass.addColorStop(.90,'#0002');glass.addColorStop(1,'#000c');
        cx.fillStyle=glass;cx.fillRect(0,0,W,H);
        stroke([[x-r,y],[x+r,y]],'#070909',1.25,.97);
        stroke([[x,y-r],[x,y+r]],'#070909',1.25,.97);
        cx.restore();
      }else
      for(const [i,j] of [[1,0],[0,1],[-1,0],[0,-1]]){
        const bar=[[W/2+i*4,H/2+j*4],[W/2+i*11,H/2+j*11]];
        stroke(bar,'#050c18',3.6,.75);stroke(bar,'#a5ffe8',1.6,1);
      }
      // A player_blind timer cannot reconstruct the player's displayed opacity.
      if(f.flash>0){
        cx.save();
        const text=W<280?'受闪 · 强度未知':'受闪记录 · 画面强度未知';
        cx.font='600 12px "Segoe UI","Microsoft YaHei UI",sans-serif';
        const width=cx.measureText(text).width+22;
        const y=Math.min(H-44,Math.max(60,H*.24));
        cx.fillStyle='#13202af5';cx.beginPath();cx.roundRect((W-width)/2,y-13,width,26,6);cx.fill();
        cx.fillStyle='#ffdc92';cx.textAlign='center';cx.textBaseline='middle';cx.fillText(text,W/2,y);
        cx.restore();
      }
      return;
    }
    const labels=[];
    const group=frame.players.filter(valid);
    const close=mode==='follow'||(mode==='orbit'&&view.distance<550);
    for(const p of frame.deaths||[]){
      const xy=project(vector(p,50));
      if(!xy||!showLabels)continue;
      const [x,y]=xy,c=color(p);
      cx.save();circle(x,y,8,'#0c1722',1,true);circle(x,y,8,c,1.3);
      for(const k of [1,-1])stroke([[x-3,y-3*k],[x+3,y+3*k]],c,1.6,.97);
      cx.font='600 11px "Segoe UI","Microsoft YaHei UI",sans-serif';
      const text=String(p.name).slice(0,15)+' · 阵亡',w=cx.measureText(text).width+16;
      cx.fillStyle='#0a1824ec';cx.fillRect(x-w/2,y-36,w,21);labels.push({l:x-w/2,t:y-36,tw:w,th:21});cx.fillStyle=c;cx.textAlign='center';cx.textBaseline='middle';cx.fillText(text,x,y-26);
      cx.restore();
    }
    // A record joins the shooter and the last pre-hit pose. It is not a ballistic ray.
    for(const m of frame.contacts||[]){
      const a=project(P(...m.start)),b=project(P(...m.end));
      if(!a||!b||Math.hypot(b[0]-a[0],b[1]-a[1])<12)continue;
      const col=m.side==='CT'?'#6af6d9':'#ffc080';
      stroke([a,b],'#101c24',5,.68);stroke([a,b],col,2.3,.94);
      const angle=Math.atan2(b[1]-a[1],b[0]-a[0]);
      const point=u=>[a[0]+(b[0]-a[0])*.66+Math.cos(angle+u)*9,a[1]+(b[1]-a[1])*.66+Math.sin(angle+u)*9];
      stroke([point(-2.45),point(0),point(2.45)],col,1,1,true);
    }
    for(const p of group){
      const tint=color(p), main=p===f;
      const trail=frame.trails?.[p.id]||[];
      if(trail.length>1){
        const route=trail.map(([x,y,z])=>project(P(x,y,z+5))).filter(Boolean);
        stroke(route,'#0b1d25',main?5.5:3.5,.38);
        stroke(route,tint,main?2.7:1.8,main?.97:.67);
      }
      const base=project(vector(p,eyeHeight(p)));
      if(!close&&main&&base&&!frame.contacts?.length&&Number.isFinite(p.yaw)&&Number.isFinite(p.pitch)){
        const arc=wedgeFor(p).map(v=>project(v.clone()));
        const end=arc[32];
        arc.splice(32,1);
        const fade=cx.createRadialGradient(...base,1,...base,Math.max(25,H*520/view.distance));
        fade.addColorStop(0,tint);fade.addColorStop(1,tint+'00');
        stroke([base,...arc],fade,1,.60,true);
        stroke([base,end],'#15202b',3.2,.44);
        stroke([base,end],tint,1.6,.95);
        if(end)circle(...end,2.7,tint,1.6);
      }
    }
    if(!frame.observing)drawUtility({cx,W,H,frame,project,P,stroke,circle,labels});
    // Reserve the focused player's label before placing the other labels.
    group.sort((a,b)=>Number(b===f)-Number(a===f));
    for(const p of group){
      const main=p===f, tint=color(p), base=project(vector(p,4));
      if(!base)continue;
      const [x,y]=base;
      if(x< -12||x>W+12||y< -12||y>H+12)continue;
      const a=(p.yaw||0)*rad;
      const d=project(vector(p,4).add(P(50*Math.cos(a),50*Math.sin(a),0)));
      const heading=d?Math.atan2(d[1]-y,d[0]-x):0;
      if(close){hits.push({x,y:y-22,id:p.id});continue;}
      const r=actorRadius(base,project(vector(p,70)),main);
      circle(x,y,r+1.2,'#0a1822cd',2,true);
      circle(x,y,r,tint,2);
      if(main&&r>=7)circle(x,y,r+5,'#ffffffac',1);
      const arrow=(a,s)=>[x+Math.cos(a+heading)*s,y+Math.sin(a+heading)*s];
      if(Number.isFinite(p.yaw))stroke([arrow(0,r*.83),arrow(-2.35,r*.74),[x,y],arrow(2.35,r*.74)],tint,1,1,true);
      else circle(x,y,3,tint,1,true);
      hits.push({x,y,id:p.id});
      if(!showLabels)continue;
      const title=String(p.name??p.id).slice(0,19);
      cx.font=(main?'700 12px ':'600 11px ')+'"Segoe UI","Microsoft YaHei",sans-serif';
      const tw=cx.measureText(title).width+18, th=main?24:21;
      const top=project(vector(p,77))||base;
      const l=clamp(x-tw/2,4,Math.max(4,W-tw-4));
      let t=Math.min(y-r-7,top[1]-4)-th;
      for(let i=0;i<5;i++){
        t=Math.max(5,t);
        if(!labels.some(b=>l<b.l+b.tw+3&&l+tw+3>b.l&&t<b.t+b.th+2&&t+th+2>b.t))break;
        t-=th+3;
      }
      if(t<1||t+th>H-3)continue;
      labels.push({l,t,tw,th});
      hits.push({l,t,tw,th,id:p.id});
      stroke([[l+tw/2,t+th],[x,y-r]],tint,.9,.68);
      cx.beginPath();cx.roundRect(l,t,tw,th,4);
      cx.fillStyle=main?tint:'#091620ea';cx.fill();
      cx.fillStyle=main?'#091823':tint;
      cx.textBaseline='middle';cx.fillText(title,l+9,t+th/2);
      if(!main&&Number.isFinite(p.hp)){
        cx.fillStyle=tint;cx.fillRect(l+3,t+th-1,(tw-6)*clamp(p.hp/100,0,1),1.5);
      }
    }
  }


  let smokeLoading=false;
  function renderSmoke(){
    const rate=frame.tickRate||64, tick=frame.tick;
    const expires=s=>(s.end_tick??s.tick+22*rate);
    const smokes=(frame.smokes||[]).filter(s=>tick>=s.tick&&tick<expires(s)).map(s=>({
      x:s.x,y:s.y,z:s.z,age:(tick-s.tick)/rate,remaining:(expires(s)-tick)/rate,
      key:[s.x,s.y,s.z,s.tick].join(':')
    }));
    if(!smokes.length)return false;
    if(!clouds){
      if(!smokeLoading){
        smokeLoading=true;
        import('./smoke.mjs').then(({SmokeSystem})=>{
          if(disposed)return;
          clouds=new SmokeSystem();clouds.setWorld(getWorld());invalidate();
        }).catch(e=>onStatus('体积烟不可用：'+e.message));
      }
      return false;
    }
    if(!clouds.update({smokes,holes:[],bullets:[],time:tick/rate}))return false;
    clouds.render(renderer,camera,buffer.depthTexture,smokeBuffer);
    return true;
  }
  function draw(){
    request=0;
    if(disposed||W<=1||H<=1)return;
    configure();
    renderer.setRenderTarget(buffer);
    renderer.setClearColor(0x101a23,1);
    renderer.render(scene,camera);
    post.uniforms.withSmoke.value=renderSmoke()?1:0;
    renderer.setRenderTarget(null);renderer.render(composite,screen);
    if(mode==='pov'&&!scope&&!frame.observing&&!frame.dual&&!frame.classic&&!document.body.classList.contains('dual')){
      const p=focus();
      if(p){
        hands??=handsView();
        hands.draw(renderer,camera.aspect,actorPose(p,frame),p,frame.visualTick??frame.tick??0,frame.tickRate||64,frame);
      }
    }
    overlay();
  }
  function invalidate(){
    if(!request&&!disposed)request=requestAnimationFrame(draw);
  }
  // Offline film capture. Render and copy in the same task because WebGL's
  // drawing buffer is deliberately not preserved between animation frames.
  function capture(type='image/png',quality=.94,cssPixels=false){
    if(disposed)throw new Error('沙盘已关闭');
    cancelAnimationFrame(request);draw();
    const out=document.createElement('canvas');
    out.width=cssPixels?W:canvas.width;out.height=cssPixels?H:canvas.height;
    const g=out.getContext('2d');
    g.imageSmoothingQuality='high';
    g.drawImage(canvas,0,0,out.width,out.height);g.drawImage(hud,0,0,out.width,out.height);
    return out.toDataURL(type,quality);
  }
  function resize(){
    if(disposed)return;
    W=Math.max(1,container.clientWidth);H=Math.max(1,container.clientHeight);
    const dpr=clamp(window.devicePixelRatio||1,1,2);
    const scale=Math.min(dpr,Math.sqrt(clamp(pixelBudget,100000,8294400)/(W*H)));
    renderer.setSize(Math.ceil(W*scale),Math.ceil(H*scale),false);
    camera.aspect=W/H;
    buffer.setSize(canvas.width,canvas.height);
    smokeBuffer.setSize(Math.ceil(canvas.width*.5),Math.ceil(canvas.height*.5));
    post.uniforms.pixel.value.set(1/canvas.width,1/canvas.height);
    hud.width=Math.round(W*dpr);hud.height=Math.round(H*dpr);cx.setTransform(dpr,0,0,dpr,0,0);
    invalidate();
  }
  function setFrame(update){
    if(disposed)return;
    if(frame.focusId!==update.focusId||update.round!==frame.round)view.target=null;
    frame={...update,players:update.players||[]};
    invalidate();
  }
  function setCamera(next){
    if(!['orbit','pov','top','follow'].includes(next))return;
    mode=next;view.target=null;view.cut=null;view.falloff=0;
    cursor();
    invalidate();
  }
  function setView(options={}){
    mode='orbit';
    if(Number.isFinite(options.azimuth))view.azimuth=options.azimuth;
    if(Number.isFinite(options.elevation))view.elevation=clamp(options.elevation,2,89.995);
    if(Number.isFinite(options.distance))view.distance=clamp(options.distance,60,9800);
    if(Number.isFinite(options.falloff))view.falloff=Math.max(0,options.falloff);
    if(options.target===null||Array.isArray(options.target)&&options.target.length===3&&options.target.every(Number.isFinite))view.target=options.target;
    if(options.cut===null||Number.isFinite(options.cut))view.cut=options.cut;
    if(typeof options.labels==='boolean')showLabels=options.labels;
    cursor();invalidate();
  }
  function reset(){
    setView({azimuth:26,elevation:52,distance:2220,target:null,cut:null,labels:true,falloff:0});
  }
  const events = new AbortController(), opts={signal:events.signal};
  const touches=new Map();
  function span(){
    const [a,b]=touches.values();
    return a&&b?Math.hypot(a.x-b.x,a.y-b.y):0;
  }
  canvas.addEventListener('contextmenu',e=>e.preventDefault(),opts);
  canvas.addEventListener('pointerdown',e=>{
    if(mode==='pov')return;
    canvas.setPointerCapture(e.pointerId);
    if(e.pointerType==='touch'){
      touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
      if(touches.size>1){drag=null;return;}
    }
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,total:0,pan:e.button!==0||e.shiftKey||mode==='top'};
    canvas.style.cursor='grabbing';
  },opts);
  canvas.addEventListener('pointermove',e=>{
    if(touches.has(e.pointerId)){
      const old=span();
      touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
      const distance=span();
      if(mode!=='follow'&&mode!=='pov'&&distance>3&&old>3){
        view.distance=clamp(view.distance*old/distance,180,8500);invalidate();return;
      }
    }
    if(!drag||drag.id!==e.pointerId||mode==='follow')return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    drag.x=e.clientX;drag.y=e.clientY;drag.total+=Math.abs(dx)+Math.abs(dy);
    if(drag.pan){
      const a=(mode==='top'?0:view.azimuth)*rad;
      const m=view.distance*.81/H;
      const p=focus();
      const t=view.target?P(...view.target):p?vector(p,35):center.clone();
      t.x-=m*(dx*Math.cos(a)+dy*Math.sin(a));
      t.y+=m*(dy*Math.cos(a)-dx*Math.sin(a));
      view.target=t.toArray();
    }else{
      view.azimuth-=dx*.32;view.elevation=clamp(view.elevation+dy*.27,9,89.99);
    }
    invalidate();
  },opts);
  canvas.addEventListener('pointerup',e=>{
    touches.delete(e.pointerId);
    if(!drag||drag.id!==e.pointerId)return;
    const select=drag.total<5&&e.button===0;
    drag=null;cursor();
    if(!select)return;
    const {left,top}=canvas.getBoundingClientRect(),x=e.clientX-left,y=e.clientY-top;
    const hit=hits.find(b=>b.tw?x>=b.l&&x<=b.l+b.tw&&y>=b.t&&y<=b.t+b.th:Math.hypot(x-b.x,y-b.y)<17);
    if(hit){view.target=null;onSelect(hit.id);}
  },opts);
  canvas.addEventListener('pointercancel',e=>{touches.delete(e.pointerId);drag=null;cursor();},opts);
  canvas.addEventListener('wheel',e=>{
    if(mode==='follow'||mode==='pov')return;
    e.preventDefault();
    view.distance=clamp(view.distance*Math.exp(clamp(e.deltaY,-240,240)*.00115),180,8500);
    invalidate();
  },{...opts,passive:false});
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();onStatus('三维图形上下文已丢失，等待浏览器恢复');
  },opts);
  canvas.addEventListener('webglcontextrestored',()=>{shadowCut=NaN;invalidate();onStatus('地图已恢复');},opts);
  const observer=new ResizeObserver(resize);observer.observe(container);resize();
  onStatus('网格就绪');
  function destroy(){
    if(disposed)return;
    disposed=true;cancelAnimationFrame(request);events.abort();observer.disconnect();
    fx.destroy();markers.destroy();clouds?.dispose();finish.dispose();hands?.dispose();world=null;
    for(const obj of [stone,depthOnly,geo,sunTarget,smokeBuffer,buffer,post,quad.geometry])obj.dispose();
    renderer.dispose();canvas.remove();hud.remove();container.style.position=original;
  }
  return {setFrame,setCamera,setView,getWorld,reset,resize,destroy,capture};
}
