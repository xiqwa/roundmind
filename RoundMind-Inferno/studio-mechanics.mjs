import {sampleAt,states} from './studio-core.mjs';
import {flashDuration} from './studio-flash.mjs';
import {Vector3} from './vendor/three.module.min.js';
const num=Number.isFinite;
const rad=Math.PI/180;
const round=n=>num(n)?Math.round(n):null;
const nav={CTSpawn:'CT 出生点',TSpawn:'T 出生点',BombsiteA:'A 包点',BombsiteB:'B 包点',TopofMid:'中路上段',Middle:'中路',Apartments:'公寓',Underpass:'下水道',BackAlley:'后巷',PalaceInterior:'宫殿',PalaceAlley:'宫殿小巷',Connector:'连接',Jungle:'丛林',Stairs:'楼梯',Ladder:'梯子间',SnipersNest:'狙击窗',TRamp:'T 坡',Truck:'货车',Shop:'商店',Banana:'香蕉道',Library:'书房',Pit:'大坑',Ruins:'遗迹',LongDoors:'A 门',LongCorridor:'长道',Short:'小道',UpperTunnels:'上层通道',TunnelEntrance:'B 通道'};
const xyz=p=>p&&[p.x,p.y,p.z].every(num);
export const eye=p=>new Vector3(p.x,p.y,p.z+64-(num(p.duck)?p.duck*18:0));
export const delta=(a,b)=>Math.abs(((a-b)%360+540)%360-180);
export const place=(v,map)=>v==='Catwalk'?(map==='de_mirage'?'B 小道':map==='de_dust2'?'A 小':v):nav[v]||v||null;
export function coverAt(world,a,b){
  if(!world?.raycast||!xyz(a)||!xyz(b))return null;
  const start=eye(b),end=eye(a),toward=end.clone().sub(start);
  if(toward.length()<1)return null;
  const lateral=new Vector3(-toward.y,toward.x,0).normalize();
  let blocked=0;
  for(const z of [0,-26,-44])for(const side of [-11,0,11]){
    const target=end.clone().addScaledVector(lateral,side);target.z+=z;
    const ray=target.sub(start),range=ray.length();
    const hit=world.raycast(start,ray.normalize(),range);
    if(hit==null||Number.isNaN(hit))return null;
    if(hit<range-1)blocked++;
  }
  return blocked;
}
export function smokeOnLine(smokes,t,a,b,hz=64){
  if(!Array.isArray(smokes)||!xyz(a)||!xyz(b))return null;
  const point=eye(a),path=eye(b).sub(point);
  const d=path.lengthSq();
  let unknown=false;
  for(const [start,end,center] of smokes){
    if(start>t||t>=(end??start+22*hz))continue;
    if(!Array.isArray(center)||center.length!==3||!center.every(num)){unknown=true;continue;}
    const v=new Vector3(...center);v.z+=60;v.sub(point);
    const f=d?Math.max(0,Math.min(1,v.dot(path)/d)):0;
    if(v.addScaledVector(path,-f).length()<=144){if(num(end))return true;unknown=true;}
  }
  return unknown?null:false;
}
// Use a prior live pose for HP, orientation and cover. Never reconstruct
// pre-impact HP from a dead actor's row on the damage tick.
export function duelContext(ctx,d){
  const {replay,rd,mapId}=ctx;
  const i=sampleAt(replay,d.t-1),at=replay.frames[i]?.[0];
  const before=Number.isFinite(at)&&d.t-at<=8?states(replay,at,ctx.names||{}):[];
  const rows=d.pair.map(id=>before.find(p=>p.id===id&&p.alive));
  let world;
  try{world=ctx.getWorld?.();}catch{}
  const persons=d.pair.map((id,i)=>{
    const a=rows[i],b=rows[1-i];
    let flash=null,flame=null;
    flash=flashAt(rd,id,d.t,ctx.hz);
    if(xyz(a)&&rd.utilityEffects){
      const fires=rd.utilityEffects.filter(e=>e.type==='fire'&&e.tick<=d.t&&(!num(e.end_tick)||e.end_tick>d.t));
      const near=fires.filter(f=>Array.isArray(f.position)&&Math.hypot(a.x-f.position[0],a.y-f.position[1],a.z-f.position[2])<=150);
      flame=near.some(f=>num(f.end_tick))?true:near.length?null:false;
    }
    const angle=xyz(a)&&xyz(b)&&num(a.yaw)?round(delta(Math.atan2(b.y-a.y,b.x-a.x)/rad,a.yaw)):null;
    return {id,location:place(rd.places?.[d.t]?.[id],mapId),hp:a?.hp??null,weapon:a?.weapon??null,
      facing:angle,cover:coverAt(world,a,b),flash,flame,z:a?.z};
  });
  return {at:rows.some(Boolean)?at:null,persons,smoke:smokeOnLine(rd.smokes,d.t,...rows,ctx.hz),
    height:xyz(rows[0])&&xyz(rows[1])?round(rows[0].z-rows[1].z):null};
}
export function sightSequence(replay,id,from,until){
  const start=Math.max(0,sampleAt(replay,from)), out=[];
  for(let i=start;i<replay.frames.length;i++){
    const [t,rows]=replay.frames[i];
    if(t<from)continue;
    if(t>until)break;
    const p=rows.find(r=>r[0]===id);
    if(!p?.[2]||!num(p[6])||!num(p[7]))continue;
    const last=out.at(-1);
    if(!last||(t-last.tick>=16&&(delta(last.yaw,p[6])>=35||Math.abs(last.pitch-p[7])>=20))){
      out.push({tick:t,yaw:round(p[6]),pitch:round(p[7])});
      if(out.length===5)break;
    }
  }
  return out;
}
export function disadvantage(replay,id){
  let value=null;
  for(const [t,rows] of replay.frames){
    const own=rows.find(r=>r[0]===id&&r[2]);
    if(!own)continue;
    const ally=rows.filter(r=>r[2]&&r[1]===own[1]).length;
    const opp=rows.filter(r=>r[2]&&r[1]!==own[1]&&['CT','T'].includes(r[1])).length;
    if(ally>=2&&ally<opp){value={t,ally,opp};break;}
  }
  return value;
}
export function flashAt(rd,id,t,hz=64){
  if(!Array.isArray(rd?.flashes)||rd.flashCoverage===false||!num(hz)||hz<=0)return null;
  const prior=rd.flashes.filter(([p,s])=>p===id&&num(s)&&s<=t);
  // Keep the unrounded player_blind interval when present. None of these
  // outcomes assert an amount of white or impairment.
  if(prior.some(row=>flashDuration(row,hz)>(t-row[1])/hz))return true;
  return !rd.flashCoverage||prior.some(row=>flashDuration(row,hz)==null)?null:false;
}
export function sniperProfile(data,id){
  const refs=[],hz=data.rate||64;
  for(const r of data.rounds){
    const rd=data.training?.rounds[r.n];
    const awp=rd?.first.filter(e=>e.id===id&&e.w==='awp');
    if(!awp?.length)continue;
    const t=awp[0].t,last=awp.at(-1).t;
    const initial=states(r,r.start,data.names);
    const self=initial.find(x=>x.id===id&&x.alive);
    const fire=when=>states(r,when,data.names).find(x=>x.id===id&&x.alive&&when-x.at<=8&&xyz(x));
    const f=fire(t),end=last>t?fire(last):null;
    const rivals=initial.filter(x=>self&&x.side!==self.side&&x.alive&&xyz(x));
    let forward=null;
    if(f&&xyz(self)&&rivals.length){
      const x=rivals.reduce((v,p)=>v+p.x,0)/rivals.length-self.x;
      const y=rivals.reduce((v,p)=>v+p.y,0)/rivals.length-self.y;
      if(Math.hypot(x,y)>0)forward=((f.x-self.x)*x+(f.y-self.y)*y)/Math.hypot(x,y);
    }
    const support=f&&rd.throws?.filter(([at,s,,who])=>s===f.side&&who&&who!==id&&at<=t&&at>=t-4*hz).at(-1);
    refs.push({n:r.n,t,last,forward:round(forward),shift:f&&end?round(Math.hypot(end.x-f.x,end.y-f.y)):null,
      support:support?.[0]??null,known:!!(f&&rd.throws),side:f?.side,at:f?.at,endAt:end?.at,
      opening:rd.trades.find(x=>x.killer_id===id&&x.opening&&x.weapon==='awp')?.tick??null});
  }
  const mean=xs=>xs.length?round(xs.reduce((s,v)=>s+v,0)/xs.length):null;
  const values=k=>refs.map(r=>r[k]).filter(num);
  const count=refs.length,entries=values('opening').length,support=values('support').length;
  const forward=mean(values('forward')),shift=mean(values('shift')),shiftCount=values('shift').length;
  const known=refs.filter(a=>a.known).length;
  const style=count<3?'样本不足':shiftCount>=2&&shift>=420?'机动换位':
    num(forward)&&forward>=1000&&entries/count>=.33?'前压抢首杀':
    shiftCount>=2&&shift<=220&&entries===0?'定点架枪候选':'混合站位';
  return {count,entries,support,known,forward,forwardCount:values('forward').length,shift,shiftCount,refs,style,
    nearby:known>=3?(support/known>=.5?'常伴队友投掷':'较少伴随投掷'):'投掷样本不足'};
}
