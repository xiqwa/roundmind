import {profiles,positionProfile} from './studio-position.mjs';
const rate=a=>a.n?(100*a.yes/a.n).toFixed(1)+'%':'—';
const pair=a=>a.n?a.yes+' / '+a.n:'无样本';
const fmt=(a,n,unit)=>a==null?'—':a.toFixed(n)+unit;
function radar(axes){
 const pt=(i,r)=>[160+r*Math.sin(i*Math.PI/3),111-r*Math.cos(i*Math.PI/3)];
 const path=r=>axes.map((_,i)=>pt(i,r).join(',')).join(' ');
 const edge=axes.map((a,i)=>a.n?pt(i,a.value*69):null);
 return `<svg class="rp-hex" viewBox="0 0 320 224" role="img" aria-label="本位置六维比例，缺项断开">
   ${[17.25,34.5,51.75,69].map(v=>`<polygon points="${path(v)}" fill="none" stroke="#34505b"/>`).join('')}
   ${edge.every(Boolean)?`<polygon fill="var(--rt-team)" opacity=".17" points="${edge.map(p=>p.join(',')).join(' ')}"/>`:''}
   ${axes.map((a,i)=>{
     const [x,y]=pt(i,69),[u,v]=pt(i,96),q=edge[i],b=edge[(i+1)%6];
     return `<path d="M160 111L${x} ${y}" stroke="#334755"/><text x="${u}" y="${v-2}" text-anchor="middle" fill="#d8e6ec" font-size="12">${a.name}</text><text x="${u}" y="${v+12}" text-anchor="middle" fill="var(--rt-team)" font-size="11">${rate(a)}</text>`+
       (q?(b?`<path d="M${q.join(' ')}L${b.join(' ')}" stroke="var(--rt-team)" stroke-width="2" />`:'')+`<circle cx="${q[0]}" cy="${q[1]}" r="3" fill="var(--rt-team)"/>`:'');
   }).join('')}</svg>`;
}
export function renderPosition(ctx,state,{tabs,jump,esc,title,note}){
 const side=state.side||'all',chosen=state.position||'auto';
 const p=positionProfile(ctx.match,ctx.me.id,side,chosen,ctx.getWorld?.()),s=p.stop;
 const rows=(items)=>items.map(e=>jump(e.t,`<span>R${e.n} · ${esc(e.desc)}</span><small>${e.yes==null?'排除':e.yes?'达成':'未达'}</small>`,'rp-ref',e.n)).join('');
 let html=`<div class="rp">${tabs([['all','全场'],['CT','防守'],['T','进攻']],'side',side)}
   ${tabs([['auto','自动'],...Object.entries(profiles).map(([k,v])=>[k,v[0]])],'position',chosen)}
   <div class="rp-score"><div><small>${chosen==='auto'?'本场按武器归类':'当前评价口径'}　/　${p.rounds} 局</small><b>${p.label}</b></div>
   <div><small>位置指数　/　100</small><strong>${p.index??'样本不足'}</strong></div></div>
   ${note(p.advice)}<div class="rp-split"><span>步枪 ${p.rifles} 段</span><span>狙击枪 ${p.snipers} 段</span><span>计入 ${p.list.length} 段</span></div>`;
 if(!p.rounds)return html+note('这一侧没有可核对的回合。')+'</div>';
 html+=`<div class="rp-stop"><b>急停成功率 <small>移动后首枪</small></b><strong>${rate(s)}</strong>
   <span>${s.n?pair(s)+' 次达标':'缺合格移动样本'}</span>
   <div class="rp-meter"><i style="width:${s.n?rate(s):'0'}"></i></div>
   <span>筛至对枪候选　${pair(s.clear)}　${rate(s.clear)}</span><span>降入阈值到开火中位数　${fmt(s.time,0,' ms')}</span></div>`;
 html+=`<details class="ma-info"><summary>哪些枪没有计入？　${p.list.length-s.n} 段</summary>
    ${note(`静止或持续低速 ${s.steady}，蹲姿 ${s.duck}，腾空 ${s.air}，加速起步 ${s.accelerating}，缺样 ${s.missing}。同枪相隔至少 16 tick 另起一段，只有开火前 16 tick 已经移动过且 17 个点连续、开火时站立着地，才评价是否降至阈值。步枪 75、狙击枪 55、其他 95 u/s，沿用项目参考值。无法仅凭速度还原键盘操作。`)}
    ${note('对枪候选另查开火前一刻，准星与对手眼位夹角不超过 15°，开镜时收窄。9 条静态射线至少 1 条通，连线不穿估算烟球，本人无受闪记录。不能证明对手真的被注意到。')}
    ${rows(p.list.filter(a=>a.stop==null).map(a=>({...a,desc:a.w+' · '+a.reason})))}</details>`;
 html+=title('分位置六维','点击下方维度回查')+radar(p.axes);
 for(const a of p.axes)html+=`<details class="ma-info"><summary><b>${a.name}</b>　${pair(a)}　${rate(a)} <small>${a.weight}% 权重</small></summary>${note(a.note)}${a.n<3?note('不足 3 次，暂不计入指数。'):''}${rows(a.refs)}</details>`;
 html+=title('再看执行细节','按当前口径');
 const facts=[['首枪关联伤害',p.first],['持续低速首枪',p.hold],['每发关联伤害',p.hit],['连发关联伤害',p.spray],['头部 / 已知命中部位',p.head]];
 html+=facts.map(([k,v])=>`<div class="rt-line"><span>${k}</span><b>${pair(v)}　${rate(v)}</b></div>`).join('');
 html+=`<div class="rt-line"><span>候选预瞄偏差 · ${p.contested} 段</span><b>${fmt(p.aimMedian,2,'°')}</b></div>
 <div class="rt-line"><span>枪线出现至先伤 · ${p.timed} 组</span><b>${fmt(p.time,0,' ms')}</b></div>`;
 if(p.role==='sniper'||p.zoomKnown)html+=`<div class="rt-line"><span>狙击枪首发前一刻开镜</span><b>${p.zoomKnown?p.zoomOn+' / '+p.zoomKnown:'无样本'}</b></div><div class="rt-line"><span>开镜到首发 · ${p.zoomCount} 段</span><b>${fmt(p.zoom,0,' ms')}</b></div><div class="rt-line"><span>狙击枪未开镜首发</span><b>${p.offscope} 段</b></div>`;
 if(p.tradeTime!=null)html+=`<div class="rt-line"><span>近距补枪耗时中位数</span><b>${fmt(p.tradeTime,2,' s')}</b></div>`;
 html+=`<details class="ma-info"><summary>指数怎么算？　可用权重 ${p.coverage}%</summary>
  ${note('自动按首枪段数识别本场使用更频繁的步枪或狙击枪，至少三段，平手先显示步枪。其他情况显示综合。位置可随时改看。')}
  ${note('每个维度至少 3 次，至少 4 维合格、覆盖 65% 权重且涉及 3 局才合成。指数等于各项达成率乘权重之和，再除以可用权重并换算到百分制。缺样不补零。权重为本项目初版，指数不代表职业段位或人群百分位，只适合同口径同覆盖复盘。')}
  ${note('预瞄取开火前 1 tick 对候选眼位的三维夹角。枪线耗时仅算首伤前半秒中能找到 30° 以内连续无遮挡起点且本人先伤的对位，排除窗口开始就已具备条件的样本。开镜时长从枪响前一刻连续回溯至明确未开镜时，缺起点不计时。三项均取中位数。')}
  ${note('伤害关联包含武器别名匹配。同一发即使穿透多人也只计 1 发有效弹。头部占比按伤害记录计，不等于爆头击杀率。')}</details></div>`;
 return html;
}
