import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { queryObservation,queryFlashEffect,eyePosition,getNearbyCover,querySmokeVolume,measuredFrame } from '../studio-observation.mjs';
import { CollisionWorld,decodeMesh } from '../collision.mjs';
import { renderTraining } from '../training.mjs';

const clear={raycast:()=>Infinity,blocked:()=>false,floorAt:()=>0};
const me=['me','CT',true,0,0,0,0,0,94,'ak47',0];
const teammate=['T1','CT',true,600,200,50,90,0,69,'usp',0];
const foe=['hidden-id','T',true,850,75,10,180,0,100,'hidden-weapon',1];
const guard=(arr,index)=>Object.defineProperty(arr,index,{get(){throw Error('unauthorized read '+index)}});
const dto=()=>({datasetId:'fixture-1',mapId:'de_inferno',focusId:'me',tick:12846,
  replay:{n:15,frames:[[12840,[me,teammate,foe]],guard([12848],1)],winner:'T',kills:[[12849,'hidden-id','me']]},
  data:{hz:64,rounds:{15:{channels:{me:{half:8,cues:[[12820,'step',1,50,0,'S(1,0)','step'],guard([12847],1)]}},
    smokes:[guard([12847],1)],throws:[[12845,'CT','flashbang','T1'],[12820,'T','hegrenade','hidden-id'],guard([12847],1)],
    flashes:[guard([null,12847],0)]}}},world:clear});

test('RBDS requested vs source ticks, DTO positions, slots, health and immutable snapshot',()=>{
  const opts=dto();
  const out=queryObservation({...opts,slots:{me:0}});
  const r=out.record;
  assert.equal(r.requested_tick,12846);
  assert.equal(r.source_tick,12840);
  assert.equal(r.match_id,'fixture-1');
  assert.equal(r.round_id,'fixture-1:15');
  assert.equal(r.player.slot,0);
  assert.equal(r.player.health,94);
  assert.equal(r.player.alive,true);
  assert.equal(r.player.duck,0);
  assert.equal(r.map_asset_version,null);
  assert.deepEqual(r.player.position,[0,0,0]);
  assert.equal(r.throws.length,1);
  assert.equal(r.throws[0].source_tick,12845);
  assert.throws(()=>r.player.position[0]=1,TypeError);
  assert.equal(Object.isFrozen(me),false);
  assert.ok(out.provenance.evidence_refs.every(v=>v.source_tick<=12846));
  assert.equal(out.estimates.sounds.signals.length,1);
  assert.doesNotMatch(JSON.stringify(out),/hidden|winner|end_tick|"low"|"high"/);
});

test('zero-bit boundary for all opponent positions, even if moved into view, counts, future and labels',()=>{
  const opts=dto(),expected=JSON.stringify(queryObservation(opts));
  opts.replay.winner='CT';opts.replay.kills=[];
  opts.replay.frames[0][1]=[guard(foe.slice(),3),me,guard(foe.slice(),2),teammate];
  opts.replay.frames[1]=[12848,[['me','T',false,90,27,700,30,0,0,'knife',0]]];
  opts.data.rounds[15].flashes.push(['hidden-id',12800,12900]);
  opts.data.rounds[15].throws.push([12800,'T','fire','hidden-id']);
  assert.equal(JSON.stringify(queryObservation(opts)),expected);
  opts.replay.frames[0][1]=[me,teammate];
  assert.equal(JSON.stringify(queryObservation(opts)),expected);
  assert.throws(()=>queryObservation({...opts,observationMode:'omniscient'}));
  assert.throws(()=>queryObservation({...opts,focusId:null}));
});

