// Post-match illustration. Only observed trajectory samples and impact entries are
// plotted. Particle sizes are glyph sizes in screen pixels, never effect radii.
// No player positions are synthesized from an effect or projectile coordinate.
import * as T from './vendor/three.module.min.js';
import {viewTime,ramp} from './studio-motion.mjs';
const style={
  smokegrenade:['烟雾弹','起烟点','#70eedc'],hegrenade:['高爆雷','爆点','#ffbf69'],
  flashbang:['闪光弹','爆点','#e4ecff'],fire:['燃烧弹','起火点','#ff8654'],decoy:['诱饵弹','生效点','#dbadff']
};
const tau=2*Math.PI, finite=Number.isFinite;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const valid=p=>Array.isArray(p)&&p.length===3&&p.every(finite);
const kind=k=>k==='molotov'||k==='incgrenade'?'fire':Object.hasOwn(style,k)?k:null;
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
export function actorRadius(base,head,main){
  const size=main?11:7.5;
  return !head||!base?size:size*(1-.66*clamp((dist(base,head)-26)/34,0,1));
}
export function markerState(frame){
  const tick=frame.tick, hz=frame.tickRate||64,pick=frame.utilityPick;
  const tracks=[],effects=[],impact=[],shots=[];
  if(!finite(tick)||frame.observing||frame.observation_mode==='player_observation')return {tracks,effects,impact,shots};
  const active=new Map((frame.players||[]).map(p=>[p.id,p]));
  const all=[...(frame.effects||[])];
  if(pick&&!all.some(e=>e===pick||pick.id!=null&&pick.id===e.id))all.push(pick);
  const ends=new Map();
  for(const e of all){
    if(e.tick>tick||!finite(e.tick)||!kind(e.type))continue;
    if(e.projectile_id!=null)ends.set(e.projectile_id,e.tick);
    if(!valid(e.position))continue;
    const selected=!!pick&&(e===pick||pick.id!=null&&pick.id===e.id);
    const age=(tick-e.tick)/hz;
    const duration=['smokegrenade','fire'].includes(kind(e.type))&&finite(e.end_tick);
    if(duration?tick>=e.end_tick:age>(selected?3.0:1.6))continue;
    effects.push({type:kind(e.type),point:e.position,age,selected});
    if(!selected)continue;
    // Marker anchors are independent, current recorded player poses. Never
    // attach an icon to a blast when the POV or a participant is missing.
    const labels=new Map();
    for(const f of pick.flashes||[]){
      if(!finite(f.tick)||f.tick>tick||(finite(f.end_tick)&&f.end_tick<tick))continue;
      labels.set(f.victim_id,'受闪');
    }
    for(const d of pick.damage||[]){
      if(!finite(d.tick)||d.tick>tick||!finite(d.hp)||d.hp<=0)continue;
      labels.set(d.victim_id,(Number(labels.get(d.victim_id))||0)+d.hp);
    }
    for(const [id,label] of labels){
      const p=active.get(id);
      if(!p||!p.alive||!valid([p.x,p.y,p.z]))continue;
      impact.push({point:[p.x,p.y,p.z+65],name:String(p.name||p.id).slice(0,13),
        effect:typeof label==='number'?'−'+label+' HP':label,color:style[kind(e.type)][2]});
    }
  }
  const paths=[...(frame.tracks||[])];
  if(pick?.track&&!paths.some(tr=>tr.id===pick.track.id))paths.push(pick.track);
  for(const tr of paths){
    if(!kind(tr.kind)||!tr.points?.length)continue;
    const selected=!!pick?.track&&pick.track.id===tr.id;
    const start=tr.points[0][0],last=tr.points.at(-1)[0];
    const stop=selected&&tick>=pick.tick?pick.tick:ends.get(tr.id);
    const end=stop??last;
    if(tick<start||tick>end+(selected?3:.46)*hz)continue;
    const route=[];
    for(const p of tr.points){
      if(p[0]>tick||p[0]>end)break;
      if(!selected&&p[0]<tick-2*hz)continue;
      if(p.length===4&&p.every(finite))route.push(p.slice(1));
    }
    if(route.length)tracks.push({type:kind(tr.kind),route,flying:stop==null&&tick<=last,selected});
  }
  const launch=pick?.launch;
  const origin=launch&&finite(launch.tick)&&launch.tick<=tick&&valid(launch.position)&&
    tick-pick.tick<=3*hz?{point:launch.position,name:String(pick.actor||'').slice(0,13)}:null;
  for(const shot of frame.gunfire||[]){
    const age=(tick-shot[0])/hz,p=active.get(shot[1]);
    if(age<0||age>.12||!finite(age)||!p?.alive||!valid([p.x,p.y,p.z])||!finite(p.yaw))continue;
    const yaw=p.yaw*Math.PI/180;
    shots.push({point:[p.x+Math.cos(yaw)*33,p.y+Math.sin(yaw)*33,p.z+55-18*(p.duck||0)],age});
  }
  return {tracks,effects,impact,origin,shots};
}

