// Timing and visibility contract shared by the replay, timeline and event index.
export function sampleAt(replay,tick) {
  let a=0,b=replay.frames.length;
  while(a<b) {
    const m=(a+b)>>>1;
    if(replay.frames[m][0]<=tick)a=m+1;else b=m;
  }
  return a-1;
}
export function states(replay,tick,names,interpolate=false) {
  const i=sampleAt(replay,tick);
  if(i<0)return [];
  const [at,rows]=replay.frames[i],next=interpolate?replay.frames[i+1]:null;
  const blend=next && next[0]-at<=8 && next[0]>at?(tick-at)/(next[0]-at):0;
  return rows.map(row=>{
    let [id,side,alive,x,y,z,yaw,pitch,hp,weapon,duck]=row;
    if(blend && alive){
      const b=next[1].find(p=>p[0]===id && p[2] && p[1]===side);
      if(b && [x,y,z,yaw,pitch,...b.slice(3,8)].every(Number.isFinite) && Math.hypot(x-b[3],y-b[4],z-b[5])<100){
        x+=(b[3]-x)*blend;y+=(b[4]-y)*blend;z+=(b[5]-z)*blend;
        yaw+=((b[6]-yaw+540)%360-180)*blend;pitch+=(b[7]-pitch)*blend;
      }
    }
    return {id,name:names[id]||id,side,alive,x,y,z,yaw,pitch,hp,weapon,duck,at};
  });
}
export function trails(replay,tick,seconds=3) {
  const out={},last={};
  for(let i=sampleAt(replay,tick);i>=0;i--){
    const [at,rows]=replay.frames[i];
    if(tick-at>64*seconds)break;
    for(const [id,,alive,x,y,z] of rows){
      if(!alive || ![x,y,z].every(Number.isFinite) || (last[id]!=null && last[id]-at>8))continue;
      if(out[id] && Math.hypot(...out[id][0].map((v,i)=>v-[x,y,z][i]))>100)continue;
      (out[id]??=[]).unshift([x,y,z]);last[id]=at;
    }
  }
  return out;
}
