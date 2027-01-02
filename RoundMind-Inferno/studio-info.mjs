// This panel receives a restricted observation. No post-match lookup.
import {queryObservation,throwWindow} from './studio-observation.mjs';
import {flashObservationHTML} from './studio-flash.mjs';
import {directionName,directions,cellName,inferredAreas,bearingName,cueNames,throwNames,interval,score,direct} from './studio-info-model.mjs';
const esc = value => String(value ?? '—').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const num = Number.isFinite;
const show = (n, suffix='') => num(n) ? n + suffix : '—';
const pct = (a,b) => b ? Math.round(100*a/b) + '%' : '—';
const fmt = (v,n=1) => num(v) ? v.toFixed(n) : '—';
const title = (left,right='') => `<h4>${left}<small>${right}</small></h4>`;
const muted = s => `<p class="rt-muted">${s}</p>`;
const note = s => `<p class="rt-note">${s}</p>`;
const stat = (value, label) => `<div><b>${value}</b><small>${label}</small></div>`;
const jump = (t,body,extra='',r='') =>
  `<button type="button" class="rt-jump ${extra}" data-go="${t}" data-r="${r}" title="定位到 tick ${t}">${body}<i aria-hidden="true">↗</i></button>`;
const tabs = (choices,key,current) => `<div class="rt-tabs">${choices.map(([value,label])=>
  `<button type="button" aria-pressed="${current===value}" data-opt="${key}" data-val="${value}">${label}</button>`
).join('')}</div>`;
const equip = {pistol:'手枪局',eco:'经济局',force:'强起',half_buy:'半起',half:'半起',full:'满装',full_buy:'满装',unknown:'装备未知'};
const whyUnknown={
  missing_geometry:'缺少地图碰撞网格',dead:'已阵亡，当前没有本人视角',missing_pose:'眼位或朝向缺失',
  missing_smoke_channel:'未保留烟雾记录',unsupported_rate:'烟雾模型仅支持 64 Hz',
  missing_smoke_position:'烟雾落点不全',measurement_unavailable:'当前无法核实遮挡',
  missing_tick_rate:'录像频率缺失',blind:'受闪记录中，实际视野未知',pause_to_measure:'暂停后可测量'
};
const explain=x=>whyUnknown[x?.reason]??'记录不足';

function evidenceHeader(ctx,record) {
  const {source_tick:t,requested_tick:q,tick_rate:hz}=record;
  const gap=q-t,dt=gap===0?'同帧':hz?'早 '+Math.round(1000*gap/hz)+' ms':'早 '+gap+' tick';
  return `<div class="m2-record"><div><small>查询 tick</small><b>${q}</b></div>
    <button type="button" data-go="${t}" title="回到原始采样帧"><small>采样 tick · ${dt}</small><b>${t} ↗</b></button>
    <button type="button" class="m2-export" data-evidence title="保存当前时刻的受限观测、估算方法和证据引用">导出证据<small>JSON ↓</small></button></div>`
    +(!ctx.rd?note('此片段未保留声音、受闪和道具事件。只核对已有的采样和地图几何。'):'');
}

function opticalPanel(ctx,evidence) {
  const {record:{blind:b},estimates:{smoke:m}}=evidence;
  let html=title('当时视野受什么影响',ctx.me?.action?.scoped?'开镜 · '+(ctx.me.fov>0&&ctx.me.fov<90?'FOV '+ctx.me.fov+'°':'倍率未知'):'本人 · 采样证据');
  html+=b.status==='recorded'?jump(b.source_tick,`<time>${ctx.stamp(b.source_tick)}</time>
    <span class="rt-hot">受闪 ${fmt(b.duration_s,2)} 秒</span><small>${b.remaining_s===0?'已到结束时刻':'余 '+fmt(b.remaining_s,2)+' 秒'}</small>`)
    :`<div class="rt-line"><b>${b.reason==='no_current_player_blind'?'此刻无本人受闪记录':'受闪时长未知'}</b><span>${b.reason==='no_current_player_blind'?'本人视角':b.reason==='missing_duration'?'事件缺少时长':'缺少受闪数据'}</span></div>`;
  if(b.status==='recorded'){
    let world=null;
    try{world=ctx.getWorld?.()??ctx.world??null;}catch{}
    html+=flashObservationHTML(ctx.rd,evidence.record,world);
  }
  if(m.reason==='pause_to_measure')return html+'<button type="button" class="rt-jump" data-optics="1"><span>暂停并测量 135 条视线</span><i>↗</i></button>';
  if(m.status!=='estimated')return html+muted('烟雾遮挡未知 · '+explain(m));
  const pc=x=>fmt(100*x,x<.01?2:1)+'%';
  const conclusion=m.center<.1?'中央视线被烟阻挡':m.center<.5?'中央视线受烟影响':
    m.affected>0?'部分周边视线受烟影响':'未采到明显烟雾遮挡';
  const back=num(m.coincident_cue_tick)?jump(m.coincident_cue_tick,
    '<time>'+ctx.stamp(m.coincident_cue_tick)+'</time><span>回看起烟同刻的道具声</span><small>未确认同源</small>'):'';
  return html+`<p class="m2-grade">${conclusion} · 估算</p>
    <section class="rt-grid m2-optics">${stat(pc(m.center),'中心透射率')}${stat(pc(m.affected),'周边受影响')}${stat(pc(m.blocked),'周边被阻挡')}</section>`+
    back+note('16∶9 视野取 15 × 9 条射线，遇墙截止。周边 134 格按立体角加权，透射率低于 50% 算受影响，低于 10% 算阻挡。未见结束的烟按 22 秒估计。');
}


