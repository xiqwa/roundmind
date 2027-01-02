import {aimViews} from './studio-aim-view.mjs';
import {renderPosition} from './studio-radar.mjs';
import {positionProfile} from './studio-position.mjs';
import {duelContext} from './studio-mechanics.mjs';
import {fireSequence,motionEvidence} from './studio-aim.mjs';
// RoundMind M1 & M2 • Offline replay evidence panels.
import {info} from './studio-info.mjs';
import { measuredFrame,downloadObservation,audibleCues } from './studio-observation.mjs';
export { audibleCues,throwWindow,pastSmoke,coarseSignals } from './studio-observation.mjs';

const ui = new WeakMap();
export function resetTraining(container){ui.delete(container);}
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
const clock = (t,start,hz) => {
  const seconds = Math.max(0,(t-start)/hz);
  return Math.floor(seconds/60) + ':' + String(Math.floor(seconds%60)).padStart(2,'0') + '.' + Math.floor(seconds*10)%10;
};
const jump = (t,body,extra='',r='') =>
  `<button type="button" class="rt-jump ${extra}" data-go="${t}" data-r="${r}" title="定位到 tick ${t}">${body}<i aria-hidden="true">↗</i></button>`;
const tabs = (choices,key,current) => `<div class="rt-tabs">${choices.map(([value,label])=>
  `<button type="button" aria-pressed="${current===value}" data-opt="${key}" data-val="${value}">${label}</button>`
).join('')}</div>`;
const directions = ['正前','右前','右侧','右后','正后','左后','左侧','左前'];
const types = {gun:'枪声',step:'脚步',throw:'投掷',blast:'道具生效',bounce:'疑似碰撞'};
const parts = {head:'头部',chest:'胸部',stomach:'腹部',left_arm:'左臂',right_arm:'右臂',left_leg:'左腿',right_leg:'右腿',neck:'颈部'};
const guns = {ak47:'AK-47',m4a1:'M4A4',m4a1_silencer:'M4A1-S',usp_silencer:'USP-S',hkp2000:'P2000',ssg08:'SSG 08',galilar:'Galil AR',deagle:'沙鹰',glock:'Glock-18',fiveseven:'Five-SeveN'};
const gun = w => esc(guns[w] || w?.toUpperCase() || '武器未知');
function bodyMap(profile) {
  const hits=profile.mechanics.hitgroups;
  const total=Object.values(hits).reduce((a,b)=>a+b,0);
  if(!total) return muted('未记录枪械对敌伤害。');
  const body=[
    ['头部',hits.head||0,'<circle cx="40" cy="14" r="10"/>'],
    ['胸部',hits.chest||0,'<path d="M24 29L35 25H45L56 29L53 59H27Z"/>'],
    ['腹部',hits.stomach||0,'<path d="M27 62H53L55 82H25Z"/>'],
    ['手臂',(hits.left_arm||0)+(hits.right_arm||0),'<path d="M21 30L13 35L9 66L6 82L15 84L21 62ZM59 30L67 35L71 66L74 82L65 84L59 62Z"/>'],
    ['腿部',(hits.left_leg||0)+(hits.right_leg||0),'<path d="M25 85H39L35 138H22ZM41 85H55L58 138H45Z"/>']
  ];
  const other=total-body.reduce((s,v)=>s+v[1],0);
  if(other>0) body.push(['其他',other,'']);
  return `<div class="rt-body"><svg viewBox="0 0 80 144" aria-hidden="true">${
    body.map(([,count,shape])=>`<g fill="var(--rt-team)" opacity="${.15+.85*Math.sqrt(count/total)}">${shape}</g>`).join('')
  }</svg><div>${body.map(([name,count])=>`<div class="rt-dist"><span>${name}</span><div class="rt-bar"><i style="width:${pct(count,total)}"></i></div><b>${count}</b><small>${pct(count,total)}</small></div>`).join('')}</div></div>`
    +note(`全场 ${total} 条枪械伤害记录，按命中部位计数。一次开火可能对应多条记录。`);
}

