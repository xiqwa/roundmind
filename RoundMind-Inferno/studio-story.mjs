// Post-round narrative only. No observer API imports or outgoing estimates.
import {states} from './studio-core.mjs';
const finite=Number.isFinite;
export const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const loc={CTSpawn:'CT 出生点',TSpawn:'T 出生点',BombsiteA:'A 包点',BombsiteB:'B 包点',TopofMid:'中路上段',Middle:'中路',Apartments:'公寓',Underpass:'下水道',BackAlley:'后巷',PalaceInterior:'宫殿',PalaceAlley:'宫殿小巷',Connector:'连接',Jungle:'丛林',Stairs:'楼梯',Ladder:'梯子间',SnipersNest:'狙击窗',TRamp:'T 坡',Truck:'货车',Shop:'商店',Banana:'香蕉道',Library:'书房',Pit:'大坑',Ruins:'遗迹',Catwalk:'小道'};
const side=s=>s==='T'?'进攻方':s==='CT'?'防守方':'一方';
const pad=n=>String(n).padStart(2,'0');
export const stamp=(n,hz=64)=>pad(Math.floor(Math.max(n,0)/(60*hz)))+':'+pad(Math.floor(Math.max(n,0)/hz)%60);
const valName={pistol:'手枪局',eco:'经济局',force:'强起',half_buy:'半起',full_buy:'全起'};
const eventName={smokegrenade:'烟',flashbang:'闪',hegrenade:'雷',fire:'火',decoy:'诱饵'};
const bombLabel={bomb_planted:'下包',bomb_defused:'拆包',bomb_exploded:'爆炸'};
const other=s=>s==='CT'?'T':s==='T'?'CT':null;
function activeCount(a,b){return {T:a.size,CT:b.size};}
function bombSite(data,r){
 const where=r.bomb?.find(e=>e.action==='bomb_planted')?.position;
 if(!where?.every(finite))return '';
 // Round level building hints only, used for a plant inside a known site.
 if(data.map==='de_mirage'){
   if(Math.hypot(where[0]+460,where[1]+2120)<465)return 'A 区';
   if(Math.hypot(where[0]+2000,where[1]-130)<450)return 'B 区';
 }
 return '';
}
function contextWindow(data,r,at){
 const live=states(r,at,data.names);
 const hit=r.kills.filter(k=>k[0]===at).map(k=>k[2]);
 const before=states(r,at-1,data.names);
 return live.map(p=>!p.alive&&hit.includes(p.id)?before.find(x=>x.id===p.id&&x.alive)??p:p);
}
export function duelPair(data,r,row,tick,focus){
 const enemy=row.events.filter(e=>e.kind==='kill');
 const related=enemy.filter(e=>e.id===focus||e.victim===focus);
 const list=related.length?related:enemy;
 if(!list.length)return null;
 const hit=list.reduce((a,b)=>Math.abs(b.tick-tick)<Math.abs(a.tick-tick)?b:a);
 const near=hit.victim===focus;
 const left=near?hit.victim:hit.id,right=near?hit.id:hit.victim;
 const at=states(r,hit.tick-1,data.names),a=at.find(p=>p.id===left&&p.alive),b=at.find(p=>p.id===right&&p.alive);
 if(!a||!b||hit.tick-a.at>8||hit.tick-b.at>8)return null;
 return {left,right,at:a.at,kill:hit.tick,event:hit};
}
export function frameScene(data,r,at,ids,extra=[]){
 const pts=contextWindow(data,r,at).filter(p=>p.alive&&ids.includes(p.id)).map(p=>[p.x,p.y,p.z]).concat(extra)
  .filter(pos=>pos?.length===3&&pos.every(finite));
 if(!pts.length)return null;
 const bound=pts[0].map((_,i)=>[Math.min(...pts.map(p=>p[i])),Math.max(...pts.map(p=>p[i]))]);
 const target=bound.map(([a,b])=>(a+b)*.5);
 const span=Math.max(0,...pts.map(p=>Math.hypot(p[0]-target[0],p[1]-target[1],p[2]-target[2])));
 const d=pts[1]??pts[0],a=Math.atan2(d[1]-pts[0][1],d[0]-pts[0][0])*180/Math.PI;
 target[2]+=28;
 return {target,azimuth:a+22,elevation:49,distance:Math.min(7400,Math.max(960,span*3.15+340)),cut:Math.min(target[2]+200,bound[2][1]+139)};
}
export function tellRound(data,r,row){
 const rd=data.training?.rounds[r.n],hz=data.rate||64,n=id=>data.names[id]||'未知选手';
 const roster=new Map(row.players.map(p=>[p.id,p.side]));
 const teams={T:new Set(),CT:new Set()};
 for(const p of states(r,r.start,data.names))if(p.alive&&teams[p.side])teams[p.side].add(p.id);
 const alive=()=>activeCount(teams.T,teams.CT);
 const initial=alive();
 const valid=initial.T>0&&initial.CT>0;
 const moments=[], site=bombSite(data,r);
 const bombs=r.bomb?.length?r.bomb:r.plant!=null?[{tick:r.plant,action:'bomb_planted'}]:[];
 const deaths=r.kills??[],kills=row.events.filter(e=>e.kind==='kill');
 const times=[...new Set([...deaths.map(e=>e[0]),...bombs.map(e=>e.tick)])].sort((a,b)=>a-b);
 const pos=(t,id)=>{const p=rd?.places?.[t]?.[id];return p?(loc[p]||p):'';};
 const opening=row.opening,win=r.winner,winName=side(win),opSide=roster.get(opening?.id);
 let accurate=valid;
 for(const tick of times){
    const same=deaths.filter(d=>d[0]===tick);
    const before=alive();
    for(const d of same)if(!teams[roster.get(d[2])]?.delete(d[2]))accurate=false;
    const after=alive();
    const opponents=kills.filter(e=>e.tick===tick);
    const key=opponents.find(e=>e.opening)||opponents.find(e=>e.trade)||opponents[0];
    if(same.length){
      const [_,id,victim,weapon]=key?[tick,key.id,key.victim,key.weapon]:same[0];
      const place=pos(tick,id),t=roster.get(id),v=roster.get(victim);
      let kind=key?.opening?'首杀':key?.trade?'补枪':key?'交火':(t&&t===v&&id!==victim?'误杀':'阵亡');
      let title=key?n(id)+' 击杀 '+n(victim):kind==='误杀'?n(id)+' 误伤队友 '+n(victim):n(victim)+' 阵亡';
      let body=(place?place+' · ':'')+(weapon||'').toUpperCase().replaceAll('_',' ');
      if(key?.trade)body=n(id)+' 在 '+key.tradeDelay.toFixed(2)+' 秒后为 '+n(key.tradeVictim)+' 补枪';
      if(same.length>1){kind='同时';title=same.length+' 人在同一 tick 阵亡';body=same.map(a=>n(a[2])).join('、')+'，先后不明';}
      let swing=0;
      if(accurate&&after.T>0&&after.CT>0){
        const was=before.T-before.CT,now=after.T-after.CT;
        if(now===0&&was!==0){swing=2;body+=(body?' · ':'')+'人数扳平';}
        if(was*now<=0&&now!==0&&!key?.opening){swing=3;body+=(body?' · ':'')+(now>0?'T':'CT')+' 取得人数优势';}
        if(Math.min(after.T,after.CT)===1&&Math.min(before.T,before.CT)>1){swing=4;body+=(body?' · ':'')+(after.T===after.CT?'进入单挑':(after.T===1?'T':'CT')+' 仅剩一人');}
      }
      moments.push({tick,id,victim,ids:same.flatMap(d=>d.slice(1,3)).filter(Boolean),kind,title,body,side:t,after:accurate?after:null,before,priority:key?.opening?10:swing+(key?.trade?3:0),key});
    }
    for(const b of bombs.filter(e=>e.tick===tick)){
      const kind=bombLabel[b.action];
      if(!kind)continue;
      const id=b.player||null;
      const title=(b.action==='bomb_exploded'?'':id?n(id)+' ':'')+({bomb_planted:'完成下包',bomb_defused:'拆除炸弹',bomb_exploded:'炸弹爆炸'})[b.action];
      moments.push({tick,id,ids:id?[id]:[],kind,title,body:(site?site+' · ':'')+(b.action==='bomb_planted'?'防守方需要拆包':b.action==='bomb_defused'?'防守方完成拆包':'进攻方引爆炸弹'),side:b.action==='bomb_defused'?'CT':'T',after:accurate?after:null,before,priority:8,bomb:b});
    }
 }
 const last=moments.at(-1);
 const ending=last?.kind==='拆包'?'拆除炸弹':last?.kind==='爆炸'?'炸弹爆炸':accurate&&other(win)&&alive()[other(win)]===0?'对方全员阵亡':'胜负来自回合记录';
 const hadComeback=win&&opSide&&win!==opSide;
 const title=!win?'胜负未记录':last?.kind==='拆包'?(hadComeback?'CT 丢掉首杀后拆包取胜':'CT 拆包取胜'):
   last?.kind==='爆炸'?(site?site+'爆炸，T 拿下回合':'炸弹爆炸，T 拿下回合'):
   hadComeback?win+' 丢掉首杀，随后翻盘':site&&win==='T'?site+'下包，T 拿下回合':opening&&opSide===win?win+' 拿到首杀并取胜':winName+'拿下回合';
 const openingText=opening?(pos(opening.tick,opening.id)?n(opening.id)+' 在'+pos(opening.tick,opening.id)+'拿下首杀':n(opening.id)+' 拿下首杀'):'首杀缺少唯一记录';
 const swing=moments.filter(e=>e.key&&e.key!==opening&&e!==last).sort((a,b)=>b.priority-a.priority||b.tick-a.tick)[0];
 const sequence=[moments.find(m=>m.key===opening&&opening),swing,moments.find(m=>m.kind==='下包'),last];
 const highlights=[...new Set(sequence.filter(Boolean))].sort((a,b)=>a.tick-b.tick);
 const count=kills.filter(k=>k.id&&roster.get(k.id)===win).reduce((m,e)=>{m.set(e.id,(m.get(e.id)||0)+1);return m;},new Map());
 const top=[...count].sort((a,b)=>b[1]-a[1])[0];
 const contribution=top?.[1]>=2?n(top[0])+' 本回合击杀 '+top[1]+' 人':'';
 const pivot=swing?.after&&swing.key&&(swing.priority>=2)?
   n(swing.id)+(swing.key.trade?' 补掉 ':' 击杀 ')+n(swing.victim)+'，场上变成 '+swing.after.T+' 打 '+swing.after.CT:'';
 const objective=bombs.find(b=>b.action==='bomb_planted');
 const finish=ending==='对方全员阵亡'?side(other(win))+'全员阵亡':ending==='胜负来自回合记录'?'':ending==='拆除炸弹'?'CT 拆除炸弹':ending;
 const flow=[{t:opening?.tick??0,s:openingText},{t:swing?.tick??0,s:pivot},
   {t:objective?.tick??0,s:objective?(objective.player?n(objective.player)+' ':'T ')+(site?'在 '+site:'')+'完成下包':''},
   {t:r.end,s:finish}].filter(x=>x.s).sort((a,b)=>a.t-b.t);
 const story=flow.map(x=>x.s).join('。')+'。'+(!pivot&&contribution?contribution+'。':'');
 const items=rd?.utilityEffects?.filter(e=>eventName[e.type])||[];
 const early=items.filter(e=>e.tick<=(opening?.tick??r.end));
 const setting=rd?.economy?['T','CT'].map(s=>s+' '+(valName[rd.economy[s]?.[0]]||'未知')).join('　'):'装备记录缺失';
 return {initial,win,title,story,highlights,moments,site,setting,items,early,ending,channel:!!rd?.utilityEffects,opening:!!opening};
}
export function momentAt(s,t){return s.moments.findLast(m=>m.tick<=t);}
export function storyUI(s,r,t,hz){
 const here=momentAt(s,t);
 const list=s.highlights.map(m=>{
    const index=s.moments.indexOf(m);
    return `<button class="beat ${m.side||''}" data-beat="${index}" aria-current="${here===m}"><i></i><time>${stamp(m.tick-r.start,hz)}</time><div><strong>${esc(m.title)}</strong><small>${esc(m.body)}</small></div>${m.after?`<b><span>${m.after.T}</span> : <span>${m.after.CT}</span></b>`:''}</button>`;
 }).join('');
 const count=k=>s.items.filter(e=>e.type===k).length;
 const util=Object.entries(eventName).filter(([k])=>count(k)).map(([k,name])=>`<button data-kind="${k}">${name} ${count(k)}</button>`).join('');
 return `<div class="brief"><div class="phase"><span>第 ${r.n} 回合　·　赛后复盘</span><small>${esc(s.setting)}</small></div><h2>${esc(s.title)}</h2><p>${esc(s.story)}</p>
 <div class="beat-actions"><button id="digestPlay" class="primary" data-reel ${list?'':'disabled'}>▶ 连看关键片段</button><button data-observe>本人信息</button><button data-dual>双方视角</button></div></div>
 <div class="phase"><strong>关键时刻</strong><small><em>进攻 T</em>　:　<b>防守 CT</b></small></div>
 <div class="beats">${list||'<p>没有可定位的关键事件。</p>'}</div>
 ${util?`<div class="phase"><strong>道具落在哪里</strong><small>${s.opening?s.early.length+' 次在首杀前或同时生效':s.items.length+' 次生效'}</small></div><div class="util-links">${util}</div>`:s.channel?'<p>本回合无道具生效记录。</p>':'<p>这份摘录没有保留道具爆点。</p>'}`;
}
