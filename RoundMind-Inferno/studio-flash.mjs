// V4 separates a player_blind time window, onset geometry, and the actual
// rendered client image. Neither seconds nor the networked alpha ceiling
// measures how white the image was. Never infer incapacitation from either.
import {Vector3} from './vendor/three.module.min.js';
const num=Number.isFinite;
const rad=Math.PI/180;
const clean=s=>String(s??'未知').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const vec3=p=>Array.isArray(p)&&p.length===3&&p.every(num);
const round=n=>Math.round(n*10)/10;
const fixed=(n,unit='')=>num(n)?round(n)+unit:'未知';

export function flashDuration(row,hz=64){
  if(!Array.isArray(row)||!num(row[1])||!num(hz)||hz<=0)return null;
  if(row.length>3)return num(row[3])&&row[3]>=0?row[3]:null;
  return num(row[2])&&row[2]>=row[1]?(row[2]-row[1])/hz:null;
}

function forward(pose){
  if(!Array.isArray(pose)||!num(pose[3])||!num(pose[4]))return null;
  const yaw=pose[3]*rad,pitch=pose[4]*rad;
  return new Vector3(Math.cos(yaw)*Math.cos(pitch),Math.sin(yaw)*Math.cos(pitch),-Math.sin(pitch));
}

function geometry(sample,world,hz){
  const out={angle_deg:null,distance_u:null,blocked:null,heading:null,turn_deg:null,
    turn_s:null,max_alpha:null,screen_opacity:null,stun:null};
  if(!sample)return out;
  const p=sample.pose,v=forward(p),burst=sample.burst;
  const alpha=sample.max_alpha;
  if(num(alpha)&&alpha>=0&&alpha<=255)out.max_alpha=alpha;
  if(num(sample.prior_tick)&&sample.prior_tick<sample.tick&&sample.tick-sample.prior_tick<=.375*hz){
    const before=forward(sample.prior);
    if(before&&v){
      out.turn_deg=round(before.angleTo(v)/rad);
      out.turn_s=(sample.tick-sample.prior_tick)/hz;
    }
  }
  if(!vec3(burst)||!Array.isArray(p)||!vec3(p.slice(0,3))||!num(p[5])||p[5]<0||p[5]>1)return out;
  const eye=new Vector3(p[0],p[1],p[2]+64-18*p[5]);
  const dir=new Vector3(...burst).sub(eye),distance=dir.length();
  if(!num(distance)||distance<1)return out;
  out.distance_u=Math.round(distance);
  dir.normalize();
  if(v){
    out.angle_deg=round(v.angleTo(dir)/rad);
    // Hemisphere, not a claim about FOV, gaze, or being fully blind.
    out.heading=out.angle_deg===90?'侧向':out.angle_deg<90?'前半区':'后半区';
  }
  if(world?.raycast){
    try{
      const d=world.raycast(eye,dir,distance);
      if(d===Infinity||num(d)&&d>=0)out.blocked=d<distance-1;
    }catch{ /* Map resources may still be loading. */ }
  }
  return out;
}

const wall=b=>b===true?'静态直线受挡':b===false?'静态直线通畅':'遮挡未知';
const heading=d=>d.heading?d.heading+' '+fixed(d.angle_deg,'°'):'朝向未知';
function one(rd,id,rec,world,hz,eventId){
  const list=rd?.flashSamples?.[id];
  const matches=Array.isArray(list)?list.filter(s=>s?.tick===rec.source_tick&&
    (eventId==null||eventId===s.event_id)):[];
  const geo=geometry(matches.length===1?matches[0]:null,world,hz);
  const summary=heading(geo)+' · '+wall(geo.blocked)+' · 闪白程度未知';
  return {...rec,...geo,summary};
}

// Selector reads the requesting victim's own onset packet only. No paths,
// actor IDs, other victims, future frames, or per-event coordinates returned.
export function flashDetail(rd,victimId,tick,world=null,hz=64){
  if(!Array.isArray(rd?.flashes)||rd.flashCoverage===false||!victimId||!num(tick)||!num(hz)||hz<=0)return null;
  let current=null,count=0;
  for(const row of rd.flashes){
    const t=row?.[1];
    if(!num(t)||t>tick||row[0]!==victimId)continue;
    const d=flashDuration(row,hz);
    if(d===null)continue;
    const remaining=d-(tick-t)/hz;
    if(remaining<0)continue;
    if(remaining>0)count++;
    if(!current||current.remaining_s<remaining)current={source_tick:t,duration_s:d,remaining_s:remaining};
  }
  return current?one(rd,victimId,{...current,overlap:count>1},world,hz):null;
}

function headingGraphic(detail){
  if(!num(detail.angle_deg))return '';
  const phi=detail.angle_deg*rad,x=37-28*Math.cos(phi),y=34-28*Math.sin(phi);
  return `<svg viewBox="0 0 74 49" role="img" aria-label="与视线夹角 ${detail.angle_deg} 度">
  <path d="M9 34a28 28 0 0 1 56 0" fill="none" stroke="#3b5062" stroke-width="3"/>
  <path d="M9 34a28 28 0 0 1 28-28" fill="none" stroke="#427970" stroke-width="3"/>
  <path d="M37 34H9M37 34V6" stroke="#6b8998" stroke-dasharray="2 2"/>
  <path d="M37 34L${x.toFixed(2)} ${y.toFixed(2)}" stroke="#ffc786" stroke-width="1.6"/>
  <circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="3.3" fill="#ffc786"/>
  <circle cx="37" cy="34" r="2" fill="#fff"/>
  <g font-size="8" fill="#afc3d0" text-anchor="middle"><text x="9" y="46">正面</text><text x="65" y="46">背面</text></g></svg>`;
}