function card(profile) {
  const k=profile.kda, m=profile.mechanics, o=profile.opening;
  return title('本场记录',`${profile.rounds} 回合`)
    +`<section class="rt-grid">${
      stat(k ? [k.kills,k.deaths,k.assists].join(' / ') : '—','击杀 / 阵亡 / 助攻')+
      stat(show(k?.adr),'ADR')+stat(show(profile.kast?.pct,'%'),'KAST')
    }</section>`
    +`<div class="rt-line"><span>普通助攻 <b>${show(k?.other_assists)}</b></span><span>闪光助攻 <b>${show(k?.utility_assists)}</b></span></div><div class="rt-line"><span>首杀 / 首死 <b>${show(o?.kills)} / ${show(o?.deaths)}</b></span><span>爆头击杀 <b>${show(m.headshot_kills)}</b></span></div>`;
}

function bars(shots,selected,stamp) {
  const hi=Math.max(120,...shots.map(s=>s.v||0));
  const h=v=>Math.max(2,Math.round(100*v/hi));
  return `<section class="rt-plot" aria-label="首枪速度，点选柱形查看证据">${shots.map(s=>
    `<button type="button" data-shot="${s.t}" aria-pressed="${s===selected}" title="${stamp(s.t)}　${gun(s.w)}　${show(s.v,' u/s')}">
      <i style="height:${h(s.v)}%" class="${s.low===null?'rt-unknown':s.low?'rt-low':'rt-high'}"></i>
      <em style="bottom:${h(s.limit)}%"></em></button>`
  ).join('')}</section><div class="rt-key"><span>≤ 参考速度</span><span>超出</span><small>最高刻度 ${Math.ceil(hi)} u/s</small></div>`;
}

function mechanics(ctx,state,p) {
  const {me,data,rd,stamp,tick,hz,who,round}=ctx;
  const all=rd.first.filter(s=>s.id===me.id);
  const weapons=[...new Set(all.map(s=>s.w))];
  if(!weapons.includes(state.weapon)) state.weapon='all';
  const shots=all.filter(s=>state.weapon==='all'||s.w===state.weapon);
  const sampled=shots.filter(s=>s.low!==null);
  const low=sampled.filter(s=>s.low).length;
  const near=shots.reduce((best,s)=>!best||Math.abs(s.t-tick)<Math.abs(best.t-tick)?s:best,null);
  const active=shots.find(s=>s.t===state.motion?.shot&&tick===state.motion?.tick);
  const past=shots.findLast(s=>s.t<=tick);
  const inSequence=past&&fireSequence(rd,past,data.gap)?.some(b=>b.t===tick);
  const shot=active || (inSequence?past:near);
  let result=title('分段首枪','本回合 · '+shots.length+' 次');
  if (!shot) {
    const others=Object.entries(data.rounds).flatMap(([r,d])=>{
      const first=d.first.find(s=>s.id===me.id);
      return first ? [[+r,first]] : [];
    });
    const next=others.find(([r])=>r>round)||others[0];
    return result+muted('此回合没有可核对的分段首枪。')+
      (next ? jump(next[1].t,`<span>查看第 ${next[0]} 回合首枪</span>`,'',next[0]) : '')+card(p);
  }
  if(weapons.length>1) result+=tabs([['all','全部'],...weapons.map(w=>[w,gun(w)])],'weapon',state.weapon);
  const hits=shot.hits;
  const h=hits.map(([victim,part,damage,status])=>
    `${who(victim)} · ${parts[part] || '部位未知'} · ${damage} HP${status==='alias'?'（别名匹配）':''}`);
  const channel=rd.channels?.[me.id];
  const prev=audibleCues(channel,shot.t-1,hz)[0];
  const cue=!Array.isArray(channel?.cues)?'缺少本人声音记录。':prev && shot.t-prev.t<=hz*3 ?
    `首枪前 ${fmt((shot.t-prev.t)/hz,2)} 秒，${directions[prev.dir]||'方位未知'}有${types[prev.kind]}线索。` : '首枪前 3 秒无可达声音记录。';
  result+=`<div class="rt-line"><span>阈值内 <b>${sampled.length ? low+' / '+sampled.length : '无样本'}</b></span><span>关联伤害 <b>${shots.filter(s=>s.hits.length).length} / ${shots.length}</b></span></div>`;
  result+=bars(shots,shot,stamp);
  const index=shots.indexOf(shot);
  const resultText=shot.low===null?'缺速度':shot.low?'阈值内':'超出参考速度';
  result+=`<section class="rt-detail">
    <div class="rt-cycle"><button type="button" title="上一枪" data-shot="${shots[(index-1+shots.length)%shots.length].t}" ${shots.length<2?'disabled':''}>‹</button>
    <b>${gun(shot.w)}　${index+1} / ${shots.length}</b>
    <button type="button" title="下一枪" data-shot="${shots[(index+1)%shots.length].t}" ${shots.length<2?'disabled':''}>›</button></div>
    <div class="rt-line"><strong>${fmt(shot.v)} <small>u/s</small></strong><small class="${shot.low===false?'rt-hot':'rt-lit'}">${resultText} · ${shot.limit} u/s</small></div>
    ${h.length ? h.map(t=>`<p>${t}</p>`).join('') : muted('同 tick 未关联对敌伤害。')}
    ${note(cue)}
    ${aimView.shotDetail(ctx,shot,fireSequence(rd,shot,data.gap))}
    ${jump(shot.t,`<time>${stamp(shot.t)}</time><span>定位首枪</span><small>tick ${shot.t}</small>`)}
    ${jump(Math.max(rd.live,shot.t-hz),'<span>回到开枪前 1 秒</span>')}
  </section>`;
  result+=note(`关联伤害含武器别名匹配。同枪相隔至少 ${data.gap} tick 算新一段。按水平速度分档，无法还原按键或准星落点。`);
  return result+card(p);
}

