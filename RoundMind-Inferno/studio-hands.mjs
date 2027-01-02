// RoundMind view model · cosmetic only. Units here are camera-space centimetres.
// No camera transforms, hit rays, observation data or replay rows are modified.
import * as T from './vendor/three.module.min.js';
import {viewAt} from './studio-camera.mjs';
const V=(x=0,y=0,z=0)=>new T.Vector3(x,y,z);
const Y=V(0,1,0), clamp=x=>Math.max(0,Math.min(1,x)), lerp=(a,b,x)=>a+(b-a)*x;
const smooth=x=>(x=clamp(x),x*x*(3-2*x));
const alpha=(t,a,b)=>smooth((t-a)/(b-a));
const around=(t,a,b,c,d)=>alpha(t,a,b)*(1-alpha(t,c,d));
const TAU=Math.PI*2;
const vertexShader=`
attribute vec4 paint;
varying vec4 coat;
varying vec3 normalEye, local, pos;
void main(){
  local=position; coat=paint;normalEye=normalMatrix*normal;
  pos=(modelViewMatrix*vec4(position,1.)).xyz;
  gl_Position=projectionMatrix*vec4(pos,1.);
}`;
const fragmentShader=`
varying vec4 coat;
varying vec3 normalEye,local,pos;
uniform vec3 team,sun,blast;
uniform float power;
uniform sampler2D grain;
void main(){
  vec3 n=normalize(normalEye),v=normalize(-pos);
  vec3 uvw=local;
  vec2 uv=uvw.xz+vec2(.72,-.47)*uvw.y;
  float facing=clamp(dot(n,v),0.,1.);
  float edge=pow(1.-facing,3.);
  vec3 tex=texture2D(grain,uv*.067).xyz-.5;
  vec3 patina=texture2D(grain,uv*.003).xyz-.5;
  float k=coat.w;
  bool fabric=k>1.5&&k<3.5,wood=k>3.5&&k<4.5;
  vec3 base=coat.r<0.?team:coat.rgb;
  if(k>4.5){ gl_FragColor=vec4(base,1.);return; }
  float grooves=0.;
  if(fabric){
    vec2 q=uv*52.;
    float weave=1.-smoothstep(1.,3.,length(fwidth(q)));
    grooves=weave*sin(q.x)*sin(q.y)*.08;
    base*=1.+grooves+.21*tex.z+.19*patina.x;
  } else if(wood){
    float band=sin((uvw.y+.42*uvw.x)*5.+4.*tex.g+patina.x*15.+sin(uvw.z*.3)*2.5);
    base*=1.+.09*band+.16*tex.x+patina.y*.24;
  } else {
    float abrasion=texture2D(grain,uv*vec2(.15,.004)).x;
    base+=vec3(.045*tex.z+.02*patina.r+.115*smoothstep(.72,.92,abrasion));
  }
  vec3 l=normalize(sun); n=normalize(n+tex*(fabric?.15:.043));
  vec3 r=reflect(-v,n);
  float sheen=k<.5?1.:k<1.5?.62:fabric?.18:.4;
  float diff=max(0.,dot(n,l));
  float spec=pow(max(0.,dot(normalize(l+v),n)),mix(13.,72.,sheen));
  float sky=smoothstep(-.5,.2,r.y);
  vec3 lit=base*(.55+.19*n.y+.68*diff)+base*vec3(.072,.10,.14);
  vec3 rim=mix(vec3(.35,.26,.19),vec3(.45,.68,1.),sky);
  float strip=pow(max(0.,1.-abs(r.y-.30)),12.);
  lit+=sheen*(rim*(.09*sky+.22*strip)+vec3(.76,.65,.52)*spec*.61);
  lit+=rim*edge*(.14+.39*sheen);
  vec3 d=blast-pos;
  lit+=vec3(1.,.44,.16)*power*(.16+.84*max(dot(n,normalize(d)),0.))/(1.+.006*dot(d,d));
  gl_FragColor=vec4(lit,1.);
}`;

// Each moving assembly is batched once. Rounded edges receive actual normals
// so specular highlights travel across bevels as the model rotates.
const dark='#111518',black='#192127',slate='#30383d',iron='#41484b',steel='#626975',
  brass='#c28d42',silver='#b9bec6',gum='#242527',ochre='#d98937',cloth='#52483b',leather='#38332d',
  optic='#103944',bark='#81452a',burnt='#532c1c',team='team';
