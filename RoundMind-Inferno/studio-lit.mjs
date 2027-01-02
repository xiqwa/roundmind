// Visual approximations over the existing surface. No positions or indices are
// changed. This data is not a source of visibility, hit or sound information.
import * as T from './vendor/three.module.min.js';

// One small noise atlas. R/G carry independent scalar noise; B/A the central
// differences of R for directional grain. Mip filtering damps distant sparkle.
export function weatherAtlas() {
  const w=256,pixels=new Uint8Array(w*w*4);
  let seed=68207;
  for(let i=0;i<pixels.length;i++){
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;pixels[i]=seed>>>24;
  }
  const h=(x,y)=>pixels[((x&255)+((y&255)<<8))*4];
  for(let y=0;y<w;y++)for(let x=0;x<w;x++){
    const k=(y*w+x)*4;
    pixels[k+2]=Math.round((255+h(x-1,y)-h(x+1,y))/2);
    pixels[k+3]=Math.round((255+h(x,y-1)-h(x,y+1))/2);
  }
  const t=new T.DataTexture(pixels,w,w,T.RGBAFormat);
  t.wrapS=t.wrapT=T.RepeatWrapping;
  t.generateMipmaps=true;
  t.magFilter=T.LinearFilter;t.minFilter=T.LinearMipmapLinearFilter;
  t.needsUpdate=true;
  return t;
}

// Assign small isolated covers and narrow supports wood or steel finishes.
// Components share a single local frame, so all faces align on every seek.
// A finish is an art choice, not a guess at a gameplay material or surface type.
export function panelFrames(map,v,i) {
  const N=v.length/3,out=new Uint8Array(N*4),parent=new Int32Array(N);
  for(let j=0;j<N;j++)parent[j]=j;
  const find=a=>{
    while(a!==parent[a]){parent[a]=parent[parent[a]];a=parent[a];}
    return a;
  };
  for(let a=0;a<i.length;a+=3){
    const p=find(i[a]);
    parent[find(i[a+1])]=p;parent[find(i[a+2])]=p;
  }
  const bounds=new Map();
  for(let n=0;n<N;n++){
    const p=find(n),x=v[n*3],y=v[n*3+1],z=v[n*3+2];
    let b=bounds.get(p);
    if(!b){b=[x,y,z,x,y,z,0,0];bounds.set(p,b);}
    b[0]=Math.min(b[0],x);b[1]=Math.min(b[1],y);b[2]=Math.min(b[2],z);
    b[3]=Math.max(b[3],x);b[4]=Math.max(b[4],y);b[5]=Math.max(b[5],z);
    b[6]++;
  }
  for(const b of bounds.values()){
    const w=b[3]-b[0],l=b[4]-b[1],h=b[5]-b[2],small=Math.min(w,l),wide=Math.max(w,l);
    if(b[6]<5 || b[6]>230 || h<3 || h>240 || wide>225)continue;
    const rail=(small<13&&wide<26&&h>32)||(small<17&&wide>32&&h<16);
    const crate=small>=18&&wide<165&&h>=27&&h<141&&h<wide*1.85&&b[6]>=8;
    if(crate)b[7]=map==='de_nuke'?3:1;
    else if(rail||(small<18&&h>40&&wide<80))b[7]=2;
  }
  for(let n=0;n<N;n++){
    const b=bounds.get(find(n));
    if(!b[7])continue;
    for(let k=0;k<3;k++)out[n*4+k]=Math.round(255*(v[n*3+k]-b[k])/Math.max(.01,b[k+3]-b[k]));
    out[n*4+3]=b[7]*64;
  }
  return out;
}

// Ambient sky access. Rasterize the highest surface over a coarse grid once,
// integrate the nearby covered area at three radii, then sample trilinearly.
// This gives alleys, overhangs and interior corners stable indirect shade
// without a dynamic probe or a screen-space readback. Keep allocation bounded.
export function skyField(v,i){
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(let j=0;j<v.length;j+=3)for(let k=0;k<3;k++){
    lo[k]=Math.min(lo[k],v[j+k]);hi[k]=Math.max(hi[k],v[j+k]);
  }
  const xy=Math.max(26,(hi[0]-lo[0])/248,(hi[1]-lo[1])/248);
  const dz=Math.max(26,(hi[2]-lo[2])/50);
  const [nx,ny,nz]=hi.map((x,j)=>Math.min(j===2?50:248,Math.ceil((x-lo[j])/(j===2?dz:xy)))+6);
  const x0=lo[0]-3*xy,y0=lo[1]-3*xy,z0=lo[2]-3*dz;
  const height=new Float32Array(nx*ny).fill(z0);
  for(let n=0;n<i.length;n+=3){
    const a=i[n]*3,b=i[n+1]*3,c=i[n+2]*3;
    const ax=(v[a]-x0)/xy-.5,ay=(v[a+1]-y0)/xy-.5,az=v[a+2];
    const bx=(v[b]-x0)/xy-.5,by=(v[b+1]-y0)/xy-.5,bz=v[b+2];
    const cx=(v[c]-x0)/xy-.5,cy=(v[c+1]-y0)/xy-.5,cz=v[c+2];
    const x1=Math.ceil(Math.min(ax,bx,cx)),x2=Math.floor(Math.max(ax,bx,cx));
    const y1=Math.ceil(Math.min(ay,by,cy)),y2=Math.floor(Math.max(ay,by,cy));
    const det=(bx-ax)*(cy-ay)-(cx-ax)*(by-ay);
    if(x2<x1||y2<y1||Math.abs(det)<1e-7)continue;
    for(let y=y1;y<=y2;y++)for(let x=x1;x<=x2;x++){
      const u=((x-ax)*(cy-ay)-(cx-ax)*(y-ay))/det;
      const w=((bx-ax)*(y-ay)-(x-ax)*(by-ay))/det;
      if(u<-.0001||w<-.0001||u+w>1.0001)continue;
      const j=y*nx+x;
      height[j]=Math.max(height[j],az+(bz-az)*u+(cz-az)*w);
    }
  }
  const field=new Uint8Array(nx*ny*nz),stride=nx+1;
  const area=new Float32Array(stride*(ny+1));
  function box(x,y,r){
    const l=Math.max(0,x-r),b=Math.max(0,y-r)*stride;
    const h=Math.min(nx,x+r+1),t=Math.min(ny,y+r+1)*stride;
    return (area[t+h]-area[b+h]-area[t+l]+area[b+l])/((r*2+1)**2);
  }
  for(let z=0;z<nz;z++){
    const plane=z0+(z+1.)*dz;
    for(let y=0;y<ny;y++){
      let s=0;
      for(let x=0;x<nx;x++){
        const d=height[y*nx+x]-plane;
        s+=Math.max(0,Math.min(1,d/(dz*2)));
        area[(y+1)*stride+x+1]=area[y*stride+x+1]+s;
      }
    }
    const slice=z*nx*ny;
    for(let y=0;y<ny;y++)for(let x=0;x<nx;x++){
      const covered=.44*box(x,y,1)+.34*box(x,y,3)+.22*box(x,y,7);
      field[slice+y*nx+x]=Math.round(255*(1-Math.min(1,Math.max(0,covered))));
    }
  }
  const t=new T.Data3DTexture(field,nx,ny,nz);
  t.format=T.RedFormat;t.type=T.UnsignedByteType;
  t.magFilter=t.minFilter=T.LinearFilter;t.unpackAlignment=1;
  t.needsUpdate=true;
  return {texture:t,origin:new T.Vector3(x0,y0,z0),scale:new T.Vector3(1/(xy*nx),1/(xy*ny),1/(dz*nz))};
}
