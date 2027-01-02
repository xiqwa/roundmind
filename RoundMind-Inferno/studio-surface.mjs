// Procedural, world-space finishes over the recorded collision surface. These
// materials introduce no geometry, occlusion, navigable openings or HUD labels.
import {panelFrames,weatherAtlas,skyField} from './studio-lit.mjs';

export function finishes(map,v=new Float32Array(3),i=new Uint32Array(0)){
  const grain=weatherAtlas(),field=skyField(v,i);
  const region={de_mirage:0,de_inferno:1,de_dust2:2,de_nuke:3}[map]??0;
  return {panels:panelFrames(map,v,i),uniforms:{patina:{value:grain},region:{value:region},
    exposureGrid:{value:field.texture},fieldOrigin:{value:field.origin},fieldScale:{value:field.scale}},
    dispose(){grain.dispose();field.texture.dispose();}};
}

export const facadeGLSL=`
uniform sampler2D patina;
uniform highp sampler3D exposureGrid;
uniform vec3 fieldOrigin,fieldScale;
uniform float region;
varying vec4 panel;

vec4 grain(vec2 uv){return texture2D(patina,(uv+.5)/256.);}
float band(float x,float a,float b,float pixelWidth){
  return smoothstep(a-pixelWidth,a+pixelWidth,x)-smoothstep(b-pixelWidth,b+pixelWidth,x);
}
float narrow(float d,float w,float px){return 1.-smoothstep(max(0.,w-px),w+px,d);}
float diamond(vec2 p){
  vec2 z=abs(p);
  return min(max(z.x,z.y),.7071*(z.x+z.y));
}
vec3 street(vec3 p,vec3 n,float shadow,float lit,float up){
  vec3 an=abs(n);
  float side=step(an.x,an.y);
  float wall=1.-smoothstep(.58,.83,an.z);
  float planar=smoothstep(.96,.9997,max(an.x,an.y));
  vec2 uv=mix(p.xy,vec2(mix(p.y,p.x,side),p.z),wall);
  vec3 eye=normalize(cameraPosition-p);
  float plane=mix(p.x,p.y,side);
  float facade=fract(floor(plane/280.+.25)*.61803399+.707);
  float scale=length(fwidth(uv));
  float px=clamp(scale*.59,.08,5.);
  float detail=1.-smoothstep(1.4,6.2,scale);
  float micro=1.-smoothstep(.25,1.9,scale);
  float decor=1.-smoothstep(.65,3.3,scale);
  // Stable anisotropic weathering. Grain axes are locked to the wall, not
  // to the camera. The rotated finer octaves keep their mip hierarchy.
  mat2 turn=mat2(.8,.6,-.6,.8);
  vec4 wash=grain(uv/96.);
  vec4 stone=grain(turn*uv/24.+4.6*wash.rg);
  vec4 fleck=grain(uv/4.65+stone.rg*.44);
  vec4 pore=grain(turn*uv/1.38);
  vec4 sand=grain(uv*2.45);
  vec4 drip=grain(vec2(uv.x*.245,uv.y*.029)+fleck.rg*.17);
  float powder=(wash.r-.5)*.13+(stone.r-.5)*.156+(fleck.r-.5)*.075+
               (pore.r-.5)*.084+(sand.r-.5)*.19;
  float vein=smoothstep(.49,.54,stone.g+.13*fleck.g+.055*pore.g)-
             smoothstep(.53,.63,stone.g+.13*fleck.g+.055*pore.g);
  vec2 gradient=(pore.ba-.5)*.32+(sand.ba-.5)*.42+(fleck.ba-.5)*.09;
  vec2 sunUV=mix(sun.xy,vec2(mix(sun.y,sun.x,side),sun.z),wall);
  float relief=dot(sunUV,gradient)*(.25+.65*shadow);
  // Neighborhood paint and local masonry. Warm courtyard, cool residential
  // lanes, chalk walls and aged industrial steel have different base tones.
  float z=p.z+276.;
  vec3 limestone=vec3(.826,.716,.566),stucco=vec3(.958,.797,.587);
  vec3 accent=vec3(.245,.573,.719),earth=vec3(.925,.481,.295);
  vec3 trim=vec3(.129,.342,.391);
  if(region>2.5){
    z=p.z+415.;limestone=vec3(.63,.686,.728);stucco=vec3(.779,.856,.90);
    accent=vec3(.181,.481,.716);earth=vec3(.968,.67,.235);trim=vec3(.19,.31,.407);
  }else if(region>1.5){
    z=p.z+126.;limestone=vec3(.89,.756,.52);stucco=vec3(.983,.83,.63);
    accent=vec3(.586,.659,.622);earth=vec3(.901,.531,.312);trim=vec3(.257,.425,.451);
  }else if(region>.5){
    z=p.z+24.;limestone=vec3(.778,.713,.625);stucco=vec3(.951,.813,.642);
    accent=vec3(.601,.687,.504);earth=vec3(.824,.361,.253);trim=vec3(.444,.299,.206);
  }
  vec3 paint=mix(stucco,earth,step(.50,facade)*planar);
  paint=mix(paint,accent,step(.813,facade)*planar);
  if(region<.5){
    float lagoon=smoothstep(-490.,345.,p.y+26.*wash.r);
    paint=mix(paint,accent,lagoon*.76);
    paint=mix(paint,vec3(.958,.642,.378),smoothstep(990.,1580.,-p.y)*.55);
    float arcade=step(-1125.,p.y)*step(p.y,-735.)*step(-916.,p.x)*step(p.x,-355.);
    paint=mix(paint,mix(limestone,earth,smoothstep(-858.,-785.,p.y)*an.y),arcade*planar);
  }
  // Asymmetric bevels, broken arrises, recesses and sun-worn pavers.
  vec2 size=mix(vec2(43.,28.),vec2(29.,13.5),wall);
  if(region>.5&&region<1.5)size=mix(vec2(28.,18.),vec2(20.,9.),wall);
  if(region>2.5)size=mix(vec2(98.,98.),vec2(17.,260.),wall);
  vec2 st=uv;
  if(region<2.5)st+=(fleck.rg-.5)*.45+(pore.rg-.5)*.38+(stone.rg-.5)*.68;
  st.x+=floor(st.y/size.y)*size.x*(region>2.5?0.:.5);
  vec2 grid=st/size;
  vec2 local=fract(grid)-.5;
  vec2 seeds=textureLod(patina,(floor(grid)+.5)/256.,0.).rg;
  vec2 edge=(.5-abs(local))*size;
  float joint=min(edge.x,edge.y);
  float taper=step(edge.y,edge.x);
  float signedEdge=mix(-sign(local.x)*sunUV.x,-sign(local.y)*sunUV.y,taper);
  float mortar=narrow(joint,.39,px);
  float bevel=band(joint,.46,1.22,px);
  float sep=1.-smoothstep(.72,4.,scale);
  float recess=(.178*signedEdge*bevel-.302*mortar-.072*narrow(joint,1.09,px))*sep;
  float salt=smoothstep(.69,.865,pore.g*.48+fleck.r*.24+sand.g*.28)*micro;
  vec3 slab=mix(limestone*.92,vec3(.706,.634,.571),seeds.g*.31);
  slab*=1.+(seeds.r-.5)*.246*detail+recess-.086*vein+.047*salt;
  vec3 rock=limestone*vec3(.925,.917,.882)*(.96+(seeds.r-.5)*.251*detail+recess);
  // Oxides pool below old paint. Small angular ceramic inlays remain part
  // of the surface and recede before they can flicker in a distant view.
  float h=mod(z+8.,208.);
  float weather=.36*stone.r+.17*drip.r+.25*fleck.g+.15*pore.r+.07*sand.g;
  float base=1.-smoothstep(27.,35.,h+6.*(weather-.5));
  float chipped=smoothstep(.693,.76,weather+.085*base+.086*(wash.g-.5));
  float runs=(1.-smoothstep(39.,114.,h))*smoothstep(.48,.84,drip.r);
  float crest=band(h,30.,42.,px);
  float rail=band(h,29.,31.,px)+band(h,41.,43.8,px)+band(h,47.,48.,px);
  float wear=smoothstep(.48,.72,weather)*.72;
  float tileFit=crest*planar*decor*(region<.5?.92:region<1.5?.025:.48);
  vec2 motif=vec2(mod(uv.x+6.,12.)-6.,h-36.);
  float star=diamond(motif);
  float glaze=band(star,2.25,3.1,px)+band(star,4.12,4.56,px);
  vec3 pattern=mix(trim,vec3(.929,.803,.571),glaze*.84);
  pattern+=vec3(.056,.19,.168)*narrow(star,1.98,px);
  if(region>2.5){
    paint=mix(paint,trim,.41*narrow(edge.x,.79,px)*sep);
    paint=mix(paint,earth,.86*band(h,40.,48.,px));
    paint*=1.+.52*recess-.116*drip.g;
  }else{
    paint*=1.-.105*runs-.094*wear-.035*vein;
    paint=mix(paint,trim,.62*rail*decor*planar*(1.-wear));
    paint=mix(paint,pattern,tileFit*(1.-wear*.69));
    float exposed=clamp(.91*base+.84*(1.-planar)+.94*chipped*detail,0.,1.);
    paint=mix(paint,rock,exposed);
    paint*=1.-.16*base*(1.-smoothstep(0.,30.,h))-.066*band(h,44.,48.,px)*decor;
    paint+=vec3(.145,.14,.126)*salt;
  }
  vec3 color=mix(slab,paint,wall);
  float polished=.0;
  if(panel.w>.10){
    vec2 xy=mix(panel.xy,vec2(mix(panel.y,panel.x,side),panel.z),wall);
    vec2 rim=.5-abs(xy-.5);
    float frame=1.-smoothstep(.046,.063,min(rim.x,rim.y));
    vec4 timber=textureLod(patina,vec2(uv.x/35.,uv.y*.97+stone.r*1.2)/256.,max(0.,log2(max(.01,scale))));
    float grainLine=.144*(timber.r-.5)+.069*sin(uv.y*3.15+timber.g*7.)*micro;
    float join=narrow(abs(fract(uv.y/9.)-.5)*9.,.21,px)*sep;
    vec3 metal=mix(vec3(.226,.26,.262),vec3(.421,.352,.249),weather);
    if(panel.w<.375){
      float brace=1.-smoothstep(.028,.062,abs(xy.x-xy.y));
      float strap=band(rim.x,.123,.147,.008);
      color=vec3(.618,.425,.262)*(.97+grainLine-.34*join+.17*(seeds.g-.5));
      color=mix(color,vec3(.449,.286,.159)*(1.+grainLine),max(brace*.91,frame));
      color=mix(color,metal,strap*decor);
    }else if(panel.w<.626){
      color=metal;polished=.85;
    }else{
      color=mix(accent,trim,.49+frame*.43)*(.95+.62*recess);
      polished=.45;
    }
  }
  color*=1.+powder*(.41+.54*detail)+relief*(.42+.58*micro);
  // Soft skylight and warm bounce. No visibility or focus data enter the
  // ambient grid. Cutaway views retain a brighter, more legible fill.
  float sky=texture(exposureGrid,(p+n*20.-fieldOrigin)*fieldScale).r;
  float indirect=mix(.79,.38+.62*sky,nearView);
  float upper=.5+.5*n.z;
  vec3 blue=mix(vec3(.255,.29,.356),vec3(.652,.803,1.04),upper);
  vec3 fill=blue*(.424+.532*indirect)+vec3(.189,.129,.082)*(1.-upper*.64);
  fill+=vec3(.051,.035,.023)*n.x+vec3(.021,.029,.037)*n.y;
  float direct=shadow*(.14+.86*lit);
  vec3 lamp=fill+vec3(.789,.582,.326)*direct;
  vec3 c=color*lamp;
  float sheen=pow(clamp(1.-dot(n,eye),0.,1.),4.);
  float glint=pow(clamp(dot(n,normalize(eye+sun)),0.,1.),21.);
  c+=vec3(.065,.111,.14)*sheen*(.33+.57*sky+polished);
  c+=vec3(1.,.89,.7)*(.056+.27*polished)*glint*direct;
  // A soft shoulder preserves the local contrast of sunlit ochre walls.
  vec3 peak=max(vec3(0.),c-.779);
  c-=peak*peak/(peak+.241);
  return clamp(c,vec3(.024),vec3(.993));
}
`;