export function drawUtility({cx,W,H,frame,project,P,stroke,circle,labels=[]}){
  const m=markerState(frame),toXY=p=>project(P(...p));
  const inside=(a,d=0)=>a&&a[0]>=-d&&a[0]<=W+d&&a[1]>=-d&&a[1]<=H+d;
  if(!m.tracks.length&&!m.effects.length&&!m.origin&&!m.shots.length&&!m.impact.length)return;
  cx.save();
  cx.lineJoin='round';cx.lineCap='round';cx.textBaseline='middle';
  const feet=(frame.players||[]).filter(p=>p.alive&&valid([p.x,p.y,p.z]))
    .map(p=>toXY([p.x,p.y,p.z+4])).filter(p=>inside(p));
  const halo=(x,y,r,c,alpha=.64)=>{
    const g=cx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,c);g.addColorStop(.36,c+'9c');g.addColorStop(1,c+'00');
    cx.globalAlpha=alpha;cx.fillStyle=g;cx.fillRect(x-r,y-r,2*r,2*r);cx.globalAlpha=1;
  };
  const tag=(pos,name,c,bold,below=false)=>{
    const [x,y]=pos;
    cx.font=(bold?'bold 12px ':'600 11px ')+'"Segoe UI","Microsoft YaHei UI",sans-serif';
    const th=bold?25:21,tw=Math.ceil(cx.measureText(name).width)+19;
    if(tw>W-10)return;
    const l=clamp(x+(x<W*.56?24:-24-tw),5,W-tw-5);
    const h=H>250?50:5;
    for(const step of [1,-1,2,-2,3,-3,4,-4,5,-5]){
      const t=clamp(y+(below?1:-1)*step*27-th*.5,h,H-th-6);
      if(Math.abs(step)<5&&feet.some(([u,v])=>u>l-17&&u<l+tw+17&&v>t-17&&v<t+th+17))continue;
      if(labels.some(b=>l<b.l+b.tw+4&&l+tw+4>b.l&&t<b.t+b.th+4&&t+th+4>b.t))continue;
      labels.push({l,t,tw,th});
      const to=[l>x?l:l+tw,t+th/2];
      stroke([pos,to],'#08141e',3,.75);stroke([pos,to],c,1.2,.92);
      cx.beginPath();cx.roundRect(l,t,tw,th,5);
      cx.fillStyle=bold?c:'#08151fee';cx.fill();
      cx.strokeStyle=bold?'#ffffff80':c+'b0';cx.lineWidth=.9;cx.stroke();
      cx.fillStyle=bold?'#08141d':c;cx.textAlign='left';cx.fillText(name,l+9,t+th/2+.4);
      break;
    }
  };
  function diamond(x,y,r,c){
    const poly=[[x,y-r],[x+r,y],[x,y+r],[x-r,y],[x,y-r]];
    stroke(poly,'#0a141f',1,1,true);stroke(poly,c,1.7,1);
  }
  function sparkle(x,y,r,c){
    const star=Array.from({length:16},(_,i)=>{
      const a=tau*i/16,k=r*(i%2?.18:i%4?.55:1);
      return [x+Math.cos(a)*k,y+Math.sin(a)*k];
    });
    stroke(star,c,1,.95,true);
  }
  for(const shot of frame.closeup?[]:m.shots){
    const a=toXY(shot.point);if(!inside(a)||frame.utilityPick)continue;
    halo(...a,15,'#ffaa58',.8);sparkle(...a,8*(1-shot.age*4),'#fff3b5');
  }
  const bodies=frame.classic?[]:sceneCues(frame).flying;
  for(const tr of m.tracks){
    const c=style[tr.type][2],big=tr.selected, pts=tr.route.map(toXY);
    const body=tr.flying?bodies.find(b=>b.type===tr.type&&
      b.source.every((v,k)=>v===tr.route.at(-1)[k])):null;
    const last=body?toXY(body.pos):pts.at(-1);
    if(body&&last&&pts.at(-1)&&dist(last,pts.at(-1))>.5)pts.push(last);
    if(pts.length>1){
      // Skip gaps in projection rather than drawing a false connector.
      let path=[];
      const trace=()=>{
        if(path.length>1){
          stroke(path,'#0b1625',big?5:4,.72);
          cx.setLineDash(big?[10,4]:[5,4]);
          stroke(path,c,big?2.6:1.9,.97);cx.setLineDash([]);
        }
        path=[];
      };
      for(const p of pts){
        if(!p){trace();continue;}
        if(!path.length||dist(path.at(-1),p)>.5)path.push(p);
      }
      trace();
      if(big&&pts.length>5){
        for(let i=4;i<pts.length-1;i+=Math.max(9,Math.floor(pts.length/4))){
          const v=pts[i-3],p=pts[i];if(!v||!inside(p)||dist(p,v)<5)continue;
          const t=Math.atan2(v[1]-p[1],v[0]-p[0]);
          const end=a=>[p[0]+Math.cos(a)*7,p[1]+Math.sin(a)*7];
          stroke([end(t-.52),p,end(t+.52)],c,2.3,1);
        }
      }
    }
    if(tr.flying&&inside(last)){
      if(!body||!frame.closeup){
        const [x,y]=last;halo(x,y,20,c);diamond(x,y,9,c);
        cx.save();cx.translate(x,y);cx.rotate(frame.tick*.085);cx.fillStyle=c;
        cx.fillRect(-2.5,-3,5,7);cx.fillRect(-1.6,-5,3.2,1.4);cx.restore();
      }
      if(big||!frame.utilityPick)tag(last,style[tr.type][0]+' · 飞行',c,false);
    }
  }
  for(const e of m.effects.sort((a,b)=>Number(b.selected)-Number(a.selected))){
    const xy=toXY(e.point);if(!inside(xy,6))continue;
    const [x,y]=xy,[name,label,c]=style[e.type];
    const t=e.age,scale=e.selected?1:.76;
    const pulse=t%1.4/1.4;
    halo(x,y,scale*(e.type==='flashbang'?57:42),c,.66);
    cx.save();cx.translate(x,y);cx.scale(scale,scale);
    cx.globalAlpha=(1-pulse)*.78;circle(0,0,11+pulse*25,c,1.6);cx.globalAlpha=1;
    if(e.type==='fire'){
      // Symbolic animated tuft, not a spreading wildfire footprint.
      for(let i=-3;i<=3;i++){
        const u=i*4,v=4-Math.abs(i);
        const h=7+v*4+Math.sin(t*11+i*4)*4;
        cx.beginPath();cx.moveTo(u-5,1);
        cx.quadraticCurveTo(u-7,-h*.6,u+Math.sin(t*6+i)*3,-h);
        cx.quadraticCurveTo(u+7,-7,u+4,2);
        cx.fillStyle=i%2?'#ff773c':'#ffc255';cx.fill();
      }
    }else if(e.type==='smokegrenade'){
      for(let i=0;i<3;i++){
        cx.beginPath();
        const d=3.5*Math.sin(i+t*2);
        cx.moveTo(-14,-14-4*i);cx.bezierCurveTo(-6,-19-4*i+d,6,-10-4*i-d,14,-16-4*i);
        cx.strokeStyle=c;cx.lineWidth=2;cx.stroke();
      }
    }else if(e.type==='flashbang')sparkle(0,0,26+Math.max(0,1-2*t)*15,c);
    else for(let i=0;i<10;i++){
      const a=i*tau/10, r=17+Math.cos(i*7)*5+Math.min(1,t*2)*7;
      stroke([[Math.cos(a)*11,Math.sin(a)*11],[Math.cos(a)*r,Math.sin(a)*r]],c,1.6,1);
    }
    diamond(0,0,9,c);circle(0,0,3,c,1,true);cx.restore();
    if(e.selected||!frame.utilityPick||t<1)tag(xy,name+' · '+label,c,e.selected);
  }
  if(m.origin){
    const p=toXY(m.origin.point);
    if(inside(p)){
      const [x,y]=p;
      cx.fillStyle='#0e1928';cx.strokeStyle='#eef5ff';cx.lineWidth=1.5;
      cx.fillRect(x-5,y-5,10,10);cx.strokeRect(x-5,y-5,10,10);
      tag(p,'出手 · '+m.origin.name,'#edfbff',false,true);
    }
  }
  for(const item of m.impact){
    const p=toXY(item.point);
    if(!inside(p))continue;
    circle(...p,4,item.color,1,true);tag(p,item.name+' · '+item.effect,item.color,false,true);
  }
  cx.restore();
}

