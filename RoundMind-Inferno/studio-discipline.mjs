// Post-match M1 only. No inferred target, ground truth or hit result is
// supplied to a player's observation stream. A speed test cannot infer keys.
import {viewAt,scopeFov} from './studio-camera.mjs';
import {sampleAt} from './studio-core.mjs';
import {motionEvidence,fireSequence} from './studio-aim.mjs';
import {coverAt,eye,flashAt,smokeOnLine} from './studio-mechanics.mjs';

// Same names and limits as collector/m1_micro.py. Weapon_fire has a rounded
// speed for display, and a comparison (low) made before rounding.
const families=new Map();
for(const [family,names] of Object.entries({
  rifle:'ak47 m4a1 m4a1_silencer famas galilar aug sg556',
  sniper:'awp ssg08 g3sg1 scar20',
  pistol:'glock usp_silencer hkp2000 p250 fiveseven tec9 cz75a deagle elite revolver',
  smg:'mp9 mac10 mp7 mp5sd ump45 p90 bizon mp5'
}))for(const name of names.split(' '))families.set(name,family);
const limits={rifle:75,sniper:55};
const num=Number.isFinite,rad=Math.PI/180;

function movement(s,pose,hz,start){
  const family=families.get(s.w)??'other',limit=limits[family]??95;
  const v=num(s.v)&&s.v>=0?s.v:null;
  const low=v==null?null:v===limit&&s.limit===limit&&typeof s.low==='boolean'?s.low:v<=limit;
  const air=pose?.action.airborne??null,duck=pose?.duck??null,scopedAtFire=pose?.action.scoped??null;
  const out={v,limit,family,low,air,duck,scopedAtFire,stop:null,steady:false,ms:null,crossing:null};
  const skip=(kind,reason)=>({...out,kind,reason});
  if(air)return skip('air','空中开火');
  if(duck>0)return skip('duck','蹲姿或蹲起中开火');
  if(air==null||duck==null)return skip('missing','缺开火姿态');
  const m=motionEvidence({...s,v,low,limit},hz);
  if(!m.continuous||s.t-16<start)return skip('missing','前 16 tick 或开火速度缺样');
  // The shot itself must not create its own opportunity. Count the final
  // downward crossing, even when an earlier attempt crossed back up.
  const last=m.rows.findLastIndex(p=>p.t<s.t&&p.v>limit);
  if(last<0)return low?{...skip('steady','全窗低速，未见急停过程'),steady:true}
                       :skip('accelerating','仅开火时超阈，未见此前高速');
  if(!low)return {...out,kind:'moving',stop:false,reason:'开火时速度仍超阈'};
  const crossing=m.rows[last+1].t;
  const reason=m.kind==='reverse'?'反向提速，开火仍在阈内':
    m.kind==='rise'?'再次提速，开火仍在阈内':'由高速降入阈内';
  return {...out,kind:'success',stop:true,reason,crossing,ms:Math.round((s.t-crossing)*1000/hz)};
}

function sight(round,rd,rows,id,side,t,hz,world){
  const self=viewAt(round,id,t);
  const flash=flashAt(rd,id,t,hz);
  // AWP and SSG08 can exit zoom in the same tick as weapon_fire. Only the
  // previous tick describes the view that was available before the shot.
  const unknown={sightTick:t,scoped:self?.action.scoped??null,target:null,angle:null,distance:null,blocked:null,smoke:null,flash,
    clear:null,sightReason:'缺开火前一刻的双方视角'};
  if(!self||self.hp===0||!['CT','T'].includes(side))return unknown;
  const origin=eye(self),pitch=self.pitch*rad,yaw=self.yaw*rad;
  const gaze=origin.clone().set(Math.cos(yaw)*Math.cos(pitch),Math.sin(yaw)*Math.cos(pitch),-Math.sin(pitch));
  // A local cone for possible contacts. This is neither hitbox detection nor
  // proof of visibility. A scoped view can only narrow the acceptance cone.
  const fov=scopeFov(self);
  const cone=Math.min(15,fov==null?15:fov/2);
  const viewKnown=self.action.scoped===false||fov!=null;
  const candidates=[];
  for(const [other,team,alive] of rows){
    if(other===id||!alive||team!==(side==='CT'?'T':'CT'))continue;
    const rival=viewAt(round,other,t);
    if(!rival||rival.hp===0)continue;
    const ray=eye(rival).sub(origin),distance=ray.length();
    if(distance<1)continue;
    candidates.push({target:other,rival,distance,angle:gaze.angleTo(ray)/rad});
  }
  // Sort before rounding and before consulting any result of the gunfire.
  candidates.sort((a,b)=>a.angle-b.angle||a.distance-b.distance);
  let nearest;
  for(const {target,rival,distance,angle} of candidates){
    if(angle>cone&&nearest)break;
    const x={...unknown,target,distance:Math.round(distance),angle:Math.round(angle*100)/100};
    if(angle>cone)return {...x,clear:false,sightReason:'偏出交火角度范围'};
    try{x.blocked=coverAt(world,rival,self);}catch{x.blocked=null;}
    x.smoke=smokeOnLine(rd.smokes,t,self,rival,hz);
    if(x.blocked===9||x.smoke===true){
      x.clear=false;x.sightReason=x.blocked===9?'九条射线均被挡':'连线穿烟';
    }else if(flash===true)x.sightReason='受闪窗口内，程度未知';
    else if(!viewKnown||[flash,x.blocked,x.smoke].includes(null))x.sightReason='视野、遮挡或道具证据不全';
    else return {...x,clear:true,sightReason:'射线通过，无穿烟或受闪记录'};
    nearest??=x;
  }
  return nearest??unknown;
}

function audit(match,id,world){
  const out=[],data=match.training,hz=match.rate||data?.hz||64;
  for(const r of match.rounds??[]){
    const rd=data?.rounds?.[r.n];
    for(const s of rd?.first??[]){
      if(s.id!==id||!Number.isInteger(s.t)||s.t<r.start||s.t>r.end)continue;
      const prev=s.t-1,i=r.frames?.length?sampleAt(r,prev):-1;
      const frame=r.frames?.[i];
      const rows=frame&&prev-frame[0]<=8?frame[1]:[];
      const side=rows.find(p=>p[0]===id)?.[1]??r.frames?.[0]?.[1]?.find(p=>p[0]===id)?.[1]??null;
      const motion=movement(s,viewAt(r,id,s.t),hz,Math.max(r.start,rd.live??r.start));
      const lane=sight(r,rd,rows,id,side,prev,hz,world);
      const hits=s.hits??[],seq=fireSequence(rd,s,data.gap);
      const shots=seq??[{t:s.t,v:motion.v,hits}];
      out.push({n:r.n,id,side,t:s.t,w:s.w,...motion,...lane,hits,shots,sequenceKnown:seq!=null});
    }
  }
  return out;
}

// Match data is immutable. Changing the mesh (including loading it after the
// first render) must invalidate the no-geometry result. Side changes reuse rays.
const cache=new WeakMap();
export function shotAudit({match,id,side='all',world}={}){
  if(!match?.training?.rounds||!id)return [];
  let players=cache.get(match);
  if(!players)cache.set(match,players=new Map());
  let entry=players.get(id);
  world=world??null;
  if(!entry||entry.world!==world){
    const all=audit(match,id,world);
    players.set(id,entry={world,all,T:all.filter(s=>s.side==='T'),CT:all.filter(s=>s.side==='CT')});
  }
  return side==='all'||side==='T'||side==='CT'?entry[side]:[];
}
