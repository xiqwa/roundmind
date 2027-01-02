// Deterministic display-only envelopes. These functions do not feed observations,
// hit testing or the movement report. Distances are in replay units and ages in s.
import {viewAt} from './studio-camera.mjs';
const tau=2*Math.PI,finite=Number.isFinite;
const saturate=x=>Math.max(0,Math.min(x,1));
export const ramp=(x,a,b)=>{const k=saturate((x-a)/(b-a));return k*k*(3-2*k);};
export const envelope=(x,a,b,c,d)=>ramp(x,a,b)*(1-ramp(x,c,d));
export const viewTime=f=>finite(f.visualTick)&&f.visualTick>=f.tick&&f.visualTick<f.tick+1?f.visualTick:f.tick||0;

// Integrate travelled distance once, only up to the last measured pose. Reading
// the cache after a seek never uses a phase from a later sample. No global
// trajectory may be accessed in player-observation mode.
const gaitByFrames=new WeakMap();
function gaitLength(speed,duck){
  return (51+43*saturate(speed/228))*(1-.29*duck);
}
function pathAt(frames,index,hz){
  let table=gaitByFrames.get(frames);
  if(!table||table.hz!==hz){table={hz,rows:[]};gaitByFrames.set(frames,table);}
  for(let i=table.rows.length;i<=index;i++){
    const [t,players]=frames[i],set=new Map();
    for(const [id,side,alive,x,y,z,,,,,duck] of players){
      if(!alive||![x,y,z].every(finite))continue;
      const last=table.rows[i-1]?.get(id);
      let cycles=0;
      if(last&&last.side===side){
        const dt=(t-last.t)/hz,d=Math.hypot(x-last.x,y-last.y);
        if(dt>0&&dt<=.25&&Math.hypot(d,z-last.z)<Math.max(16,480*dt)){
          cycles=last.cycles;
          if(d/dt>6)cycles+=d/gaitLength(d/dt,saturate(duck||0));
        }
      }
      set.set(id,{x,y,z,side,t,cycles});
    }
    table.rows.push(set);
  }
  return table.rows[index];
}
export function cyclePhase(p,f,index,speed,duck){
  const hz=f.tickRate||64;
  const id=String(p.id),seed=((id.codePointAt(id.length-1)||0)%11)*.54;
  if(!f.observing&&!f.previousPlayers&&f.observation_mode!=='player_observation'&&index>=0){
    const last=pathAt(f.replay.frames,index,hz)?.get(p.id);
    if(last&&last.side===p.side){
      const d=Math.hypot(p.x-last.x,p.y-last.y);
      return seed+tau*(last.cycles+(d>0&&d<80&&speed>6?d/gaitLength(speed,duck):0));
    }
  }
  return seed+tau*viewTime(f)/hz*2.08;
}

// Keep a near-linear backwards stroke during ground contact. A sine would
// skate at heel strike. The airborne leg eases ahead then sets the heel down.
export function footAt(s,side){
  const phase=s.phase/tau+(side>0?.5:0);
  const t=phase-Math.floor(phase);
  const length=gaitLength(s.speed,s.duck);
  const contact=.54-.175*s.run;
  const airborne=saturate((t-contact)/(1-contact));
  const u=t<contact?1-2*t/contact:2*ramp(airborne,0,1)-1;
  const step=length*contact*.5*ramp(s.speed,6,39)*(1-.82*s.air);
  const arc=Math.sin(airborne*Math.PI);
  const lift=arc*arc*(4.5+s.run*4.1)*ramp(s.speed,6,62)*(1-.45*s.duck)*(1-s.air);
  const swing=u*step;
  const sideStep=Math.abs(s.uy);
  const adv=side*2.2+s.ux*swing+sideStep*arc*side*1.8;
  const out=side*(5.6+2*s.duck)+s.uy*swing*(1-.08*sideStep);
  return {adv,out,lift,roll:(.12*Math.max(u,0)-.30*Math.max(-u,0))*arc*s.run};
}