const palette=new Map();
function parts(){
 const pos=[],norm=[],paint=[],index=[];
 function add(g,c,x=0,y=0,z=0,s=1){
   if(!palette.has(c))palette.set(c,c===team?[-1,0,0]:new T.Color(c).convertLinearToSRGB().toArray());
   const rgb=palette.get(c),i0=pos.length/3,a=g.attributes.position,b=g.attributes.normal;
   for(let i=0;i<a.count;i++){
     pos.push(a.getX(i)+x,a.getY(i)+y,a.getZ(i)+z);
     norm.push(b.getX(i),b.getY(i),b.getZ(i));paint.push(rgb[0],rgb[1],rgb[2],s);
   }
   const ix=g.index;
   for(let i=0;i<(ix?.count??a.count);i++)index.push(i0+(ix?ix.getX(i):i));
   g.dispose();
 }
 function box(c,x,y,z,w,h,d,r=.08,rx=0,ry=0,rz=0,s=1){
   r=Math.min(r,w*.47,h*.47,d*.47);
   let g;
   if(r<.026)g=new T.BoxGeometry(w,h,d);
   else {
     g=new T.BoxGeometry(2,2,2,3,3,3);
     const p=g.attributes.position,n=g.attributes.normal,N=V();
     for(let i=0;i<p.count;i++){
       const x=p.getX(i),y=p.getY(i),z=p.getZ(i);
       N.set(Math.round(x),Math.round(y),Math.round(z)).normalize();
       p.setXYZ(i,Math.sign(x)*(w*.5-r)+N.x*r,Math.sign(y)*(h*.5-r)+N.y*r,Math.sign(z)*(d*.5-r)+N.z*r);
       n.setXYZ(i,N.x,N.y,N.z);
     }
   }
   if(rx)g.rotateX(rx);if(ry)g.rotateY(ry);if(rz)g.rotateZ(rz);
   add(g,c,x,y,z,s);
 }
 function oval(c,x,y,z,w,h,d,rx=0,ry=0,rz=0,s=2){
   add(new T.SphereGeometry(1,16,11).scale(w*.5,h*.5,d*.5).rotateX(rx).rotateY(ry).rotateZ(rz),c,x,y,z,s);
 }
 function tube(c,a,b,w,h=w,s=1,n=16){
   const A=V(...a),B=V(...b),D=B.clone().sub(A),p=A.lerp(B,.5);
   const g=new T.CylinderGeometry(h*.5,w*.5,D.length(),n);
   add(g.applyQuaternion(new T.Quaternion().setFromUnitVectors(Y,D.normalize())),c,p.x,p.y,p.z,s);
 }
 function ring(c,x,y,z,r,w,ry=0,rx=0,s=0){
   add(new T.TorusGeometry(r,w,7,24).rotateY(ry).rotateX(rx),c,x,y,z,s);
 }
 function end(){
   const g=new T.BufferGeometry();
   for(const [k,a,len] of [['position',pos,3],['normal',norm,3],['paint',paint,4]])
     g.setAttribute(k,new T.Float32BufferAttribute(a,len));
   g.setIndex(index);return g;
 }
 return {add,box,oval,tube,ring,end};
}