// One trajectory descriptor per real projectile. Only a recorded pair spanning
// <= 4 ticks is interpolated, and only for display. The analysis path above
// remains a list of individually observed points. Never invent the first
// flight between the throw event and a track or bridge a missing sample.
export function sceneCues(frame){
  const result={flying:[],bursts:[]};
  if(frame.observing||frame.observation_mode==='player_observation'||!finite(frame.tick))return result;
  const t=viewTime(frame),hz=frame.tickRate||64;
  const stopped=new Set();
  for(const e of frame.effects||[]){
    if(!finite(e.tick)||e.tick>frame.tick||!kind(e.type))continue;
    if(e.projectile_id!=null)stopped.add(e.projectile_id);
    if(!valid(e.position)||finite(e.end_tick)&&t>=e.end_tick)continue;
    const type=kind(e.type),age=(t-e.tick)/hz;
    const left=finite(e.end_tick)?(e.end_tick-t)/hz:Infinity;
    const limit=type==='fire'&&finite(e.end_tick)?Infinity:type==='flashbang'?.31:
      type==='smokegrenade'?.44:type==='hegrenade'?1.24:.42;
    if(age<limit)result.bursts.push({type,age,left,pos:e.position,seed:e.tick%137});
  }
  for(const tr of frame.tracks||[]){
    const type=kind(tr.kind),pts=tr.points;
    if(!type||!pts?.length||stopped.has(tr.id)||t<pts[0][0]||t>pts.at(-1)[0])continue;
    let a=0,b=pts.length;
    while(a<b){const i=(a+b)>>>1;if(pts[i][0]<=t)a=i+1;else b=i;}
    const prev=pts[a-2],p=pts[a-1],q=pts[a];
    if(!p||p.length!==4||!p.every(finite)||t-p[0]>4)continue;
    const pos=p.slice(1);
    if(q&&q.length===4&&q.every(finite)&&q[0]-p[0]<=4&&q[0]>p[0]){
      const u=(t-p[0])/(q[0]-p[0]);
      for(let k=0;k<3;k++)pos[k]+=u*(q[k+1]-pos[k]);
    }
    const moving=prev&&p[0]-prev[0]<=4?Math.hypot(p[1]-prev[1],p[2]-prev[2],p[3]-prev[3]):5;
    const spin=(t-pts[0][0])/hz*14;
    result.flying.push({pos,type,source:p.slice(1),spin:moving>.8?spin:1.49});
  }
  return result;
}

