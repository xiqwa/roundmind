import { Vector3 } from './vendor/three.module.min.js';
import { range as soundRange,direct,loudnessBand,estimateSoundCell } from './studio-info-model.mjs';
export { coarseSignals } from './studio-info-model.mjs';
import { measureView,smokeLimitedRange } from './studio-optics.mjs';
import {flashDuration} from './studio-flash.mjs';

import { sampleAt } from './studio-core.mjs';
import { viewAt,scopeFov } from './studio-camera.mjs';
const num=Number.isFinite;
const types = {gun:'枪声',step:'脚步',throw:'投掷',blast:'道具生效',bounce:'疑似碰撞'};
export function audibleCues(channel,tick,hz=64,filter='all') {
  if (!Array.isArray(channel?.cues)) return [];
  const out=[],half=num(channel.half)&&channel.half>0?channel.half:9;
  for(const row of channel.cues) {
    const t=row?.[0];
    if(!num(t)||t>tick||t<tick-15*hz)continue;
    // Do not even read slot 5. In older archives it contains the true
    // origin cell and cannot be used for player information or scoring.
    const kind=row[1],dir=row[2],strength=row[3],faint=row[4],model=row[6];
    if(!Object.hasOwn(types,kind)||!(filter==='all'||kind===filter||
      (filter==='util'&&!['gun','step'].includes(kind))))continue;
    const age=(tick-t)/hz, fresh=2**(-age/half);
    const level=loudnessBand(strength);
    out.push({t,kind,dir:Number.isInteger(dir)&&dir>=0&&dir<8?dir:null,age,
      strength:level,faint:faint==null?null:!!faint,fresh,weight:level===null?null:fresh*level/100,
      sector:null,
      model:typeof model==='string'&&Object.hasOwn(soundRange,model)?model:null});
  }
  for(const s of out) {
    s.range_u=soundRange[s.model]??null;
    s.origin=direct(s)?'player_source':'utility_effect';
    s.proxy=s.kind==='throw'?'release':s.kind==='bounce'?'trajectory_turn':null;
  }
  return out.sort((a,b)=>b.t-a.t);
}

export function listenerCues(channel,tick,hz,replay,focusId){
  const sounds=audibleCues(channel,tick,hz);
  for(const cue of sounds){
    const index=sampleAt(replay,cue.t),frame=replay.frames[index];
    cue.listener_tick=null;
    if(!frame||cue.t-frame[0]>8)continue;
    const row=frame[1].find(p=>p[0]===focusId);
    if(!row||!(row[2]===true||row[2]===1))continue;
    cue.listener_tick=frame[0];
    cue.sector=estimateSoundCell(cue,{x:row[3],y:row[4],yaw:row[6]});
  }
  return sounds;
}

export function throwWindow(rows,side,tick,hz=64,pre=16,post=24) {
  if(!Array.isArray(rows)||!['CT','T'].includes(side))return null;
  const events=[],counts=new Map(),ticks=new Map();
  for(const row of rows){
    const t=row?.[0];
    if(!num(t)||t>tick||t<tick-3*hz||row[1]!==side)continue;
    const kind=row[2],id=row[3];
    counts.set(kind,(counts.get(kind)||0)+1);
    events.push({t,id,kind,start:t-pre,end:t+post,active:tick<=t+post});
    if(!ticks.has(t))ticks.set(t,{t,total:0,counts:new Map()});
    const rowAt=ticks.get(t);rowAt.total++;
    rowAt.counts.set(kind,(rowAt.counts.get(kind)??0)+1);
  }
  const at=[...ticks.values()].sort((a,b)=>b.total-a.total||b.t-a.t);
  const same=at.flatMap(group=>[...group.counts].map(([kind,total])=>({kind,total,t:group.t})))
    .sort((a,b)=>b.total-a.total||b.t-a.t)[0]??null;
  return {events:events.sort((a,b)=>b.t-a.t),counts:[...counts],
    concurrent:at[0]?.total??0,peak_tick:at[0]?.t??null,same,
    max:Math.max(0,...counts.values()),active:events.filter(e=>e.active).length};
}

// Only smoke that has already started may participate. Suppress all future
// expiration times. An expiration is evidence only once it has occurred.
export function pastSmoke(rows,tick,hz=64) {
  if(!Array.isArray(rows))return null;
  const active=[];
  for(const row of rows){
    const t=row?.[0];
    if(!num(t)||t>tick||tick>=t+22*hz)continue;
    if(num(row[1])&&row[1]<=tick)continue;
    const xyz=row[2];
    active.push([t,null,Array.isArray(xyz)&&xyz.length===3&&xyz.every(num)?xyz:null]);
  }
  return active;
}