export function variant(name,kind){
 const w=String(name||'').toLowerCase().replace(/[\s_-]/g,'');
 if(kind==='blade')return 'blade';
 if(kind==='pack')return 'pack';
 if(kind==='utility')return /molotov/.test(w)?'bottle':/flash/.test(w)?'flash':/smoke/.test(w)?'smoke':/incend|incgrenade|fire/.test(w)?'fire':/decoy/.test(w)?'decoy':'frag';
 if(kind==='pistol')return /usps/.test(w)?'quiet':/eagle|revolver/.test(w)?'heavy':'pistol';
 if(kind==='scope')return 'scope';
 if(kind==='rifle')return /ak47/.test(w)?'wood':/m4a1s/.test(w)?'silent':/mp9|mac10|p90|mp5|mp7|ump|ppbizon/.test(w)?'compact':'rifle';
 return 'empty';
}
function buildGun(id){
 const base=parts(),slide=parts(),mag=parts();
 const {box,tube,ring}=base;
 const short=['quiet','pistol','heavy'].includes(id),silenced=id==='quiet'||id==='silent',
   scope=id==='scope',ak=id==='wood',sub=id==='compact';
 const muzzle=short?(silenced?-32:id==='heavy'?-20:-16.8):sub?-37:scope?-63:silenced?-65:-52;
 const y=short?3.22:2.65;
 const barrel=(c,ya,a,b,w,h=w,s=0)=>tube(c,[0,ya,a],[0,ya,b],w,h,s,22);
 const pin=(x,y,z,r=.46)=>{
   tube(steel,[x,y,z],[x-.14,y,z],r,r,0);
   tube(dark,[x-.13,y,z],[x-.17,y,z],r*.6,r*.6,1,6);
 };
 function badge(b,x,y,z,n=3){
   for(let k=0;k<n;k++)b(ochre,x,y,z+k*.45,.05,.87,.23,.01,-.43);
 }
 box(gum,0,-4.3,.48,3.5,11.9,5.4,.62,.18,0,0,2);
 for(let i=0;i<7;i++)box(black,-1.66,-1.2-i*.95,.1+.17*i,.32,.38,4.2,.07,.04);
 box(black,0,-2.5,-4.11,1.24,.53,4.45,.12);
 box(black,0,-.82,-6.2,1.3,3.9,.64,.17,.22);
 box(dark,0,-.72,-3.92,.77,2.66,.77,.27,.32);
 if(short){
   const heavy=id==='heavy',w=heavy?4.46:3.82, l=heavy?23.1:19.8;
   box(black,0,.55,-4.6,3.78,2.12,15.1,.49);
   box(slate,0,1.38,-5.9,3.99,.48,17,.11);
   for(let i=0;i<4;i++)box(gum,0,.09,-9.23-i*.81,3.86,.52,.51,.08);
   const b=slide.box;
   b(heavy?'#707278':iron,0,3.22,3.34-l*.5,w,3.23,l,.47);
   b(slate,0,4.81,3.34-l*.5,w-.83,.22,l-.72,.07);
   b(black,0,3.23,3.4,2.95,2.18,.23,.22);
   b(dark,0,3.28,3.53,1.26,.5,.17,.06);
   b(gum,0,4.87,-6,3.41,.16,4.53,.04);
   b(steel,0,4.96,-5.98,3.21,.09,4.23,.02);
   b(dark,0,5.04,1.68,w+.21,.45,1.62,.11);
   for(const side of [-1,1]){
     b(black,side*1.26,5.57,1.97,1.37,1.02,1.23,.14);
     slide.tube('#b9dcc1',[side*1.18,5.55,2.58],[side*1.18,5.55,2.63],.45,.45,5);
     for(let k=0;k<8;k++)b(black,side*w*.5,3.11,2.11-k*.59,.15,2.2,.29,.03,-.2);
     for(let k=0;k<5;k++)b(slate,side*w*.5,3.13,5.28-l+k*.59,.12,2,.31,.03,-.2);
   }
   b(black,0,5.36,4.78-l,1,1.02,1.43,.15);
   b('#df9750',0,5.54,5.51-l,.51,.42,.08,.02,0,0,0,5);
   b('#282e33',-w*.5,3.48,-7.32,.09,1.17,6.5,.02);
   badge(b,-w*.5-.07,3.48,-5.72);
   for(let i=0;i<8;i++)b(steel,-w*.5-.07,3.32,-10+i*.41,.06,.43+(i%3)*.1,.21,.01);
   box(iron,-2,.72,-3.03,.55,.62,4.82,.13);
   for(let i=0;i<5;i++)box(slate,-2.34,.84,-1.01-i*.37,.21,.44,.21,.03);
   pin(-1.94,.4,-5.94);
   mag.box(slate,0,-10.43,1.54,3.94,1.07,5.8,.19,.16);
   barrel(black,y,-9,muzzle,1.95);
 }else{
   box(black,0,.63,-7.78,4.93,3.94,24.8,.43);
   box(ak?slate:iron,0,3,-7.24,4.66,3.41,26.53,.52);
   box(black,0,4.59,-8.44,3.89,.72,22.18,.21);
   box(gum,-2.4,2.86,-10.12,.16,1.67,14,.05);
   slide.box(steel,-2.58,2.96,-8.15,.43,1.31,6,.12);
   slide.tube(slate,[-2.67,3.1,-6.3],[-4.08,3.1,-6.3],.72,1.4);
   box(slate,-2.43,.53,-7.16,.17,1.21,7.12,.08);
   for(let i=0;i<3;i++)pin(-2.44,1.33,-1-i*6.4);
   pin(-2.48,.33,1.8,1.09);
   badge(box,-2.55,.56,-7.46);
   box(ak?bark:slate,0,1.42,9.02,4.25,5.1,9.41,.66,0,0,0,ak?4:1);
   box(ak?burnt:gum,0,.08,17.65,4.8,7.7,10.9,.58,.13,0,0,ak?4:1);
   box(black,0,-.77,23.14,5.26,9.16,1.13,.4);
   for(let i=0;i<4;i++)box(iron,-2.28,1.8,7+i*.64,.37,2.46,.26,.08,.24);
   const fore=sub?-23:-29,len=sub?9:19;
   box(ak?bark:slate,0,1.49,fore,5.14,4.74,len,.53,0,0,0,ak?4:1);
   box(ak?burnt:gum,0,3.38,fore,4.14,2.61,len+.08,.68,0,0,0,ak?4:1);
   for(let i=0;i<(sub?4:8);i++){
     let z=fore+len*.5-i*1.95-1.42;
     box(black,0,3.1,z,4.84,1.09,1.23,.17);
     if(!ak)box(iron,0,1.36,z,5.31,1.03,1.24,.17);
   }
   barrel(iron,y,-21,muzzle,2.08);
   barrel(black,y,fore-len*.5-1.53,fore-len*.5,3.86);
   if(ak){
     barrel(iron,4,-20,-40,2.1);
     tube(black,[0,2.93,-42],[0,4,-39],2.4);
     box(black,0,5,-18,3.41,1.65,6.72,.15);
     box(slate,0,6.06,-17.43,2.89,.72,5.24,.12,.13);
     for(let i=0;i<6;i++){
       box(iron,0,6.18+i*.079,-18.7+i*.64,3.49,.33,.21,.07);
       box(iron,0,5.03,-10.33+i*1.78,3.14,.27,.69,.07);
     }
     box(iron,0,4.91,-3.02,3.71,.34,3.64,.14);
     for(let i of [-1,1])box(black,i*1.06,6.82,-14.94,1.12,1.1,1,.17);
   }else{
     box(black,0,5,-9.74,4.54,.63,22.18,.16);
     for(let i=0;i<17;i++)box(iron,0,5.53,.61-i*1.23,4.33,.56,.77,.12);
   }
   if(scope){
     box(gum,0,6.56,-9.21,4,1.9,15,.26);
     barrel(black,9.37,2,-23,4.21);
     for(let z of [-2,-14]){
       box(slate,0,7.67,z,4.17,4.61,2.02,.34);
       barrel(iron,9.37,z+1,z-1,5.16);
       pin(-2.06,7.64,z);
     }
     tube(black,[0,10,-7],[0,13,-7],3.67);
     tube(iron,[0,12.1,-7],[0,12.66,-7],4.26);
     tube(black,[-1.46,9.4,-7],[-4.41,9.4,-7],3.44);
     tube(steel,[-3.44,9.4,-7],[-4.04,9.4,-7],3.86);
     barrel(slate,9.37,-19,-26,4.29,7.08);
     barrel(black,9.37,-26,-31,7.11);
     barrel(slate,9.37,-.55,3,5.16,6.33);
     barrel(black,9.37,3,7.31,6.41);
     for(let i=0;i<3;i++)barrel(iron,9.37,4+i*.82,4.36+i*.82,6.67);
     barrel(optic,9.37,7.31,7.51,5.63);
     ring(black,0,9.37,7.66,2.97,.43);
     ring(steel,0,9.37,7.73,2.58,.1);
     base.oval('#28617a',-.16,9.65,7.59,4.32,4.32,.43,0,0,0,0);
     base.oval('#6397a4',-.72,10.42,7.74,1.65,.74,.19,0,0,.46,0);
   }else{
     box(black,0,4.43,sub?-28:-44,1.86,4.33,2.4,.24);
     ring(black,0,6.42,sub?-28:-44,1.57,.33);
     box(slate,0,5.83,sub?-28:-44,.57,1.8,1,.09);
     if(!ak)box(dark,0,6.33,-.14,3.88,1.1,2.85,.14);
     if(!ak)ring(black,0,7.78,.43,1.2,.47);
   }
   mag.box(slate,0,-6,-11.69,4.14,11,7.52,.44,ak?.26:.09);
   mag.box(iron,0,-13.37,ak?-14.39:-12.46,4.1,5.28,7.18,.47,ak?.53:.16);
   mag.box(black,0,-15.46,ak?-15.72:-12.88,4.46,1.36,7.53,.28,ak?.53:.16);
   for(let i=0;i<4;i++)mag.box(black,-2.07,-6,-14.37+i*1.76,.27,8.71,.69,.11,ak?.26:.09);
 }
 const outer=silenced?4.5:short?1.95:3;
 if(silenced){
   barrel(gum,y,muzzle+14,muzzle,outer);
   for(let i=0;i<6;i++)barrel(slate,y,muzzle+12.4-i*.52,muzzle+12.66-i*.52,outer+.18);
 }else if(!short){
   barrel(black,y,muzzle+5.18,muzzle,outer);
   for(let i=0;i<3;i++)barrel(iron,y,muzzle+1.01+i*1.2,muzzle+1.37+i*1.2,outer+.11);
 }
 ring(black,0,y,muzzle,outer*.46,.16);
 barrel(dark,y,muzzle,muzzle-.05,outer*.77);
 return {body:base.end(),slide:slide.end(),mag:mag.end(),muzzle:[0,y,muzzle],short,silenced};
}