// Flags are sampled independently for each actor. Restrict interpolation of
// the animation duration to the explicitly enabled retrospective renderer.
export function actionClock(p,f){
  const enabled=!f.observing&&f.observation_mode!=='player_observation';
  const flags=enabled&&p.highRate&&p.action?p.action:enabled&&p.id===f.focusId&&f.actionState?f.actionState:{};
  const rows=enabled&&!f.previousPlayers&&f.poseStates?.[p.id];
  const tick=f.tick||0,hz=f.tickRate||64,view=viewTime(f);
  let i=-1;
  if(rows?.length){
    let a=0,b=rows.length;
    while(a<b){const m=(a+b)>>>1;if(rows[m][0]<=tick)a=m+1;else b=m;}
    i=a-1;
    if(i>=0&&tick-rows[i][0]>8)i=-1;
  }
  const active=(j,bit)=>!!(j>=0&&rows[j]&&rows[j][2]&rows[j][1]&bit);
  const state={...flags};
  if(i>=0)for(const [bit,name] of ['inspect','scoped','reload','defuse','walk','airborne','held'].entries()){
    if(!(name in state)&&rows[i][2]&(1<<bit))state[name]=active(i,1<<bit);
  }
  function progress(bit,length){
    if(enabled&&p.highRate&&f.cinematicMotion&&!f.previousPlayers&&f.replay?.camera){
      const key=bit===1?'inspect':'reload';
      let first=tick,last=tick+1;
      while(tick-first<5*hz&&viewAt(f.replay,p.id,first-1)?.action?.[key])first--;
      while(last-tick<5*hz&&viewAt(f.replay,p.id,last)?.action?.[key])last++;
      return saturate((view-first)/Math.max(1,last-first));
    }
    if(!active(i,bit))return .36;
    let k=i;
    while(k>0&&rows[k][0]-rows[k-1][0]<=8&&active(k-1,bit))--k;
    const start=rows[k][0];
    if(f.cinematicMotion){
      let end=i+1;
      while(end<rows.length&&rows[end][0]-rows[end-1][0]<=8&&active(end,bit))end++;
      if(end<rows.length&&rows[end][0]-rows[end-1][0]<=8)length=(rows[end][0]-start)/hz;
    }
    return saturate((view-start)/Math.max(1,length*hz));
  }
  return {flags:state,inspectPhase:state.inspect?progress(1,2.8):0,reloadPhase:state.reload?progress(4,2.2):0};
}

export function impulse(p,f,preview){
  const tick=f.tick||0,view=viewTime(f),hz=f.tickRate||64;
  let shot=null,launch=null,due=null;
  const recent=[];
  if(!preview){
    for(const e of f.gunfire||[]){
      if(e[0]>tick||tick-e[0]>hz||e[1]!==p.id||!finite(e[0]))continue;
      if(!shot||e[0]>shot[0])shot=e;
      recent.push(e);
    }
    const anticipate=f.cinematicMotion&&!f.observing&&f.observation_mode!=='player_observation'&&!f.previousPlayers&&
      !(p.highRate&&p.pin===0)&&
      /grenade|molotov|decoy|flash|incendiary|smoke/i.test(p.weapon||'');
    for(const e of f.throws||[]){
      if(!finite(e[0]))continue;
      if(e[0]<=tick){
        if(e[3]===p.id&&(!launch||e[0]>launch[0]))launch=e;
      }else if(anticipate&&e[0]-view<=.45*hz&&e[3]===p.id&&(!due||e[0]<due[0]))due=e;
    }
  }
  const sinceShot=shot?(view-shot[0])/hz:Infinity,sinceThrow=launch?(view-launch[0])/hz:Infinity;
  const shotAge=sinceShot<=.50&&sinceShot<=sinceThrow?sinceShot:Infinity;
  const throwAge=sinceThrow<.56&&sinceThrow<sinceShot?sinceThrow:Infinity;
  const shotName=finite(shotAge)?shot[2]||p.weapon:null;
  let burst=0;
  if(shotName){
    let t=shot[0];
    for(const e of recent.sort((a,b)=>b[0]-a[0])){
      if((t-e[0])/hz>.168||e[2]!==shotName||burst===6)break;
      burst++;t=e[0];
    }
  }
  const shotPower=/awp|mag7|nova|xm10|sawed/i.test(shotName)?1.47:/deagle|ssg|revolver/i.test(shotName)?1.32:
    /glock|cz75|tec9|usp|hkp|mp[579]|bizon|mac10|p90|ump/i.test(shotName)?.72:/silencer|p250|fiveseven/i.test(shotName)?.86:1;
  const duration=.135+.046*shotPower;
  const recoil=1-ramp(shotAge,.018,duration);
  const recover=envelope(shotAge,.078,.157,.161,.259);
  const throwing=1-ramp(throwAge,0,.43);
  const until=due?(view-due[0])/hz:-Infinity;
  const held=!preview&&f.cinematicMotion&&!f.observing&&f.observation_mode!=='player_observation'&&!f.previousPlayers&&
    p.highRate&&p.pin===1;
  let windup=envelope(until,-.45,-.115,-.115,0);
  let swing=finite(throwAge)?1:ramp(until,-.115,0);
  if(held){
    let start=tick;
    if(f.replay?.camera)while(tick-start<.45*hz&&viewAt(f.replay,p.id,start-1)?.pin===1)start--;
    const duration=due?Math.min((due[0]-start)/hz,.45):.45;
    const swingTime=Math.min(.115,duration*.49);
    const ready=ramp((view-start)/hz,0,duration-swingTime);
    swing=ramp(until,-swingTime,0);
    windup=ready*(.72+.28*ramp(until,-duration,-swingTime))*(1-swing);
  }
  const throwName=finite(throwAge)?launch[2]:due?.[2]??null;
  return {recoil,throwing,shotAge,shotName,shotPower,burst,recover,throwAge,throwName,windup,swing,
    shotTick:recoil?shot[0]:null,throwTick:throwing?launch[0]:null};
}
