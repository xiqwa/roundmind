// A portable, script-free report. Dynamic strings are always inserted as text.
import {tellRound,stamp} from './studio-story.mjs';
import {collectUtility,kinds} from './studio-utility.mjs';
import {positionProfile} from './studio-position.mjs';
const str=s=>String(s??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pad=n=>String(n).padStart(2,'0');
const p=(x,n)=>Number.isFinite(x)&&n>0?(x*100/n).toFixed(1)+'%':'—';
const ratio=(x,n)=>Number.isFinite(x)&&n>0?x+' / '+n:'—';
const stats=(labels)=>'<div class="stats">'+labels.map(([k,v])=>`<div><b>${str(v)}</b><span>${str(k)}</span></div>`).join('')+'</div>';
const table=(cols,rows)=>`<div class="wrap"><table><thead><tr>${cols.map(c=>`<th>${str(c)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(c=>'<td>'+str(c)+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
export function reportHtml(data,summary,cover=null,world=null) {
  const {totals:t,rounds,players}=summary;
  const map=data.map.replace(/^de_/,'').replace('dust2','Dust II').toUpperCase(),alias=id=>data.names[id]??'未知';
  const observations=Object.values(data.training?.rounds||{}), sum=key=>observations.length?observations.reduce((n,r)=>n+(r[key]?.length||0),0):null;
  const complete=rounds.filter(r=>r.winner&&r.opening&&r.players.find(x=>x.id===r.opening.id)?.side);
  const won=complete.filter(r=>r.players.find(x=>x.id===r.opening.id).side===r.winner);
  const shots=observations.flatMap(r=>r.first), valid=shots.filter(s=>s.low!=null);
  const playersSorted=[...players].sort((a,b)=>b.kills-a.kills);
  const positionRows=!data.rounds?.some(r=>r.camera)||!data.training?[]:playersSorted.flatMap(x=>{
    const profiles=['all','rifle','sniper'].map(k=>positionProfile(data,x.id,'all',k,world));
    return profiles.filter(r=>r.list.length).map(r=>[x.name,r.label,r.list.length,
       p(r.stop.yes,r.stop.n)+' ('+ratio(r.stop.yes,r.stop.n)+')',ratio(r.stop.clear.yes,r.stop.clear.n),r.stop.steady,
       ratio(r.first.yes,r.first.n),ratio(r.hit.yes,r.hit.n),r.role==='sniper'?ratio(r.axes[0].yes,r.axes[0].n):ratio(r.spray.yes,r.spray.n),
       r.aimMedian!=null?r.aimMedian.toFixed(2)+'°':null,r.index??'缺样',r.coverage+'%']);
  });
  const rows=playersSorted.map(x=>{
    const a=data.training?.profiles?.[x.id],k=a?.kda;
    return [x.name,x.kills,x.deaths,k?.other_assists,k?.utility_assists,k?.adr,a?.kast?.pct!=null?a.kast.pct+'%':null,x.openings,a?.opening?.deaths,x.trades,x.headshots];
  });
  const events=rounds.map(r=>{
    const me=r.opening,rd=data.training?.rounds?.[r.n];
    return ['R'+pad(r.n),r.winner,me?alias(me.id)+' → '+alias(me.victim):'—',me?.tick,r.kills,r.trades,r.damage,rd?.duels?.length,rd?.smokes?.length,r.flashes];
  });
  const trade=summary.events.filter(e=>e.trade).map(e=>['R'+pad(e.round),e.tradeTick,alias(e.tradeVictim),e.tick,alias(e.id)+' → '+alias(e.victim),e.tradeDelay==null?'—':e.tradeDelay.toFixed(2)+' s',e.tradeCount]);
  const width=100*won.length/(complete.length||1);
  const hero=/^data:image\/jpeg;base64,[a-zA-Z0-9+/=]+$/.test(cover?.image)?cover:null;
  const flashRows=observations.flatMap(rd=>(rd.utilityEvents||[]).filter(e=>e.action==='blind'&&Number.isFinite(e.blind_seconds)).map(e=>{
    const fire=rd.gunfire?.filter(s=>s[1]===e.victim_id&&s[0]>=e.tick&&s[0]<e.tick+e.blind_seconds*data.rate);
    return [e.tick,alias(e.victim_id),e.blind_seconds.toFixed(2)+' s',fire?.length,fire?.[0]?.[0]];
  }));
  const stories=(data.rounds||[]).map(r=>{
    const row=rounds.find(i=>i.n===r.n);
    if(!row)return '';
    const s=tellRound(data,r,row);
    const effects=collectUtility(data,r);
    const key=effects.flatMap(e=>e.flashes.filter(b=>b.relationship==='enemy'&&Number.isFinite(b.blind_seconds)).map(b=>({e,b}))).sort((a,b)=>b.b.blind_seconds-a.b.blind_seconds)[0];
    const impact=key?`<p><strong>对敌受闪</strong>　${str(key.e.actor)} 的闪在${str(key.e.where)}附近生效。${str(alias(key.b.victim_id))} 同一实体关联受闪 ${key.b.blind_seconds.toFixed(2)} 秒。爆点不表示人的位置。<small>#${key.e.tick}</small></p>`:'';
    const timeline=s.highlights.map(m=>`<li><b>${stamp(m.tick-r.start,data.rate)}</b>　${str(m.title)}${m.after?'　 ·　T '+m.after.T+'　CT '+m.after.CT:''}<small>#${m.tick}</small></li>`).join('');
    return `<article><h3>R${pad(r.n)}　${str(s.title)}</h3><p>${str(s.story)}</p><ul>${timeline}</ul>${impact}</article>`;
  }).join('');
  const html=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RoundMind · ${str(map)} 分析报告</title>
<style>*{box-sizing:border-box}body{margin:0;background:#eff4f4;color:#182b38;font:15px/1.65 "Segoe UI","Microsoft YaHei UI",sans-serif}header{background:#0e1a24;color:white;padding:36px 4% 62px}main,header>div{max-width:1050px;margin:auto}main{width:94%;margin-top:-38px;padding-bottom:42px}.brand{font-weight:750;font-size:23px;letter-spacing:-.5px}.brand i{color:#54e7cd;font-style:normal}small{font-size:13px;color:#a4c6ce;float:right;letter-spacing:1px}h1{font-size:clamp(24px,4vw,42px);line-height:1.35;margin:21px 0 8px}header p{color:#b8ced7;margin:0}section,.stats{background:white;border:1px solid #d9e4e5;border-radius:11px;margin:16px 0;padding:24px 26px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:0}.stats div:not(:first-child){padding-left:22px;border-left:1px solid #d9e4e5}.stats b{display:block;font:700 32px/1.25 Consolas,monospace;color:#08736a}span,p,footer{color:#536977}h2{font-size:20px;margin:0 0 15px}p{margin:10px 0}section p:last-child{margin-bottom:0}.wrap{overflow:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;white-space:nowrap}td,th{font-weight:400;border-bottom:1px solid #e3ebeb;text-align:right;padding:9px;font-size:14px}td:first-child,th:first-child{text-align:left;font-weight:600}th{color:#45616a;background:#f0f6f6;font-size:13px}tr:nth-child(even){background:#fbfdfd}.bar{height:8px;border-radius:6px;background:#ffb485;overflow:hidden;margin-bottom:17px}.bar i{display:block;height:100%;background:#10ad94}footer{padding:8px 4px;overflow-wrap:anywhere;font-size:13px}strong{color:#0a665f} @media(max-width:660px){section,.stats{padding:16px}.stats{grid-template-columns:1fr 1fr}.stats div:nth-child(odd){border:0;padding:0}small{font-size:10px}}@page{size:A4;margin:12mm}@media print{body{background:white;font-size:10pt}header{padding:0;color:#162733}header p,small{color:#344}main{width:100%;margin:0}.stats,section{padding:8px;margin:10px 0}.wrap{overflow:visible}td,th{font-size:8pt;white-space:normal;padding:4px}tr,h2{break-inside:avoid}h2{break-after:avoid;font-size:15pt}.stats b{font-size:19pt}}</style>
${hero?`<style>@media screen{header{background:linear-gradient(90deg,#061118fa 5%,#061118b8 43%,#06111829 87%),linear-gradient(0deg,#0b1826ad,transparent 60%),url('${hero.image}') center 48%/cover;padding-top:48px;padding-bottom:70px}h1{margin-top:clamp(68px,10vw,132px);letter-spacing:-1.5px;text-shadow:0 2px 22px #07131b}header small{background:#0c1a23db;border:1px solid #bddfe438;padding:5px 10px;border-radius:5px}header em{display:block;font:600 13px/2.4 Consolas,monospace;color:#8cffe5;letter-spacing:1px}}</style>`:''}
<header><div><small>DEMO　/　${data.source==='pro'?'职业摘录':data.source==='sample'?'匿名样例':'本机导入'}</small><div class="brand"><i>◎</i> RoundMind</div><h1>${str(map)}　全场分析</h1><p>${players.length} 名选手　 ·　 ${str(data.rate)} tick/s　 ·　 赛后统计与事件记录</p>${hero?'<em>'+str(hero.caption)+'</em>':''}</div></header>
<style>article{margin:17px 0;padding-top:12px;border-top:1px solid #e1eaeb;break-inside:avoid}article h3{font-size:17px;margin:0}article small{color:#526a74;font:13px Consolas,monospace;letter-spacing:0}article ul{list-style:none;margin:10px 0;padding:6px 12px 6px 14px;border-left:3px solid #20ad98;background:#f1f8f7}article li{margin:4px 0;color:#344d5c}article b{font:600 14px Consolas,monospace;color:#167e73}article p{font-size:14px}summary{font-size:19px;font-weight:700;cursor:pointer}article li:after{content:"";display:block;clear:both}@media print{article li,article p{font-size:9pt}article h3{font-size:12pt}}</style>
<main>${stats([['有效回合',t.rounds],['对敌击杀',t.kills],['补枪击杀',t.trades],['分段首枪',t.firstShots]])}
<section><h2>首杀方拿下了 ${won.length} / ${complete.length} 个可核实回合</h2><div class="bar"><i style="width:${width}%"></i></div>
<p>${t.deaths} 条阵亡记录中有 ${t.kills} 次对敌击杀。队友在 5 秒内完成 ${t.trades} 次反杀，覆盖 ${t.tradedDeaths} 次阵亡。一次反杀可以补回多次阵亡。</p>
${data.training?`<p>全场有 <strong>${sum('duels')} 组枪械对位</strong>。${valid.length} 次有速度记录的分段首枪中，${valid.filter(x=>x.low).length} 次在武器参考值内。${t.firstHits} 次同 tick 精确关联对敌伤害，另有 ${t.firstAlias} 次仅按武器别名关联。</p>`:'<p>职业摘录缺少开火、命中、烟闪和伤害明细。未知项用横线标记。</p>'}
</section><section><h2>选手数据</h2>${table(['选手','击杀','阵亡','其他助攻','闪助','ADR','KAST','首杀','首死','补枪','爆头'],rows)}<p>ADR 取每回合对敌生命值伤害，含道具伤害。KAST 统计有击杀、助攻、存活或阵亡后被补回的回合比例。</p></section>
<section><h2>逐回合复盘</h2>${table(['回合','胜方','首杀','首杀 tick','对敌击杀','补枪','伤害','对位','烟雾','受闪'],events)}<p>胜方按当回合阵营记录，换边后阵营与队伍的对应关系会变化。可在同一份 Demo 中按 G 输入 tick 返回对应现场。</p></section>
${data.training?`<section><h2>枪法与对位</h2>${table(['选手','分段首枪','速度阈值内','枪械伤害条数','头部命中','AWP 击杀','交叉火力候选','残局'],playersSorted.map(x=>{const a=data.training.profiles[x.id],m=a?.mechanics,l=shots.filter(y=>y.id===x.id&&y.low!=null),hg=m?.hitgroups;return [x.name,x.firstShots,p(l.filter(y=>y.low).length,l.length),hg?Object.values(hg).reduce((a,b)=>a+b,0):null,hg?hg.head??0:null,m?.awp_kills,a?.context_counts?.crossfire?.supported??0,a?.context_counts?.clutches];}))}
<p>同枪间隔至少 ${str(data.training.gap)} tick 另起一段。开火速度是急停的代理量，无法还原按键。交叉火力候选按距离、夹角与朝向筛选，须另查墙体和烟闪。</p></section>
<section><h2>信息记录</h2>${stats([['投掷次数',sum('throws')],['烟雾起始',sum('smokes')],['受闪人次',t.flashes],['对位组数',sum('duels')]])}
<p>投掷与烟雾按事件计数，受闪按选手记录计数。声音可达性与视线遮挡属于模型估计，无法确认注意、报点或战术意图。</p>
${flashRows.length?`<h3>闪光之后，谁还在开火？</h3><p>${flashRows.length} 条有时长的受闪记录，${flashRows.filter(x=>x[3]>0).length} 条记录期间出现本人开火。时长不能换算成屏幕亮度。重叠记录可能包含同一枪。</p><details><summary>逐条核对</summary>${table(['起始 tick','选手','记录时长','期间开火','首次开火 tick'],flashRows)}</details>`:''}</section>`:''}
<section><h2>补枪时间线</h2>${trade.length?table(['回合','最近阵亡 tick','队友','反杀 tick','对位','间隔','覆盖阵亡数'],trade):'<p>未记录到符合条件的补枪。</p>'}<p>一次反杀覆盖多人时，间隔按最近一次阵亡计算。零秒表示同 tick，先后顺序未知。</p></section>
${stories?`<section><h2>每局发生了什么</h2><p>按事件先后列出关键转折。人数先列进攻方 T，再列防守方 CT。右侧是回放 tick，在同一份录像中按 G 可定位。受闪示例取能关联到同一实体的最长对敌记录，区域按粗网格标注。</p>${stories}</section>`:''}
${positionRows.length?`<section><h2>枪法 · 分位置复核</h2>${table(['选手','口径','段数','急停成功率','对枪急停','持续低速','首发','每发','连发或开镜首发','预瞄偏差','指数','权重覆盖'],positionRows)}<p>急停只纳入开火前曾高速移动、17 个连续速度点、开火时站立着地的分段首枪。步枪 75、狙击 55、其他 95 u/s 为项目参考。对枪候选另查开火前一刻的角度、墙面、烟与受闪。首发及每发按关联伤害计。狙击列看开火前一刻开镜的首发，其他列看至少三发的连发。</p><p>六维指数为当前样本的加权比例，未经职业标定。至少 4 维各有 3 次、权重覆盖 65% 且涉及 3 局才显示。分母、武器和权重不同时不作横向排名。可在枪法页的「六维」逐项回看。</p></section>`:''}
<footer>RoundMind　 /　 本地 Demo 分析　 ·　 未记录的项目以 — 表示。${data.match_id?'　'+str(data.match_id):''}</footer></main></html>`;
  return html;
}
