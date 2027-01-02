// Before the cut only the frozen observer record and the observer's history
// are used. No side roster, outcome, engagement label or opposing pose input.
import {sampleAt} from './studio-core.mjs';
import {inferredAreas,interval,bearingName,cellName,direct,directionName} from './studio-info-model.mjs';

const num=Number.isFinite;
const esc=x=>String(x??'未知').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
function weapon(x){
  if(typeof x!=='string'||!x)return '武器未知';
  const k=x.toLowerCase().replace(/^weapon_/,'').replaceAll(' ','_');
  if(k.startsWith('knife'))return '匕首';
  const table={hkp2000:'P2000',usp_silencer:'USP-S',glock:'Glock-18',ak47:'AK-47',m4a1_silencer:'M4A1-S',m4a1:'M4A4',
    flashbang:'闪光弹',smokegrenade:'烟雾弹',hegrenade:'手雷',incgrenade:'燃烧弹',molotov:'燃烧瓶'};
  return Object.hasOwn(table,k)?table[k]:esc(k.replaceAll('_',' ').toUpperCase());
}
const seconds=n=>num(n)?n.toFixed(2)+' 秒':'时长未知';
const stat=(name,v)=>`<div><small>${name}</small><b>${v}</b></div>`;
const note=v=>`<p class="sn-note">${v}</p>`;
const jump=(at,name,aside,aim=false)=>`<button type="button" ${aim?'data-sense-aim':'data-sense-time'}="${at}" title="${aim?'查看本人枪法':'查看当时信息'} · t ${at}"><span>${name}</span><small>${aside} ↗</small></button>`;
const labels={gun:'枪声',step:'脚步',throw:'道具出手',bounce:'疑似弹跳',blast:'道具生效'};
const names={smokegrenade:'烟',flashbang:'闪',hegrenade:'雷',molotov:'火',incgrenade:'火',fire:'火',decoy:'诱饵'};
const pos=a=>Array.isArray(a)&&a.length===3&&a.every(num);
const angle=(a,b)=>Math.abs(((b-a)%360+540)%360-180);
function pose(rows,side,id,t){
  const r=rows?.find(a=>a?.[1]===side&&a[0]===id);
  return r?{t,alive:r[2]===true||r[2]===1,dead:r[2]===false||r[2]===0,
    position:r.slice(3,6),yaw:r[6],weapon:r[9]}:null;
}
function motion(rows){
  let distance=0,turn=0,space=true,heading=true,gaps=0;
  for(let i=1;i<rows.length;i++){
    const a=rows[i-1],b=rows[i];
    if(!a?.alive||!b?.alive||b.t-a.t>8||b.t<=a.t){gaps++;continue;}
    if(pos(a.position)&&pos(b.position)){
      const d=Math.hypot(b.position[0]-a.position[0],b.position[1]-a.position[1]);
      if(d>150)space=false;else distance+=d;
    }else space=false;
    if(num(a.yaw)&&num(b.yaw))turn+=angle(a.yaw,b.yaw);else heading=false;
  }
  const complete=rows.length>1&&!gaps;
  return {distance:complete&&space?Math.round(distance):null,turn:complete&&heading?Math.round(turn):null};
}
const metrics=m=>`<div class="sn-metrics">${stat('平面路程',num(m.distance)?m.distance+' u':'未知')}${stat('累计水平转角',num(m.turn)?m.turn+'°':'未知')}</div>`;
const valid=(a,lo,hi)=>Number.isInteger(a)&&a>=lo&&a<=hi;
function previous(replay,r){
  const lo=r.requested_tick-2*r.tick_rate,rows=[];
  if(!Array.isArray(replay?.frames))return rows;
  for(let i=sampleAt(replay,r.source_tick);i>=0;i--){
    const t=replay.frames[i][0];
    if(t<lo)break;
    const a=pose(replay.frames[i][1],r.player.side,r.observer_id,t);
    if(!a?.alive)break;
    rows.push(a);
  }
  return rows.reverse();
}
function observed(snapshot,replay){
  const r=snapshot.record,p=r.player,t=r.requested_tick,hz=r.tick_rate;
  const past=previous(replay,r),m=motion(past),e=snapshot.estimates||{};
  const at=a=>seconds((t-a)/hz)+'前';
  const sounds=Array.isArray(e.sounds?.signals)?e.sounds.signals.filter(s=>valid(s?.t,t-15*hz,t)).sort((a,b)=>b.t-a.t):null;
  const cue=sounds?.find(direct),other=sounds?.find(s=>!direct(s));
  const toss=r.throws?.filter(a=>valid(a?.source_tick,t-3*hz,t)).sort((a,b)=>b.source_tick-a.source_tick);
  const blind=r.blind?.status==='recorded'&&valid(r.blind.source_tick,0,t)?r.blind:null;
  const smoke=e.smoke?.status==='estimated'&&num(e.smoke.center)?e.smoke.center:null;
  const dim=smoke!==null&&smoke<.1;
  const stale=t-r.source_tick>8;
  const headline=stale?'本人采样已过期':dim?'准星方向烟雾遮挡较强':blind?(blind.remaining_s===0?'受闪记录已到结束时刻':'当前有受闪记录'):
    cue&&t-cue.t>3*hz?'最近的人员声源已过 3 秒':cue?`${esc(directionName(cue.dir))}曾有${labels[cue.kind]}线索`:other?'只有道具声线索':sounds?'没有近期人员声源':'声音记录缺失';
  let html=`<div class="sn-cap"><span>当时信息</span><span>R${r.round_number}　t ${t}</span></div>
    <div class="sn-lead"><div>${esc(p.side)} · ${weapon(p.weapon_id)} · ${num(p.health)?p.health+' HP':'血量未知'}</div>
    <strong>${headline}</strong><small>本人采样 t ${r.source_tick} · ${t===r.source_tick?'同刻':at(r.source_tick)}</small></div>`;
  if(stale)return html+note('当前时点缺少可用的本人姿态，跳回原采样核对。')+jump(r.source_tick,'查看最近采样','本人信息');
  if(cue){
    html+=jump(cue.t,`估区 · ${esc(cellName(r.map_id,cue.sector))} · ${cue.faint?'弱':''}${labels[cue.kind]}`,at(cue.t));
    const best=inferredAreas(r,{...e.sounds,signals:sounds})[0];
    if(best)html+=note(`按声音方位和强弱估算，当前${esc(bearingName(best.bearing))}的 ${esc(best.name)} 声源较强，${interval(best)} 人。线索距今 ${seconds(best.age)}，其他方向仍可能有人。`);
  }else if(other)html+=jump(other.t,'道具声 · 无法估计人数',at(other.t));
  else html+=note(sounds?'过去 15 秒未检出可达声源，不能排除有人。':'本局无法从声音估计人员分布。');
  if(blind)html+=jump(blind.source_tick,'本人受闪 · 程度未知',at(blind.source_tick));
  if(toss?.length)html+=jump(toss[0].source_tick,`己方 3 秒内 ${toss.length} 次投掷 · 最近为${names[toss[0].kind]||'道具'}`,at(toss[0].source_tick));
  const lost=e.sight?.history?.find(a=>valid(a?.source_tick,t-3*hz,t)&&a.id!==r.observer_id&&
    (a.last_alive||a.before_sector_change)&&a.uncovered?.length&&!a.static_only);
  if(lost)html+=jump(lost.source_tick,`队友${lost.last_alive?'离场':'换位'}前的视线 · ${esc(cellName(r.map_id,lost.uncovered[0]))}`,at(lost.source_tick))+
    note('这片区域目前没有己方采样线覆盖，不能断言那里有人。');
  const optics=smoke===null?'烟雾透射未知':`中心烟雾透射率约 ${(100*smoke).toFixed(2)}%`;
  const flare=blind?'时长不能判断闪白程度':r.blind?.reason==='no_current_player_blind'?'当前无本人受闪记录':'受闪未知';
  html+=note(optics+'。'+flare+'。'+(toss==null?'己方投掷记录缺失。':''));
  if(past.length>1)html+=`<div class="sn-sub">此前 ${seconds((r.source_tick-past[0].t)/hz)} · 本人轨迹</div>`+metrics(m);
  else html+=note('此前 2 秒缺少连续的本人轨迹。');
  html+=jump(t,'查看完整本人信息','t '+t);
  return html;
}