const age=s=>s<.01?'刚刚':fmt(s,s<1?2:1)+' 秒前';
const label=(r,sector)=>cellName(r.map_id,sector);
const strength=s=>num(s.strength)?(s.faint===true?'微弱 ':s.faint===false?'可达 ':'')+s.strength+'%':'强度未知';
const bar=(level,label)=>`<span class="si-bar" aria-label="${esc(label)}"><i style="width:${Math.min(100,Math.max(0,level))}%"></i></span>`;
const more=(state,n)=>n>0?`<button type="button" class="rt-more" data-more>${state.more?'收起':'展开其余 '+n+' 条'}</button>`:'';
const historyButton=(t,time,subject,sub,value='')=>jump(t,
  `<time>${time}</time><span class="si-copy"><b>${subject}</b><small>${sub}</small></span><strong>${value}</strong>`,'si-event');
const gearName=k=>Object.hasOwn(throwNames,k)?throwNames[k]:'其他道具';

function polar(values,description){
  const paths=values.map((value,i)=>{
    const r=17+37*Math.sqrt(Math.max(0,value)),ang=Math.PI/10;
    const arc=(a,b)=>`M${-a*Math.sin(ang)},${-a*Math.cos(ang)} L${-b*Math.sin(ang)},${-b*Math.cos(ang)} A${b},${b} 0 0 1 ${b*Math.sin(ang)},${-b*Math.cos(ang)} L${a*Math.sin(ang)},${-a*Math.cos(ang)} A${a},${a} 0 0 0 ${-a*Math.sin(ang)},${-a*Math.cos(ang)}Z`;
    return `<g transform="rotate(${i*45})"><title>${directions[i]} · ${value?'强度 '+Math.round(value*100):'缺少线索'}</title>
      <path d="${arc(13,54)}" fill="#263948"/>
      ${value?`<path d="${arc(13,r)}" fill="currentColor" opacity="${.55+value*.45}"/>`:''}</g>`;
  }).join('');
  return `<svg viewBox="-70 -70 140 140" role="img" aria-label="${description}">${paths}
    <circle r="34" stroke="#95b7bb" fill="none" stroke-opacity=".33" stroke-dasharray="1 4"/>
    <path d="M0 -9L7 6L0 3L-7 6Z" fill="#f5f9fd"/>
    <g fill="#bfd5dc" font-size="11" text-anchor="middle"><text y="-58">前</text><text y="67">后</text>
      <text x="-63" y="4">左</text><text x="63" y="4">右</text></g></svg>`;
}