// RBDS v1. The replay DTO is private input. Only project records from the
// observer's own side. Never enumerate opponents to compute occupancy or FOV.
const deg=Math.PI/180;
const finite=v=>num(v)?v:null;
const pos=p=>[p.x,p.y,p.z].every(num);
const unknown=reason=>({status:'unknown',reason});
const sector=v=>'S('+Math.floor(v.x/650)+','+Math.floor(v.y/650)+')';
const direction=(yaw,pitch=0)=>new Vector3(Math.cos(yaw*deg)*Math.cos(pitch*deg),
  Math.sin(yaw*deg)*Math.cos(pitch*deg),-Math.sin(pitch*deg));
const estimate={status:'estimated',confidence:null};
const alive=value=>value===1||value===true?true:value===0||value===false?false:null;

export function measuredFrame(replay,tick,focusId) {
  if(!Array.isArray(replay?.frames)||!num(tick)||!focusId)return [];
  const i=sampleAt(replay,tick);
  if(i<0)return [];
  const [at,rows]=replay.frames[i];
  if(!Array.isArray(rows))return [];
  const side=rows.find(p=>p?.[0]===focusId)?.[1];
  if(!['CT','T'].includes(side))return [];
  return rows.filter(p=>p?.[1]===side).map(p=>({
    id:p[0],side,alive:alive(p[2]),x:finite(p[3]),y:finite(p[4]),z:finite(p[5]),
    yaw:finite(p[6]),pitch:finite(p[7]),hp:finite(p[8]),weapon:typeof p[9]==='string'?p[9]:null,
    duck:finite(p[10]),at
  })).map(p=>{
    // Only the filtered roster is eligible. No interpolation or next-tick action.
    const exact=viewAt(replay,p.id,tick);
    return exact?{...p,...exact,alive:true,highRate:true}:p;
  }).sort((a,b)=>Number(b.id===focusId)-Number(a.id===focusId));
}

// Prefer original event seconds over legacy rounded tick spans. These are
// durations of the record, never a claim about image intensity or visibility.
export function queryFlashEffect(rows,id,tick,hz=64) {
  const missing=reason=>({status:'no_record',reason,duration_s:null,remaining_s:null,source_tick:null});
  if(!Array.isArray(rows))return missing('missing_player_blind');
  let best=null,incomplete=null;
  for(const e of rows) {
    if(!num(e?.[1])||e[1]>tick||e[0]!==id)continue;
    const d=flashDuration(e,hz);
    if(!num(d)){incomplete=Math.max(incomplete??-Infinity,e[1]);continue;}
    const remaining=d-(tick-e[1])/hz;
    if(remaining<0||best&&remaining<=best.remaining_s)continue;
    best={status:'recorded',source_tick:e[1],duration_s:d,remaining_s:remaining};
  }
  return best?best:incomplete===null?missing('no_current_player_blind'):
    {...missing('missing_duration'),source_tick:incomplete};
}

export function eyePosition(p) {
  if(!p?.alive||!pos(p)||!num(p.duck))return null;
  return new Vector3(p.x,p.y,p.z+64-18*Math.min(1,Math.max(0,p.duck)));
}

// Four horizontal sightlines at eye and waist level. A floor probe 64 u
// ahead is valid only if an intervening wall does not block the probe.
export function getNearbyCover(world,p) {
  const eye=eyePosition(p);
  if(!eye||!num(p.yaw))return unknown(p.alive===false?'dead':'missing_pose');
  if(!world?.raycast)return unknown('missing_geometry');
  const waist=new Vector3(p.x,p.y,p.z+30);
  const rays=[0,-90,180,90].map((offset,i)=>{
    const dir=direction(p.yaw+offset);
    const hit=v=>{const d=world.raycast(v,dir,192);return num(d)&&d>=0&&d<=192?d:null;};
    return {direction:['front','right','back','left'][i],eye_u:hit(eye),waist_u:hit(waist)};
  });
  const front=rays[0],probe=eye.clone().addScaledVector(direction(p.yaw),64);
  let floor=null;
  const blocked=[front.eye_u,front.waist_u].some(d=>d!==null&&d<=64);
  if(!blocked&&typeof world.floorAt==='function')floor=world.floorAt(probe,256);
  return {...estimate,method_version:'cover-1.0',rays,delta_z_u:num(floor)?floor-p.z:null,
    floor_reason:num(floor)?null:blocked?'blocked':'no_walkable_surface'};
}