export const skyGLSL=`
uniform mat3 skyFrame;
uniform vec2 skyScale;
uniform vec3 sunDir;
uniform sampler2D patina;
uniform float region;
float vapor(vec2 x){
  vec2 f=fract(x);
  return texture2D(patina,(floor(x)+f*f*(3.-2.*f)+.5)/256.).g;
}
vec3 daylight(vec2 uv){
  vec3 d=normalize(skyFrame*vec3((uv*2.-1.)*skyScale,-1.));
  float e=max(0.,d.z);
  float angle=max(0.,dot(d,sunDir));
  // Project a stable cloud sheet into the viewing direction. Near the
  // horizon, atmospheric dust absorbs the finest high-frequency detail.
  vec2 pos=vec2(d.x*2.41,d.y*3.45)/(e+.105)+vec2(43.,14.);
  mat2 warp=mat2(1.61,1.23,-1.23,1.61);
  float a=vapor(pos);
  float b=vapor(warp*pos);
  float mist=.47*a+.258*b+.154*vapor(warp*warp*pos)
    +.077*vapor(warp*warp*warp*pos)+.041*vapor(warp*warp*warp*warp*pos);
  float cloud=smoothstep(.506,.748,mist+(region>2.5?.076:0.))*smoothstep(.04,.32,e);
  vec3 sky=mix(vec3(.969,.901,.774),vec3(.215,.561,.827),smoothstep(-.059,.461,e));
  sky=mix(sky,vec3(.087,.296,.616),smoothstep(.39,1.,e)*.68);
  vec3 vaporColor=mix(vec3(.79,.839,.854),vec3(1.,.971,.886),smoothstep(.266,.819,b));
  sky=mix(sky,vaporColor,cloud*.84);
  sky+=vec3(.499,.387,.194)*pow(angle,11.)+vec3(.67,.61,.32)*pow(angle,305.);
  sky+=vec3(.61,.57,.48)*smoothstep(.99969,.99997,angle);
  return min(sky,vec3(1.));
}
`;