// Read after the explicit reveal only. The follow-up is bounded by the
// observer leaving play, round end and 3 s, whichever occurs first.
function followup(rd,replay,r){
  const t=r.requested_tick,id=r.observer_id,hz=r.tick_rate,p=r.player;
  const horizon=t+3*hz,cap=Math.min(replay.end,horizon);
  let end=cap,why=cap<horizon?'回合结束':'观察到 3 秒';
  const rows=[{t:r.source_tick,alive:true,position:p.position,yaw:p.yaw_deg,weapon:p.weapon_id}];
  const moves=[];
  for(let i=sampleAt(replay,t)+1;i<replay.frames.length;i++){
    const at=replay.frames[i][0];
    if(at>cap)break;
    const a=pose(replay.frames[i][1],p.side,id,at);
    if(!a||!a.alive){end=at;why=a?.dead?'本人离场':'本人采样中断';break;}
    const prev=rows.at(-1);
    if(prev.weapon&&a.weapon&&prev.weapon!==a.weapon&&at-prev.t<=8)moves.push({at,label:'切换为 '+weapon(a.weapon)});
    rows.push(a);
  }
  const inRange=n=>valid(n,t+1,end);
  const ownFire=rd?.gunEvents?.filter(a=>inRange(a?.[1])&&a[0]===id).sort((a,b)=>a[1]-b[1]);
  const first=ownFire?.[0],at=first?.[1];
  const outgoing=rd?.throws?.filter(a=>inRange(a?.[0])&&a[3]===id);
  const incoming=rd?.impacts?.filter(a=>inRange(a?.tick)&&a.victim_id===id&&a.gun).sort((a,b)=>a.tick-b.tick)?.[0];
  const flash=rd?.flashes?.filter(a=>inRange(a?.[1])&&a[0]===id)?.[0];
  const rel=n=>'+'+seconds((n-t)/hz);
  const events=moves.slice(0,2);
  if(outgoing?.length)events.push({at:outgoing[0][0],label:'本人投出'+(names[outgoing[0][2]]||'道具')});
  if(flash)events.push({at:flash[1],label:'本人受闪 · 程度未知'});
  if(incoming)events.push({at:incoming.tick,label:'本人首次受枪伤'+(num(incoming.hp)?' · '+incoming.hp+' HP':'')});
  if(first)events.push({at,label:'首次开火 · '+weapon(first[2]),aim:true});
  const last=rows.at(-1),m=motion(rows);
  let html=`<section class="sn-after"><div class="sn-cap"><span>赛后核对 · ${seconds((end-t)/hz)}</span><span>${why}</span></div>`;
  html+=metrics(m)+note(`本人移动按 t ${r.source_tick} 至 ${last.t} 的存活采样累加。事件只核对 t ${t} 之后至 ${end}。`);
  for(const a of events.sort((a,b)=>a.at-b.at))html+=jump(a.at,a.label,rel(a.at),a.aim);
  if(first){
    const s=rd.first?.find(s=>s.t===at&&s.id===id&&s.w===first[2]);
    const pace=num(first[3])?first[3].toFixed(1)+' u/s':'速度未知';
    const status=s?.low!=null?(s.low?'分段首枪速度在参考范围内':'分段首枪速度超出参考值'):'未确认是分段首枪';
    const count=ownFire.filter(x=>x[4]?.length).length;
    html+=note(`${status}，${pace}。窗口内开火 ${ownFire.length} 次，${count} 次关联同刻伤害。`);
    if(incoming){
      const dt=at-incoming.tick;
      const msg=dt===0?'受枪伤与开火同刻，顺序未知。':dt>0?`首次受枪伤早于开火 ${seconds(dt/hz)}。`:`首次开火早于受枪伤 ${seconds(-dt/hz)}。`;
      html+=note(msg+'不能认定双方在打同一场交火。');
    }
  }else html+=note(ownFire?'此窗口未记录本人开火。':'这份录像缺少逐枪通道。');
  if(!rd?.impacts||!rd?.throws||!rd?.flashCoverage)html+=note('伤害、投掷或受闪通道不完整，缺项保留未知。');
  return html+note('先核对线索时效，再检查走位、开枪和受伤的先后。仅凭结果无法判断当时决策。')+'</section>';
}