function accessory(id){
 const g=parts(),{add,box,tube,oval,ring}=g;
 const vertical=(c,r,y1,y2,w=r,s=1)=>tube(c,[0,y1,0],[0,y2,0],r,w,s,24);
 if(id==='blade'){
   box(black,0,-3.4,0,3.46,13.1,4.2,.92);
   for(let i=0;i<10;i++)box(slate,0,-8.74+i*1.13,0,3.55,.53,4.37,.24);
   box(gum,0,2.46,0,4.01,1.62,9.63,.51);
   box(iron,0,2.65,-3.81,4.26,1.49,2,.4);
   const levels=[[3,-2.5,2.7],[7,-2.62,2.46],[17,-2.54,2.15],[21,-2.3,1.36],[24,-1.4,-1.39]];
   for(const s of [-1,1])for(let i=0;i<levels.length-1;i++){
     const facet=([y,z,q])=>[[s*.26,y,z],[s*.34,y,z*.56+q*.44],[0,y,q]];
     const a=facet(levels[i]),b=facet(levels[i+1]);
     for(let j=0;j<2;j++){
       const f=[a[j],b[j],b[j+1],b[j+1],a[j+1],a[j]];
       const face=new T.BufferGeometry();
       face.setAttribute('position',new T.Float32BufferAttribute((s>0?f:f.reverse()).flat(),3));face.computeVertexNormals();
       add(face,j?'#a4a5a0':'#535e68',0,0,0,0);
     }
   }
   for(let i=0;i<6;i++)box(slate,0,4.32+i*1.14,-2.68,.51,.74,.86,.06,.43);
   box(ochre,0,3.53,0,.85,.42,4,.04);
 }else if(id==='pack'){
   box(cloth,0,1,0,13,15,6,.86,0,0,0,3);
   box(gum,0,1,3.4,8.76,14,2,.63);
   box(optic,0,5.16,4.44,7,2.21,.6,.17);
   for(let i=0;i<12;i++)box(iron,i%3*2.14-2.14,2.7-2*(i/3|0),4.54,1.78,1.53,.8,.09);
 }else if(id==='bottle'){
   vertical('#4c4725',6.53,-6.5,5,6.53,0);vertical('#42381c',6.61,5,8.6,2.43,0);
   vertical('#4f4826',2.46,8.5,15,2.36,0);vertical('#65582a',3.1,13.67,15);
   vertical('#bb9b68',6.73,-3.7,1.34,6.73,3);
   box(cloth,0,15.78,0,2.88,4.68,3.21,.7,.33,.04,.13,3);
   box('#a87c45',0,15.87,-3.63,2.02,1.09,7.28,.53,-.46,.13,.04,3);
 }else{
   const band={frag:'#d39144',flash:'#bbdec2',smoke:'#d8883c',decoy:'#55999b',fire:'#da4934'}[id];
   if(id==='frag'){
     oval('#555631',0,.02,0,8.3,9.48,8.35,0,0,0,1);
     vertical(band,7.88,1.5,2.07,7.45);vertical(black,4.3,3.71,4.86);
   }else{
     const shell=id==='fire'?'#95382c':id==='smoke'?'#7e817a':'#303b3f';
     vertical(shell,5.67,-5.72,5.18);vertical(slate,6,-5.77,-5.14);
     vertical(black,5.79,4.5,5.42);vertical(band,5.78,3.35,4.38);vertical(band,5.78,1.33,1.58);
     if(id==='flash'){
       for(let i=0;i<8;i++)for(let j=0;j<4;j++){
         const a=i*TAU/8,r=2.89;
         box(black,Math.sin(a)*r,2.47-2.14*j,Math.cos(a)*r,1.14,1.19,.18,.08,0,a);
       }
     }else{
       for(let k=0;k<6;k++)box(gum,-.94+k*.37,2.35,2.87,.17,.76,.23,.03);
     }
   }
   vertical(gum,3.69,4.81,6.56);box(iron,0,6.29,.24,3,2.42,4.98,.25);
   box(slate,1.57,4.48,2.46,1.43,6.62,.76,.21,-.25);
   tube(steel,[-1.94,6.56,1.26],[2.2,6.56,1.26],.52);
   ring(silver,-2.19,5.63,1.98,1.7,.17,1.08,.19);
 }
 return {body:g.end()};
}

