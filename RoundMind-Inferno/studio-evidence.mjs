// Answers are composed from the RBDS projection. No DOM, replay, roster,
// user text, winner or future outcome is used as a source of evidence.
import {throwWindow} from './studio-observation.mjs';
import {direct,directionName,bearingName,cellName,cueNames,throwNames,inferredAreas,interval} from './studio-info-model.mjs';
const n=Number.isFinite;
const sec=t=>t.toFixed(2)+' 秒';
const pct=x=>(100*x).toFixed(1)+'%';
const gridList=(r,zones)=>[...new Set(zones.map(s=>cellName(r.map_id,s)))].join('、');
const grenade=k=>Object.hasOwn(throwNames,k)?throwNames[k]:'道具';

export function describe(kind,evidence,text=''){
  const {record:r,estimates:e}=evidence;
  const refs=[],lines=[];
  if(!e||!r?.player)return {lines:['没有可用的本人历史采样，不能用之后的帧补足。'],refs};
  const ref=(label,t)=>{
    if(n(t)&&t<=r.requested_tick&&!refs.some(v=>v.tick===t))refs.push({label,tick:t});
  };
  const b=r.blind,s=e.smoke,signals=e.sounds?.signals;
  if(kind==='view'||kind==='flash'){
    if(!r.player.alive)lines.push('该采样没有存活的本人视角。');
    if(kind==='view'&&n(s?.center)){
      const what=s.center<.1?'视野中心受烟雾明显遮挡':s.center<.5?'视野中心受到烟雾影响':s.affected>0?'周边部分视线受到烟雾影响':'没有测到显著的烟雾遮挡';
      lines.push(`${what}。135 条视线估算，中心透射率为 ${(s.center*100).toFixed(2)}%，周边受影响 ${pct(s.affected)}，被阻挡 ${pct(s.blocked)}。射线遇墙截止。`);
      ref('同期道具声',s.coincident_cue_tick);
    }else if(kind==='view')lines.push('缺少可用的烟雾测量，遮挡情况未知。');
    if(n(b?.remaining_s)){
      lines.push('本人受闪始于 tick '+b.source_tick+'，记录时长 '+sec(b.duration_s)+'，'+(b.remaining_s===0?'已到结束时刻':'还剩约 '+sec(b.remaining_s))+'。时长不能说明画面闪白程度，也不能证明失去瞄准能力。');
      ref('受闪记录',b.source_tick);
    }else{
      lines.push(b?.reason==='no_current_player_blind'?'这一刻没有本人的受闪记录，致盲时长未知。':'受闪时长未知，录像没有保留完整记录。');
      const before=e.sight?.prior_flashes?.[0];
      if(before&&kind==='flash'){
        lines.push('此前最近一次记录始于 tick '+before.source_tick+'，'+(n(before.duration_s)?'时长 '+sec(before.duration_s):'时长未知')+'。');
        ref('此前受闪',before.source_tick);
      }
    }
    if(kind==='view'&&/队友|覆盖|阵亡|换位|换区|丢|失去|没再扫到/.test(text)){
      const before=e.sight?.history?.find(x=>x.id!==r.observer_id&&
        (/阵亡/.test(text)?x.last_alive:/换位|换区/.test(text)?x.before_sector_change:x.uncovered?.length));
      if(before){
        lines.push(`队友在 tick ${before.source_tick} 的视线采样${before.zones?.length?'扫过 '+gridList(r,before.zones):'无法确证覆盖区域'}。`);
        if(before.uncovered?.length)lines.push('本帧己方射线没再扫到 '+gridList(r,before.uncovered)+'。不能证明此前看见人或报过点。');
        ref('此前队友视线',before.source_tick);
      }else lines.push('过去 15 秒缺少匹配的视线变化记录，无法确定何时丢失覆盖。');
    }
    if(kind==='flash'&&/帮|香蕉道|突破|进点|队友|反清/.test(text)){
      const effect=signals?.find(v=>v.kind==='blast');
      if(effect){
        lines.push('最近的道具生效声线索在 tick '+effect.t+'。声音本身不能确认这是哪颗闪。');
        ref('道具声线索',effect.t);
      }else lines.push('没有能核对的道具生效声，无法确认爆点。');
      const crossing=e.sight?.transitions?.find(item=>item.id!==r.observer_id&&
        (!/香蕉道/.test(text)||(!cellName(r.map_id,item.from).includes('香蕉道')&&cellName(r.map_id,item.to).includes('香蕉道'))));
      if(crossing){
        lines.push('过去 15 秒内，队友于 tick '+crossing.source_tick+' 进入“'+cellName(r.map_id,crossing.to)+'”所在粗网格。不能确认精确过点时刻。');
        ref('队友换区',crossing.source_tick);
      }else lines.push('没有匹配的队友换区记录，无法确认进点时刻。');
    }
    if(kind==='flash')lines.push('不能确认对手受闪，也不能据此判定道具是否帮助队友突破。');
  }else if(kind==='sound'){
    const isEstimate=/哪里人多|哪边人多|哪里人少|哪边人少|区域人数|估计.{0,5}人|推测.{0,5}人|哪边.{0,4}密集|哪边.{0,3}信号|人数区间|信号强弱/.test(text);
    const asked=/脚步/.test(text)?'step':/枪声|枪响/.test(text)?'gun':/弹跳|落地|碰撞/.test(text)?'bounce':
      /爆点|爆炸|生效/.test(text)?'blast':/拉环|出手声/.test(text)?'throw':null;
    const list=signals?.filter(s=>(!asked||s.kind===asked)&&(!/弱音|微弱/.test(text)||s.faint)&&(!/隐声/.test(text)||['throw','bounce'].includes(s.kind)));
    if(isEstimate&&signals){
      const zones=inferredAreas(r,e.sounds);
      if(zones.length){
        lines.push('独立估计，按声音发生时的本人位置、八向方位和五档强弱估区。按衰减后的声源强弱排列，方向随当前朝向更新。');
        for(const g of zones.slice(0,3)){
          lines.push(`${bearingName(g.bearing)} · ${g.name}，估计 ${interval(g)} 人。最近线索 ${sec(g.age)}前。`);
          ref(g.name,g.t);
        }
      }else lines.push('没有足够的人员声源，无法估计区域人数。');
      lines.push('爆点和落地声不计人数。区间未经校准，未标出的方向也可能有人。');
    }else if(!list?.length){
      lines.push(list?'过去 15 秒没有符合条件的声音线索。不能由此判断附近无人。':'录像缺少声音通道。');
    }else{
      const a=list[0],level=n(a.strength)?(a.faint?'微弱，':'')+a.strength+'%':'未知';
      lines.push(`过去 15 秒有 ${list.length} 条匹配记录。最近一条是 ${sec(a.age)}前、事发时${directionName(a.dir)}的${cueNames[a.kind]}。`);
      lines.push(`传播强度 ${level}，时效余 ${pct(a.fresh)}。${a.range_u?'参考半径 '+a.range_u+' u。':''}距离模型不能证明本人听见。`);
      if(!direct(a))lines.push('这是道具声，不能说明投掷者或其他人在那里。');
      ref('最近声源',a.t);
    }
    if(asked==='throw')lines.push('拉环声用出手时刻代替，没有提前读取后续投掷。');
    if(asked==='bounce')lines.push('落地声根据轨迹转向估算，第三次采样后才能记录。');
    if(!list?.length&&['blast','bounce'].includes(asked))lines.push('即使记录到道具声音，也不能据此推断人数。');
  }else if(kind==='cover'){
    if(!e.cover?.rays)lines.push('缺少眼位、朝向或地图数据，无法测量掩体。');
    else{
      if(n(e.eye?.height_u))lines.push('本人眼高约 '+e.eye.height_u.toFixed(1)+' u。');
      lines.push('在当前眼高，前、右、后、左四个方向的首次碰撞距离依次为 '+e.cover.rays.map(x=>n(x.eye_u)?Math.round(x.eye_u)+' u':'192 u 内未碰到').join('、')+'。碰撞表面不一定能挡住子弹。');
      const dz=e.cover.delta_z_u;
      lines.push(n(dz)?'前方 64 u 处地面相对脚底高差 '+(dz>0?'+':'')+dz.toFixed(1)+' u。':'无法核实前方地面高差。');
    }
  }else if(kind==='throw'){
    const wanted=/闪/.test(text)?'flashbang':/烟/.test(text)?'smokegrenade':/火/.test(text)?'fire':/雷/.test(text)?'hegrenade':null;
    const list=r.throws?.filter(v=>!wanted||v.kind===wanted);
    if(!list)lines.push('此录像的投掷通道缺失。');
    else {
      lines.push(`过去 3 秒己方记录到 ${list.length} 次${wanted?grenade(wanted):''}投掷。`);
      if(list.length){
        const w=throwWindow(list.map(x=>[x.source_tick,r.player.side,x.kind,x.player_id]),r.player.side,r.requested_tick,r.tick_rate,e.recovery.pre_ticks,e.recovery.post_ticks);
        lines.push(`同一 tick 最多 ${w.concurrent} 次，同刻同类最多 ${w.same.total} 次。${w.active} 次仍在估计后摇窗口。`);
        const a=w.events[0];
        lines.push(`最近一次${grenade(a.kind)}出手于 tick ${a.t}，前摇回看 ${sec(e.recovery.pre_ticks/r.tick_rate)}，后摇估计 ${sec(e.recovery.post_ticks/r.tick_rate)}。不能证明能否开枪。`);
        ref('最近出手',a.t);ref('同刻峰值',w.peak_tick);ref('同类峰值',w.same.t);
      }
    }
  }else lines.push('现有证据无法回答这个问题。可以查视野、烟闪、声音、道具和掩体。');
  ref('原始采样',r.source_tick);
  return {lines,refs};
}
export async function compareRecord(record){
  const {match_id,round_number,requested_tick,observer_id,observation_mode}=record;
  try{
    const res=await fetch('/api/observation',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({match_id,round_number,requested_tick,observer_id,observation_mode}),signal:AbortSignal.timeout(7000)});
    if(!res.ok)return 'unavailable';
    const other=(await res.json()).record;
    return same(other,record)?'verified':'different';
  }catch{return 'unavailable';}
}
function same(a,b){
  if(a===b)return true;
  if(!a||!b||typeof a!=='object'||typeof b!=='object')return false;
  return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k]));
}