export function senseUI({snapshot,rd,replay,tick,focusId,hz,mapId,reveal=false}){
  const r=snapshot?.record,p=r?.player;
  const invalid=!r||r.observation_mode!=='player_observation'||r.requested_tick!==tick||r.observer_id!==focusId||
    r.round_number!==replay?.n||r.tick_rate!==hz||!(hz>0)||!num(hz)||!Number.isInteger(tick)||
    (mapId&&r.map_id!==mapId)||r.status!=='recorded'||!valid(r.source_tick,0,tick)||p?.player_id!==focusId||!['T','CT'].includes(p?.side);
  const shell=s=>`<div class="sn-view">${s}</div>`;
  if(invalid)return shell(note('缺少匹配该人、回合和时刻的本人信息，无法核对。'));
  if(!p.alive)return shell(note(p.alive===false?'本人已离场，请回到存活时刻。':'本人存活状态未知。'));
  let html=observed(snapshot,replay);
  if(tick-r.source_tick>8)return shell(html);
  if(reveal===true){
    html+=Array.isArray(replay?.frames)&&num(replay.end)&&replay.end>=tick?followup(rd,replay,r):note('缺少后续采样或回合边界。');
  }else html+='<button type="button" data-sense-reveal>核对后续 3 秒</button>'+note('当前只显示此时及此前的证据。赛后对照单独展开。');
  return shell(html);
}
