// Post-match illustration. Only observed trajectory samples and impact entries are
// plotted. Particle sizes are glyph sizes in screen pixels, never effect radii.
// No player positions are synthesized from an effect or projectile coordinate.
const style={
  smokegrenade:['烟雾弹','起烟点','#70eedc'],hegrenade:['高爆雷','爆点','#ffbf69'],
  flashbang:['闪光弹','爆点','#e4ecff'],fire:['燃烧弹','起火点','#ff8654'],decoy:['诱饵弹','生效点','#dbadff']
};
const tau=2*Math.PI, finite=Number.isFinite;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const valid=p=>Array.isArray(p)&&p.length===3&&p.every(finite);
const kind=k=>k==='molotov'||k==='incgrenade'?'fire':Object.hasOwn(style,k)?k:null;
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
export function actorRadius(base,head,main){
  const size=main?11:7.5;
  return !head||!base?size:size*(1-.66*clamp((dist(base,head)-26)/34,0,1));
}
export function markerState(frame){
  const tick=frame.tick, hz=frame.tickRate||64,pick=frame.utilityPick;
  const tracks=[],effects=[],impact=[],shots=[];
  if(!finite(tick)||frame.observing||frame.observation_mode==='player_observation')return {tracks,effects,impact,shots};
  const active=new Map((frame.players||[]).map(p=>[p.id,p]));
  const all=[...(frame.effects||[])];
  if(pick&&!all.some(e=>e===pick||pick.id!=null&&pick.id===e.id))all.push(pick);
  const ends=new Map();
  for(const e of all){
    if(e.tick>tick||!finite(e.tick)||!kind(e.type))continue;
    if(e.projectile_id!=null)ends.set(e.projectile_id,e.tick);
    if(!valid(e.position))continue;
    const selected=!!pick&&(e===pick||pick.id!=null&&pick.id===e.id);
    const age=(tick-e.tick)/hz;
    const duration=['smokegrenade','fire'].includes(kind(e.type))&&finite(e.end_tick);
    if(duration?tick>=e.end_tick:age>(selected?3.0:1.6))continue;
    effects.push({type:kind(e.type),point:e.position,age,selected});
    if(!selected)continue;
    // Marker anchors are independent, current recorded player poses. Never
    // attach an icon to a blast when the POV or a participant is missing.
    const labels=new Map();
    for(const f of pick.flashes||[]){
      if(!finite(f.tick)||f.tick>tick||(finite(f.end_tick)&&f.end_tick<tick))continue;
      labels.set(f.victim_id,'受闪');
    }
    for(const d of pick.damage||[]){
      if(!finite(d.tick)||d.tick>tick||!finite(d.hp)||d.hp<=0)continue;
      labels.set(d.victim_id,(Number(labels.get(d.victim_id))||0)+d.hp);
    }
    for(const [id,label] of labels){
      const p=active.get(id);
      if(!p||!p.alive||!valid([p.x,p.y,p.z]))continue;
      impact.push({point:[p.x,p.y,p.z+65],name:String(p.name||p.id).slice(0,13),
        effect:typeof label==='number'?'−'+label+' HP':label,color:style[kind(e.type)][2]});
    }
  }
  const paths=[...(frame.tracks||[])];
  if(pick?.track&&!paths.some(tr=>tr.id===pick.track.id))paths.push(pick.track);
  for(const tr of paths){
    if(!kind(tr.kind)||!tr.points?.length)continue;
    const selected=!!pick?.track&&pick.track.id===tr.id;
    const start=tr.points[0][0],last=tr.points.at(-1)[0];
    const stop=selected&&tick>=pick.tick?pick.tick:ends.get(tr.id);
    const end=stop??last;
    if(tick<start||tick>end+(selected?3:.46)*hz)continue;
    const route=[];
    for(const p of tr.points){
      if(p[0]>tick||p[0]>end)break;
      if(!selected&&p[0]<tick-2*hz)continue;
      if(p.length===4&&p.every(finite))route.push(p.slice(1));
    }
    if(route.length)tracks.push({type:kind(tr.kind),route,flying:stop==null&&tick<=last,selected});
  }
  const launch=pick?.launch;
  const origin=launch&&finite(launch.tick)&&launch.tick<=tick&&valid(launch.position)&&
    tick-pick.tick<=3*hz?{point:launch.position,name:String(pick.actor||'').slice(0,13)}:null;
  for(const shot of frame.gunfire||[]){
    const age=(tick-shot[0])/hz,p=active.get(shot[1]);
    if(age<0||age>.12||!finite(age)||!p?.alive||!valid([p.x,p.y,p.z])||!finite(p.yaw))continue;
    const yaw=p.yaw*Math.PI/180;
    shots.push({point:[p.x+Math.cos(yaw)*33,p.y+Math.sin(yaw)*33,p.z+55-18*(p.duck||0)],age});
  }
  return {tracks,effects,impact,origin,shots};
}

