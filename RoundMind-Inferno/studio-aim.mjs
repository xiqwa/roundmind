// Post-match only. This module never supplies player-observation features.
import {sampleAt,states} from './studio-core.mjs';
import {coverAt,smokeOnLine,flashAt,delta,eye,sightSequence,place} from './studio-mechanics.mjs';
const ok=Number.isFinite,deg=180/Math.PI;
const valid=p=>p?.alive&&[p.x,p.y,p.z].every(ok);
const planar=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
const yaw=(a,b)=>Math.atan2(b.y-a.y,b.x-a.x)*deg;
const before=(ctx,t)=>{
  const i=sampleAt(ctx.replay,t-1);
  return i>=0&&t-ctx.replay.frames[i][0]<=8?states(ctx.replay,t-1,ctx.names||{}):[];
};
const at=(rows,id)=>rows.find(p=>p.id===id&&valid(p));
const alive=(rows,side)=>rows.filter(p=>p.alive&&p.side===side);
const others=side=>side==='CT'?'T':'CT';
const teamCounts=(rows,side)=>rows.length?[alive(rows,side).length,alive(rows,others(side)).length]:null;
function worldFor(ctx){try{return ctx.getWorld?.();}catch{return null;}}
export function line(ctx,rows,a,b,t){
  const self=at(rows,a),enemy=at(rows,b);
  if(!self||!enemy)return null;
  const world=worldFor(ctx),blocked=coverAt(world,enemy,self);
  const smoke=smokeOnLine(ctx.rd.smokes,t,self,enemy,ctx.hz);
  const flash=flashAt(ctx.rd,a,t,ctx.hz);
  const bearing=ok(self.yaw)?delta(yaw(self,enemy),self.yaw):null;
  const known=[blocked,smoke,flash,bearing].every(v=>v!=null);
  // A blind record only dates an effect. It does not say how much the
  // target was obscured. Never count it as full blackout or clear sight.
  const clear=blocked===9||smoke||bearing>60?false:known&&!flash?true:null;
  return {t:self.at,distance:Math.round(planar(self,enemy)),height:Math.round(self.z-enemy.z),blocked,
    cover:coverAt(world,self,enemy),smoke,flash,clear,bearing:ok(bearing)?Math.round(bearing):null};
}
// The following three views contain post-match comparisons. They never feed
// the listener model. Only movement and per-shot measurements are shooter-only.
export function motionEvidence(s,hz=64){
  const rows=(s.motion||[]).filter(a=>a?.length===3&&a.every(ok)&&Number.isInteger(a[0])&&a[0]<=s.t&&a[0]>=s.t-16)
    .map(([t,x,y])=>({t,x,y,v:Math.hypot(x,y)})).sort((a,b)=>a.t-b.t);
  const end=rows.at(-1);
  if(!end||end.t!==s.t||!ok(s.v)||!ok(s.limit)||Math.abs(end.v-s.v)>.02)
    return {kind:'missing',label:'缺可核对的速度轨迹',rows:[]};
  const continuous=rows.length===17&&rows.every((a,i)=>s.t-a.t===16-i);
  const peak=rows.reduce((a,b)=>a.v>=b.v?a:b);
  const floor=rows.filter(p=>p.t>=peak.t).reduce((a,b)=>a.v<=b.v?a:b);
  const lastHigh=rows.findLastIndex(p=>p.v>s.limit);
  const crossing=lastHigh>=0&&lastHigh+1<rows.length&&rows[lastHigh+1].t===rows[lastHigh].t+1?
    rows[lastHigh+1]:null;
  let kind,label;
  if(!continuous){kind='partial';label='轨迹有缺口';}
  else if(!s.low){kind='moving';label='开火速度仍高于参考值';}
  else if(!crossing){kind='steady';label='观察窗内持续低速';}
  else if(end.v-floor.v>=20&&peak.x*end.x+peak.y*end.y<0){
    kind='reverse';label='降速后反向提速';
  }else if(end.v-floor.v>=20){kind='rise';label='降速后再次提速';}
  else{kind='brake';label='由高速降入参考范围';}
  return {rows,peak,floor,end,continuous,crossing:continuous?crossing:null,kind,label,
    ms:continuous&&crossing?Math.round((s.t-crossing.t)*1000/hz):null};
}
export function fireSequence(rd,s,gap=16){
  if(!Array.isArray(rd.gunEvents))return null;
  const stream=rd.gunEvents.filter(([id,t,w])=>s.id===id&&s.w===w&&t>=s.t)
    .sort((a,b)=>a[1]-b[1]);
  if(stream[0]?.[1]!==s.t||stream[1]?.[1]===s.t)return null;
  const rows=[];
  for(const [,t,,v,hits] of stream){
    if(rows.length&&t-rows.at(-1).t>=gap)break;
    rows.push({t,v,hits:hits||[]});
  }
  return rows;
}
function offsetTo(a,b){
  const o=eye(a),v=eye(b).sub(o),pitch=a.pitch/deg,yaw=a.yaw/deg;
  if(!v.length())return null;
  return Math.round(o.set(Math.cos(yaw)*Math.cos(pitch),Math.sin(yaw)*Math.cos(pitch),-Math.sin(pitch))
      .angleTo(v)*deg*100)/100;
}
const leadCache=new WeakMap();
export function exchangeLead(ctx,d){
  const world=worldFor(ctx),hz=ctx.hz||64;
  const cache=leadCache.get(d);
  if(cache&&cache.world===world&&cache.rd===ctx.rd&&cache.hz===hz&&cache.lead===d.lead)return cache.result;
  const result=d.pair.map(id=>({id,points:[]}));
  for(const [t,...positions] of d.lead||[]){
    if(!ok(t)||t>=d.t||d.t-t>hz/2||positions.length!==2||positions.some(p=>p?.length!==6||!p.every(ok)))continue;
    const pair=positions.map(([x,y,z,yaw,pitch,duck])=>({x,y,z,yaw,pitch,duck}));
    const smoke=smokeOnLine(ctx.rd.smokes,t,...pair,hz);
    for(const [i,a] of pair.entries()){
      const b=pair[1-i],angle=offsetTo(a,b),blocked=coverAt(world,b,a);
      const flash=flashAt(ctx.rd,d.pair[i],t,hz);
      // Direction is a distance from the recorded gaze to a point in 3D,
      // not a rendered visibility/frustum test or an aim success measure.
      const reason=blocked===9?'墙挡':smoke===true?'连线穿烟':flash===true?'受闪程度未知':
          [angle,blocked,smoke,flash].some(v=>v==null)?'证据不全':'有射线通过';
      result[i].points.push({t,angle,blocked,smoke,flash,reason});
    }
  }
  for(const a of result){
    a.points.sort((a,b)=>a.t-b.t);
    a.first=a.points[0];a.last=a.points.at(-1);
    a.clear=a.points.filter(p=>p.reason==='有射线通过').length;
    a.nearest=a.points.filter(p=>ok(p.angle)).reduce((m,p)=>!m||p.angle<=m.angle?p:m,null);
    a.tied=a.points.length===hz/2&&a.points.every((p,i)=>d.t-p.t===hz/2-i);
  }
  leadCache.set(d,{world,rd:ctx.rd,hz,lead:d.lead,result});
  return result;
}
// Time from a teammate death to an observed firing lane is kept separate
// from the remaining time to a trade. No interpolation through cover.
export function tradeLane(ctx,e){
  const a=e.avenged_by;
  if(!a||a.tick<=e.tick)return null;
  const first=sampleAt(ctx.replay,e.tick),last=sampleAt(ctx.replay,a.tick-1);
  if(first<0||last<first)return null;
  const begin=ctx.replay.frames[first][0]===e.tick?first:first+1;
  let seen=0,uncertain=0,blocked=0,through=null,prev=e.tick;
  for(let i=begin;i<=last;i++){
    const t=ctx.replay.frames[i][0];
    if(t-prev>8)uncertain++;
    prev=t;
    const rows=states(ctx.replay,t,ctx.names||{});
    const p=line(ctx,rows,a.player_id,e.killer_id,t);
    seen++;
    if(p?.clear==null)uncertain++;
    else if(p.clear){through=p;break;}
    else blocked++;
  }
  if(!through&&a.tick-prev>8)uncertain++;
  return {seen,uncertain,blocked,through,
    elapsed:through?(through.t-e.tick)/ctx.hz:null,
    remaining:through?(a.tick-through.t)/ctx.hz:null};
}
// A single avenger kill can correspond to several deaths in the same window.
// Assign the response once, to the nearest earlier death, stable on equal ticks.
export function canonicalTrades(rd){
  const unique=new Map();
  for(const e of rd.trades){
    const a=e.avenged_by;
    if(!a||a.tick<=e.tick)continue;
    const key=a.kill_id??[a.tick,a.player_id,e.killer_id].join('/');
    if(!unique.has(key)||unique.get(key).tick<e.tick)unique.set(key,e);
  }
  return [...unique.values()];
}
export function response(ctx,e){
  const a=e.avenged_by,rd=ctx.rd;
  const first=before(ctx,e.tick);
  const later=a?before(ctx,a.tick):[];
  const attacker=a?.player_id??ctx.me.id;
  const start=line(ctx,first,attacker,e.killer_id,e.tick);
  const finish=a?line(ctx,later,attacker,e.killer_id,a.tick):null;
  const moved=at(first,attacker)&&at(later,attacker)?Math.round(planar(at(first,attacker),at(later,attacker))):null;
  const dmg=e.damage_to_killer.find(d=>d.player_id===attacker);
  const unique=canonicalTrades(rd).includes(e);
  const status=!a?e.damage_to_killer.length?'有伤害，未补回':'未见反击伤害':
    e.tick===a.tick?'同刻击杀，先后未知':!unique?'同一反杀，合并计算':
    !ok(a.distance_at_death)?'初始距离未知':a.distance_at_death>950?'远距离补回':
    a.tick-e.tick>ctx.hz*3.5?'延迟补回':start?.clear===true?'已架住枪线，快速补回':
    start?.clear===false&&finish?.clear===true?'转入枪线，快速补回':'近距快速补回';
  const counts=teamCounts(first,e.victim_side);
  const after=a?teamCounts(states(ctx.replay,a.tick,ctx.names||{}),e.victim_side):null;
  const losses=a?rd.trades.filter(d=>d.tick>e.tick&&d.tick<a.tick&&d.killer_id===e.killer_id):[];
  return {status,start,finish,dmg,counts,after,moved,losses,unique,lane:tradeLane(ctx,e)};
}
export function entry(ctx,e){
  const rd=ctx.rd,id=e.player_id,t=e.tick;
  const kill=rd.trades.find(k=>k.kill_id===e.kill_id);
  if(!kill)return {status:'未找到首轮记录'};
  const enemy=e.role==='killer'?kill.victim_id:kill.killer_id;
  const rows=before(ctx,t),self=at(rows,id),rival=at(rows,enemy);
  if(!self||!rival)return {status:'交火前位置未知'};
  const mates=rows.filter(p=>p.side===self.side&&p.id!==id&&valid(p));
  const sorted=mates.sort((a,b)=>planar(a,self)-planar(b,self));
  const nearby=sorted[0],dead=e.role==='victim';
  const ally=nearby?line(ctx,rows,nearby.id,enemy,t):null;
  const start=at(before(ctx,t-2*ctx.hz+1),id);
  const advance=start?Math.round(planar(start,rival)-planar(self,rival)):null;
  const stop=Math.min(t+4*ctx.hz,ctx.replay.end);
  const axis=planar(self,rival);
  let follow=null;
  // A teammate must cross the actor's lateral line in a 300u lane
  // and gain at least 160u along the opening contact axis.
  if(axis>1){
    const dx=(rival.x-self.x)/axis,dy=(rival.y-self.y)/axis;
    const projection=p=>(p.x-self.x)*dx+(p.y-self.y)*dy;
    for(let i=sampleAt(ctx.replay,t)+1;i<ctx.replay.frames.length;i++){
      const [tick,rows2]=ctx.replay.frames[i];if(tick>stop)break;
      for(const p of sorted){
        if(projection(p)>0||planar(p,self)>1100)continue;
        const r=rows2.find(r=>r[0]===p.id&&r[2]&&r.slice(3,6).every(ok));
        if(!r||Math.abs(r[5]-self.z)>96)continue;
        const end={x:r[3],y:r[4]},gain=projection(end)-projection(p);
        const lateral=Math.abs((end.x-self.x)*dy-(end.y-self.y)*dx);
        if(gain>=160&&projection(end)>0&&lateral<=300){
          follow={id:p.id,t:tick,gain:Math.round(gain),lateral:Math.round(lateral)};break;
        }
      }
      if(follow)break;
    }
  }
  const support=rd.utilityEffects?.filter(a=>a.side===self.side&&a.actor_id&&a.actor_id!==id&&a.tick<=t&&a.tick>=t-4*ctx.hz)
      .filter(a=>a.position?.length===3&&a.position.every(ok)&&Math.min(...[self,rival].map(b=>Math.hypot(a.position[0]-b.x,a.position[1]-b.y,a.position[2]-b.z)))<=450).at(-1);
  const locator=rd.places?.[t]?.[id];
  const trade=dead&&kill.avenged_by?.tick>t?kill.avenged_by:null;
  const isolated=ok(e.ally_dist)&&e.ally_dist>1100&&!support&&!trade;
  const status=follow?'队友跟进越线':trade?'队友补回，未见越线':isolated&&dead?'首死时接应较远':
       ally?.clear?'队友具备射界':support?'道具邻近，未见越线':'暂无换空间证据';
  return {status,at:self.at,from:start?.at,advance,follow,trade,stop,support,ally,mate:nearby?.id,mateDistance:nearby?Math.round(planar(nearby,self)):null,
    enemy,position:place(locator,ctx.mapId),self:line(ctx,rows,id,enemy,t),dead};
}
export function crossfire(ctx,c){
  const victim=ctx.rd.trades.find(e=>e.kill_id===c.kill_id)?.victim_id;
  const rows=before(ctx,c.tick);
  const paths=[c.player_id,c.teammate_id].map(id=>({id,path:line(ctx,rows,id,victim,c.tick)}));
  const hits=ctx.rd.impacts?.filter(d=>d.actor_id===c.teammate_id&&d.victim_id===victim&&d.gun&&d.tick<=c.tick&&d.tick>=c.tick-ctx.hz);
  const status=paths.some(a=>a.path?.clear===false)?'至少一路受限':
    paths.every(a=>a.path?.clear===true)?'双线覆盖候选':'射界证据不全';
  return {status,paths,victim,hits};
}
export function clearing(ctx,from,until){
  const id=ctx.me.id,world=worldFor(ctx);
  const marks=sightSequence(ctx.replay,id,from,until);
  const d=ctx.rd.duels.find(d=>d.t>=from&&d.pair.includes(id)&&d.t<=until);
  const target=d?.pair.find(x=>x!==id);
  if(d)for(const ticks of [Math.round(ctx.hz/2),1]){
    const t=ctx.replay.frames[sampleAt(ctx.replay,d.t-ticks)]?.[0];
    if(ok(t)&&t>=from&&d.t-ticks-t<8&&!marks.some(m=>m.tick===t))marks.push({tick:t});
  }
  const list=[];
  for(const m of marks.sort((a,b)=>a.tick-b.tick)){
    const rows=states(ctx.replay,m.tick,ctx.names||{}),p=at(rows,id),r=at(rows,target);
    if(!p||!ok(p.yaw)||!ok(p.pitch))continue;
    const yaw=p.yaw/deg,pitch=p.pitch/deg,o=eye(p);
    const dir=o.clone().set(Math.cos(yaw)*Math.cos(pitch),Math.sin(yaw)*Math.cos(pitch),-Math.sin(pitch));
    const wall=world?.raycast?.(o,dir,1600);
    const dst=ok(wall)?Math.min(wall,1600):wall===Infinity?1600:null;
    const end=ok(dst)?o.clone().addScaledVector(dir,dst):null;
    const offset=r&&m.tick<d.t?Math.round(dir.angleTo(eye(r).sub(o))*deg*10)/10:null;
    list.push({tick:m.tick,yaw:Math.round(p.yaw),pitch:Math.round(p.pitch),offset,wall:ok(dst)?Math.round(dst):null,
      sector:end?[Math.floor(end.x/650),Math.floor(end.y/650)]:null});
  }
  return {list,d,target};
}
export function progression(ctx){
  const id=ctx.me.id;
  let prev=null,period=1;
  return (ctx.match?.rounds||[ctx.replay]).flatMap(r=>{
    const rd=ctx.data.rounds[r.n],row=r.frames[0]?.[1]?.find(p=>p[0]===id);
    if(!rd||!row)return [];
    const side=row[1];if(prev&&side!==prev)period++;prev=side;
    const shots=rd.first.filter(s=>s.id===id),sampled=shots.filter(s=>s.low!=null);
    const kills=rd.trades.filter(e=>e.killer_id===id);
    const deaths=r.kills.filter(k=>k[2]===id),gear=rd.economy?.[side]?.[0];
    const start=shots[0]?.t??kills[0]?.tick??deaths[0]?.[0]??r.start;
    return [{n:r.n,t:start,side,period,gear,kills:kills.length,deaths:deaths.length,
      hp:rd.damage[id],below:sampled.filter(s=>s.low).length,total:sampled.length}];
  });
}
function roleAxes(ctx,scope){
  const id=ctx.me.id;
  const samples=(ctx.match?.rounds||[ctx.replay]).flatMap(r=>{
    const rd=ctx.data.rounds[r.n],side=r.frames[0]?.[1]?.find(p=>p[0]===id)?.[1];
    if(!rd||!side||scope&&scope!=='all'&&side!==scope)return [];
    const event=rd.entries.find(a=>a.player_id===id),shot=rd.first.filter(s=>s.id===id);
    const trades=canonicalTrades(rd).filter(e=>e.avenged_by.player_id===id);
    const x=rd.cross.filter(c=>c.player_id===id||c.teammate_id===id);
    const tools=rd.utilityActions?.filter(e=>e.player_id===id&&e.kind!=='enemy_flash');
    const solo=rd.clutch.filter(c=>c.player_id===id);
    const reply=rd.trades.filter(e=>e.victim_side===side&&e.victim_id!==id&&e.frame_available&&e.in_range_teammates.some(m=>m.player_id===id));
    const opt={...ctx,rd,replay:r};
    const space=event?entry(opt,event):null;
    const pairs=x.map(e=>[e,crossfire(opt,e)]);
    return [{n:r.n,side,shot,event,space,reply,trades,pairs,tools,solo}];
  });
  return samples;
}
export function roles(ctx,scope='all'){
  const samples=roleAxes(ctx,scope);
  const axes=['首枪','跟进','补回','双线','道具','残局'].map(name=>({name,refs:[]}));
  let awp=0,open=0;
  for(const r of samples){
    const add=(k,t,yes,why)=>axes[k].refs.push({n:r.n,t,yes,why});
    for(const s of r.shot)add(0,s.t,s.low,'水平速度 '+(ok(s.v)?s.v+' u/s':'未知'));
    if(r.shot.some(s=>s.w==='awp'))awp++;
    if(r.event){
      open++;
      add(1,r.space.follow?.t??r.event.tick,!r.space.at?null:!!r.space.follow,r.space.status);
    }
    // One opportunity per team death in radius; duplicated avenges cannot
    // generate a second positive. Only an observed response ≤3.5s qualifies.
    for(const e of r.reply){
      const a=e.avenged_by;
      const quick=r.trades.includes(e)&&a.tick-e.tick<=ctx.hz*3.5;
      add(2,r.trades.includes(e)?a.tick:e.tick,a?.tick===e.tick?null:quick,quick?'近距快速补回':r.trades.includes(e)?'延迟补回':'近距阵亡记录');
    }
    for(const [c,x] of r.pairs)add(3,c.tick,x.paths.every(a=>a.path?.clear===true)?true:x.paths.some(a=>a.path?.clear===false)?false:null,x.status);
    if(r.tools)add(4,r.tools[0]?.tick??ctx.data.rounds[r.n].live,r.tools.length>0,r.tools.length+' 条作用记录');
    if(r.solo.length)add(5,r.solo[0].start_tick,r.shot.some(s=>s.t>=r.solo[0].start_tick&&s.hits.length),'1 对 '+r.solo[0].opponents);
  }
  const n=samples.length;
  const role=n<3?'样本不足':awp>=3&&awp/n>=.3?'狙击':open>=2&&open/n>=.3?'首轮交火':
    axes[4].refs.filter(x=>x.yes).length>=n*.5?'道具支援':'多面';
  // Allocate reading emphasis, not a player ranking. An unavailable axis is
  // never imputed, and weights do not change the observed percentages.
  const weights=({'狙击':[32,12,14,18,10,14],'首轮交火':[20,30,18,15,10,7],
    '道具支援':[16,10,20,16,28,10]})[role]||[20,16,18,16,16,14];
  axes.forEach((a,i)=>{
    a.weight=weights[i];a.total=a.refs.filter(x=>x.yes!=null).length;a.yes=a.refs.filter(x=>x.yes).length;
    a.ratio=a.total?a.yes/a.total:null;
    a.contribution=a.total?Math.round(a.ratio*a.weight*10)/10:null;
  });
  return {axes,role,n,awp,open};
}
