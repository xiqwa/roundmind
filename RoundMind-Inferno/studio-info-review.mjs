// L3 only. Never imported by the observation panel or evidence reader.
// Estimates are frozen before the post-match count. We compare to the same
// historical frame used for the POV, not a nearby or interpolated future frame.
import {sampleAt} from './studio-core.mjs';
import {listenerCues,measuredFrame} from './studio-observation.mjs';
import {inferredAreas,cellAt,cellName,interval,bearingName} from './studio-info-model.mjs';

export function reviewAt({data,replay,focusId,tick}){
  const hz=data?.rate,channel=data?.training?.rounds?.[replay?.n]?.channels?.[focusId];
  if(!Array.isArray(channel?.cues)||!(hz>0))return {reason:'缺少声音通道或录像频率，无法对照人数。'};
  const self=measuredFrame(replay,tick,focusId)[0];
  if(!self)return {reason:'没有有效的历史采样。'};
  const signals=listenerCues(channel,tick,hz,replay,focusId);
  const predicted=inferredAreas({map_id:data.map,requested_tick:tick,tick_rate:hz,
      player:{position:[self.x,self.y,self.z],yaw_deg:self.yaw}},
    {signals,half_life_s:channel.half}).map(Object.freeze);
  const i=sampleAt(replay,tick);
  const actual=new Map();
  let complete=true;
  for(const row of replay.frames[i][1]){
    if(!['T','CT'].includes(row[1])||row[1]===self.side||row[2]===false||row[2]===0)continue;
    if(!(row[2]===true||row[2]===1)||![row[3],row[4]].every(Number.isFinite)){complete=false;continue;}
    const zone=cellAt(row[3],row[4]);
    actual.set(zone,(actual.get(zone)??0)+1);
  }
  const compared=predicted.map(g=>{
    const count=complete?(actual.get(g.sector)??0):null;
    actual.delete(g.sector);
    return {...g,count,miss:count===null?null:Math.max(g.low-count,0,count-g.high)};
  });
  const absent=[...actual.entries()].map(([sector,count])=>({sector,count,name:cellName(data.map,sector)}));
  return {tick,at:self.at,complete,compared,absent,signals:signals.length};
}

export function renderInfoReview(options){
  const m=reviewAt(options);
  const wrap=body=>'<details id="info-review" class="rm-info-review"><summary>核对当时的人数估计 <small>赛后对照</small></summary>'+body+'</details>';
  if(m.reason)return wrap('<p>'+m.reason+'</p>');
  const correct=m.compared.filter(v=>v.miss===0).length;
  const conclusion=m.complete&&m.compared.length?
    '预测的 '+m.compared.length+' 格中有 '+correct+' 格落在区间内。':'没有可完整核对的预测格。';
  const examined=m.compared.map(g=>`<button type="button" title="回到最后一条线索 · tick ${g.t}" data-t="${g.t}">
    <span>${g.name}<small>${bearingName(g.bearing)} · ${g.sector}</small></span>
    <b>${interval(g)}</b><b>${g.count??'—'}</b><em class="${g.miss?'miss':''}">${g.miss==null?'未知':g.miss?'差 '+g.miss:'区间内'}</em></button>`).join('');
  return wrap(`<p>查询 ${m.tick} · 同帧采样 ${m.at}</p>
    <p>${conclusion}另有 ${m.absent.length} 个记录到对手的格子没有人数估计。估格只用听者当时的位置、八向方位和五档强弱。</p>
    ${examined?'<div class="rm-compare"><span>声源区</span><span>估算</span><span>实录</span><span>误差</span></div>'+examined:''}
    ${m.absent.length?'<div class="rm-silent"><b>没有估计的区域</b><p>'+m.absent.map(r=>r.name+' '+r.sector+' · '+r.count+' 人').join('，')+'</p></div>':''}
    <p>${m.complete?'误差取实录人数到最近区间边界的距离。':'部分在场选手缺位姿，无法计算区间误差。'}只核对本帧记录，未估计不等于无人。点估算行回看声音时刻。</p>`);
}