export function drawUtility({cx,W,H,frame,project,P,stroke,circle,labels=[]}){
  const m=markerState(frame),toXY=p=>project(P(...p));
  const inside=(a,d=0)=>a&&a[0]>=-d&&a[0]<=W+d&&a[1]>=-d&&a[1]<=H+d;
  if(!m.tracks.length&&!m.effects.length&&!m.origin&&!m.shots.length&&!m.impact.length)return;
  cx.save();
  cx.lineJoin='round';cx.lineCap='round';cx.textBaseline='middle';
  const feet=(frame.players||[]).filter(p=>p.alive&&valid([p.x,p.y,p.z]))
    .map(p=>toXY([p.x,p.y,p.z+4])).filter(p=>inside(p));
  const halo=(x,y,r,c,alpha=.64)=>{
    const g=cx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,c);g.addColorStop(.36,c+'9c');g.addColorStop(1,c+'00');
    cx.globalAlpha=alpha;cx.fillStyle=g;cx.fillRect(x-r,y-r,2*r,2*r);cx.globalAlpha=1;
  };
  const tag=(pos,name,c,bold,below=false)=>{
    const [x,y]=pos;
    cx.font=(bold?'bold 12px ':'600 11px ')+'"Segoe UI","Microsoft YaHei UI",sans-serif';
    const th=bold?25:21,tw=Math.ceil(cx.measureText(name).width)+19;
    if(tw>W-10)return;
    const l=clamp(x+(x<W*.56?24:-24-tw),5,W-tw-5);
    const h=H>250?50:5;
    for(const step of [1,-1,2,-2,3,-3,4,-4,5,-5]){
      const t=clamp(y+(below?1:-1)*step*27-th*.5,h,H-th-6);
      if(Math.abs(step)<5&&feet.some(([u,v])=>u>l-17&&u<l+tw+17&&v>t-17&&v<t+th+17))continue;
      if(labels.some(b=>l<b.l+b.tw+4&&l+tw+4>b.l&&t<b.t+b.th+4&&t+th+4>b.t))continue;
      labels.push({l,t,tw,th});
      const to=[l>x?l:l+tw,t+th/2];
      stroke([pos,to],'#08141e',3,.75);stroke([pos,to],c,1.2,.92);
      cx.beginPath();cx.roundRect(l,t,tw,th,5);
      cx.fillStyle=bold?c:'#08151fee';cx.fill();
      cx.strokeStyle=bold?'#ffffff80':c+'b0';cx.lineWidth=.9;cx.stroke();
      cx.fillStyle=bold?'#08141d':c;cx.textAlign='left';cx.fillText(name,l+9,t+th/2+.4);
      break;
    }
  };
  function diamond(x,y,r,c){
    const poly=[[x,y-r],[x+r,y],[x,y+r],[x-r,y],[x,y-r]];
    stroke(poly,'#0a141f',1,1,true);stroke(poly,c,1.7,1);
  }
  function sparkle(x,y,r,c){
    const star=Array.from({length:16},(_,i)=>{
      const a=tau*i/16,k=r*(i%2?.18:i%4?.55:1);
      return [x+Math.cos(a)*k,y+Math.sin(a)*k];
    });
    stroke(star,c,1,.95,true);
  }
  for(const shot of m.shots){
    const a=toXY(shot.point);if(!inside(a)||frame.utilityPick)continue;
    halo(...a,15,'#ffaa58',.8);sparkle(...a,8*(1-shot.age*4),'#fff3b5');
  }
  for(const tr of m.tracks){
    const c=style[tr.type][2],big=tr.selected, pts=tr.route.map(toXY);
    const last=pts.at(-1);
    if(pts.length>1){
      // Skip gaps in projection rather than drawing a false connector.
      let path=[];
      const trace=()=>{
        if(path.length>1){
          stroke(path,'#0b1625',big?5:4,.72);
          cx.setLineDash(big?[10,4]:[5,4]);
          stroke(path,c,big?2.6:1.9,.97);cx.setLineDash([]);
        }
        path=[];
      };
      for(const p of pts){
        if(!p){trace();continue;}
        if(!path.length||dist(path.at(-1),p)>.5)path.push(p);
      }
      trace();
      if(big&&pts.length>5){
        for(let i=4;i<pts.length-1;i+=Math.max(9,Math.floor(pts.length/4))){
          const v=pts[i-3],p=pts[i];if(!v||!inside(p)||dist(p,v)<5)continue;
          const t=Math.atan2(v[1]-p[1],v[0]-p[0]);
          const end=a=>[p[0]+Math.cos(a)*7,p[1]+Math.sin(a)*7];
          stroke([end(t-.52),p,end(t+.52)],c,2.3,1);
        }
      }
    }
    if(tr.flying&&inside(last)){
      const [x,y]=last;halo(x,y,20,c);diamond(x,y,9,c);
      cx.save();cx.translate(x,y);cx.rotate(frame.tick*.085);cx.fillStyle=c;
      cx.fillRect(-2.5,-3,5,7);cx.fillRect(-1.6,-5,3.2,1.4);cx.restore();
      if(big||!frame.utilityPick)tag(last,style[tr.type][0]+' · 飞行',c,false);
    }
  }
  for(const e of m.effects.sort((a,b)=>Number(b.selected)-Number(a.selected))){
    const xy=toXY(e.point);if(!inside(xy,6))continue;
    const [x,y]=xy,[name,label,c]=style[e.type];
    const t=e.age,scale=e.selected?1:.76;
    const pulse=t%1.4/1.4;
    halo(x,y,scale*(e.type==='flashbang'?57:42),c,.66);
    cx.save();cx.translate(x,y);cx.scale(scale,scale);
    cx.globalAlpha=(1-pulse)*.78;circle(0,0,11+pulse*25,c,1.6);cx.globalAlpha=1;
    if(e.type==='fire'){
      // Symbolic animated tuft, not a spreading wildfire footprint.
      for(let i=-3;i<=3;i++){
        const u=i*4,v=4-Math.abs(i);
        const h=7+v*4+Math.sin(t*11+i*4)*4;
        cx.beginPath();cx.moveTo(u-5,1);
        cx.quadraticCurveTo(u-7,-h*.6,u+Math.sin(t*6+i)*3,-h);
        cx.quadraticCurveTo(u+7,-7,u+4,2);
        cx.fillStyle=i%2?'#ff773c':'#ffc255';cx.fill();
      }
    }else if(e.type==='smokegrenade'){
      for(let i=0;i<3;i++){
        cx.beginPath();
        const d=3.5*Math.sin(i+t*2);
        cx.moveTo(-14,-14-4*i);cx.bezierCurveTo(-6,-19-4*i+d,6,-10-4*i-d,14,-16-4*i);
        cx.strokeStyle=c;cx.lineWidth=2;cx.stroke();
      }
    }else if(e.type==='flashbang')sparkle(0,0,26+Math.max(0,1-2*t)*15,c);
    else for(let i=0;i<10;i++){
      const a=i*tau/10, r=17+Math.cos(i*7)*5+Math.min(1,t*2)*7;
      stroke([[Math.cos(a)*11,Math.sin(a)*11],[Math.cos(a)*r,Math.sin(a)*r]],c,1.6,1);
    }
    diamond(0,0,9,c);circle(0,0,3,c,1,true);cx.restore();
    if(e.selected||!frame.utilityPick||t<1)tag(xy,name+' · '+label,c,e.selected);
  }
  if(m.origin){
    const p=toXY(m.origin.point);
    if(inside(p)){
      const [x,y]=p;
      cx.fillStyle='#0e1928';cx.strokeStyle='#eef5ff';cx.lineWidth=1.5;
      cx.fillRect(x-5,y-5,10,10);cx.strokeRect(x-5,y-5,10,10);
      tag(p,'出手 · '+m.origin.name,'#edfbff',false,true);
    }
  }
  for(const item of m.impact){
    const p=toXY(item.point);
    if(!inside(p))continue;
    circle(...p,4,item.color,1,true);tag(p,item.name+' · '+item.effect,item.color,false,true);
  }
  cx.restore();
}