// Fingers wrap the grip or open during follow-through. Finger pads, knuckle
// plates, cuff and stitched palm share a single mesh for each grip.
function glove(style){
 const g=parts(),{oval,tube,box}=g;
 const s=style==='grip'||style==='release'?1:-1;
 const open=style==='release'||style==='guard',hold=style==='hold';
 const pt=(x,y,z)=>[s*x,y,z];
 function segment(a,b,w,tint=leather,r=w){
   tube(tint,a,b,w,r,2,12);
   oval(tint,...b,r,r,r,0,0,0,2);
 }
 oval(gum,...pt(2.69,-4,1),5.69,9.06,9.9,-.08,0,.18*s);
 oval(leather,...pt(3.38,-4.28,1.04),5.44,9.72,9.74,-.09,0,.16*s);
 oval(cloth,...pt(4.63,-4.03,1.3),3.37,8.44,7.33,.14,-.23*s,.21*s,3);
 oval(gum,...pt(5.24,-3.12,1.21),2.46,5.44,5.33,.13,.25*s,.23*s,3);
 for(let i=0;i<4;i++){
   const y=-1.08-1.92*i, z=-1.88+i*.26;
   const w=2.26-i*.115;
   const origin=pt(4.12-i*.06,y,z),knuckle=pt(4.67-i*.25,y+.06,z-.42);
   oval(gum,...knuckle,w*1.19,w*1.06,w*1.43,.18*s,.31*s,0,2);
   box(iron,...pt(5.73-i*.21,y+.05,z-.2),.58,w*.61,w*.9,.23,.11,.22*s,.12*s,2);
   const bend=pt(open?4.51-i*.35:2.39,y+(open?1.31-i*.75:.1),z-(i===0?2.84:2.21));
   const mid=pt(open?3.61-i*.66:0,y+(open?2.16-i*1.28:.08),z-(open?5.14-i*.24:2.43));
   const tip=pt(open?2.65-i*.83:-2.32,y+(open?2.73-i*1.38:-.22),z-(open?6.65-i*.31:.6));
   segment(origin,bend,w,cloth,w*.95);segment(bend,mid,w*.95,leather,w*.94);segment(mid,tip,w*.94,gum,w*.93);
   tube(black,bend,V(...bend).lerp(V(...mid),.1).toArray(),w*1.014,w*1.004,2);
 }
 const thumb=pt(.22,-.95,2.49);
 segment(pt(2.87,-2.55,3.59),thumb,3.67,leather,3.08);
 const end=pt(open?-2.41:hold?1.13:-2.41,open?2.63:hold?.44:-1.14,open?-1.39:hold?-3.78:.08);
 segment(thumb,end,2.72,cloth,2.33);
 if(!open&&!hold)segment(end,pt(-2.68,-1.37,-2.53),2.35,leather,1.99);
 const start=pt(2.64,-5.84,2.66),wrist=pt(5.66,-8.33,6.21);
 tube(gum,start,wrist,8.87,8.24,2);
 tube(black,pt(4.18,-7.08,4.36),wrist,9.21,9.47,2);
 tube(team,pt(4.86,-7.66,5.17),pt(5.11,-7.86,5.49),9.58,9.59,3);
 box(slate,...pt(7.35,-5.24,4.62),3.39,1.49,3.26,.42,.24,.24*s,-.79*s,2);
 return g.end();
}
function brace(){
 const g=parts(),{oval,box,tube}=g;
 const bone=(c,a,b,w,h=w)=>{
   tube(c,a,b,w,h,2);
   oval(c,...b,h,h,h,0,0,0,2);
 };
 // Support hand under the fore-end. Thumb rides over the side, with all four
 // finger chains following the handguard instead of a second vertical fist.
 oval(gum,-3,-1.93,.56,6.21,6.18,10.87,.32,.13,.09);
 oval(cloth,-4.42,-1.79,.59,4.32,5.11,9.75,.34,.13,0,3);
 for(let i=0;i<4;i++){
    const z=3-i*2.14,y=-1.61+(.57-i*.12);
    bone(cloth,[-4.63,y,z],[-3.33,-3.12,z-.15],2.33);
    bone(leather,[-3.33,-3.12,z-.15],[-.53,-3.64,z-.21],2.21);
    bone(gum,[-.53,-3.64,z-.21],[2.59,-1.84,z-.3],2.05);
    bone(black,[2.59,-1.84,z-.3],[3.42,.25,z-.42],1.79);
    box(gum,-5.89,y-.25,z,.83,2.12,1.81,.37,.17,0,-.41,2);
    box(slate,-6.24,y-.15,z,.37,1.37,1.14,.15,.12,0,-.43,2);
 }
 bone(leather,[-4.81,-2.2,4.49],[-4.42,1.89,2.46],3.55,3.29);
 bone(cloth,[-4.42,1.89,2.46],[-3.51,2.61,-.49],3.29,2.68);
 bone(leather,[-3.51,2.61,-.49],[-3.46,2.81,-3.49],2.74,2.42);
 box(gum,-4.91,2.88,.34,1.17,1.71,2.46,.47,.38,.26,.12,2);
 tube(leather,[-3.6,-1.32,2],[-6.22,-6.23,5.79],7.6,8.45,2);
 tube(black,[-5.28,-4.48,4.45],[-6.22,-6.23,5.79],8.38,8.91,2);
 tube(team,[-5.59,-5.05,4.89],[-5.75,-5.33,5.11],8.78,8.86,3);
 box(gum,-7.85,-2.78,5.08,3.14,1.86,3.52,.42,.38,.11,.88,2);
 for(let i=0;i<3;i++)box(slate,-8.23,-2.1,4.06+i*.56,1.41,.81,.37,.08,.38,.11,.88,2);
 return g.end();
}
function sleeve(){
 const g=parts();
 // The sleeve deforms only along its length; wrist and elbow are constrained
 // to the glove and a separate point below the bottom border respectively.
 const rings=[[0,4.58],[.07,4.88],[.09,5.51],[.2,5.78],[.25,5.31],[.31,5.92],[.42,6.03],
   [.46,5.76],[.52,6.38],[.69,6.5],[.77,6.18],[.81,6.67],[.98,6.66],[1,6.2]];
 const position=[],index=[],N=20;
 for(let j=0;j<rings.length;j++)for(let i=0;i<N;i++){
   const [a,r]=rings[j],t=i*TAU/N;
   const k=a*27,radius=a<=.25?4.51:r+.28*Math.sin(t*5+k*.21)+.09*Math.sin(t*11-k);
   position.push(radius*Math.cos(t),k+.53*Math.sin(t*2+k*.23),radius*Math.sin(t));
   if(j){
     let id=j*N+i,next=j*N+(i+1)%N;index.push(id-N,id,next,next,next-N,id-N);
   }
 }
 const mesh=new T.BufferGeometry();mesh.setAttribute('position',new T.Float32BufferAttribute(position,3));
 mesh.setIndex(index);mesh.computeVertexNormals();g.add(mesh,'#363636',0,0,0,3);
 g.tube(gum,[0,-1,0],[0,1.1,0],9.37,9.85,3);
 g.tube(black,[0,1,0],[0,6.1,0],10.32,11.82,3);
 for(let i=0;i<5;i++)g.tube('#393639',[0,1.37+i*.64,0],[0,1.53+i*.64,0],10.69+i*.19,10.77+i*.19,3);
 g.tube('#272726',[0,5.73,0],[0,6.26,0],11.99,12.07,3);
 g.tube('#3f4345',[0,5.89,0],[0,6.05,0],12.26,12.28,3);
 return g.end();
}
function casing(){
 const g=parts();
 g.tube(brass,[0,-1.45,0],[0,1.4,0],1.16,.94,0);
 g.tube('#ce9d58',[0,-1.71,0],[0,-1.46,0],1.28,1.28,0);
 g.tube(burnt,[0,1.4,0],[0,1.43,0],.82);
 return g.end();
}