// L2 summary stays visually separate from the observations and is calculated
// solely from the per-listener projection. No roster or opponent positions.
function areaPanel(ctx,evidence,detail=false){
  const {record:r,estimates:{sounds}}=evidence;
  const areas=inferredAreas(r,sounds);
  const intensity=Array(8).fill(0);
  for(const g of areas)if(g.bearing>=0&&g.bearing!==null)intensity[g.bearing]=Math.max(intensity[g.bearing],score(g.weight)/100);
  const list=areas.slice(0,detail?areas.length:3).map(g=>{
    const place=esc(g.name),dir=bearingName(g.bearing),size=score(g.weight);
    return `<button class="si-zone" type="button" data-go="${g.t}" title="${place} · ${g.sector} · 最后线索 tick ${g.t}">
      <span>${dir} · ${place}</span><b>${interval(g)} 人</b>
      ${bar(size,'相对信号 '+size)}
      ${detail?`<small>${g.sources.map(s=>cueNames[s]||s).join('、')} · ${age(g.age)} · 时效余 ${pct(g.fresh,1)} ↗</small>`:''}</button>`;
  }).join('');
  const keys=sounds.signals,nonPlayer=keys?.length&&keys.every(s=>!direct(s));
  const preview=areas.length?
    `<div class="si-region-grid">${polar(intensity,'按本人当前朝向，声源区的相对强弱')}<div>${list}</div></div>`:
    muted(!keys?'缺少声音通道，人数未知。':nonPlayer?'仅有爆点或落地线索，无法估计人数。':'没有足够的人员声源，人数未知。');
  const detailBtn=`<button type="button" class="si-show" data-opt="infoPage" data-val="areas">展开估计 ↗</button>`;
  const reviewBtn='<button type="button" class="si-review" data-review-now>离开观测，核对赛后误差 ↗</button>';
  const tier=ctx.rd?.channels?.[ctx.me.id]?.tier;
  const model=`${r.player.side} · ${Object.hasOwn(equip,tier)?equip[tier]:'装备未知'}，时效每 ${sounds.half_life_s} 秒减半。从声音发生时的本人位置，按八向方位和五档强弱估算 650 u 方格。可能落在邻区，不区分楼层。相对方向跟随本人当前朝向。`;
  return `<section class="si-estimate${detail?' is-expanded':''}"><div class="si-cap"><b>区域人数推断</b>${detail?'<small>过去 15 秒</small>':detailBtn}</div>
    ${preview}${note('按听者方位和声音强弱估区。条越长，信号越强。爆点和落地声不计人数。')}
    ${detail?note('只用枪声、脚步与出手声。近 0.55 秒内同区同类声取最强一次，压低连发的影响。弱音或超过 0.75 秒的线索允许该区已空。')+
      (keys?note(model):'')+note('估计区间未经校准，不能跨区相加。未标出的方向也可能有人。观测导出不含人数推断。')+reviewBtn:''}
    </section>`;
}

function soundPanel(ctx,state,evidence){
  const {record:r,estimates:{sounds}}=evidence;
  if(!sounds.signals)return muted('未保留声音通道。无法判断哪边有动静。');
  const all=sounds.signals;
  const signals=all.filter(s=>state.audio==='all'||s.kind===state.audio||
    (state.audio==='util'&&(s.kind==='throw'||s.kind==='bounce'))||
    (state.audio==='weak'&&s.faint));
  const weights=Array(8).fill(0);
  for(const s of signals)if(s.dir!==null&&num(s.weight))weights[s.dir]=Math.max(weights[s.dir],s.weight);
  let html=title('声音来自哪边','相对事发时朝向');
  const first=signals[0];
  html+=tabs([['all','全部'],['gun','枪声'],['step','脚步'],['util','隐声'],['blast','爆点'],['weak','弱音']],'audio',state.audio);
  const count=kind=>all.filter(s=>s.kind===kind).length;
  const desc=first?`<div><b>${directionName(first.dir)} · ${cueNames[first.kind]}</b>
    <small>${age(first.age)} · 估计在${label(r,first.sector)}</small>
    <small>强度 ${strength(first)}</small>${bar(first.strength??0,'传播强度')}
    <small>时效余 ${pct(first.fresh,1)}</small>${bar(first.fresh*100,'时效余量')}</div>`:
    muted('过去 15 秒没有这类线索。不能据此排除附近有人。');
  html+=`<section class="si-rosette">${polar(weights,'声音发生时的方向，按最强声音和时效余量显示')}${desc}</section>`;
  html+=note('每个方向取最强的一条，按时效衰减。强度显示五档估算值。区域由声音发生时的本人位置、八向方位和强弱档推算。');
  html+=title('声音记录','近 15 秒 · '+signals.length+' 条');
  for(const s of signals.slice(0,state.more?signals.length:5)){
    const hint=direct(s)?'估区 · '+label(r,s.sector):'仅道具声';
    html+=historyButton(s.t,ctx.stamp(s.t),directionName(s.dir)+' · '+cueNames[s.kind],
      hint+' · '+age(s.age)+' · 时效 '+pct(s.fresh,1),strength(s));
  }
  html+=more(state,signals.length-5);
  html+=title('不易分辨的声音','过去 15 秒');
  html+=`<div class="rt-grid si-trio">${stat(count('throw'),'出手声代理')}${stat(count('bounce'),'疑似落地')}${stat(all.filter(s=>s.faint).length,'弱音线索')}</div>`;
  html+=note('拉环缺少独立事件，只按道具出手时刻估计。弹跳按轨迹转向估计，记录在第三个采样点到达时。落地和爆点不能定位投掷者。');
  html+=title('声音能传多远','参考半径 · u');
  const radii=[['枪声',2400],['脚步',1100],['出手声',650],['碰撞',900],['道具生效',2000]];
  html+=radii.map(([name,d])=>`<div class="si-range"><span>${name}</span>${bar(100*d/2400,name+' '+d+' u')}<b>${d}</b></div>`).join('');
  return html+note('按距离衰减，达到参考半径的 55% 时强度约减半。超过 72% 算弱音，超过 115% 不收录。未计墙体、环境混音或本人漏听。');
}

