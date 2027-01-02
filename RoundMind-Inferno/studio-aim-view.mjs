import {sampleAt} from './studio-core.mjs';
import {sniperProfile,disadvantage,flashAt} from './studio-mechanics.mjs';
import {flashDetail} from './studio-flash.mjs';
import {canonicalTrades,entry,response,clearing,crossfire,roles,progression,motionEvidence,exchangeLead} from './studio-aim.mjs';
export function aimViews(ui){
const {esc,fmt,show,pct,title,note,muted,jump,tabs,gun,stat,parts}=ui;
const yes=Number.isFinite;
const signed=v=>yes(v)?(v>0?'+':'')+v+' u':'未知';
const band=(k,v)=>`<div class="rt-line"><span>${k}</span><b>${v}</b></div>`;
const tag=(title,kind='规则线索')=>`<div class="ma-tag"><b>${title}</b><small>${kind}</small></div>`;
const shell=body=>`<section class="rt-detail ma-box">${body}</section>`;
const hint=body=>`<details class="ma-info"><summary>计算依据与边界</summary>${note(body)}</details>`;
const eq=t=>({eco:'经济局',pistol:'手枪局',force:'强起',half:'半起',half_buy:'半起',full:'满装',full_buy:'满装'})[t]??'装备未知';
const gear=t=>({fire:'燃烧弹',flashbang:'闪光弹',smokegrenade:'烟雾弹',hegrenade:'手雷',decoy:'诱饵弹'})[t]??'道具';
const link=(ctx,t,label,side='',n=ctx.round)=>!yes(t)?'':jump(t,`<time>${n===ctx.round?ctx.stamp(t):'R'+n}</time><span>${label}</span><small>${side||'t '+t}</small>`,'ma-link',n);
const path=p=>!p?'缺位置快照':[
  `朝向差 ${show(p.bearing,'°')}`,`墙挡 ${show(p.blocked,'/9')}`,
  p.smoke==null?'烟未知':p.smoke?'穿烟':'未穿烟',p.flash==null?'闪未知':p.flash?'有受闪记录，程度未知':'无受闪记录'
].join(' · ');
const pm=p=>p?.join('v')||'未知';
const gearLine=ctx=>`${eq(ctx.rd.economy?.[ctx.me.side]?.[0])} · ${ctx.me.side==='CT'?'防守':'进攻'}`;
const method='按录像采样核对交火前 8 tick 内最后一帧。眼位向目标三层九点投射，静态地图全挡、水平偏差超过 60° 或连线穿过 144 u 烟球，记为受限。仅有受闪记录时程度未知，不能确认射界。未校准弹道及穿墙。';
const infoBtn=(ctx,t,label)=>ctx.inspectInfo&&yes(t)&&t>=ctx.replay.start?
  `<button type="button" class="ma-obs" data-inspect-info="${t}">${label}<span>本人信息 ↗</span></button>`:'';
function movement(ctx,s){
  const x=motionEvidence(s,ctx.hz);
  if(!x.rows.length)return muted(x.label+'。仅显示开火事件的速度。');
  const top=Math.max(s.limit*1.15, ...x.rows.map(p=>p.v))*1.07;
  const getY=v=>Math.round(74-64*v/top);
  const getX=t=>7+17*(t-s.t+16);
  const dots=x.rows.map((p,i)=>{
    const prev=x.rows[i-1],X=getX(p.t),Y=getY(p.v),col=p.v<=s.limit?'#65e2c7':'#ffb27c';
    return (prev&&p.t===prev.t+1?`<path d="M${getX(prev.t)} ${getY(prev.v)}L${X} ${Y}" stroke="${col}" stroke-width="2" />`:'')+
      `<circle fill="${col}" cx="${X}" cy="${Y}" r="${p===x.end||p===x.floor||p===x.peak?3.7:1.75}"><title>${p.t} · ${fmt(p.v)} u/s</title></circle>`;
  }).join('');
  let html=`<div class="ma-break">${tag(x.label, x.rows.length+' / 17 帧')}
    <svg class="ma-speed" viewBox="0 0 286 80" role="img" aria-label="开火前 16 tick 的水平速度，虚线为枪械参考值">
    <path d="M0 74H286" stroke="#263e4c"/><path d="M0 ${getY(s.limit)}H286" stroke="#9eb4c4" stroke-opacity=".65" stroke-dasharray="3 4"/>${dots}</svg>
    <div class="ma-axis"><span>开火前 ${fmt(16/ctx.hz,2)} 秒</span><span>虚线 ${s.limit} u/s</span><span>开火</span></div>`;
  if(x.continuous&&x.crossing)html+=note(`从 ${fmt(x.peak.v)} 降到 ${fmt(x.floor.v)} u/s。最后一次降至参考值以内，距开火 ${x.ms} 毫秒。`);
  if(x.continuous&&x.kind==='steady')html+=note('前 16 tick 一直处在参考范围，没有由高速降下来的过程。');
  if(!x.continuous)html+=note('采样有缺失，折线留空。');
  const mark=(r,txt)=>`<button type="button" data-motion="${s.t}" data-go="${r.t}"><small>${txt}</small><b>${fmt(r.v)}</b><small>t ${r.t} ↗</small></button>`;
  html+='<div class="ma-stops">'+(x.peak!==x.end?mark(x.peak,'峰值'):'')+(x.crossing&&x.crossing!==x.end?mark(x.crossing,'降到线内'):'')+
    (x.floor!==x.peak&&x.floor!==x.end&&x.floor!==x.crossing?mark(x.floor,'峰后最低'):'')+mark(x.end,'开火')+'</div>';
  return html+hint('逐 tick 读取解析器的水平速度，单位 u/s。与相邻位置差的时间可能相差一 tick，无法还原按键或弹道。峰值后降至参考线内，再升至少 20 u/s，记为再次提速。开火速度向量和峰值方向夹角大于 90° 才记反向。')+'</div>';
}
function sequence(ctx,s,shots){
  if(!shots?.length)return '';
  const first=shots.find(b=>b.hits.length);
  let html=title('本段逐枪',shots.length+' 次开火 · '+shots.filter(b=>b.hits.length).length+' 次关联伤害');
  const overlap=shots.filter(b=>flashAt(ctx.rd,s.id,b.t,ctx.hz)===true);
  if(overlap.length){
    const detail=flashDetail(ctx.rd,s.id,overlap[0].t,ctx.getWorld?.(),ctx.hz);
    html+=tag('受闪记录与开火重叠',overlap.length+' 次开火');
    if(detail)html+=link(ctx,detail.source_tick,'查看首个重叠窗口的受闪记录',fmt(detail.duration_s,2)+' s')+
        note(esc(detail.summary)+'。开火记录不能证明当时看清了目标。');
  }
  if(first&&first!==shots[0])html+=note(`第 ${shots.indexOf(first)+1} 枪首次关联伤害，距首枪 ${Math.round((first.t-s.t)*1000/ctx.hz)} 毫秒。`);
  html+='<div class="ma-burst">'+shots.map((b,i)=>{
    const hits=b.hits.map(([id,part,hp,status])=>ctx.who(id)+' · '+(parts[part]||'部位未知')+' '+show(hp,' HP')+(status==='alias'?'（别名）':'')).join('、');
    const name=(hits||'无同刻关联')+(overlap.includes(b)?' · 受闪记录内':'');
    return `<button type="button" data-go="${b.t}" data-motion="${s.t}" aria-pressed="${ctx.tick===b.t}" class="${hits?'ma-hit':''}"><i>${i+1}</i><span>${name}<small>t ${b.t} · +${Math.round((b.t-s.t)*1000/ctx.hz)} ms</small></span><b>${show(b.v,' u/s')}</b></button>`;
  }).join('')+'</div>';
  return html+note('每次开火单列。无同刻关联不等于确认打空。');
}
function shotDetail(ctx,s,shots){
  const index=shots?.findIndex(b=>b.t===ctx.tick)??-1;
  const at=index>=0?shots[index].t:s.t;
  const label=index>0?'查看第 '+(index+1)+' 枪前一刻':'只看首枪前能得到的线索';
  return movement(ctx,s)+infoBtn(ctx,at-1,label)+sequence(ctx,s,shots);
}
function lead(ctx,d){
  const xs=exchangeLead(ctx,d).sort((a,b)=>Number(b.id===ctx.me.id)-Number(a.id===ctx.me.id));
  if(!xs[0]?.points.length)return muted('缺少首伤前的连续姿态，无法比较预瞄变化。');
  const max=Math.max(2,...xs.flatMap(q=>q.points.map(p=>p.angle??0)));
  const count=Math.round(ctx.hz/2);
  const plot=(q,i)=>{
    const x=t=>5+276*(t-d.t+count)/(count-1),y=v=>72-64*v/max;
    const color=i?'#c2cbd9':'var(--rt-team)';
    return q.points.map((p,j)=>{
      if(!yes(p.angle))return '';
      const b=q.points[j-1];
      const l=b&&b.t===p.t-1&&yes(b.angle)?`<path d="M${x(b.t)} ${y(b.angle)}L${x(p.t)} ${y(p.angle)}" stroke="${color}" stroke-width="1.9"/>`:'';
      return l+`<circle cx="${x(p.t)}" cy="${y(p.angle)}" r="${p===q.last?3:1.25}" fill="${color}"/>`;
    }).join('');
  };
  let html=title('首伤前半秒 · 双方预瞄',xs.every(q=>q.tied)?count+' 帧':'部分采样')+
    '<p class="rt-note">朝向与对方眼位的夹角，越靠下越接近。墙后目标也参与计算。</p>'+
    `<div class="ma-axis"><span>${fmt(max)}°</span><span class="ma-own">● ${ctx.who(xs[0].id)}</span><span>● ${ctx.who(xs[1].id)}</span></div>
    <svg class="ma-speed" viewBox="0 0 286 78" role="img" aria-label="双方与对方眼位的三维角度变化"><path d="M5 8H281M5 40H281M5 72H281" stroke="#2e485a"/>${xs.map(plot).join('')}</svg>
    <div class="ma-axis"><span>−500 ms</span><span>0°</span><span>首伤前 1 tick</span></div>`;
  for(const q of xs){
    const first=q.first,last=q.last;
    if(!last)continue;
    html+=link(ctx,last.t,ctx.who(q.id)+' · '+last.reason,
      (yes(first.angle)?fmt(first.angle,2)+'°':'未知')+' → '+(yes(last.angle)?fmt(last.angle,2)+'°':'未知'))+
      note(`${q.points.length} 帧中 ${q.clear} 帧有射线通过且未检出烟闪。末帧 t ${last.t}，墙挡 ${show(last.blocked,'/9')}。`);
  }
  const refs=xs[0];
  html+=link(ctx,refs.first.t,'从首个采样回看')+link(ctx,refs.nearest?.t,'本人角度最小处',refs.nearest?fmt(refs.nearest.angle,2)+'°':'')+
        infoBtn(ctx,d.t-1,'收起对手证据，查首伤前的线索');
  return html+hint('半秒内两人均存活且位姿完整时逐 tick 计算，缺帧断开。角偏差取相机朝向与两人眼位连线的三维夹角，不含后坐力、散布及开镜倍率。每帧从眼位向对手三层九点投射，至少一路通过且无烟球相交、无受闪记录才列作通过帧，不要求目标落在画面内。射线和角度不能证明玩家看见、瞄准或击中。');
}
function trade(ctx){
  const {rd,me,who}=ctx;
  const items=rd.trades.filter(e=>e.victim_side===me.side);
  const unique=canonicalTrades(rd).filter(e=>e.victim_side===me.side);
  const own=unique.filter(e=>e.avenged_by.player_id===me.id);
  const near=items.filter(e=>e.frame_available&&e.in_range_teammates.some(m=>m.player_id===me.id));
  let html=title('队友倒下后的 5 秒',gearLine(ctx))+
    `<div class="rt-grid ma-grid">${stat(items.length,'遭敌方击杀')+stat(unique.length,'独立反杀')+stat(own.length,'本人反杀')}</div>`;
  const sorted=[...items].sort((a,b)=>Number(b.avenged_by?.player_id===me.id)-Number(a.avenged_by?.player_id===me.id)||a.tick-b.tick);
  for(const e of sorted){
    const a=e.avenged_by,x=response(ctx,e),owner=a?.player_id??me.id;
    const nearby=e.in_range_teammates.find(m=>m.player_id===owner);
    const whoDied=e.victim_id===me.id?'本人':who(e.victim_id);
    const ally=a?who(owner):'本人';
    let body=tag(x.status,a?`+${fmt(a.delay_sec,2)} s`:'己方')+
      link(ctx,e.tick,`${who(e.killer_id)} 击杀 ${whoDied}`,gun(e.weapon));
    const range=a?.distance_at_death??nearby?.distance;
    body+=band('阵亡点 950 u 内',e.frame_available?e.in_range_teammates.length+' 名队友':'未知');
    if(a||nearby){
      body+=band(`${ally} 距阵亡点`,show(range,' u'))+
        link(ctx,x.start?.t,`${ally} · 当时枪线`) + note(path(x.start));
    }
    if(a){
      if(x.lane?.through){
        const l=x.lane,early=l.uncertain?'有缺帧或干扰待核对。':'';
        body+=`<div class="ma-break">${tag('把补枪时间拆开','枪线采样')}
         <div class="ma-split" aria-hidden="true"><i style="width:${100*l.elapsed/(l.elapsed+l.remaining)}%"></i></div>
         <div class="ma-axis"><span>倒下 → 有枪线 ${fmt(l.elapsed,2)} s</span><span>至反杀 ${fmt(l.remaining,2)} s</span></div>
         ${link(ctx,l.through.t,'首个符合条件的采样')}
         ${note(`此前 ${l.blocked} 个采样不满足条件。${early}采样窗口内还可能有更早的机会，时间差不能当作反应速度。`)}</div>`;
      }else if(x.lane)body+=note('倒下至反杀前没有同时满足全部条件的采样，无法拆分间隔。');
      if(x.finish)body+=link(ctx,x.finish.t,`反杀前 · ${ally} 的枪线`)+note(path(x.finish));
      if(x.start?.blocked===9&&x.finish?.blocked<9&&x.finish?.blocked!=null){
        body+=note('队友倒下前，九条采样线全被遮挡。反杀前已有 '+(9-x.finish.blocked)+' 条未被墙体挡住。');
      }
      if(x.start&&x.finish)body+=band('对手平距变化',`${x.start.distance} → ${x.finish.distance} u`)+band('补枪人净位移',show(x.moved,' u'));
    }
    for(const d of e.damage_to_killer){
      body+=link(ctx,d.first_tick,`${who(d.player_id)} · 首次伤害 +${fmt(d.first_delay_sec,2)} s`,`${d.hits} 次 · ${d.damage} HP`);
    }
    for(const loss of x.losses)body+=link(ctx,loss.tick,`${who(loss.victim_id)} 也被击杀`);
    if(a)body+=link(ctx,a.tick,`${ally} 反杀 ${who(e.killer_id)}`,`+${fmt(a.delay_sec,2)} s`)+
      band('己方在前 · 事前 → 反杀帧',`${pm(x.counts)} → ${pm(x.after)}`);
    if(!a&&e.window_end_tick<e.tick+ctx.hz*5)body+=note('回合提前结束，观察窗未满 5 秒。');
    html+=shell(body);
  }
  if(!items.length)html+=muted('没有己方被对手击杀的记录。');
  const late=rd.contexts.filter(e=>e.player_id===me.id&&e.label==='isolated_info_frag');
  for(const e of late){
    const pre=beforeHead(ctx,e.tick),post=beforeHead(ctx,e.tick+1),id=rd.trades.find(t=>t.kill_id===e.kill_id)?.victim_id;
    html+=shell(tag('孤立击杀 · 单独列出')+link(ctx,e.tick,`击杀 ${who(id)}`,`${pre} → ${post}`)+
       note('最后一人面对至少三名对手时的非补枪击杀。人数有变化，战术收益和动机无法由单次击杀确定。'));
  }
  html+=hint('按己方被对手击杀统计。快速补回要求距阵亡点不超过 950 u、反杀不晚于 3.5 秒。多人先后倒在同一人手里，只计距离反杀最近的一起。窗口伤害为各人累计，点击回首伤。人数包含期间其他交火，延迟不代表卖队友。'+method);
  const all=Object.entries(ctx.data.rounds).flatMap(([n,rd])=>canonicalTrades(rd).filter(e=>e.avenged_by.player_id===me.id&&+n!==ctx.round));
  if(all.length)html+=title('本人其他回合的补枪',`本局近处 ${near.length} 次`)+all.map(e=>link(ctx,e.avenged_by.tick,`补回 ${who(e.victim_id)}`,`+${fmt(e.avenged_by.delay_sec,2)} s`,e.round)).join('');
  return html;
}
function beforeHead(ctx,t){
  const f=ctx.replay.frames[sampleAt(ctx.replay,t-1)];
  if(!f||t-f[0]>8)return '未知';
  const n=s=>f[1].filter(r=>r[1]===s&&r[2]).length;
  return n(ctx.me.side)+'v'+n(ctx.me.side==='T'?'CT':'T');
}
function opening(ctx){
  const {rd,me,who}=ctx;
  let html=title('首轮交火与空间',gearLine(ctx));
  const event=rd.entries.find(a=>a.player_id===me.id);
  if(event){
    const x=entry(ctx,event);
    let body=tag(x.status,event.role==='killer'?'首杀':'首死')+link(ctx,event.tick,`对位 ${who(x.enemy)} · ${esc(x.position||'点位未知')}`);
    if(x.self){
      body+=band('前 2 秒与交火点的距离',x.advance==null?'未知':x.advance===0?'不变':(x.advance>0?'缩短 ':'增加 ')+Math.abs(x.advance)+' u')+link(ctx,x.from,'回看接触前站位')+
        link(ctx,x.at,'交火前枪位')+note(path(x.self));
      if(x.mate)body+=band(`平面最近队友 · ${who(x.mate)}`,show(x.mateDistance,' u'))+note(path(x.ally));
      if(x.ally?.blocked===9)body+=note('最近队友的九条射线都被遮挡，仅凭间距无法确认接应。');
      if(x.support)body+=link(ctx,x.support.tick,`${who(x.support.actor_id)} · ${gear(x.support.type)}邻近生效`);
      if(x.follow)body+=link(ctx,x.follow.t,`${who(x.follow.id)} 越线`, `+${fmt((x.follow.t-event.tick)/ctx.hz,2)} s`)+
        note(`沿交火方向推进 ${x.follow.gain} u，距枪线侧向 ${x.follow.lateral} u。`);
      else body+=link(ctx,x.stop,'核对跟进窗口末帧');
      if(x.trade)body+=link(ctx,x.trade.tick,`${who(x.trade.player_id)} 补回`, `+${fmt(x.trade.delay_sec,2)} s`);
    }
    html+=shell(body);
  }else html+=muted('本回合未参与首杀或首死。下方可跳至本人的其他回合。');
  html+=hint('首杀和首死只作突破候选。接近量以对手交火前的位置为固定参照。4 秒内近处队友从本人身后越线，纵向净前进至少 160 u、侧距不超过 300 u、高差不超过 96 u，才记录跟进。接应较远指队友距离超过 1100 u。道具限前 4 秒队友在任意交火者 450 u 内生效。时空相邻不能证明谁吸引火力。');
  const all=Object.values(ctx.data.rounds).flatMap(d=>d.entries.filter(e=>e.player_id===me.id&&e.round!==ctx.round));
  if(all.length)html+=title('其他首轮对位',all.length+' 起')+all.map(e=>link(ctx,e.tick,e.role==='killer'?'首杀':'首死','',e.round)).join('');
  return html+cross(ctx);
}
function cross(ctx){
  const {me,rd,who}=ctx;
  const includes=c=>c.player_id===me.id||c.teammate_id===me.id;
  let html=title('枪位与交叉火力','双向遮挡 · 几何估算');
  const list=rd.cross.filter(includes);
  for(const c of list){
    const x=crossfire(ctx,c);
    let body=tag(x.status,`夹角 ${c.angle_deg}°`)+link(ctx,c.tick,`${who(c.player_id)} 击杀 ${who(x.victim)}`)+
      band('队友间距',show(c.distance,' u'));
    for(const {id,path:p} of x.paths){
      body+=`<div class="ma-lane">${band(`${who(id)} · 高差 ${signed(p?.height)}`,'自身掩体 '+show(p?.cover,'/9'))}${note(path(p))}</div>`;
    }
    body+=link(ctx,x.paths.find(a=>a.path)?.path.t,'回到交火前枪位');
    if(x.hits?.length)body+=link(ctx,x.hits[0].tick,`${who(c.teammate_id)} 也命中`,`${x.hits.reduce((s,h)=>s+h.hp,0)} HP`);
    else body+=note(x.hits?'前 1 秒至击杀时，无此队友对目标的枪械伤害记录。':'缺少逐次伤害记录。');
    html+=shell(body);
  }
  if(!list.length)html+=muted('本回合没有本人参与的交叉角度候选。');
  const alt=Object.values(ctx.data.rounds).flatMap(d=>d.cross.filter(c=>includes(c)&&c.round!==ctx.round));
  if(alt.length)html+=alt.map(c=>link(ctx,c.tick,'与 '+who(c.player_id===me.id?c.teammate_id:c.player_id),`${c.angle_deg}°`,c.round)).join('');
  return html+hint('先筛队友相距 1100 u 内、目标处夹角 25° 至 155°、队友朝向差不超过 60° 的击杀。自身掩体从目标反向采样。两路均通过才是双线候选。'+method);
}
function clutch(ctx){
  const {me,replay,rd,who}=ctx;
  const c=rd.clutch.find(e=>e.player_id===me.id),short=disadvantage(replay,me.id);
  let html=title('从少打多到最后一人',gearLine(ctx));
  if(short)html+=link(ctx,short.t,`先进入 ${short.ally} 对 ${short.opp}`);
  if(c)html+=link(ctx,c.start_tick,`1 对 ${c.opponents}`,`此后 ${c.clutch_kills} 杀`);
  if(!c&&!short)html+=muted('未进入少打多或最后一人局面，以下回看第一组交火。');
  const first=rd.duels.find(d=>d.pair.includes(me.id));
  const start=c?.start_tick??short?.t??(first&&Math.max(replay.start,first.t-2*ctx.hz));
  if(yes(start)){
    const shots=rd.first.filter(s=>s.id===me.id&&s.t>=start);
    const known=shots.filter(s=>s.low!=null);
    html+=band('阶段内首枪 · 阈值内 / 已知',known.length?`${known.filter(s=>s.low).length} / ${known.length}`:'缺速度样本');
    const scan=clearing(ctx,start,replay.end);
    if(scan.list.length){
      html+=title('预瞄与搜点顺序',scan.target?'参照 '+who(scan.target):'朝向采样');
      html+=note('依次看准星射线落区和偏差。偏差取同帧对手眼位的三维夹角，对手可能在墙后。');
      let pending=scan.d?link(ctx,scan.d.t,'首次交火 · '+who(scan.target)):'';
      for(const m of scan.list){
        if(pending&&m.tick>=scan.d.t){html+=pending;pending='';}
        const zone=m.sector?'格 '+m.sector.join(' / '):'落区未知';
        html+=link(ctx,m.tick,`${zone} · ${m.yaw}° / ${m.pitch}°`,yes(m.offset)?'差 '+m.offset+'°':show(m.wall,' u'));
      }
      html+=pending;
      html+=hint('每格 650 u，眼位沿准星取首个静态碰撞，最远 1600 u。水平变化至少 35° 或俯仰变化至少 20°，间隔 16 tick，取前五次，并补交火前半秒和最后快照。角度依次为水平与俯仰。无法证明玩家逐点清完或看见对手。');
    }
    html+=title('阶段内分段首枪',shots.length+' 次')+shots.map(s=>link(ctx,s.t,`${gun(s.w)} · ${show(s.v,' u/s')}`,s.hits.length?s.hits.reduce((n,h)=>n+h[2],0)+' HP':'无关联')).join('');
  }
  const [t,last]=replay.frames.at(-1),self=last.find(row=>row[0]===me.id);
  if(self?.[2]&&['CT','T'].includes(replay.winner)&&replay.winner!==me.side&&self[9]&&!/knife|grenade|molotov|flashbang|c4|decoy|taser/i.test(self[9])){
    html+=shell(tag('落败时仍存活','保枪候选')+link(ctx,t,'末帧 · '+gun(self[9]))+note('仅记录末帧所持物品，无法确认保枪意图。'));
  }
  const others=Object.values(ctx.data.rounds).flatMap(d=>d.clutch.filter(c=>c.player_id===me.id&&c.round!==ctx.round));
  if(others.length)html+=title('其他回合的残局')+others.map(e=>link(ctx,e.start_tick,'1 对 '+e.opponents,'',e.round)).join('');
  return html;
}

function tools(ctx){
  const {rd,me,who}=ctx;
  const actions=rd.utilityActions?.filter(e=>e.player_id===me.id);
  if(!actions)return muted('未保留逐条道具作用记录。');
  const labels={enemy_flash:'对手受闪记录',he_chip_damage:'手雷伤害',fire_area_denial:'火焰伤害',flash_assist:'闪光助攻',he_break_smoke:'炸烟候选',smoke_extinguish_fire:'灭火候选'};
  const unused=ctx.data.unused;
  let html=title('体系作用与应急处理',gearLine(ctx));
  for(const k of ['structured','reactive']){
    const list=actions.filter(a=>a.track===k);
    html+=tag(k==='structured'?'受闪、助攻与伤害':'空间邻近 · 应急候选',list.length+' 条');
    for(const a of list){
      const hp=yes(a.hp);
      const raw=a.source_event_id==null?null:(hp?rd.impacts:rd.utilityEvents)?.find(e=>e.id===a.source_event_id);
      const id=raw?.victim_id||a.victim_id;
      const ref=id?' · '+who(id):'';
      html+=link(ctx,a.tick,labels[a.kind]+ref,hp?a.hp+' HP':yes(a.blind_seconds)?fmt(a.blind_seconds,2)+' s':'');
      if(a.kind==='enemy_flash'){
        const detail=flashDetail(rd,id,a.tick,ctx.getWorld?.(),ctx.hz);
        if(detail&&detail.source_tick===a.tick&&!detail.overlap)html+=note(esc(detail.summary));
        const fire=rd.gunEvents?.find(([actor,t])=>actor===id&&t>a.tick&&t<=a.tick+ctx.hz);
        const hit=rd.impacts?.find(e=>e.actor_id===id&&e.gun&&e.tick>a.tick&&e.tick<=a.tick+ctx.hz);
        if(fire)html+=link(ctx,fire[1],who(id)+' 随后开火', '+'+fmt((fire[1]-a.tick)/ctx.hz,2)+' s');
        if(hit)html+=link(ctx,hit.tick,who(id)+' 随后造成伤害',show(hit.hp,' HP'));
        html+=note('时长只表示受闪事件。后续 1 秒内的开火或伤害也不能反推闪白程度。');
      }
      if(raw?.projectile_id){
        const thrown=rd.utilityEvents.find(e=>e.action==='throw'&&e.projectile_id===raw.projectile_id);
        if(thrown)html+=link(ctx,thrown.tick,'回看出手 · 时间窗匹配');
      }
    }
    if(!list.length)html+=muted('本回合无此类作用记录。');
  }
  html+=hint('受闪按人次原样列出，包含短闪。闪光助攻按游戏记录单列。伤害按对敌伤害事件逐次计。烟与火中心距离 260 u 内、雷与烟 240 u 内仅作应急候选，无法确认灭火或炸烟成功。');
  html+=title('本人投掷与生效点','本回合');
  for(const e of (rd.utilityEvents||[]).filter(e=>e.actor_id===me.id&&['throw','start','detonate'].includes(e.action))){
    html+=link(ctx,e.tick,`${gear(e.type)} · ${e.action==='throw'?'出手':'生效'}`,e.projectile_link==='entity'?'实体匹配':e.projectile_link?'时间窗匹配':'未关联轨迹');
  }
  html+=band('全场阵亡未用道具估算',unused?.available?show(unused.by_player?.[me.id]??0,' 件'):'未知')+note('阵亡局购买减去投掷，按局取非负差额。未计捡取及跨局继承。');
  const other=Object.entries(ctx.data.rounds).flatMap(([n,r])=>+n===ctx.round?[]:
    (r.utilityActions||[]).filter(e=>e.player_id===me.id).map(e=>({...e,n:+n})));
  if(other.length)html+=title('其他回合的道具记录',other.length+' 条')+other.map(e=>link(ctx,e.tick,labels[e.kind],yes(e.hp)?show(e.hp,' HP'):yes(e.blind_seconds)?fmt(e.blind_seconds,2)+' s':'',e.n)).join('');
  return html;
}
function sniper(ctx,p){
  const s=sniperProfile(ctx.match||{rounds:[ctx.replay],training:ctx.data,names:ctx.names},ctx.me.id),m=p.mechanics;
  let html=title('狙击风格 · 本场',s.count+' 局有 AWP 开火')+tag(s.style,s.nearby);
  html+=band('AWP 击杀 · 其中首杀',`${show(m.awp_kills)} · ${show(m.awp_opening)} (${pct(m.awp_opening,m.awp_kills)})`);
  if(!s.count)return html+muted('本人未记录 AWP 分段开火。');
  html+=band('首次开火前压投影',`${signed(s.forward)} · ${s.forwardCount} 局`)+band('首末开火平均平移',`${show(s.shift,' u')} · ${s.shiftCount} 局`)+band('前 4 秒队友投掷',s.known?`${s.support} / ${s.known} 局`:'未知');
  html+=hint('前压投影取开局到首次开火，沿对方初始中心方向。满三局才分类。至少两局可比且平均位移 ≥420 u 为机动，前压 ≥1000 u 且至少三分之一开火局拿首杀为前压，至少两局且位移 ≤220 u、无首杀为定点，其余混合。至少三局中半数以上有相邻投掷，标为常伴投掷，无法确认依赖。');
  for(const e of s.refs)html+=shell(link(ctx,e.t,`首枪 · 前压 ${signed(e.forward)}`,'',e.n)+
    (e.last!==e.t?link(ctx,e.last,'末枪 · 平移 '+show(e.shift,' u'),'',e.n):'')+link(ctx,e.support,'附近时段的队友投掷','',e.n)+link(ctx,e.opening,'AWP 首杀','',e.n));
  return html;
}
function context(ctx,state,p){
  const scope=state.scene||'entry';
  const list=[['entry','突破与枪位'],['clutch','残局搜点'],['sniper','狙击'],['tools','道具']];
  return tabs(list,'scene',scope)+({entry:opening,clutch,sniper,tools})[scope](ctx,p);
}
function role(ctx,state){
  const side=state.side||'all';
  const r=roles(ctx,side);
  let html=tabs([['all','全场'],['CT','防守'],['T','进攻']],'side',side);
  if(!r.n)return html+muted('没有该侧回合。');
  html+=title('本场参与画像',`${r.role} · ${r.n} 局`);
  const point=(i,r)=>[155+Math.sin(i*Math.PI/3)*r,104-Math.cos(i*Math.PI/3)*r];
  const polygon=v=>r.axes.map((a,i)=>point(i,v).join(',')).join(' ');
  const points=r.axes.map((a,i)=>a.ratio!=null?point(i,70*a.ratio):null);
  html+=`<svg class="rm-radar" viewBox="0 0 310 208" aria-label="角色六维发生率，缺项断开">
  ${[17.5,35,52.5,70].map(v=>`<polygon points="${polygon(v)}" fill="none" stroke="#324754"/>`).join('')}
  ${r.axes.map((a,i)=>{const [x,y]=point(i,70),[u,v]=point(i,92);return `<line x1="155" y1="104" x2="${x}" y2="${y}" stroke="#334753"/><text x="${u}" y="${v+4}" fill="#bdd5de" text-anchor="middle" font-size="12">${a.name}</text>`;}).join('')}
  ${points.every(Boolean)?`<polygon points="${points.map(q=>q.join(',')).join(' ')}" fill="var(--rt-team)" opacity=".14"/>`:''}
  ${points.map((q,i)=>{const next=points[(i+1)%6];return !q?'':(next?`<line x1="${q[0]}" y1="${q[1]}" x2="${next[0]}" y2="${next[1]}" stroke="var(--rt-team)" stroke-width="2"/>`:'')+`<circle cx="${q[0]}" cy="${q[1]}" r="3" fill="var(--rt-team)"/>`;}).join('')}</svg>`;
  html+=note('六轴为观察比例，空白代表缺样。展开下方各项回看。权重用于角色分析，不合成个人总分。');
  const labels=['速度在参考值内 / 有速度的分段首枪','队友跟进越线 / 本人参与首轮交火','近距快速补回 / 队友在近处阵亡','双线覆盖 / 本人参与的夹角候选','有伤害、闪光助攻或应急候选的回合 / 参赛回合，仅有受闪记录不计入','分段首枪有伤害 / 最后一人局面'];
  for(const [i,a] of r.axes.entries()){
    html+=`<details class="ma-info"><summary><b>${a.name}</b>　${a.total?a.yes+'/'+a.total:'—'}　${pct(a.yes,a.total)}<small>权重 ${a.weight}%</small></summary>`+
      note(labels[i]+`。比例 × 权重 = ${show(a.contribution,' 个百分点')}，排除未知 ${a.refs.length-a.total} 条。`)+
      a.refs.map(e=>link(ctx,e.t,e.why,e.yes==null?'未知':e.yes?'计入':'未计入',e.n)).join('')+'</details>';
  }
  return html+hint(`本侧 ${r.n} 局。AWP 开火 ${r.awp} 局，参与首杀或首死 ${r.open} 局。满三局起按狙击（至少三局且占三成）、首轮交火（至少两局且占三成）、道具支援（至少半数局有记录）依次匹配。权重为未校准的分析假设，六项分母不同，不能比较整体强弱。`)+note('狙击站位、投掷和原始枪线可在「情境」分别回看。');
}
function form(ctx){
  const all=progression(ctx);
  let html=title('攻防与逐局变化','击杀 / 阵亡 · 对敌伤害');
  const periods=[...new Set(all.map(e=>e.period))];
  for(const i of periods){
    const items=all.filter(e=>e.period===i);
    const sum=k=>items.reduce((s,e)=>s+e[k],0);
    const period=periods.length===1?'单侧样本':i===1?'换边前':i===2?'换边后':'第 '+i+' 段';
    html+=tag(`${period} · ${items[0].side}`,`阈值内 ${pct(sum('below'),sum('total'))}`);
    for(const r of items)html+=link(ctx,r.t,`${eq(r.gear)}　${r.kills} / ${r.deaths}`,`${show(r.hp,' HP')} · ${r.total?r.below+'/'+r.total:'—'}`,r.n);
  }
  html+=note('按实际换边分段，末列为首枪速度在参考值内 / 有速度样本。点击回到该局首枪，无首枪时定位击杀、阵亡或开局。');
  const assists=Object.entries(ctx.data.rounds).flatMap(([n,r])=>(r.assists||[]).filter(e=>e.actor_id===ctx.me.id&&r.trades.some(k=>
    k.tick===e.tick&&k.victim_id===e.victim_id&&k.killer_side===all.find(a=>a.n===+n)?.side&&k.killer_id!==e.actor_id)).map(e=>({...e,n:+n})));
  if(assists.length)html+=title('逐次助攻')+assists.map(e=>link(ctx,e.tick,`${e.flash==null?'类型未知':e.flash?'闪光助攻':'普通助攻'} · ${ctx.who(e.victim_id)}`,'',e.n)).join('');
  const hits=Object.entries(ctx.data.rounds).flatMap(([n,r])=>(r.impacts||[]).filter(e=>e.actor_id===ctx.me.id&&e.gun).map(e=>({...e,n:+n})));
  if(hits.length)html+=`<details class="ma-info"><summary>逐次命中 · ${hits.length} 条</summary>${hits.map(h=>link(ctx,h.tick,`${gun(h.weapon)} · ${parts[h.hitgroup]||'其他'} · ${ctx.who(h.victim_id)}`,show(h.hp,' HP'),h.n)).join('')}</details>`;
  return html;
}
return {trade,context,role,form,shotDetail,lead};
}
