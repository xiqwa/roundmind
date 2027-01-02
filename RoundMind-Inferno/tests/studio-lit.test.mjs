import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {decodeMesh} from '../collision.mjs';
import {finishes} from '../studio-surface.mjs';
import {panelFrames,skyField,weatherAtlas} from '../studio-lit.mjs';

test('weather grain has stable texels and neutral filtered gradients',()=>{
  const a=weatherAtlas(),b=weatherAtlas();
  assert.deepEqual(a.image.data,b.image.data);
  assert.equal(a.image.width,256);
  assert.equal(a.generateMipmaps,true);
  let u=0,v=0;
  for(let i=0;i<a.image.data.length;i+=4){u+=a.image.data[i+2];v+=a.image.data[i+3];}
  assert.ok(Math.abs(u/65536-127.5)<1&&Math.abs(v/65536-127.5)<1);
  a.dispose();b.dispose();
});

test('lighting marks an enclosed area as shaded, leaves the surrounding yard exposed',()=>{
  const v=Float32Array.from([-620,-620,0,620,-620,0,620,620,0,-620,620,0,
    -240,-240,168,240,-240,168,240,240,168,-240,240,168]);
  const i=Uint32Array.from([0,1,2,2,3,0,4,5,6,6,7,4]);
  const {texture,origin,scale}=skyField(v,i);
  const {data,width,height,depth}=texture.image;
  const sample=(x,y,z)=>data[Math.floor((x-origin.x)*scale.x*width)+width*(
    Math.floor((y-origin.y)*scale.y*height)+height*Math.floor((z-origin.z)*scale.z*depth))];
  assert.ok(sample(0,0,56)<40);
  assert.ok(sample(480,0,56)>230);
  assert.ok(sample(0,0,194)>230);
  texture.dispose();
});

test('panel frames are consistent over detached covers and keep disconnected details separate',()=>{
  const v=Float32Array.from([0,0,0,50,0,0,50,50,0,0,50,0,0,0,50,50,0,50,50,50,50,0,50,50,0,0,0]);
  const i=Uint32Array.from([0,1,2,2,3,0,4,5,6,6,7,4,4,7,3,0,3,4]);
  const a=panelFrames('de_mirage',v,i),b=panelFrames('de_nuke',v,i);
  for(let j=0;j<8;j++){
    assert.equal(a[4*j+3],64);assert.equal(b[4*j+3],192);
  }
  assert.equal(a[35],0);
  assert.deepEqual(Array.from(a.slice(24,27)),[255,255,255]);
});

test('four local collision meshes remain byte-identical after building all render attributes',()=>{
  for(const [region,map] of ['de_mirage','de_inferno','de_dust2','de_nuke'].entries()){
    const input=readFileSync(new URL('../assets/'+map+'.mesh',import.meta.url));
    const bytes=input.buffer.slice(input.byteOffset,input.byteOffset+input.byteLength);
    const {vertices,indices}=decodeMesh(bytes);
    const f=finishes(map,vertices,indices);
    const {exposureGrid,patina}=f.uniforms;
    assert.equal(Buffer.compare(input,Buffer.from(bytes)),0,map);
    assert.equal(f.panels.length,vertices.length/3*4);
    assert.equal(f.uniforms.region.value,region);
    assert.ok(f.panels.some((v,i)=>i%4===3&&v>0));
    const image=exposureGrid.value.image;
    assert.ok(image.width<=256&&image.height<=256&&image.depth<=56);
    assert.ok(image.data.length<4*1024*1024);
    let released=0;
    for(const t of [exposureGrid,patina])t.value.addEventListener('dispose',()=>released++);
    f.dispose();assert.equal(released,2);
  }
});