function throwPanel(ctx,evidence){
  const {record:r,estimates:{recovery}}=evidence;
  const {tick,hz}=ctx;
  let html=title('己方道具密度','含本人 · 过去 3 秒');
  if(!r.throws)return html+muted('未保留己方投掷通道，投掷次数与前后摇未知。');
  const window=throwWindow(r.throws.map(s=>[s.source_tick,r.player.side,s.kind,s.player_id]),r.player.side,tick,hz,
    recovery.pre_ticks,recovery.post_ticks);
  const {events,concurrent,same,counts,active}=window;
  if(!events.length)return html+muted('这段时间没有记录到己方出手。');
  html+=`<div class="rt-grid si-trio">${stat(events.length,'总出手')}${stat(concurrent,'同刻最多')}${stat(same.total,'同刻同类最多')}</div>
    <div class="rt-line">${counts.map(([k,n])=>'<b>'+gearName(k)+' × '+n+'</b>').join('')}</div>`;
  html+=jump(window.peak_tick,'<time>'+ctx.stamp(window.peak_tick)+'</time><span>同一 tick 出手峰值</span><b>'+concurrent+' 次</b>');
  html+=jump(same.t,'<time>'+ctx.stamp(same.t)+'</time><span>同类峰值 · '+gearName(same.kind)+'</span><b>'+same.total+' 次</b>');
  html+=title('出手前后窗口','估计后摇中 '+active+' 次');
  html+='<div class="si-key"><span>前摇</span><span>出手</span><span>后摇</span><span>当前时刻</span></div>';
  const at=x=>Math.max(0,Math.min(100,100*(1-(tick-x)/(3*hz))));
  for(const e of events){
    const before=Math.max(e.start,ctx.replay.start??e.start),after=Math.min(e.end,tick);
    const recoveryText=e.active?'后摇余 '+fmt((e.end-tick)/hz,2)+' 秒':'后摇已过';
    html+=`<div class="si-throw">${jump(e.t,'<time>'+ctx.stamp(e.t)+'</time><span>'+ctx.who(e.id)+' · '+gearName(e.kind)+'</span><small>'+recoveryText+'</small>')}
      <div class="si-strip" aria-label="前摇和后摇在过去三秒内的区间"><i style="left:${at(before)}%;width:${at(e.t)-at(before)}%"></i>
      <i style="left:${at(e.t)}%;width:${at(after)-at(e.t)}%"></i><b style="left:${at(e.t)}%"></b></div>
      <div class="si-ticks"><button type="button" data-go="${before}">回看前摇 #${before} ↗</button>
      <button type="button" data-go="${after}">${e.active?'截至':'后摇结束'} #${after} ↗</button></div></div>`;
  }
  return html+note('同刻指同一 tick。仅在出手后回看前摇 '+fmt(recovery.pre_ticks/hz,2)+' 秒，后摇取 '+fmt(recovery.post_ticks/hz,3)+' 秒。窗口为固定估计，不能证明当时能否开枪。');
}


function coverPanel({record:r,estimates:{eye,cover:c}}){
  let html=title('眼位和掩体','地图版本未知');
  if(eye.position)html+=`<div class="rt-line"><b>${label(r,eye.sector)} · 眼高 ${fmt(eye.height_u)} u</b>
    <span>朝向 ${fmt(r.player.yaw_deg)}°　俯仰 ${fmt(r.player.pitch_deg)}°</span></div>`;
  if(!c.rays)return html+muted(explain(c));
  const f=v=>num(v)?fmt(v,0):'—';
  html+=`<div class="m2-cover"><small>距离 u</small><small>前</small><small>右</small><small>后</small><small>左</small>
    <small>眼高</small>${c.rays.map(v=>'<b>'+f(v.eye_u)+'</b>').join('')}
    <small>腰高</small>${c.rays.map(v=>'<b>'+f(v.waist_u)+'</b>').join('')}</div>`;
  const step=num(c.delta_z_u)?(c.delta_z_u>0?'+':'')+fmt(c.delta_z_u)+' u':
    c.floor_reason==='blocked'?'未知，前方受阻':'未知，未找到地面';
  return html+note('前方 64 u 处地面相对脚底高差 '+step+'。横线表示 192 u 内未碰到表面。眼高按蹲姿在 46–64 u 间估算，碰撞面未必能挡住子弹。');
}

