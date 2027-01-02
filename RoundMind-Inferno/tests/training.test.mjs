import test from 'node:test';
import assert from 'node:assert/strict';
import { audibleCues } from '../training.mjs';

test('silence after the requested tick, expiry and time decay',()=>{
  const channel={half:8, cues:[[100,'step',0,100,0],[600,'gun',4,50,1]]};
  assert.deepEqual(audibleCues(channel,99),[]);
  assert.equal(audibleCues(channel,100).length,1);
  assert.equal(audibleCues(channel,612,64,'step')[0].fresh,.5);
  assert.equal(audibleCues(channel,1060).length,2);
  assert.equal(audibleCues(channel,1061).length,1);
  assert.equal(audibleCues(channel,1061)[0].kind,'gun');
});

const self={alive:true,x:0,y:0,z:0,pitch:0,yaw:0,side:'CT'};
const foe={...self,x:1000,side:'T'};
const clear={raycast:()=>Infinity};
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { CollisionWorld,decodeMesh } from '../collision.mjs';
import { throwWindow, pastSmoke, coarseSignals, renderTraining } from '../training.mjs';

const guarded=(row,index)=>{
  Object.defineProperty(row,index,{get(){throw new Error('read forbidden payload '+index)}});
  return row;
};

test('M2 ignores future payloads before reading direction, position or actor',()=>{
  const channel={half:8,cues:[[310,'throw',2,50,1,'S(-2,1)','pin_pull'],guarded([511],1)]};
  const signals=audibleCues(channel,510);
  assert.equal(signals.length,1);
  assert.equal(signals[0].model,'pin_pull');
  assert.equal(signals[0].strength,45);
  assert.equal(signals[0].sector,null); // no event-time listener pose
  assert.equal(throwWindow([guarded([511],1)],'T',510).events.length,0);
  assert.deepEqual(pastSmoke([guarded([511],1)],510),[]);
  const active=pastSmoke([[110,541,[30,20,10]]],510);
  assert.deepEqual(active,pastSmoke([[110,1024,[30,20,10]]],510));
  assert.deepEqual(active,pastSmoke([[110,null,[30,20,10]]],510));
  assert.deepEqual(pastSmoke([[110,510,[30,20,10]]],510),[]);
  assert.deepEqual(pastSmoke([[110,null,[30,20,10]]],1518),[]);
});

test('M2 utility counts own throws in the preceding three seconds, not the next pre-throw window',()=>{
  const rows=[[107,'T','flashbang','x'],[108,'T','flashbang','x'],[276,'T','flashbang','y'],
    [300,'T','smokegrenade','z'],[294,'CT','smokegrenade','enemy'],[301,'T','hegrenade','q']];
  const current=throwWindow(rows,'T',300);
  assert.deepEqual([current.events.length,current.max,current.active],[3,2,2]);
  assert.equal(current.events[1].start,260);
  assert.equal(current.events[1].end,300);
  assert.equal(throwWindow(rows,'T',301).events[2].active,false);
  assert.equal(throwWindow(null,'T',300),null);
});

test('M2 coarse sectors use signal age, half-life and the repository weighting model',()=>{
  const seen=[{t:612,self:true,sector:'S(0,1)'}];
  // Unit test the pooling stage on already estimated cells.
  const cues=[{t:100,kind:'gun',strength:100,sector:'S(0,1)'},{t:100,kind:'step',strength:80,sector:'S(-1,1)'}];
  const areas=coarseSignals(cues,seen,612,64,8);
  assert.deepEqual(areas.map(s=>s.sector),['S(0,1)','S(-1,1)']);
  assert.equal(areas[0].weight,1.5);
  assert.equal(areas[0].high,2);
  assert.equal(areas[1].fresh,.5);
  assert.ok(Math.abs(areas[1].weight-.3)<1e-10);
  assert.deepEqual(coarseSignals([],[],612),[]);
});

function panel(options){
  const previous=globalThis.document;
  try{
    globalThis.document={activeElement:null};
    const container={innerHTML:'',scrollTop:0,contains:()=>false};
    renderTraining(container,{tab:'info',round:1,focusId:'a',tick:512,playing:false,
      getWorld:()=>clear,names:{a:'Self'},...options});
    return container.innerHTML;
  }finally{
    if(previous===undefined)delete globalThis.document;
    else globalThis.document=previous;
  }
}
test('M2 rendered measurements ignore silent off-cone opponents, later poses and unsampled animation coordinates',()=>{
  function render(x){
    const rows=[['a','CT',true,0,0,0,0,0,100,'gun',0],['opponent','T',true,x,0,0,0,0,100,'gun',0]];
    const replay={start:0,frames:[[500,rows],guarded([520],1)]};
    const rd={live:0,throws:[guarded([513],1)],flashes:[guarded([null,513],0)],
      smokes:[guarded([513],1)],channels:{a:{cues:[guarded([513],1)],half:9}}};
    return panel({replay,players:[{...self,id:'a',yaw:180},{...foe,x:5}],data:{rounds:{1:rd},hz:64}});
  }
  assert.equal(render(-50),render(-2000));
  assert.ok(!render(-50).includes('opponent'));
  assert.equal(render(-50),render(800));
});

test('M2 paused smoke automatically measures 135 rays. Playing offers pause, pro remains unavailable',()=>{
  const read=name=>readFileSync(new URL('../assets/'+name,import.meta.url));
  const sample=JSON.parse(gunzipSync(read('studio.json.gz')));
  const mesh=read('de_mirage.mesh');
  const {vertices,indices}=decodeMesh(mesh.buffer.slice(mesh.byteOffset,mesh.byteOffset+mesh.byteLength));
  const world=new CollisionWorld(vertices,indices);
  const opts={data:sample.training,names:sample.names,replay:sample.rounds[0],tick:3325,focusId:'p2',getWorld:()=>world};
  const html=panel(opts);
  assert.match(html,/中心透射率/);
  assert.match(html,/0\.84%/);
  assert.match(html,/100\.0%/);
  assert.doesNotMatch(html,/data-optics/);
  assert.match(panel({...opts,playing:true}),/data-optics/);
  const pro=JSON.parse(gunzipSync(read('pro.json.gz')));
  const reduced=panel({data:null,names:pro.names,replay:pro.rounds[0],tick:3990,focusId:'p6'});
  assert.match(reduced,/未保留声音/);
  assert.doesNotMatch(reduced,/中心透射率/);
});
