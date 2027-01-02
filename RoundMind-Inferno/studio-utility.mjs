import {cellName,cellAt} from './studio-info-model.mjs';
import {esc,stamp,frameScene} from './studio-story.mjs';
import {flashUtilityHTML} from './studio-flash.mjs';

export const kinds={smokegrenade:'烟雾弹',flashbang:'闪光弹',hegrenade:'高爆雷',fire:'燃烧弹',decoy:'诱饵弹'};
const small={smokegrenade:'烟',flashbang:'闪',hegrenade:'雷',fire:'火',decoy:'诱饵'};
const hasPoint=v=>v?.length===3&&v.every(Number.isFinite);
const unique=arr=>arr.length===1?arr[0]:null;
const area=(d,p)=>hasPoint(p)?cellName(d.map,cellAt(...p)):'地点未知';
const detail=e=>e.type==='fire'?'起火点':e.type==='smokegrenade'?'起烟点':'爆点';
export function collectUtility(data,r){
  const rd=data.training?.rounds[r.n];
  if(!rd?.utilityEffects)return [];
  const events=rd.utilityEvents||[];
  return rd.utilityEffects.map(e=>{
    const direct=e.projectile_link==='entity'&&e.projectile_id!=null;
    const tr=direct?unique((rd.tracks||[]).filter(a=>a.id===e.projectile_id&&a.kind===e.type&&a.actor_id===e.actor_id)):
      e.type==='fire'&&e.actor_id&&hasPoint(e.position)?unique((rd.tracks||[]).filter(a=>{
        const last=a.points.at(-1);
        return a.kind===e.type&&a.actor_id===e.actor_id&&last&&Math.abs(last[0]-e.tick)<=8&&
          Math.hypot(...e.position.map((n,i)=>last[i+1]-n))<=160;
      })):null;
    const launch=tr&&unique(events.filter(a=>a.action==='throw'&&a.projectile_id===tr.id&&a.actor_id===e.actor_id&&a.type===e.type&&a.tick<=e.tick));
    const flashes=e.type==='flashbang'&&e.entity_id!=null?events.filter(a=>a.action==='blind'&&a.tick===e.tick&&a.entity_id===e.entity_id&&a.actor_id===e.actor_id):[];
    const damage=(rd.impacts||[]).filter(a=>e.actor_id&&a.actor_id===e.actor_id&&a.hp>0&&
      (e.type==='hegrenade'&&a.weapon==='hegrenade'&&a.tick===e.tick||
       e.type==='fire'&&a.weapon==='inferno'&&a.tick>=e.tick&&a.tick<e.end_tick&&
       rd.utilityEffects.filter(b=>b.type==='fire'&&b.actor_id===e.actor_id&&b.tick<=a.tick&&(!b.end_tick||a.tick<b.end_tick)).length===1));
    const actions=(rd.utilityActions||[]).filter(a=>a.source_event_id===e.id&&a.track==='reactive');
    return {...e,launch,track:tr,link:tr?(direct?'实体匹配':'轨迹末端邻近，推定'):'轨迹未关联',flashes,damage,actions,
      where:area(data,e.position),from:area(data,launch?.position),label:detail(e),actor:data.names[e.actor_id]||'投掷者未知',
      impact:[...new Set([...flashes,...damage].map(a=>a.victim_id).filter(Boolean))]};
  }).sort((a,b)=>a.tick-b.tick);
}
export function utilityView(data,r,e){
 if(!e)return null;
 const list=[e.position,e.launch?.position];
 if(e.track?.points.length)list.push(...e.track.points.filter(p=>p[0]<=e.tick).map(p=>p.slice(1)));
 const view=frameScene(data,r,e.tick,[],list);
 if(view){view.cut=(e.position?.[2]??view.target[2])+155;view.distance=Math.max(1290,view.distance);view.elevation=55;}
 return view;
}
export function utilityPair(data,r,item,focusId,statesAt){
 if(!item?.actor_id||!item.impact?.length)return null;
 const candidates=[...item.flashes,...item.damage].filter(d=>d.victim_id);
 const targets=[...new Set([focusId,...item.impact])];
 for(const id of targets){
   for(const d of candidates.filter(v=>v.victim_id===id)){
     const t=d.tick,rows=statesAt(r,t,data.names);
     const a=rows.find(v=>v.id===item.actor_id&&v.alive);
     const b=rows.find(v=>v.id===id&&v.alive);
     if(!a||!b||a.side===b.side||t-a.at>8)continue;
     return {left:id===focusId?id:a.id,right:id===focusId?a.id:id,at:t,source:a.at,utility:true};
   }
 }
 return null;
}
export function utilityUI(data,r,items,filter,id,world=null){
 const panel=`<div class="phase"><strong>第 ${r.n} 回合　道具复盘</strong><small>${data.training?.rounds?.[r.n]?.utilityEffects?items.length+' 次生效':'生效记录缺失'}</small></div>`;
 if(!items.length)return panel+'<p>'+(data.training?'本回合没有可定位的生效事件。':'这份职业摘录未保留抛物轨迹、爆点和受闪数据。请打开带道具记录的 Demo。')+'</p>';
 const list=items.filter(e=>!filter||e.type===filter),e=items.find(v=>v.id===id)??list[0];
 const ct=kind=>items.filter(v=>!kind||v.type===kind).length;
 const tabs=`<div class="mnav">${Object.keys({'':1,...kinds}).filter(k=>ct(k)).map(k=>`<button data-kind="${k}" aria-pressed="${k===filter}">${small[k]||'全部'} ${ct(k)}</button>`).join('')}</div>`;
 if(!e)return panel+tabs;
 const local=t=>stamp(t-r.start,data.rate),nm=p=>esc(data.names[p]||'未知');
 const pts=hasPoint(e.position)?e.position.map(i=>i.toFixed(0)).join(' / '):'未记录';
 const jump=(t,label,p)=>`<button class="u-action" data-u-time="${t}" data-observer="${esc(p||'')}">${label}<span>${local(t)} ↗</span></button>`;
 const grp={self:'本人',team:'队友',enemy:'对手',unknown:'阵营未知'};
 const msgs=e.flashes.map(f=>jump(f.tick,'受闪 · '+(grp[f.relationship]||'')+' '+nm(f.victim_id)+'　'+(Number.isFinite(f.blind_seconds)?f.blind_seconds.toFixed(2)+' 秒':'时长未知'),f.victim_id));
 for(const pid of new Set(e.damage.map(d=>d.victim_id))){
    const ds=e.damage.filter(d=>d.victim_id===pid);
    msgs.push(jump(ds[0].tick,'伤害 · '+nm(pid)+'　−'+ds.reduce((s,v)=>s+v.hp,0)+' HP',pid));
 }
 const info=e.type==='smokegrenade'?'烟雾是否切断视线，要回到具体选手的眼位查。':e.type==='fire'?'未关联到可核实的对敌灼伤。火区边界未采集。':e.type==='flashbang'?'未关联到同一实体的受闪记录。':'未关联到同人同刻的对敌伤害。';
 return panel+tabs+`<div class="u-detail"><div class="phase"><strong>${kinds[e.type]} · ${esc(e.where)}</strong><time>${local(e.tick)}</time></div>
 <p>${esc(e.actor)}${e.launch?' 从'+esc(e.from)+'投出':' · 出手点未关联'}。${e.label}只标道具生效位置，不能据此定位人。</p>
 <div class="beat-actions"><button class="primary" data-flight>▶　回放这颗道具</button>${e.actor_id?`<button data-u-pov="${esc(e.actor_id)}">看投掷者</button>`:''}</div>
 ${e.launch?jump(e.launch.tick,'出手 · '+esc(e.actor)):''}${jump(e.tick,e.label+' · '+esc(e.where))}
 ${msgs.length?msgs.join(''):'<p>'+info+'</p>'}
 ${e.type==='flashbang'?flashUtilityHTML(data.training?.rounds?.[r.n],e,world,data.rate,data.names):''}
 ${e.actions.map(a=>'<p>临场作用候选 · '+(a.kind==='smoke_extinguish_fire'?'烟落入火区':'手雷与烟区重叠')+'。仅为时空匹配。</p>').join('')}
 <small>${e.label}坐标　${pts} u<br>${e.link}${e.launch?' · 出手按时间窗关联':''}${e.damage.length?' · 伤害按同人、武器和时段关联':''}</small></div>
 <div class="phase"><strong>生效时间线</strong><small>点击定位</small></div>
 ${list.map(x=>`<button class="u-line" data-utility="${x.id}" aria-current="${e.id===x.id}"><time>${local(x.tick)}</time><i class="u-${x.type}">${small[x.type]}</i><span>${esc(x.where)}</span><small>${esc(x.actor)}</small></button>`).join('')}`;
}