// Drawing a different item is cued only when successive real player samples
// record a switch. A gap or a round start does not manufacture a switch.
function equipAge(p,frame,tick,rate){
 if(!frame.cinematicMotion||!p.highRate||!frame.replay?.camera)return Infinity;
 const now=Math.floor(tick);
 for(let t=now-1;t>tick-rate*.31-1;t--){
    const prev=viewAt(frame.replay,p.id,t);
    if(!prev?.weapon)break;
    if(prev.weapon!==p.weapon)return (tick-t-1)/rate;
 }
 return Infinity;
}
const gunKinds=['quiet','heavy','pistol','rifle','silent','scope','compact','wood'];
// All motion is a closed-form function of the event age so reverse scrubbing,
// pause, slow motion and frame export give the very same pose.
export function cameraPose(pose,p,tick,rate=64,frame={}){
 if(!p||p.alive===false||!pose||pose.defuse||frame.observing||frame.observation_mode==='player_observation'||frame.dual||frame.classic)return null;
 const preview=!!pose.preview;
 const age=preview?Infinity:pose.shotAge??Infinity,thrown=preview?Infinity:pose.throwAge??Infinity;
 const activeThrow=thrown<.56&&!preview;
 const wind=preview?0:pose.windup||0,swing=preview?0:pose.swing||0;
 const holding=activeThrow?thrown<.36:(wind>0||swing>0);
 const id=holding?variant(pose.throwName||p.weapon,'utility'):variant(age<.17?pose.shotName||p.weapon:p.weapon,pose.weapon);
 if(id==='empty')return null;
 const gun=gunKinds.includes(id),pistol=['pistol','heavy','quiet'].includes(id),rifle=gun&&!pistol;
 const blade=id==='blade',scope=id==='scope',pack=id==='pack';
 const t=tick/rate;
 const phase=pose.phase||0,run=(pose.run||0)*(pose.walk?.61:1),step=Math.sin(phase)*run;
 const shake=(pose.bob||0)*.36,turn=pose.turn||0;
 const u=pose.inspecting?clamp(pose.inspectPhase??frame.inspectProgress??.36):0;
 const inspect=around(u,0,.24,.77,1),tilt=around(u,.22,.5,.61,.87);
 const r=pose.reload?(pose.reloadPhase??.33):0;
 const reload=around(r,0,.18,.77,1), mag=around(r,.16,.35,.43,.64);
 const pull=around(r,.66,.718,.738,.79);
 const burst=clamp(((pose.burst||1)-1)/5);
 const kick=gun&&age<.32?(.49+.51*alpha(age,-.008,.026))*(pose.recoil||0)*(pose.shotPower||1):0;
 const counter=gun?(pose.recover||0)*(pose.shotPower||1):0;
 const bounce=kick*(1+.1*burst)-.14*counter;
 const swap=(preview||holding||age<.22||inspect||reload)?Infinity:equipAge(p,frame,tick,rate);
 const draw=1-alpha(swap,0,.217),seat=around(swap,.151,.217,.217,.289);
 const decay=activeThrow&&thrown>=.36?1-alpha(thrown,.36,.56):0;
 let x=rifle?14.3:pistol?13.1:blade?16.1:pack?9.6:14.8;
 let y=rifle?(scope?-18.55:-16.8):pistol?-16.82:blade?-17.52:pack?-18.1:-17.35;
 let z=rifle?(scope?-39:-33):pistol?-42:blade?-43:-41;
 let pitch=rifle?.127:pistol?.136:blade?-1.14:.07;
 let yaw=rifle?.23:pistol?.291:blade?.39:.17;
 let roll=blade?.09:-.01;
 const move=(1-inspect)*(1-.67*reload);
 x+=move*(step*.83-turn*1.1)+.44*kick;
 y+=move*(shake+.16*Math.sin(t*2.49)+.43*(pose.air||0))+bounce*(rifle?1.24:1.93);
 z+=move*(.32*Math.sin(phase*2)*run)+bounce*(rifle?4.5:3.58);
 pitch+=bounce*(rifle?.097:.223)+step*.009*move;
 yaw+=.01*move*Math.cos(phase)*run-.013*kick;
 roll+=.04*move*step-bounce*.085;
 // Ease the rising weapon to a stop without moving the player's crosshair.
 if(draw||seat){
   x+=3.2*draw;y+=-21*draw+seat*.68;z+=4.7*draw;
   pitch+=-.31*draw+.027*seat;yaw+=.18*draw;roll+=.53*draw-.03*seat;
 }
 if(inspect){
   // Raise, roll to reveal the off-side, check the sight and return to grip.
   x=lerp(x,rifle?12.48:blade?14.7:pistol?6.1:3.11,inspect)-tilt*(rifle?4:2.5);
   y=lerp(y,rifle?(scope?-10:-6.55):blade?-10:pistol?-5:-2.15,inspect)+1.2*tilt;
   z=lerp(z,rifle?-44:blade?-35:-33,inspect)+3*tilt;
   pitch=lerp(pitch,rifle?.022:blade?-.83:pistol?.28:-.24,inspect)-tilt*(blade?-.48:.24);
   yaw=lerp(yaw,rifle?1:blade?1.13:pistol?1.32:.51,inspect)-tilt*(rifle?.45:blade?.57:.55);
   roll=lerp(roll,blade?.25:-.41,inspect)+tilt*(blade?-.86:1.12);
 }
 x-=reload*3;y+=reload*3.49-mag*2.67;z+=reload*1.84+pull*1.28;
 yaw+=.23*reload;roll+=.61*reload;pitch+=.11*reload-.06*mag;
 if(holding){
   // Negative attack, ballistic swing and a downward sweep after release.
   const follow=activeThrow?alpha(thrown,0,.30):0;
   const over=activeThrow?around(thrown,0,.064,.072,.24):0;
   x+=wind*10.87-swing*5.4-over*7.81+follow*4.31;
   y+=wind*5.94+swing*13.65+over*3.51-follow*37;
   z+=wind*10.72-swing*14.66-over*5.8+follow*16;
   pitch+=.88*wind-.62*swing-.86*follow;
   yaw+=.51*wind+.25*swing;
   roll+=-.41*wind+.37*swing+.5*over;
 }else y-=decay*20*(1-draw);
 const release=activeThrow&&thrown<.36;
 const kickSlide=gun&&age<.11?around(age,-.006,.016,.025,.097):pull;
 const flash=gun&&age<.059?(1-alpha(age,.007,.059))*(pose.shotPower||1):0;
 return {id,gun,pistol,rifle,x,y,z,pitch,yaw,roll,age,thrown,wind,release,inspect,reload,mag,pull,step,
   slide:kickSlide*(pistol?2.63:3.44),flash,hidden:release||activeThrow&&pose.weapon==='utility'&&thrown<.5};
}