// Billboard particles are depth tested and anchored at recorded world positions.
// All thermal artwork is illustrative, not the area of effect or screen opacity.
const particleVertex=`
varying vec2 coord;
varying vec4 hue;
attribute vec4 tint;
void main(){
  vec4 anchor=modelViewMatrix*instanceMatrix*vec4(0.,0.,0.,1.);
  anchor.xy+=position.xy*vec2(instanceMatrix[0].x,instanceMatrix[1].y);
  gl_Position=projectionMatrix*anchor;
  coord=uv*2.-1.;
  hue=tint;
}`;
const particleFragment=`
varying vec2 coord;
varying vec4 hue;
void main(){
  float r=dot(coord,coord);
  if(r>=1.)discard;
  float k=1.-r;
  gl_FragColor=vec4(hue.rgb,hue.a*k*k*(.65+.35*k));
}`;
export function munitions(scene){
  const all=[],rot=new T.Euler(),q=new T.Quaternion(),origin=new T.Vector3(),move=new T.Vector3(),
    matrix=new T.Matrix4(),scale=new T.Vector3(),c=new T.Color();
  function batch(geometry,n,mat){
    const mesh=new T.InstancedMesh(geometry,mat,n);
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.count=0;mesh.visible=false;
    mesh.frustumCulled=false;scene.add(mesh);all.push(mesh);
    return mesh;
  }
  function particles(additive){
    const geom=new T.PlaneGeometry(1,1);
    geom.setAttribute('tint',new T.InstancedBufferAttribute(new Float32Array(960*4),4).setUsage(T.DynamicDrawUsage));
    const mesh=batch(geom,960,new T.ShaderMaterial({
      vertexShader:particleVertex,fragmentShader:particleFragment,
      transparent:true,depthTest:true,depthWrite:false,
      blending:additive?T.AdditiveBlending:T.NormalBlending
    }));
    mesh.renderOrder=additive?4:3;return mesh;
  }
  const glow=particles(true),dust=particles(false);
  const body=new T.ShaderMaterial({
    vertexShader:`varying vec3 tone,wp;void main(){
      vec4 world=modelMatrix*instanceMatrix*vec4(position,1.);
      wp=world.xyz;tone=instanceColor;gl_Position=projectionMatrix*viewMatrix*world;}`,
    fragmentShader:`varying vec3 tone,wp;void main(){
      vec3 n=normalize(cross(dFdx(wp),dFdy(wp)));
      float key=max(0.,dot(n,normalize(vec3(-.55,-.38,.92))));
      float rim=pow(1.-abs(dot(n,normalize(cameraPosition-wp))),3.);
      gl_FragColor=vec4(tone*(.66+.45*key)+vec3(.16*rim),1.);}`});
  const tube=batch(new T.CylinderGeometry(.5,.5,1,12).rotateX(Math.PI/2),132,body);
  const ball=batch(new T.SphereGeometry(.5,12,9),24,body);
  for(const m of [tube,ball])m.setColorAt(0,c);
  const zero=new T.Quaternion();
  function puff(pool,x,y,z,width,height,r,g,b,alpha){
    if(alpha<.003||width<=0||height<=0||pool.count>=pool.instanceMatrix.count)return;
    matrix.compose(move.set(x,y,z).add(origin),zero,scale.set(width,height,1));
    pool.setMatrixAt(pool.count,matrix);
    pool.geometry.attributes.tint.setXYZW(pool.count++,r,g,b,alpha);
  }
  function part(pool,color,radius,height,dz){
    if(pool.count>=pool.instanceMatrix.count)return;
    matrix.compose(move.set(0,0,dz).applyQuaternion(q).add(origin),q,scale.set(radius,radius,height));
    pool.setMatrixAt(pool.count,matrix);
    pool.setColorAt(pool.count++,c.set(color).convertLinearToSRGB());
  }
  function projectile({pos,type,spin}){
    origin.fromArray(pos);q.setFromEuler(rot.set(spin*.6,spin,.38+spin*.2));
    const label=type==='flashbang'?0xc4e1ef:type==='smokegrenade'?0x84c7b6:type==='fire'?0xeb7942:0xd1ac4b;
    const round=type==='hegrenade',h=round?4.1:5.9,w=round?4.1:3.4;
    part(round?ball:tube,round?0x51533e:0x50575a,w,h,0);
    part(tube,label,w+.09,.54,.3);
    part(tube,0x1c2425,w*.84,.57,h*.45);
    part(tube,0x595451,1.69,1.1,h*.5+.28);
    if(!round)part(tube,0x202323,w+.02,.37,-h*.5);
  }
  function burst({pos,type,age:a,left,seed}){
    origin.fromArray(pos);
    const flash=type==='flashbang',frag=type==='hegrenade',fire=type==='fire';
    if(fire){
      const k=(.35+.65*ramp(a,0,.32))*ramp(left,0,.58);
      puff(glow,0,0,7,84,56,1,.19,.01,.47*k);
      for(let i=0;i<17;i++){
        const u=(a*(1.45+.064*i)+.61*i+seed)%1,t=i*2.399+seed,
          x=Math.cos(t)*Math.sqrt(i)*4.1,y=Math.sin(t)*Math.sqrt(i)*4.1;
        const h=(20+Math.sin(a*13+i*1.8)*6)*k;
        puff(dust,x,y,4+u*h,11*(1-u*.73),h,1,.23,.04,(1-u)*k);
        puff(glow,x,y,2+u*h*.7,12-u*8,h*.67,1,.47,.02,.98*(1-u)*k);
        if(i%2===0)puff(glow,x+u*5,y,h*(.4+1.7*u),1.6,3,1,.57,.03,k*(1-u));
      }
      return;
    }
    if(frag||flash){
      const k=1-ramp(a,.013,flash?.135:.235),r=flash?79:118;
      puff(glow,0,0,0,r*1.7,r*1.7,1,flash?.97:.5,flash?.95:.13,k);
      puff(glow,0,0,0,r*.57,r*.54,1,1,.94,k);
      if(flash)puff(glow,0,0,0,163,5,.83,.89,1,k*.8);
      for(let i=0;i<27;i++){
        const b=i*2.4+seed,d=(1-Math.exp(-a*7))*(23+i*2.1);
        puff(glow,Math.cos(b)*d,Math.sin(b)*d,6+d*(.67*Math.sin(i*3.26)+.21)-a*a*99,
          1.3+i%3,4+i%4,1,.78,flash?.94:.22,1-ramp(a,0,flash?.29:.54));
      }
    }
    if(frag){
      for(let i=0;i<15;i++){
        const b=i*2.4+seed,d=(1-Math.exp(-a*5))*(10+i*2.4);
        const u=ramp(a,0,.51),z=5+u*(9+i)+a*19;
        puff(dust,Math.cos(b)*d,Math.sin(b)*d,z,30+41*u,33+50*u,
          .32+.16*u,.266+.17*u,.22+.14*u,(1-ramp(a,.05,1.24))*.7);
      }
    }else if(type==='smokegrenade'){
      // The existing volumetric smoke renderer supplies the actual cloud.
      for(let i=0;i<7;i++){
        const t=i*2.4+seed;
        puff(dust,a*57*Math.cos(t),a*57*Math.sin(t),a*46,12+a*39,15+a*64,.72,.74,.73,.6*(1-ramp(a,.14,.44)));
      }
    }
  }
  return {update(frame){
    for(const m of all)m.count=0;
    if(!frame.classic){
      const {flying,bursts}=sceneCues(frame);
      for(const f of flying)projectile(f);
      for(const b of bursts)burst(b);
    }
    for(const m of all){
      m.visible=m.count>0;
      if(!m.visible)continue;
      m.instanceMatrix.needsUpdate=true;
      if(m.instanceColor)m.instanceColor.needsUpdate=true;
      if(m.geometry.attributes.tint)m.geometry.attributes.tint.needsUpdate=true;
    }
  },destroy(){
    for(const m of all){scene.remove(m);m.geometry.dispose();m.dispose();}
    glow.material.dispose();dust.material.dispose();body.dispose();
  }};
}
