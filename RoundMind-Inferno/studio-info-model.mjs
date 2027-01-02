// Pure view helpers for a limited observation. No raw replay or player list.
// The approximate names describe entire 650u cells. Based on the repository
// overview images and map_data.json (asset pack 2000939), not a player's nav ID.
// Floors cannot be distinguished from a 2D acoustic sector.
const labels={
  de_mirage:{
    '-4,1':'B 车附近','-4,0':'B 包点','-4,-1':'超市入口','-3,1':'B 公寓','-3,0':'B 小道西段','-3,-1':'超市附近',
    '-3,-2':'超市南侧','-3,-3':'CT 区西侧','-3,-4':'CT 出生区','-2,-4':'警亭附近','-2,-3':'丛林 / A 侧',
    '-2,-2':'跳台 / 窗口','-2,-1':'中路 / B 小','-2,0':'B 小 / 下水道','-2,1':'公寓入口',
    '-1,-4':'A 包点南侧','-1,-3':'A 包点 / 楼梯','-1,-2':'连接 / 中路','-1,-1':'中路东段','-1,0':'后巷','-1,1':'后巷北侧',
    '0,-4':'宫殿','0,-3':'A 坡 / 宫殿','0,-2':'中路上段','0,-1':'中路上段','0,0':'中路入口','0,1':'T 区北侧',
    '1,-4':'宫殿东侧','1,-3':'宫殿小巷','1,-2':'T 区南侧','1,-1':'T 出生区','1,0':'T 出生区','1,1':'T 区北侧',
    '2,-1':'T 区东侧','2,0':'T 区东侧'
  },
  de_inferno:{
    '-3,0':'T 出生区','-3,1':'T 出生区','-2,0':'T 出口','-2,1':'T 区坡道','-1,0':'侧道入口','-1,1':'匪口附近',
    '0,-1':'侧道西侧','0,0':'侧道 / 匪口','0,1':'中路下段','0,2':'香蕉道下段','0,3':'香蕉道上段',
    '0,4':'B 包点','0,5':'B 包点北侧','1,5':'遗迹','1,4':'B 点入口','1,3':'香蕉道口','1,1':'中路',
    '1,0':'公寓入口','1,-1':'侧道 / 公寓','2,-1':'公寓南侧','2,0':'公寓','2,1':'中路上段','2,2':'拱门',
    '2,4':'B 回防路','3,-1':'大坑 / 阳台','3,0':'A 包点','3,1':'A 点入口','3,2':'书房 / 拱门','3,3':'CT 出生区',
    '3,4':'CT 区北侧','4,0':'大坑附近','4,1':'A 点东侧','4,2':'书房附近','4,3':'CT 区东侧'
  },
  de_dust2:{
    '-3,4':'B 包点','-3,3':'B 入口','-3,2':'B 洞出口','-3,1':'B 洞','-3,0':'B 洞外','-3,-1':'B 洞外',
    '-2,4':'B 窗附近','-2,3':'B 门附近','-2,2':'下层通道','-2,1':'B 洞楼梯','-2,-1':'T 出生区','-2,-2':'T 出生区',
    '-1,3':'中门外','-1,2':'中门附近','-1,1':'中路','-1,0':'中路上段','-1,-1':'T 出生区','-1,-2':'T 出生区',
    '0,3':'CT 区 / A 小','0,2':'A 小道','0,1':'A 小入口','0,0':'A 门入口','0,-1':'T 出口',
    '1,4':'A 包点','1,3':'A 斜坡','1,2':'A 大道','1,1':'A 门外','1,0':'A 门','2,3':'A 大北侧','2,2':'A 大道','2,1':'A 大拐角'
  },
  de_nuke:{
    '-5,-2':'T 出生区','-4,-2':'T 出生区','-3,-2':'T 出口','-2,-2':'大厅西侧','-2,-3':'外场西侧',
    '-1,-1':'大厅北侧','-1,-2':'大厅 / 铁门','-1,-3':'外场西侧','0,-1':'内场北侧','0,-2':'内场上下层',
    '0,-3':'外场中段','0,0':'斜坡区','0,1':'斜坡区','1,-1':'内场东侧','1,-2':'内场东侧','1,-3':'外场东段',
    '2,-1':'CT 出口','2,-2':'外场东侧','2,-3':'车库附近','3,-1':'CT 出生区','4,-1':'CT 出生区'
  }
};
export const directions=['正前','右前','右侧','右后','正后','左后','左侧','左前'];
export const cueNames={gun:'枪声',step:'脚步',throw:'出手声代理',blast:'道具生效声',bounce:'疑似落地 / 弹跳'};
export const throwNames={smokegrenade:'烟雾弹',fire:'燃烧弹',flashbang:'闪光弹',hegrenade:'手雷',decoy:'诱饵弹'};
export const range={gunshot:2400,detonate:2000,step:1100,pin_pull:650,bounce:900};
export const direct=s=>['gun','step','throw'].includes(s.kind)&&!['detonate','bounce'].includes(s.model);
export const directionName=i=>directions[i]??'方位未知';
export const cellAt=(x,y)=>'S('+Math.floor(x/650)+','+Math.floor(y/650)+')';
// Same levels as studio_training._signals. Older files also go through this
// filter. Do not invert the detailed attenuation curve to recover distance.
const bands=[[83,94,.13],[55,68,.375],[37,45,.61],[25,30,.835],[0,22,1.05]];
export const loudnessBand=x=>Number.isFinite(x)&&x>0?bands.find(([lower])=>x>=lower)[1]:x===0?0:null;
export function estimateSoundCell(cue,listener){
  const band=bands.find(([,level])=>cue.strength===level);
  if(!band||!(cue.range_u>0)||!Number.isInteger(cue.dir)||cue.dir<0||cue.dir>7||
     !listener||![listener.x,listener.y,listener.yaw].every(Number.isFinite))return null;
  // The cue's octant is relative to the listener AT THE EVENT, not the
  // current heading. Each band projects its representative radius only.
  const angle=(listener.yaw-45*cue.dir)*Math.PI/180,distance=cue.range_u*band[2];
  return cellAt(listener.x+distance*Math.cos(angle),listener.y+distance*Math.sin(angle));
}
const coords=s=>/^S\((-?\d{1,3}),(-?\d{1,3})\)$/.exec(s);
export function cellName(map,sector){
  const m=coords(sector);
  if(!m)return '区域未知';
  const key=m[1]+','+m[2];
  return labels[map]?.[key]||'区 '+m[1]+' / '+m[2];
}
export function bearing(sector,position,yaw){
  const c=coords(sector);
  if(!c||!position||!Number.isFinite(yaw)||!position.slice(0,2).every(Number.isFinite))return null;
  if(cellAt(...position)===sector)return -1;
  const dx=(Number(c[1])+.5)*650-position[0],dy=(Number(c[2])+.5)*650-position[1];
  return Math.floor(((yaw-Math.atan2(dy,dx)*180/Math.PI+22.5)%360+360)%360/45);
}
export const bearingName=i=>i===-1?'同区':directionName(i);