const gasVertex=`varying vec2 uv0;void main(){uv0=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`;
const gasFragment=`
 varying vec2 uv0;uniform float energy,age,kind;uniform sampler2D grain;
 void main(){
   vec2 p=uv0;
   float n=texture2D(grain,(p+vec2(.7,.4)*age)*.061).r;
   float r=length(p);
   float edge=1.-smoothstep(.54,.98,r);
   if(kind<.5){
     float a=atan(p.y,p.x+.0001)+age*8.;
     float ray=pow(max(0.,cos(4.*a+r*.96+2.7*n)),8.);
     float shape=r/(.29+.35*ray+.17*n+.13*sin(a*9.+3.*n));
     float flame=1.-smoothstep(.05,1.13,shape);
     float haze=pow(max(0.,1.-r),4.);
     vec3 c=mix(vec3(1.,.22,.034),vec3(1.,.94,.71),flame*flame);
     gl_FragColor=vec4(c,edge*energy*(flame+.82*haze));
   }else{
     float f=texture2D(grain,p*.024+vec2(.45,age*.25)).g;
     float mist=smoothstep(.13,.72,f*.66+n*.34);
     gl_FragColor=vec4(vec3(.75,.80,.84),energy*.42*edge*mist*(1.-r*.5));
   }
 }`;