test('missing history or observer and death do not use future state, live replay poses or effects',()=>{
  const opts=dto();
  for(const query of [{tick:12839},{focusId:'unknown'}]) {
    const r=queryObservation({...opts,...query,players:[{id:'me',hp:100}]});
    assert.equal(r.record.status,'unknown');
    assert.equal(r.record.source_tick,null);
    assert.equal(r.record.player,null);
    assert.equal(r.estimates,null);
  }
  const dead=me.slice();dead[2]=false;dead[8]=0;
  opts.replay.frames.splice(1,0,[12845,[dead,teammate]]);
  const out=queryObservation(opts);
  assert.equal(out.record.player.health,0);
  assert.equal(out.estimates.eye.reason,'dead');
  assert.equal(out.estimates.smoke.reason,'dead');
  assert.equal(out.estimates.sight.history.find(x=>x.last_alive).source_tick,12840);
  assert.equal(queryObservation({...opts,tick:12840}).record.player.alive,true);
  assert.equal(measuredFrame(opts.replay,12845,'me')[0].side,'CT');
});

test('flash record missing, genuine zero and overlapping onset durations remain distinct',()=>{
  assert.equal(queryFlashEffect(null,'me',0).duration_s,null);
  assert.equal(queryFlashEffect([],'me',0).remaining_s,null);
  assert.equal(queryFlashEffect([['me',0,null]],'me',0).duration_s,null);
  assert.equal(queryFlashEffect([['me',0,0]],'me',0).duration_s,0);
  assert.deepEqual(queryFlashEffect([['me',30,158],['me',32,92]],'me',94),
    {status:'recorded',source_tick:30,duration_s:2,remaining_s:1});
  const opts=dto();opts.data.rounds[15].flashCoverage=false;
  assert.equal(queryObservation(opts).record.blind.reason,'missing_player_blind');
});

test('history includes a teammate’s last live frame between regular samples and expires after 15 s',()=>{
  const opts=dto(),dead=teammate.slice();dead[2]=false;
  opts.replay.frames=[[12500,[me,teammate]],[12841,[me,teammate]],[12842,[me,dead]],[12845,[me,dead]]];
  const item=queryObservation(opts).estimates.sight.history.find(s=>s.last_alive);
  assert.equal(item.id,'T1');
  assert.equal(item.source_tick,12841);
  assert.ok(item.freshness>0&&item.freshness<1);
  assert.ok(item.zones.length);
  assert.equal(queryObservation({...opts,data:{hz:64},tick:13802}).estimates.sight.history.length,0);
});

test('a sector change is sampled between probes; flash onset between frames suppresses the current fan',()=>{
  const opts=dto();
  const moved=teammate.slice();moved[3]=680;
  opts.replay.frames=[[12840,[me,teammate]],[12844,[me,moved]]];
  opts.data.rounds[15].flashes.push(['me',12845,12909]);
  const out=queryObservation(opts);
  assert.equal(out.estimates.sight.rows[0].reason,'blind');
  assert.equal(out.estimates.sight.history.find(e=>e.before_sector_change).source_tick,12840);
  assert.equal(out.record.blind.duration_s,1);
});

// Small explicit geometry, including vertical and slanted planes, with
// the same raycast and floorAt implementation as the actual map.
function geometry(...faces){
  const vertices=[],indices=[];
  for(const face of faces){
    const n=vertices.length/3;
    vertices.push(...face.flat());indices.push(n,n+1,n+2,n,n+2,n+3);
  }
  return new CollisionWorld(new Float32Array(vertices),new Uint32Array(indices));
}
const wall=(x,z,y1=-80,y2=80)=>[[x,y1,-10],[x,y2,-10],[x,y2,z],[x,y1,z]];
const floor=(z,dz=0)=>[[32,-90,z],[96,-90,z+dz],[96,90,z+dz],[32,90,z]];
const actor={alive:true,x:0,y:0,z:0,yaw:0,pitch:0,duck:0};
test('eye height, doorway gap, low box, high wall, stair, slope and multi-level floor',()=>{
  assert.equal(eyePosition(actor).z,64);
  assert.equal(eyePosition({...actor,duck:1}).z,46);
  assert.equal(eyePosition({...actor,duck:null}),null);
  assert.equal(getNearbyCover(null,actor).reason,'missing_geometry');
  const gap=geometry(wall(35,100,-90,-20),wall(35,100,20,90),floor(8));
  assert.equal(getNearbyCover(gap,actor).rays[0].eye_u,null);
  assert.equal(getNearbyCover(gap,actor).delta_z_u,8);
  const box=geometry(wall(41,52));
  assert.equal(getNearbyCover(box,actor).rays[0].eye_u,null);
  assert.equal(getNearbyCover(box,actor).rays[0].waist_u,41);
  assert.equal(getNearbyCover(box,{...actor,duck:1}).rays[0].eye_u,41);
  assert.equal(getNearbyCover(geometry(wall(41,99)),actor).floor_reason,'blocked');
  assert.equal(getNearbyCover(geometry(floor(0,32)),actor).delta_z_u,16);
  assert.equal(getNearbyCover(geometry(floor(-20),floor(12),floor(82)),actor).delta_z_u,12);
});