function duels(ctx,state) {
  const {rd,me,who,stamp}=ctx;
  const distance=d=>d==null?'na':d<500?'near':d<1000?'mid':'far';
  const pairs=rd.duels.filter(d=>d.pair.includes(me.id)&&(state.dist==='all'||distance(d.dist)===state.dist));
  const openings={first_received:'先受伤',first_dealt:'先造成伤害',same_tick:'同 tick 互伤',unobserved:'先后未知'};
  const outcomes={won:'击杀对手',lost:'被对手击杀',damage_only:'仅伤害',mutual:'互换',interrupted:'第三方介入'};
  const rows=pairs.map(d=>{
    const evidence=duelContext(ctx,d);
    const person=evidence.persons.find(p=>p.id===me.id);
    const sign=person===evidence.persons[0]?1:-1;
    const overview=evidence.persons.map(a=>`<div class="rm-combat"><b>${who(a.id)} · ${esc(a.location||'点位未知')}</b><span>${show(a.hp,' HP')}　${a.weapon?gun(a.weapon):'武器未知'}</span>
      <small>朝向偏差 ${show(a.facing,'°')}　掩体 ${show(a.cover,'/9')}　${a.flash==null?'受闪未知':a.flash?'有受闪记录，程度未知':'无受闪记录'}${a.flame?' · 邻近火区':a.flame==null?' · 火区未知':''}</small></div>`).join('');
    const other=d.pair.find(pid=>pid!==me.id);
    const role=d.roles.find(r=>r.id===me.id);
    return `<section class="rt-detail">${jump(d.t,`<time>${stamp(d.t)}</time><span>对位 ${who(other)}</span>`)}
      <div class="rt-line"><span>${openings[role.opening]}</span><b>${outcomes[role.result]}</b></div>
      <div class="rt-line"><small>打出 / 承受</small><b>${show(d.hp[me.id])} / ${show(d.hp[other])} HP</b><small>${show(d.dist,' u')}</small></div>
      ${overview}
      <div class="rt-line"><span>${evidence.smoke==null?'烟雾未知':evidence.smoke?'连线穿烟 · 估算':'未检出穿烟'}</span><small>本人高差 ${show(evidence.height==null?null:sign*evidence.height,' u')}</small></div>
      ${evidence.at!=null?jump(evidence.at,`<span>交火前快照</span><small>tick ${evidence.at}</small>`):muted('无足够近的交火前快照。')}
      ${aimView.lead(ctx,d)}
      ${d.end>d.t?jump(d.end,`<span>定位交火结束</span><small>tick ${d.end}</small>`):''}</section>`;
  });
  return title('对位时间线','本回合 · '+pairs.length+' 组') + tabs([['all','全部'],['near','近'],['mid','中'],['far','远'],['na','未知']],'dist',state.dist)
      +note('以起手距离分档。近距离小于 500 u，中距离 500 至不足 1000 u，远距离从 1000 u 开始。')
      + (rows.join('')||muted('该距离档没有可核对的对位记录。'))
      + note('地名取当次伤害时的区域记录。双方血量、武器与几何取之前 8 tick 内的最近快照。掩体为对方眼位到三层九点的墙体遮挡数。烟按 144 u 球体估计，火区按 150 u 距离估计，不能证明受迫走位。')
      + note('按同一对手的伤害与击杀事件分组，间隔超过 3 秒另起一组。同 tick 事件不排列先后。');
}