// This samples traversable sightlines, never actors. Silhouettes, names,
// exact opponent counts and even "no opponent" are deliberately unavailable.
function sampleZones(world,p,rd,hz,asOf=p.at) {
  const eye=eyePosition(p);
  if(!world?.raycast||!eye||!num(p.yaw)||!num(p.pitch))return unknown(!world?.raycast?'missing_geometry':'missing_pose');
  const blind=queryFlashEffect(rd?.flashCoverage===false?null:rd?.flashes,p.id,asOf,hz);
  if(blind.remaining_s>0)return unknown('blind');
  const active=pastSmoke(rd?.smokes,asOf,hz);
  if(active?.some(s=>!s[2]))return unknown('missing_smoke_position');
  const zones=new Set();
  const half=scopeFov(p)==null?36:Math.min(36,scopeFov(p)*.5);
  for(const offset of [-half,-half/2,0,half/2,half]){
    const ray=direction(p.yaw+offset,p.pitch);
    let range=Math.min(1300,world.raycast(eye,ray,1300));
    if(active?.length){
      range=smokeLimitedRange(world,eye,ray,range,active,asOf,hz);
      if(!num(range))return unknown('missing_geometry');
    }
    for(let d=32;d<range;d+=80)zones.add(sector(eye.clone().addScaledVector(ray,d)));
  }
  return {...estimate,zones:[...zones],static_only:active===null,blind_status:blind.status};
}

function coverage({world,replay,players,tick,hz,rd,half,playing}) {
  const now=players[0].at,index=sampleAt(replay,tick);
  const rows=players.map(p=>({id:p.id,alive:p.alive,source_tick:p.at,
    ...(!p.alive?unknown(p.alive===false?'dead':'missing_pose'):sampleZones(world,p,rd,hz,tick))}));
  const history=[],transitions=[],liveCoverage=new Set(rows.flatMap(p=>p.zones??[]));
  const incomplete=rows.some(r=>r.alive!==false&&!r.zones);
  if(!playing&&world?.raycast) {
    // Include the final alive sample on any alive -> dead transition even
    // between the 1 Hz historical probes. Expire all samples after 15 s.
    const later=new Map(players.map(p=>[p.id,p.alive])),seen=new Set();
    const sectorAfter=new Map(players.filter(p=>p.alive&&pos(p)).map(p=>[p.id,sector(p)]));
    const tickAfter=new Map(players.map(p=>[p.id,now]));
    let next=now-hz;
    for(let i=index-1;i>=0;i--) {
      const [at,records]=replay.frames[i];
      if(tick-at>hz*15)break;
      const regular=at<=next;
      if(regular)next=at-hz;
      for(const row of records){
        if(row[1]!==players[0].side||!later.has(row[0]))continue;
        const id=row[0],last=alive(row[2])&&later.get(id)===false;
        later.set(id,alive(row[2]));
        if(!alive(row[2])){sectorAfter.delete(id);tickAfter.delete(id);continue;}
        const p={id,alive:true,x:row[3],y:row[4],z:row[5],yaw:row[6],pitch:row[7],duck:row[10],at,...viewAt(replay,id,at)};
        const zone=pos(p)?sector(p):null;
        const moved=!!zone&&!!sectorAfter.get(id)&&zone!==sectorAfter.get(id);
        if(moved&&tickAfter.get(id)-at<=Math.ceil(hz/8)){
          transitions.push({id,source_tick:tickAfter.get(id),from:zone,to:sectorAfter.get(id)});
        }
        sectorAfter.set(id,zone);
        tickAfter.set(id,at);
        if(!last&&!regular&&!moved)continue;
        const sample=sampleZones(world,p,rd,hz);
        if(!sample.zones){
          if(last||moved)history.push({id,source_tick:at,zones:[],last_alive:last,before_sector_change:moved,
            reason:sample.reason,uncovered:null,freshness:2**(-(tick-at)/hz/half)});
          continue;
        }
        const zones=sample.zones.filter(z=>last||moved||!seen.has(id+'/'+z));
        for(const z of zones)seen.add(id+'/'+z);
        if(last||moved||zones.length)history.push({id,source_tick:at,zones,last_alive:last,before_sector_change:moved,
          uncovered:incomplete?null:zones.filter(z=>!liveCoverage.has(z)),
          static_only:sample.static_only,
          freshness:2**(-(tick-at)/hz/half)});
      }
    }
  }
  return {...(world?.raycast?estimate:unknown('missing_geometry')),method_version:'sector-rays-1.1',rows,
    transitions:playing||!world?.raycast?null:transitions,
    history:playing||!world?.raycast?null:history,half_life_s:half};
}

