import {reportHtml} from './studio-report.mjs';
const esc=s=>String(s??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pad=n=>String(n).padStart(2,'0');
const time=n=>pad(Math.floor(n/3840))+':'+pad(Math.floor(n/64)%60);
const pct=(n,d)=>Number.isFinite(n)&&d>0?Math.round(n*100/d)+'%':'—';
const label=w=>esc(w?.replaceAll('_',' ').toUpperCase());
const metric=(v,s)=>`<div><strong>${v??'—'}</strong><small>${s}</small></div>`;
const side=s=>s==='CT'?'CT':s==='T'?'T':'';
const nav=(name,list,current)=>`<div class="mnav">${list.map(([key,text])=>`<button data-${name}="${key}" aria-pressed="${key===current}">${text}</button>`).join('')}</div>`;
const economy={pistol:'手枪局',eco:'经济局',force:'强起',half_buy:'半起',full_buy:'全起'};
const dir=['前','右前','右侧','右后','后','左后','左侧','左前'];
const eventKind=e=>e.kind==='plant'?'下包':e.kind==='flash'?'受闪':e.kind==='first'?'首枪':e.trade?'补枪':e.opening?'首杀':'击杀';
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';

function eventRow(data,r,e){
  const player=esc(data.names[e.id]||''), enemy=esc(data.names[e.victim]||'');
  const trade=e.kind==='kill'&&e.trade;
  const view=e.kind==='plant'?'round':e.kind==='flash'?'info':'aim';
  let details=label(e.weapon),text=player,sub='';
  if(e.kind==='kill'){
    text+=' <i>→</i> '+enemy;
    if(trade){details='+'+fmt(e.tradeDelay)+' s';sub='trade';}
    else if(!r.events.some(a=>a.id===e.id&&a.kind==='first'&&a.tick===e.tick))sub='duels';
  }else if(e.kind==='flash')details=fmt(e.duration)+' s';
  else if(e.kind==='first')details=e.speed!=null?e.speed.toFixed(1)+' u/s':'缺速度';
  else {details='下包';text='炸弹已安装';}
  return `<button class="mrow" data-t="${e.tick}" data-n="${e.round}" data-owner="${esc(e.id||'')}" data-where="${view}" data-sub="${sub}" data-cam="${e.kind==='flash'?'pov':'orbit'}" title="${eventKind(e)} · tick ${e.tick}"><em>R${pad(e.round)}</em><time>${time(e.tick-r.start)}</time><b>${text}</b><small>${details}</small><i>›</i></button>`;
}
function teamTrack(s,round){
  return `<div class="mtrack" style="--n:${Math.max(1,Math.min(s.rounds.length,15))}">${s.rounds.map(r=>`<button data-goto="${r.n}" aria-current="${round===r.n}" class="${side(r.winner)}" title="第 ${r.n} 回合 · ${side(r.winner)||'结果未知'} · ${r.kills??'—'} 次对敌击杀"><i></i>${r.n}</button>`).join('')}</div>`;
}
function roster(s,data){
  return `<div class="mplayer labels"><span>选手</span><span>击杀</span><span>阵亡</span><span>补枪</span><span>ADR</span></div>`+
    [...s.players].sort((a,b)=>(b.kills??-1)-(a.kills??-1)).map(p=>{
    const a=data.training?.profiles[p.id]?.kda?.adr;
    return `<button class="mplayer" title="${esc(p.name)} · 查看个人事件" data-scope="${esc(p.id)}"><b>${esc(p.name)}</b><span>${p.kills??'—'}</span><span>${p.deaths??'—'}</span><span>${p.trades??'—'}</span><span>${a??'—'}</span></button>`;
  }).join('')+'<p>点击姓名，可逐条回查该选手的交火记录。ADR 为每回合平均对敌伤害。</p>';
}
function findings(data,s){
  const t=s.totals;
  const line=(name,value,desc,e)=>`<section class="mnote"><strong>${name}</strong><b>${value}</b><p>${desc}</p>${e?eventRow(data,s.rounds.find(r=>r.n===e.round),e):''}</section>`;
  const tside=s.rounds.filter(r=>r.opening&&r.winner);
  const converted=tside.filter(r=>r.players.find(p=>p.id===r.opening.id)?.side===r.winner);
  const longest=s.events.filter(e=>e.trade).sort((a,b)=>b.tradeDelay-a.tradeDelay)[0];
  const burst=s.events.filter(e=>e.kind==='flash'&&e.duration>0).sort((a,b)=>b.duration-a.duration)[0];
  let html=line('首杀方拿下回合',tside.length?converted.length+' / '+tside.length:'—','仅统计首杀和胜方都有记录的回合。若首杀方有落败，列出首个对应回合。',tside.find(r=>!converted.includes(r))?.opening);
  html+=line('补枪覆盖',t.tradedDeaths==null?'—':t.tradedDeaths+' 次阵亡','以击杀者在 5 秒内被队友反杀为准。一次反杀可能覆盖多次阵亡。若有补枪，列出间隔最长的一次。',longest);
  if(!data.training)return html+'<p>职业摘录缺少开火、对敌伤害和烟闪记录。相应分析不作推算。</p>';
  const rr=Object.values(data.training.rounds),shots=rr.flatMap(x=>x.first);
  const measured=shots.filter(x=>x.low!=null),slow=measured.filter(x=>x.low).length;
  html+=line('急停参考 · 阈值内',pct(slow,measured.length),`${measured.length} 次有速度的分段首枪中，${slow} 次开火时水平速度未超过对应武器参考值。无法还原按键。`,s.events.find(e=>e.kind==='first'&&e.hit));
  html+=line('对敌伤害',t.damage==null?'—':t.damage+' HP',`对敌伤害含道具，按目标剩余血量封顶。分段首枪同 tick 精确关联 ${t.firstHits} 组，另有 ${t.firstAlias} 组仅武器别名关联。`);
  html+=line('烟雾与受闪',rr.reduce((n,r)=>n+r.smokes.length,0)+' 颗烟',`录像有 ${t.flashes} 条选手受闪记录，按人次计数。下方为记录时长最长的一次。`,burst);
  return html;
}
export function matchPanel(data,s,{filter,matchPage,filterPlayer,round}){
  const t=s.totals, archive=!data.training;
  const wins=team=>s.rounds.filter(r=>r.winner===team).length;
  const main=`<div class="mhead"><span>全场概览</span><small>${archive?'职业摘录':'Demo 解析'}　·　${s.players.length} 名选手</small></div>
    <section class="mstats">${metric(t.rounds,'回合')}${metric(t.kills,'对敌击杀')}${metric(t.trades,'补枪击杀')}${archive?metric(t.deaths,'阵亡'):metric(t.firstShots,'分段首枪')}</section>
    <div class="mleg">各回合胜方 <span><b>CT</b> ${wins('CT')}　<strong>T</strong> ${wins('T')}</span></div>${teamTrack(s,round)}
    ${archive?`<p>${t.deaths} 条阵亡含 ${t.teamDeaths} 次队内误杀、${t.environmentDeaths} 次环境死亡。无开火、伤害和烟闪明细。</p>`:''}
    ${nav('page',[['events','事件索引'],['players','选手数据'],['findings','分析摘要']],matchPage)}`;
  if(matchPage==='players')return main+roster(s,data);
  if(matchPage==='findings')return main+findings(data,s);
  const categories=[['opening','首杀'],['kill','击杀'],['trade','补枪'],...(!archive?[['first','首枪'],['flash','受闪']]:[]),['plant','下包']];
  const matches=e=>(!filterPlayer||[e.id,e.victim].includes(filterPlayer))&&(filter==='opening'?e.opening:filter==='trade'?e.trade:e.kind===filter);
  const rows=s.rounds.flatMap(r=>r.events.filter(matches).map(e=>eventRow(data,r,e)));
  return main+`<div class="mfilter">${nav('filter',categories,filter)}</div>
    <div class="mleg">${filterPlayer?`<button data-scope="">${esc(data.names[filterPlayer])}　×</button>`:'点击事件定位到沙盘'}<span>${rows.length} 条</span></div>`+rows.join('')+
    (rows.length?'':'<p>当前范围无相应事件。</p>')+
    (filter==='trade'?`<p>同一击杀者在队友阵亡后 5 秒内被反杀，每次反杀记一次。全场 ${t.trades} 次补枪覆盖 ${t.tradedDeaths} 次阵亡。</p>`:'');
}
export function roundDigest(data,s,r){
  const row=s.rounds.find(z=>z.n===r.n),rd=data.training?.rounds[r.n];
  const econ=team=>economy[rd?.economy?.[team]?.[0]]||'局型未知';
  return `<div class="mhead"><span>第 ${r.n} 回合</span><small>${side(r.winner)?side(r.winner)+' 方获胜':'结果未知'}</small></div>
   <div class="mleg">${row.kills??'—'} 次对敌击杀　 ${row.trades??'—'} 次补枪 ${rd?`<span>CT ${econ('CT')}　T ${econ('T')}</span>`:''}</div>`;
}
export function eventBar(data,s,r,tick,id,anchor){
  const t=anchor??tick, row=s.rounds.find(z=>z.n===r.n);
  const rd=data.training?.rounds[r.n], here=row.events.filter(e=>e.tick===t);
  const current=here.find(e=>e.id===id)||here[0];
  const shot=rd?.first.find(x=>x.id===id&&x.t===t);
  const cues=rd?.channels[id]?.cues??[];
  const cue=cues.findLast(c=>c[0]<=t&&c[0]>=t-192);
  const before=row.events.findLast(e=>e.kind==='kill'&&e.tick<t),after=row.events.find(e=>e.kind==='kill'&&e.tick>t);
  const arrow=(e,ch,title)=>`<button title="${title}" aria-label="${title}" ${e?`data-t="${e.tick}" data-owner="${esc(e.id)}"`:'disabled'}>${ch}</button>`;
  const e=current;
  let detail=e?.kind==='kill'?`${esc(data.names[e.id])}　${label(e.weapon)}　→　${esc(data.names[e.victim])}${e.headshot?' · 爆头':''}`:
    e?.kind==='flash'?`${esc(data.names[e.id])}　受闪 ${fmt(e.duration)} 秒`:e?.kind==='first'?`${esc(data.names[e.id])} · ${label(e.weapon)}`:e?'炸弹已安装':'';
  if(shot?.v!=null&&current?.id===id)detail+='　·　'+shot.v.toFixed(1)+' u/s';
  if(!detail&&cue)detail=`${esc(data.names[id])}　·　${fmt((t-cue[0])/64)} 秒前${dir[cue[2]]??''}有${({step:'脚步',gun:'枪声',blast:'引爆',bounce:'碰撞',throw:'投掷'})[cue[1]]||'声音'}线索（估算）`;
  if(!detail)detail=after?`距下一次对敌击杀 ${fmt((after.tick-t)/64)} 秒`:'本回合没有后续对敌击杀';
  return `<b>${anchor!=null?'片段中心':e?eventKind(e):'回合动态'}</b><span title="${detail}">${detail}</span><em>${anchor!=null?'#'+anchor:''}</em>${arrow(before,'‹','上一次对敌击杀')}${arrow(after,'›','下一次对敌击杀')}`;
}
export function downloadReport(data,summary,cover,world=null){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([reportHtml(data,summary,cover,world)],{type:'text/html;charset=utf-8'}));
  a.download='RoundMind-'+String(data.map).replace(/^de_/,'')+'-分析报告.html';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