function shotBands(ctx){
  const bins=[['still','< 10'],['low','10–<100'],['run','≥ 100'],['na','缺速度']];
  const band=v=>v==null?'na':v<10?'still':v<100?'low':'run';
  const shots=Object.values(ctx.data.rounds).flatMap(r=>r.first.filter(s=>s.id===ctx.me.id));
  const traced=shots.map(s=>({s,e:motionEvidence(s,ctx.hz)}));
  const available=traced.filter(({e})=>e.continuous);
  const changed=available.filter(({e})=>e.crossing);
  const steady=available.filter(({e})=>e.kind==='steady');
  const high=available.filter(({e})=>e.kind==='moving');
  let html=title('开枪前是否有降速？', '全场 · '+available.length+' 段完整');
  for(const [desc,list] of [['观察窗内持续低速',steady],['由高速降入参考范围',changed],['开火仍高于参考值',high]]){
    if(!list.length)continue;
    const {s}=list.find(({s})=>s.t>ctx.tick)??list[0];
    const associated=list.filter(({s})=>s.hits.length).length;
    html+=jump(s.t,`<span>${desc}</span><b>${list.length} 段</b><small>${associated} 段首枪有伤害</small>`,'rt-band ma-link',s.r);
  }
  html+=note(`开火前 16 tick 到开火共 17 个速度点。缺失或不一致的 ${traced.length-available.length} 段不分组。速度达到参考值无法证明按键动作。`);
  html+=title('水平速度分档','关联 / 首枪 · 含别名');
  for(const [key,label] of bins){
    const group=shots.filter(s=>band(s.v)===key);
    const hits=group.filter(s=>s.hits.length).length;
    if(!group.length)continue;
    const next=group.find(s=>s.t>ctx.tick)??group[0];
    html+=jump(next.t,`<span>${label} u/s</span><b>${hits} / ${group.length}</b><small>R${next.r} · 下一例</small>`,'rt-band',next.r);
  }
  return html+note('分档只描述速度。点击查看同档下一枪，枪械参考速度另按类别计算。');
}
const aimView=aimViews({esc,fmt,show,pct,title,note,muted,jump,tabs,gun,stat,parts});