function context(d){
  const lines=[heading(d),num(d.distance_u)?'距眼位 '+d.distance_u+' u':'距离未知'];
  let extra=wall(d.blocked);
  if(num(d.turn_deg))extra+=' · 此前 '+Math.round(1000*d.turn_s)+' ms 转动 '+fixed(d.turn_deg,'°');
  return `<div class="sf-sight">${headingGraphic(d)}<div><b>${lines.join(' · ')}</b><span>${extra}</span></div></div>`;
}

export function flashObservationHTML(rd,record,world=null){
  const b=record.blind;
  if(b?.status!=='recorded')return '';
  const d=flashDetail(rd,record.observer_id,record.requested_tick,world,record.tick_rate);
  if(!d||d.source_tick!==b.source_tick)return '<p class="rt-note">受闪时长已记录，闪白和眩晕程度未知。</p>';
  const alpha=num(d.max_alpha)?'录像中的 '+fixed(d.max_alpha)+' 是亮度参数上限。':'画面亮度未记录。';
  const overlap=d.overlap?'<span>多次受闪记录重叠。按剩余最长的一条展示，不累加强度。</span>':'';
  return `<div class="sf-card"><b>受闪时长 ≠ 闪白程度</b>${context(d)}${overlap}
    <span>${alpha}实际闪白和眩晕程度未知，不能仅按时长判断丢失枪线。</span>
    <span>夹角按起爆时视线与眼位到爆点连线估算。遮挡仅查静态地图。</span></div>`;
}

function flashContact(rd,e,hz,seconds){
  if(!num(hz)||hz<=0||seconds===null||seconds<=0)return '';
  const id=e.victim_id;
  const jump=(tick,label)=>{
    if(tick===e.tick)return `<span>${label} · 同 tick，先后未知</span>`;
    const delay=(tick-e.tick)/hz;
    const phase=delay<seconds?'记录内':'记录结束后';
    return `<button type="button" class="sf-contact" data-u-time="${tick}" data-observer="${clean(id)}"
      title="定位到 tick ${tick}"><b>${label}</b><i>起爆 +${delay.toFixed(2)} 秒 · ${phase} ↗</i></button>`;
  };
  let html='',firstShot=null;
  if(Array.isArray(rd?.gunfire)){
    const shots=rd.gunfire.filter(s=>s[1]===id&&num(s[0])&&s[0]>=e.tick&&(s[0]-e.tick)/hz<seconds);
    if(shots.length){
      firstShot=Math.min(...shots.map(s=>s[0]));
      html+=jump(firstShot,'开火 '+shots.length+' 次 · 首发');
    }else html+='<span>记录窗口内未见枪械开火</span>';
  }
  if(Array.isArray(rd?.impacts)){
    const hit=rd.impacts.filter(s=>s.gun&&s.hp>0&&num(s.tick)&&s.tick>=e.tick&&
      (s.tick-e.tick)/hz<=5&&(s.actor_id===id||s.victim_id===id)).sort((a,b)=>a.tick-b.tick)[0];
    if(hit){
      const label=(hit.actor_id===id?'打出':'受到')+'枪伤 '+Math.round(hit.hp)+' HP';
      html+=hit.tick===firstShot?`<span>与首发同刻 · ${label}</span>`:jump(hit.tick,label);
    }
  }
  return html;
}

// Post-match utility rail only. The user may inspect all affected players
// here, including gunfire inside the recorded interval. No causal labels.
export function flashUtilityHTML(rd,item,world=null,hz=64,names={}){
  if(item?.type!=='flashbang'||!Array.isArray(item.flashes)||!item.flashes.length)return '';
  const body=item.flashes.map(e=>{
    if(!e.victim_id||!num(e.tick)||e.tick!==item.tick)return '';
    const seconds=num(e.blind_seconds)&&e.blind_seconds>=0?e.blind_seconds:null;
    const d=one(rd,e.victim_id,{source_tick:e.tick},world,hz,e.id);
    const span=seconds===null?'时长未知':seconds.toFixed(2)+' 秒';
    return `<div class="sf-row"><b>${clean(names?.[e.victim_id]??e.victim_id)}　${span}</b>${context(d)}${flashContact(rd,e,hz,seconds)}</div>`;
  }).join('');
  if(!body)return '';
  return `<section class="sf-card"><b>受闪时长 ≠ 闪白程度</b>${body}
    <span>夹角取起爆时眼位和朝向，遮挡只查静态地图。看受闪记录内的开火和起爆后 5 秒内首条对敌枪伤。多闪重叠可能重复计入。</span>
    <span>实际闪白和眩晕程度未知。开火与否不能单独证明这颗闪是否奏效。</span></section>`;
}