// L2 only. Visible areas are not sightings. The UI never sends a geometric
// area as a sighting. A bounce or a detonation can be far from its thrower.
// Max pooling over a 0.55 s burst limits repeated shots by a single source.
export function coarseSignals(signals,sights,tick,hz=64,half=9){
  if(!Number.isFinite(tick)||!(hz>0))return [];
  const groups=new Map(),halfLife=half>0?half:9;
  const admit=(s,source,intensity)=>{
    if(!coords(s.sector)||!Number.isFinite(s.t)||s.t>tick||s.t<tick-15*hz||!(intensity>0))return;
    if(!groups.has(s.sector))groups.set(s.sector,[]);
    const age=(tick-s.t)/hz;
    const fresh=2**(-age/halfLife);
    groups.get(s.sector).push({source,t:s.t,age,fresh,value:fresh*intensity,faint:s.faint});
  };
  for(const s of signals)if(direct(s)&&Number.isFinite(s.strength))admit(s,s.kind,Math.min(100,s.strength)/100*(s.kind==='gun'?1:.75));
  for(const s of sights)admit(s,s.self?'本人通线':'队友通线',1);
  const rows=[];
  for(const [sector,entries] of groups){
    entries.sort((a,b)=>b.t-a.t);
    const {t,age,fresh}=entries[0],sources=new Set(),peaks=new Map();
    let weight=0;
    for(const item of entries){
      const prev=peaks.get(item.source);
      if(!prev||prev.t-item.t>.55*hz){
        peaks.set(item.source,{...item});weight+=item.value;
      }else if(item.value>prev.value){weight+=item.value-prev.value;prev.value=item.value;}
      sources.add(item.source);
    }
    // An older cue cannot exclude an empty cell. The upper end estimates
    // plausible activity, not a statistical confidence interval.
    const low=age<=.75&&fresh>=.45&&entries[0].faint===false?1:0;
    const high=Math.min(5,Math.max(1,Math.ceil(weight*1.15)));
    rows.push({sector,t,age,fresh,weight,low,high,sources:[...sources],samples:entries.length});
  }
  return rows.sort((a,b)=>b.weight-a.weight||b.t-a.t||a.sector.localeCompare(b.sector));
}

export function inferredAreas(record,sounds){
  if(!sounds?.signals)return [];
  return coarseSignals(sounds.signals,[],record.requested_tick,record.tick_rate,sounds.half_life_s)
    .map(g=>({...g,name:cellName(record.map_id,g.sector),
      bearing:bearing(g.sector,record.player?.position,record.player?.yaw_deg)}));
}
export const interval=g=>g.low===g.high?('约 '+g.high):g.low+'–'+g.high;
export const score=x=>Math.round(100*(1-Math.exp(-x)));