export function handsView(){
 const size=128,pixels=new Uint8Array(size*size*4);
 let state=532409;
 for(let i=0;i<pixels.length;i++){
    state=(Math.imul(1103515245,state)+12345)>>>0;pixels[i]=state>>>24;
 }
 const grain=new T.DataTexture(pixels,size,size,T.RGBAFormat);
 grain.wrapS=grain.wrapT=T.RepeatWrapping;grain.generateMipmaps=true;
 grain.minFilter=T.LinearMipMapLinearFilter;grain.magFilter=T.LinearFilter;grain.needsUpdate=true;
 const uniforms={grain:{value:grain},team:{value:new T.Color()},sun:{value:V()},blast:{value:V()},power:{value:0}};
 const material=new T.ShaderMaterial({vertexShader,fragmentShader,uniforms});
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(58,1,.1,240),models=new Map(),geo=new Set();
 let active,disposed=false;
 function mesh(geometry,parent,mat=material){
   geo.add(geometry);const obj=new T.Mesh(geometry,mat);obj.frustumCulled=false;parent.add(obj);return obj;
 }
 function group(parent){
   const obj=new T.Group();parent.add(obj);return obj;
 }
 const world=group(scene),root=group(world),right=group(root),left=group(root);
 const fingers=mesh(glove('grip'),right),open=mesh(glove('release'),right);
 const support=mesh(glove('hold'),left),guard=mesh(glove('guard'),left),braced=mesh(brace(),left);
 const clothMesh=sleeve(),arms=[mesh(clothMesh,world),mesh(clothMesh,world)];
 const shell=mesh(casing(),world),plane=new T.PlaneGeometry(1,1);
 const haze=[0,1,2].map(i=>{
   const mat=new T.ShaderMaterial({vertexShader:gasVertex,fragmentShader:gasFragment,depthWrite:false,
     transparent:true,blending:i?T.NormalBlending:T.AdditiveBlending,
     uniforms:{grain:{value:grain},age:{value:0},energy:{value:0},kind:{value:i}}});
   const m=mesh(plane,world,mat);m.renderOrder=i?2:3;return m;
 });
 function model(id,gun){
   let model=models.get(id);
   if(model)return model;
   const kit=gun?buildGun(id):accessory(id);
   const object=group(root);model={object,muzzle:kit.muzzle,silenced:kit.silenced};
   for(const k of ['body','slide','mag'])if(kit[k])model[k]=mesh(kit[k],object);
   models.set(id,model);return model;
 }
 function arm(i,hand,x,k){
   const wrist=(i&&braced.visible?V(-6.22,-6.23,5.79):V(i?-5.66:5.66,-8.33,6.21)).applyMatrix4(hand.matrix).applyMatrix4(root.matrix);
   const d=V(x,-37,-6).sub(wrist);
   const m=arms[i];m.position.copy(wrist);
   m.scale.set(k,d.length()/27,k);
   m.quaternion.setFromUnitVectors(Y,d.normalize());
 }
 function draw(renderer,aspect,pose,p,tick,rate=64,frame={}){
   if(disposed||!(aspect>0))return;
   const d=cameraPose(pose,p,tick,rate,frame);if(!d)return;
   if(active)active.object.visible=false;
   const item=active=model(d.id,d.gun);
   item.object.visible=!d.hidden;
   if(item.slide)item.slide.position.z=d.slide;
   if(item.mag)item.mag.position.set(-2.19*d.mag,-22*d.mag,2.34*d.mag);
   const {x,y,z,pitch,yaw,roll,pistol,rifle,wind,inspect,step,age}=d;
   const knife=d.id==='blade',pack=d.id==='pack',holding=!d.gun&&!knife&&!pack;
   const scaling=clamp(aspect/1.32);
   camera.aspect=aspect;camera.updateProjectionMatrix();
   root.position.set(x*scaling,y,z-(1-scaling)*6);
   root.rotation.set(pitch,yaw,roll,'YXZ');
   root.updateMatrix();
   fingers.visible=!d.release;open.visible=d.release;
   guard.visible=knife||holding;braced.visible=rifle;support.visible=!guard.visible&&!braced.visible;
   right.position.set(pack?5.44:holding?.79:0,holding?2.13:0,0);
   right.rotation.set(d.release?.35:0,d.release?.46:0,d.release?-.21:0);
   if(rifle){
     const front=d.id==='compact'?-21:-25;
     left.position.set(-2.19*d.mag-.66*d.reload,-6.4*d.reload-22*d.mag,lerp(front,-11.69,d.reload)+2.34*d.mag);
     left.rotation.set(.04+.27*d.reload,.04,.06+.21*d.reload);
   }else if(pistol){
     left.position.set(-1.55-7*inspect-2.19*d.mag,-1.61-20*inspect-6*d.reload-22*d.mag,-1.12-1.06*inspect+2.34*d.mag);
     left.rotation.set(-.08,.08,.24);
   }else if(knife||holding){
     // A free hand follows the step with a lower amplitude and only rises
     // as the arm winds back. The open pose continues after release.
     const target=V((-16.1+step*.55+wind*14)*scaling,-16.6+wind*9-9.1*inspect-6*(d.release?1:0),-43+wind*6);
     left.position.copy(target.sub(root.position).applyQuaternion(root.quaternion.clone().invert()));
     left.quaternion.copy(root.quaternion).invert().multiply(new T.Quaternion().setFromEuler(new T.Euler(-.25,-.46,.35)));
   }else {left.position.set(-6.58,1,1);left.rotation.set(0,.12,.03);}
   right.updateMatrix();left.updateMatrix();arm(0,right,32,.904);arm(1,left,-31,.86);
   uniforms.team.value.set(p.side==='CT'?'#4c948e':'#c17544').convertLinearToSRGB();
   const h=(p.yaw||0)*Math.PI/180;
   uniforms.sun.value.set(-.57+.23*Math.sin(h),.87,-.29+.42*Math.cos(h));
   uniforms.power.value=0;shell.visible=false;
   for(const m of haze)m.visible=false;
   if(d.gun&&age<.42){
     const seed=((Math.round(tick-age*rate)*137)%47)/47;
     const emitter=V(...item.muzzle).applyMatrix4(root.matrix);
     uniforms.blast.value.copy(emitter);
     uniforms.power.value=d.flash*(item.silenced?.13:.96);
     for(let i=0;i<haze.length;i++){
       const m=haze[i],u=m.material.uniforms,j=i-1;
       const strength=i===0?d.flash*(item.silenced?.11:1.3):around(age,.016,.079,.13,.42)*(item.silenced?.31:.76);
       if(!strength)continue;
       m.visible=true;u.age.value=age;u.energy.value=strength;
       m.position.copy(emitter);
       if(i)m.position.add(V(age*(j?14:-12),age*(j?32:20),-2-age*(j?4:24)));
       else m.position.add(V(-.78,1.1,-2.3));
       m.rotation.z=i===0?seed*TAU:j*.9;
       m.scale.setScalar(i?9.2+age*36:(pistol?20:27)*(item.silenced?.51:1)*(1+.18*seed));
     }
     if(age>=.01&&age<.31&&d.id!=='scope'&&!/revolver/i.test(pose.shotName||'')){
       const a=age-.01;
       shell.visible=true;shell.scale.setScalar(pistol?.68:1.02);
       shell.position.set(2.59,3.51,pistol?-4:-8).applyMatrix4(root.matrix);
       shell.position.add(V(a*(121+seed*21),a*(132+seed*30)-490*a*a,a*67));
       shell.rotation.set(a*27,a*42,a*37,'XYZ');
     }
   }
   const auto=renderer.autoClear;
   try{renderer.autoClear=false;renderer.clearDepth();renderer.render(scene,camera);}
   finally{renderer.autoClear=auto;}
 }
 function dispose(){
   if(disposed)return;disposed=true;for(const g of geo)g.dispose();
   material.dispose();for(const m of haze)m.material.dispose();
   grain.dispose();models.clear();geo.clear();scene.clear();
 }
 return {draw,dispose};
}