function aim(ctx,state) {
  const p=ctx.data.profiles[ctx.me.id];
  if(!p) return muted('该选手的枪法样本不可用。');
  const head=tabs([['first','首枪'],['position','六维'],['duels','对位'],['trade','补枪'],['context','情境'],['all','全场'],['role','配合']],'view',state.view);
  if(state.view==='position')return head+renderPosition(ctx,state,{tabs,jump,esc,title,note});
  if(state.view==='role')return head+aimView.role(ctx,state);
  if(state.view==='context')return head+aimView.context(ctx,state,p);
  if(state.view==='duels') return head+duels(ctx,state);
  if(state.view==='trade') return head+aimView.trade(ctx);
  if(state.view==='first'){
    const s=ctx.match?positionProfile(ctx.match,ctx.me.id,'all','all',ctx.getWorld?.()).stop:null;
    return head+(s?`<button class="rp-go" data-opt="view" data-val="position"><span>急停成功率　<b>${pct(s.yes,s.n)}</b><small>全场移动后首枪 · ${s.yes} / ${s.n}</small></span><b>分位置六维 ↗</b></button>`:'')+mechanics(ctx,state,p);
  }
  const m=p.mechanics;
  return head+card(p)+shotBands(ctx)+title('命中分布','全场 · 对敌枪械伤害')+bodyMap(p)
    +title('开火与狙击枪')+
    `<div class="rt-line"><span>首枪速度中位数</span><b>${show(m.first_shot_speed_median,' u/s')}</b></div>
     <div class="rt-line"><span>开火低速占比 · ${m.counter_strafe_samples} 枪</span><b>${num(m.counter_strafe_rate)?pct(m.counter_strafe_rate,1):'—'}</b></div>
     <div class="rt-line"><span>AWP 击杀 / 首杀</span><b>${show(m.awp_kills)} / ${show(m.awp_opening)}</b></div>`
    +note('ADR 为每回合对敌生命值伤害，含道具。KAST 统计有击杀、助攻、存活或阵亡后 5 秒内队友反杀的回合占比。')+aimView.form(ctx);
}

export function renderTraining(container,opts) {
  const {tab,data,round,tick,focusId,seek,select}=opts;
  const players=tab==='info'?measuredFrame(opts.replay,tick,focusId):opts.players;
  let state=ui.get(container);
  if(!state || state.data!==data) {
    state={data,view:'first',weapon:'all',audio:'all'};
    ui.set(container,state);
  }
  const rd=data?.rounds?.[round];
  const me=players?.find(p=>p.id===focusId);
  if(!me || (!rd && !opts.replay)) {
    state.html=null;
    container.onclick=null;
    if(tab==='info'&&focusId&&num(tick)&&Number.isInteger(round)){
      container.innerHTML='<div class="rt"><b>查询 tick '+tick+' · 采样未知</b><p>此前没有这名选手的有效采样，无法判断当时视野。</p><button type="button" class="rt-jump" data-evidence>导出证据 JSON ↓</button></div>';
      container.onclick=e=>{if(e.target.closest('[data-evidence]'))downloadObservation(opts);};
    }else container.innerHTML='<div class="rt"><p>请选择有回放数据的选手与回合。</p></div>';
    return;
  }
  const key=[round,me.id,tab].join('/');
  const changed=state.key!==key;
  if(changed) Object.assign(state,{infoPage:'view',audio:'all',key,shot:null,motion:null,weapon:'all',more:false,dist:'all',optical:null});
  const hz=data?.hz||opts.hz||(tab==='info'?null:64);
  const who=id=>esc(data?.profiles?.[id]?.name || opts.names?.[id] || players.find(p=>p.id===id)?.name || '未知选手');
  const context={...opts,players,rd,hz,me,who,stamp:t=>clock(t,rd?.live??opts.replay?.start??0,hz)};
  const color=me.side==='CT'?'#51efd1':'#ff985d';
  const html=`<div class="rt" style="--rt-team:${color}">
    <header class="rt-header"><b>${esc(me.side)}</b><strong>${who(me.id)}</strong><small>R${round} · ${tab==='info'?'当时信息':'赛后复盘'}</small></header>
    ${tab==='info'?info(context,state):!rd?archivePanel(context):aim(context,state)}
  </div>`;
  if(state.html!==html || !container.querySelector('.rt')) {
    const scroll=changed?0:container.scrollTop;
    const active=container.contains(document.activeElement)?[...container.querySelectorAll('button')].indexOf(document.activeElement):-1;
    container.innerHTML=html;
    state.html=html;
    if(!changed && active>=0) container.querySelectorAll('button')[active]?.focus({preventScroll:true});
    container.scrollTop=scroll;
  }
  container.onclick=e=>{
    const el=e.target.closest('.rt button');
    if(!el || el.disabled) return;
    const d=el.dataset;
    if(d.inspectInfo!=null&&tab==='aim')return opts.inspectInfo?.(+d.inspectInfo,round);
    if(tab==='aim')state.motion=d.motion!=null?{shot:+d.motion,tick:+d.go}:null;
    if(d.reviewNow!=null)return;
    if(d.evidence!=null&&tab==='info')return downloadObservation(context);
    if(d.optics){
      state.optical=null;
      seek(tick);
      renderTraining(container,{...opts,playing:false});
      return;
    }
    if(d.pid!=null) return select(d.pid);
    if(d.go!=null) {
      if(el.classList.contains('rp-ref')&&opts.inspectPosition)return opts.inspectPosition(+d.go,+d.r||round);
      if(el.classList.contains('rt-band')){
        state.view='first';state.weapon='all';container.scrollTop=0;
      }
      if(d.r) return seek(+d.go,+d.r);
      return seek(+d.go);
    }
    if(d.shot!=null) {
      state.shot=+d.shot;
      renderTraining(container,opts);
      return seek(+d.shot);
    }
    if(d.opt) {
      if(d.opt==="view"||d.opt==="scene"||d.opt==="side"||d.opt==="position"||d.opt==="infoPage")container.scrollTop=0;
      state[d.opt]=d.val;
      state.shot=null;
      state.more=false;
    }
    if(d.more!=null) state.more=!state.more;
    renderTraining(container,opts);
  };
}