test('wall prevents smoke behind it from changing view, no smoke coordinates or inferred count returned',()=>{
  const world=geometry(wall(40,250,-500,500));
  const r=querySmokeVolume(world,actor,[[100,999,[900,0,0]]],250);
  assert.deepEqual(r,querySmokeVolume(world,actor,[],250));
  assert.deepEqual(r,querySmokeVolume(world,actor,[[100,null,[900,0,0]]],250));
  assert.equal(r.center,1);
  assert.equal(r.active,undefined);
  assert.equal(querySmokeVolume(world,actor,null,250).status,'unknown');
});

test('direct and sequential access to Mirage sample agree; Inferno R15 without smoke data stays unknown',()=>{
  const read=file=>readFileSync(new URL('../assets/'+file,import.meta.url));
  const load=name=>JSON.parse(gunzipSync(read(name+'.json.gz')));
  const sample=load('studio'),pro=load('pro');
  const bytes=read('de_mirage.mesh');
  const {vertices,indices}=decodeMesh(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  const world=new CollisionWorld(vertices,indices);
  const opts={replay:sample.rounds[0],focusId:'p2',tick:3325,data:sample.training,world};
  const a=queryObservation(opts);
  queryObservation({...opts,tick:3324});
  assert.deepEqual(queryObservation(opts),a);
  assert.equal(a.estimates.smoke.center,.0084);
  assert.equal(a.estimates.smoke.coincident_cue_tick,3025);
  assert.ok(a.provenance.evidence_refs.some(v=>v.kind==='cue'&&v.source_tick===3025));
  const r=pro.rounds.find(v=>v.n===15);
  const out=queryObservation({replay:r,focusId:'p1',tick:r.start+2,hz:pro.rate,world:clear});
  assert.equal(out.record.source_tick,r.start);
  assert.equal(out.estimates.smoke.reason,'missing_smoke_channel');
  assert.equal(out.record.blind.duration_s,null);
});

test('panel jumps to source tick, exports restricted JSON, and keeps occupancy inference separate',async()=>{
  const prev=globalThis.document;
  let href,where;
  try{
    globalThis.document={activeElement:null,body:{append:()=>{}},createElement:()=>({
      click(){href=this.href;},remove(){}})};
    const container={scrollTop:0,contains:()=>false};
    const opts={...dto(),round:15,tab:'info',seek:t=>where=t};
    renderTraining(container,opts);
    assert.match(container.innerHTML,/查询 tick/);
    assert.match(container.innerHTML,/data-go="12840"/);
    assert.match(container.innerHTML,/区域人数推断/);
    assert.doesNotMatch(container.innerHTML,/hidden-id|hidden-weapon/);
    const click=dataset=>container.onclick({target:{closest:()=>({dataset,classList:{contains:()=>false}})}});
    click({go:'12840'});
    assert.equal(where,12840);
    click({evidence:''});
    const json=await (await fetch(href)).json();
    assert.deepEqual(json,queryObservation(opts));
    URL.revokeObjectURL(href);
  }finally{
    if(prev===undefined)delete globalThis.document;
    else globalThis.document=prev;
  }
});