export function querySmokeVolume(world,p,rows,tick,hz=64,playing=false) {
  if(!p.alive)return unknown(p.alive===false?'dead':'missing_pose');
  if(!Array.isArray(rows))return unknown('missing_smoke_channel');
  if(!eyePosition(p)||!num(p.yaw)||!num(p.pitch))return unknown('missing_pose');
  if(!world?.raycast)return unknown('missing_geometry');
  if(hz!==64)return unknown('unsupported_rate');
  if(playing)return unknown('pause_to_measure');
  try {
    const active=pastSmoke(rows,tick,hz);
    if(active.some(r=>!r[2]))return unknown('missing_smoke_position');
    const {center,affected,blocked}=measureView(world,p,active,tick);
    // Never return active counts, source entity coordinates, or future
    // endpoints. A smoke wholly behind a wall has no effect on this record.
    return {...estimate,method_version:'voxel-15x9-1.0',center,affected,blocked};
  }catch{return unknown('measurement_unavailable');}
}

function deepFreeze(obj) {
  if(!obj||typeof obj!=='object'||Object.isFrozen(obj))return obj;
  for(const v of Object.values(obj))deepFreeze(v);
  return Object.freeze(obj);
}

// Browser-only, least-privilege adapter. No omniscient selector, caller-
// supplied interpolated poses, map objects, or raw DTO references in output.
export function queryObservation(options) {
  const {datasetId,mapId,replay,data,tick,round=replay?.n,focusId,playing=false,
    observationMode='player_observation'}=options;
  if(observationMode!=='player_observation')throw new Error('信息页只支持选手观测');
  if(typeof focusId!=='string'||!focusId||!num(tick)||!Number.isInteger(round))
    throw new Error('请选择回合、时间和观察选手');
  if(replay?.n!=null&&replay.n!==round)throw new Error('选手观测的回合不一致');
  const hz=options.hz??data?.hz??null,rate=num(hz)&&hz>0?hz:null;
  const match_id=typeof datasetId==='string'&&datasetId?datasetId:null;
  const round_id=match_id?match_id+':'+round:null;
  const map_id=typeof mapId==='string'&&mapId?mapId:null;
  const players=measuredFrame(replay,tick,focusId),me=players[0];
  const record={schema_version:'1.0.0',match_id,round_id,round_number:round,map_id,
    map_asset_version:null,requested_tick:tick,source_tick:me?.at??null,tick_rate:rate,
    observation_mode:observationMode,observer_id:focusId,player:null,blind:null,throws:null};
  const provenance={source:'round_dto',method_version:'rbds-browser-1.0.0',evidence_refs:[],unknowns:['map_asset_version']};
  const missing=k=>provenance.unknowns.push(k);
  if(!match_id)missing('match_id');
  if(!map_id)missing('map_id');
  if(!rate)missing('tick_rate');
  const evidence=(kind,t,id=focusId,order=0)=>{
    const event_id=[round_id??'R'+round,t,id,kind,order].join(':');
    provenance.evidence_refs.push({event_id,kind,player_id:id,source_tick:t});
  };
  if(!me) {
    const reason=Array.isArray(replay?.frames)&&sampleAt(replay,tick)>=0?'missing_observer':'no_history';
    return deepFreeze({record:{...record,...unknown(reason)},provenance,estimates:null});
  }
  const rd=data?.rounds?.[round],channel=rd?.channels?.[focusId];
  const slot=options.slots?.[focusId];
  record.player={player_id:focusId,slot:Number.isInteger(slot)&&slot>=0?slot:null,side:me.side,alive:me.alive,
    position:pos(me)?[me.x,me.y,me.z]:null,yaw_deg:me.yaw,pitch_deg:me.pitch,health:me.hp,
    weapon_id:me.weapon,duck:me.duck};
  for(const [key,v] of Object.entries(record.player))if(v===null)missing('player.'+key);
  evidence('frame',me.at);
  record.status='recorded';
  record.blind=rate?queryFlashEffect(rd?.flashCoverage===false?null:rd?.flashes,focusId,tick,rate):
    {...unknown('missing_tick_rate'),duration_s:null,remaining_s:null,source_tick:null};
  if(record.blind.source_tick!==null)evidence('player_blind',record.blind.source_tick);
  if(record.blind.status!=='recorded')missing('blind.duration_s');
  let world=null;
  try{world=options.getWorld?.()??options.world??null;}catch{}
  const eye=eyePosition(me);
  const eyeData=eye?{...estimate,method_version:'duck-eye-1.0',position:eye.toArray(),height_u:eye.z-me.z,sector:sector(eye)}
    :unknown(me.alive===false?'dead':'missing_pose');
  const cover=getNearbyCover(world,me);
  const smoke=rate?querySmokeVolume(world,me,rd?.smokes,tick,rate,playing):unknown('missing_tick_rate');
  const half=num(channel?.half)&&channel.half>0?channel.half:9;
  const sight=rate?coverage({world,replay,players,tick,hz:rate,rd,half,playing}):unknown('missing_tick_rate');
  for(const item of [...sight.rows??[],...sight.history??[]]){
    if(item.id!==focusId||item.source_tick!==me.at)evidence('view',item.source_tick,item.id);
  }
  for(const a of sight.transitions??[])evidence('ally_sector',a.source_tick,a.id);
  const sounds=rate&&Array.isArray(channel?.cues)?listenerCues(channel,tick,rate,replay,focusId):null;
  // Time-only coincidence. The estimated cell is too uncertain to match
  // a specific source. Only smoke already affecting the observer is used.
  if(sounds&&(smoke.center<1||smoke.affected>0)){
    const active=pastSmoke(rd.smokes,tick,rate);
    for(const cue of sounds){
      if(cue.model!=='detonate'||cue.kind!=='blast')continue;
      const same=active.filter(([t])=>t===cue.t);
      if(!same.length)continue;
      const impact=same.length===active.length?smoke:querySmokeVolume(world,me,same,tick,rate);
      if(impact.center<1||impact.affected>0){
        smoke.coincident_cue_tick=cue.t;
        break;
      }
    }
  }
  const pre=num(data?.preThrow)?data.preThrow:16,post=num(data?.postThrow)?data.postThrow:24;
  const throws=rate?throwWindow(rd?.throws,me.side,tick,rate,pre,post):null;
  const events=new Map();
  function add(k,t,p){
    const key=[k,t,p].join('/');
    const n=events.get(key)??0;events.set(key,n+1);evidence(k,t,p,n);
  }
  for(const s of sounds??[]){
    add('cue',s.t,focusId);
  }
  if(throws){
    const friends=new Set(players.map(p=>p.id));
    record.throws=throws.events.filter(e=>friends.has(e.id)).map(e=>{
      const id=e.id;
      add('throw',e.t,id);
      return {source_tick:e.t,player_id:id,kind:typeof e.kind==='string'?e.kind:null};
    });
  }else missing('throws');
  if(!sounds)missing('sounds');
  if(sight.status==='unknown')missing('sight');
  const flashHistory=[];
  if(rate&&rd?.flashCoverage!==false&&Array.isArray(rd?.flashes)){
    let skippedMain=false;
    for(const ev of rd.flashes){
      const at=ev?.[1];
      if(!num(at)||at>tick||at<tick-15*rate||ev[0]!==focusId)continue;
      const duration=flashDuration(ev,rate);
      if(!skippedMain&&at===record.blind.source_tick&&duration===record.blind.duration_s){
        skippedMain=true;continue;
      }
      flashHistory.push({source_tick:at,duration_s:duration});
      add('blind_history',at,focusId);
    }
    flashHistory.sort((a,b)=>b.source_tick-a.source_tick);
  }
  for(const [k,v] of Object.entries({eye:eyeData,cover,smoke}))if(v.status==='unknown')missing(k);
  const estimates={eye:eyeData,cover,smoke,sight:{...sight,prior_flashes:rd?.flashCoverage===false||!Array.isArray(rd?.flashes)?null:flashHistory},
    sounds:sounds?{...estimate,method_version:'listener-octant-2.0',window_s:15,half_life_s:half,signals:sounds}:unknown('missing_sound_channel'),
    recovery:throws?{...estimate,method_version:'throw-window-1.0',pre_ticks:pre,post_ticks:post}:unknown('missing_throws')};
  return deepFreeze({record,provenance,estimates});
}

export function downloadObservation(options) {
  // Re-query on click. Never serialize a UI state object or external callback.
  const evidence=queryObservation({...options,playing:false});
  const b=new Blob([JSON.stringify(evidence,null,2)],{type:'application/json;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(b);
  a.download='RoundMind-R'+evidence.record.round_number+'-tick'+evidence.record.requested_tick+'.json';
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000).unref?.();
}