// The bundled pro archive has no weapon_fire, player_hurt or effect rows.
// Derive only facts that can be recovered from frames and the public feed.
function archivePanel(ctx) {
  const {me,players,replay,hz,who,stamp}=ctx;
  const sideOf=id=>players.find(p=>p.id===id)?.side;
  const enemyKill=([,a,b])=>a && b && sideOf(a) && sideOf(b) && sideOf(a)!==sideOf(b);
  const feed=([t,a,b,w])=>jump(t,`<time>${stamp(t)}</time><span>${a?who(a):'环境'} → ${who(b)}</span><small>${gun(w)}</small>`);
  const all=replay.kills.filter(enemyKill);
  const kills=all.filter(e=>e[1]===me.id);
  const deaths=replay.kills.filter(e=>e[2]===me.id);
  const first=all[0];
  const own=replay.kills.filter(e=>e[1]===me.id||e[2]===me.id);
  const lost=all.filter(e=>sideOf(e[2])===me.side);
  return title('回合交火','职业片段 · 击杀记录')
    +`<div class="rt-grid">${stat(kills.length,'对敌击杀')+stat(deaths.length,'阵亡')+stat(first?.[1]===me.id?'首杀':first?.[2]===me.id?'首死':'—','开局对位')}</div>`
    +note('此片段只有位置与击杀记录。无法核对开火速度、命中部位、首伤时间或助攻。')
    +title('本人参与','第 '+replay.n+' 回合')
    +(own.length ? own.map(feed).join('') : muted('没有本人参与的击杀或阵亡。'))
    +title('阵亡后的 5 秒','己方 · '+lost.length+' 起')
    +(lost.length?lost.map(e=>{
      const [t,killer,victim]=e;
      const answer=all.find(([t2,a,b])=>t2>t && t2<=t+5*hz && b===killer && a!==victim && sideOf(a)===me.side);
      return `<section class="rt-detail">${feed(e)}${answer ?
        jump(answer[0],`<span>${who(answer[1])} 反杀</span><small>+${fmt((answer[0]-t)/hz,2)} s</small>`)
        : muted('5 秒内无队友反杀记录。')}</section>`;
    }).join(''):muted('未记录己方被对手击杀。'))
    +note('只统计更晚 tick 的反杀。缺少伤害记录，无法确认其他队友是否命中。');
}
