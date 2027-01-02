// Byte-packed, anonymous full-tick camera. Never exported as observation data.
// Flag changes are discrete; only camera presentation may blend adjacent samples.
const cache=new WeakMap(),stride=26;
const flagNames=['inspect','scoped','reload','defuse','walk','airborne','held'];
function viewTrack(round,id){
  if(round?.camera?.v!==1)return null;
  let tracks=cache.get(round);
  if(!tracks)cache.set(round,tracks=new Map());
  if(tracks.has(id))return tracks.get(id);
  const raw=round.camera.actors?.[id];if(!raw)return null;
  let bytes;
  try{bytes=Uint8Array.from(atob(raw),ch=>ch.charCodeAt(0));}catch{return null;}
  if(!bytes.length||bytes.length%stride)return null;
  const v=new DataView(bytes.buffer);
  const index=new Int32Array(Math.min(round.end-round.start+1,65536)).fill(-1);
  for(let off=0;off<v.byteLength;off+=stride)index[v.getUint16(off,true)]=off;
  const t={v,index};tracks.set(id,t);return t;
}
export function viewAt(round,id,tick,blend=false){
  const track=viewTrack(round,id);
  if(!track)return null;
  const t=Math.floor(tick),dt=t-round.start,{index,v}=track;
  const o=index[dt];if(!(o>=0))return null;
  const at=(k)=>v.getUint8(o+k);
  const opt=k=>at(k)===255?null:at(k);
  const flags=at(23),known=at(24),action={};
  for(let i=0;i<7;i++)action[flagNames[i]]=(known&(1<<i))?!!(flags&(1<<i)):null;
  const cam={at:t,x:v.getInt32(o+2,true)/32,y:v.getInt32(o+6,true)/32,z:v.getInt32(o+10,true)/32,
    yaw:v.getInt16(o+14,true)/128,pitch:v.getInt16(o+16,true)/128,duck:at(18)/255,hp:opt(19),
    weapon:round.camera.guns[at(20)]??null,clip:opt(21),fov:opt(22),action,pin:opt(25)};
  const next=index[dt+1];
  if(blend&&tick>t&&next>=0){
    const f=tick-t;
    const dx=v.getInt32(next+2,true)/32-cam.x,dy=v.getInt32(next+6,true)/32-cam.y,dz=v.getInt32(next+10,true)/32-cam.z;
    if(Math.hypot(dx,dy,dz)<32){
      cam.x+=dx*f;cam.y+=dy*f;cam.z+=dz*f;
      cam.yaw+=((v.getInt16(next+14,true)/128-cam.yaw+540)%360-180)*f;
      cam.pitch+=(v.getInt16(next+16,true)/128-cam.pitch)*f;
      cam.duck+=(v.getUint8(next+18)/255-cam.duck)*f;
    }
  }
  return cam;
}
export function cameraPlayers(round,players,clock,blend){
  if(!round?.camera)return players;
  return players.map(p=>{
    const exact=viewAt(round,p.id,clock,blend);
    if(!exact)return p;
    return {...p,...exact,alive:true,sampleAt:p.at,highRate:true};
  });
}
export function scopeFov(player){
  if(!player?.action?.scoped||!Number.isFinite(player.fov)||player.fov<4||player.fov>=90)return null;
  return 360/Math.PI*Math.atan(.75*Math.tan(player.fov*Math.PI/360));
}