const zoneList=(record,zones)=>[...new Set(zones.map(z=>label(record,z)))].join('、');
function teamPanel(ctx,state,{record:r,estimates:{sight:s}}){
  if(!s.rows)return muted(explain(s));
  let html=title('己方此刻能扫到哪里','点击切换观察者');
  for(const row of s.rows){
    const status=row.zones?zoneList(r,row.zones)||'视线在近处截止':explain(row);
    html+=`<button class="rt-person m2-person" type="button" data-pid="${esc(row.id)}" aria-pressed="${row.id===r.observer_id}">
      <span>${ctx.who(row.id)}</span><span title="${esc(row.zones?.join(' '))}">${row.alive===false?'已阵亡':status}</span></button>`;
  }
  if(!s.history)return html+muted(ctx.playing?'暂停后可核对过去 15 秒的覆盖变化。':'缺少地图，无法核实此前视线。');
  const lost=s.history.filter(x=>x.uncovered?.length);
  const changes=s.history.filter(x=>x.last_alive||x.before_sector_change);
  html+=title('现在哪些方向没再扫到','过去 15 秒');
  const shown=new Set();
  const unobserved=[];
  for(const h of lost){
    const zones=h.uncovered.filter(z=>!shown.has(z));
    if(!zones.length)continue;
    zones.forEach(z=>shown.add(z));
    unobserved.push(historyButton(h.source_tick,ctx.stamp(h.source_tick),zoneList(r,zones),
      ctx.who(h.id)+' · '+age((ctx.tick-h.source_tick)/ctx.hz),pct(h.freshness,1)));
  }
  if(unobserved.length)html+=unobserved.slice(0,state.more?unobserved.length:4).join('')+more(state,unobserved.length-4);
  else html+=muted(s.rows.some(row=>row.alive!==false&&!row.zones)?'有队员缺少有效视线，当前覆盖变化未知。':'未检出丢失的采样区域。');
  html+=title('队友换位或阵亡前','最后可核对的采样');
  if(!changes.length)html+=muted('窗口内没有记录到换区或阵亡前的采样。');
  for(const h of changes.slice(0,state.more?changes.length:6)){
    const where=h.reason?explain(h):zoneList(r,h.zones)||'射线在近处截止';
    html+=historyButton(h.source_tick,ctx.stamp(h.source_tick),ctx.who(h.id)+' · '+(h.last_alive?'阵亡前':'换区前'),where,pct(h.freshness,1));
  }
  return html+more(state,changes.length-6)+note('时效每 '+s.half_life_s+' 秒减半。每秒复查一次，补查换区与阵亡前采样。')+
    note('每位队员取 5 条视线，常规左右各 36°，已知开镜视场时收窄到镜内，最远 1300 u。'+
      (ctx.rd?.smokes?'墙面截断，体素烟透射率低于 10% 时停止。':'未记录烟雾，仅参考静态地图。')+
      '覆盖仅指可能的视野，无法证明看到了人或报过点。');
}

export function info(ctx,state) {
  const e=queryObservation(ctx);
  const {record:r,estimates:m}=e;
  if(!m)return muted('此前没有有效采样，无法判断当时视野。');
  const page=state.infoPage||'view';
  const nav=tabs([['view','视野'],['sound','声音'],['throw','投掷'],['team','队伍'],['areas','估计']],'infoPage',page);
  let body='';
  if(page==='sound')body=soundPanel(ctx,state,e);
  else if(page==='throw')body=throwPanel(ctx,e);
  else if(page==='team')body=teamPanel(ctx,state,e);
  else if(page==='areas')body=areaPanel(ctx,e,true);
  else{
    const active=r.blind?.status==='recorded';
    if(ctx.rd&&!active)body+=areaPanel(ctx,e);
    body+=opticalPanel(ctx,e);
    if(ctx.rd&&active)body+=areaPanel(ctx,e);
    const previous=m.sight?.prior_flashes?.[0];
    if(previous)body+=historyButton(previous.source_tick,ctx.stamp(previous.source_tick),'此前受闪',
      '回看受闪记录',num(previous.duration_s)?fmt(previous.duration_s,2)+' 秒':'时长未知');
    body+=coverPanel(e);
  }
  return '<section class="si">'+evidenceHeader(ctx,r)+nav+body+
    note('RBDS 1.0 · 本人观测。导出文件仅含采样、物理估算和证据引用。')+'</section>';
}
