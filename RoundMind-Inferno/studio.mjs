import {tellRound,storyUI,duelPair,frameScene,momentAt} from './studio-story.mjs';
import {collectUtility,utilityUI,utilityView,utilityPair} from './studio-utility.mjs';
import {renderInfoReview} from './studio-info-review.mjs';
import {buildSummary} from './studio-summary.mjs';
import {measuredFrame,pastSmoke,queryObservation,queryFlashEffect} from './studio-observation.mjs';
import {describe,compareRecord} from './studio-evidence.mjs';
import {matchPanel,eventBar,downloadReport} from './studio-dashboard.mjs';
import {mountSandbox} from './sandbox.mjs';
import {renderTraining,resetTraining} from './training.mjs';
import {states,trails} from './studio-core.mjs';
import {poseUI,flagsAt,eventList} from './studio-cut.mjs';
import {parseRig} from './studio-actors.mjs';
import {senseUI} from './studio-sense.mjs';
import {cameraPlayers} from './studio-camera.mjs';
import {openReal} from './studio-real.mjs';

const $=id=>document.getElementById(id), all=sel=>[...document.querySelectorAll(sel)];
const esc=s=>String(s??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pad=x=>String(x).padStart(2,'0');
const stamp=n=>pad(Math.floor(n/3840))+':'+pad(Math.floor(n/64)%60);
const weapon=w=>esc(w?.replaceAll('_',' ').toUpperCase()||'—');
const mapName={de_mirage:'MIRAGE',de_inferno:'INFERNO',de_dust2:'DUST II',de_nuke:'NUKE'};
const elPanel=$('panel'), train=$('training'), source=$('source');
let data,local,replay,viewer,tick,focusId,tab='match',mode='orbit',playing=false,paths=true;
let summary,stopAt=null,busy=false,clock0=0,origin=0,raf=0,toastID,clipAnchor=null;
let filter='opening',matchPage='events',filterPlayer='',activeSource='sample';
let story,roundRow,inventory=[],kind='',picked=null,mirror=null,pair=null,pairRequest=0;
let reel=null,autoNext=null,closeup=false;
let bones=true,rig=null,rigName='',classic=false,poseView='angle',preview=null,spin=0,serialRig=0,reviewKey='';
let tape=null,reelMode=false,visualTick=0;
const hiddenPOV=()=>tab==='info'||tab==='sense';
const scopeKey=()=>[data.match_id,replay.n,tick,focusId].join('/');
const observeAt=()=>queryObservation({datasetId:data.match_id,mapId:data.map,round:replay.n,replay,tick,focusId,hz:data.rate,data:data.training,playing,getWorld:()=>viewer?.getWorld()});
const selected=()=>inventory.find(x=>x.id===picked);
function clearReel(){
  clearTimeout(autoNext);autoNext=null;reel=null;
}
function mirrorOff(){
  pairRequest++;pair=null;
  document.body.classList.remove('dual');
  $('mirror').hidden=true;$('pairKeys').hidden=true;$('pairKeys').replaceChildren();
  $('dual').setAttribute('aria-pressed','false');
  mirror?.destroy();mirror=null;$('mirror').replaceChildren();viewer?.resize();
}
function resetFocus(){
  stopPreview();
  closeup=false;$('closeup').setAttribute('aria-pressed','false');
}
const active=(obj,yes)=>obj.setAttribute('aria-pressed',!!yes);
function toast(message) {
  $('toast').hidden=false;$('toast').textContent=message;
  clearTimeout(toastID);toastID=setTimeout(()=>$('toast').hidden=true,3500);
}
function mark(selector,key,val){for(const b of all(selector))active(b,b.dataset[key]===val);}
function camera(value){
  if(!viewer)return;
  if(pair||mirror){mirrorOff();}
  pairRequest++;resetFocus();
  if(hiddenPOV())value='pov';
  mode=value;viewer.setCamera(value);mark('#cams button','mode',mode);
}
function finish(keep=false){
  if(!keep)clearReel();
  cancelAnimationFrame(raf);playing=false;stopAt=null;
  $('play').innerHTML='<svg viewBox="0 0 24 24"><path d="M6 3L21 12 6 21Z"/></svg>';
  $('play').setAttribute('aria-label','播放');
}
let panelTime=0;
function play(to=null){
  stopPreview();reviewKey='';
  if(!viewer || busy )return;
  if(to!==null&&to<=tick)return;
  if(playing){finish();clipAnchor=null;draw();return;}
  if(to==null)clipAnchor=null;
  if(tick>=replay.end)tick=replay.start;
  stopAt=to??replay.end;playing=true;origin=tick;clock0=performance.now();
  $('play').innerHTML='<svg viewBox="0 0 24 24"><path d="M5 4H10V20H5ZM14 4H19V20H14Z"/></svg>';
  $('play').setAttribute('aria-label','暂停');
  function step(now){
    if(!playing)return;
    visualTick=Math.min(stopAt,origin+Math.max(0,(now-clock0)*data.rate*.001*Number($('speed').value)));
    tick=Math.floor(visualTick);
    if(tick>=stopAt){
      finish(true);
      if(reel){if(reel.index+1<reel.items.length)autoNext=setTimeout(()=>playScene(reel?.index+1),720);else clearReel();}
    }
    draw();
    if(playing)raf=requestAnimationFrame(step);
  }
  raf=requestAnimationFrame(step);
}
function seek(n,r){
  if(busy||!viewer)return;
  stopPreview();reviewKey='';
  finish();
  if(r && r!==replay.n)setRound(r);
  clipAnchor=null;
  tick=Math.max(replay.start,Math.min(replay.end,Math.round(n)));draw();
}
function select(id){
  if(busy || !viewer || !data.names[id])return;
  if(pair)camera('orbit');
  stopPreview();reviewKey='';
  clearReel();
  clipAnchor=null;
  focusId=id;$('player').value=id;
  viewer.setCamera(mode);draw();
}
function setRound(n){
  finish();mirrorOff();resetFocus();picked=null;kind='';
  replay=data.rounds.find(r=>r.n===+n)||data.rounds[0];
  $('round').value=replay.n;tick=replay.start;
  roundRow=summary.rounds.find(r=>r.n===replay.n);
  story=tellRound(data,replay,roundRow);
  inventory=collectUtility(data,replay);
  if(tab==='utility')picked=inventory[0]?.id??null;
  const starters=states(replay,tick,data.names);
  if(!starters.some(p=>p.id===focusId&&p.alive))focusId=starters.find(p=>p.alive)?.id||starters[0]?.id;
  viewer?.reset();camera('orbit');clipAnchor=null;
  $('player').replaceChildren(...Object.entries(data.names).map(([id,name])=>new Option(name,id)));
  $('player').value=focusId;
  $('time').min=replay.start;$('time').max=replay.end;
  paintEvents();
  $('rl').textContent='R '+pad(replay.n);
  elPanel.scrollTop=train.scrollTop=0;
}
function paintEvents(){
  if(hiddenPOV()){$('events').replaceChildren();return;}
  const event=(t,title,cls='')=>`<button data-t="${t}" class="${cls}" style="left:${100*(t-replay.start)/Math.max(1,replay.end-replay.start)}%" title="${stamp(t-replay.start)} · ${esc(title)}" aria-label="${esc(title)}"></button>`;
  $('events').innerHTML=replay.kills.map(([t,a,b])=>event(t,`${data.names[a]||'环境'} → ${data.names[b]||'未知'}`)).join('')+
    (replay.plant?event(replay.plant,'安装完成','bomb'):'')+
    inventory.filter(x=>x.tick>=replay.start&&x.tick<=replay.end).map(x=>event(x.tick,x.label+' · '+x.where,'util')).join('');
}
function showTab(next){
  if(busy||!viewer)return;
  $('toast').hidden=true;
  const previous=tab;
  stopPreview();reviewKey='';
  clearReel();
  if(pair&&next!==previous)camera('orbit');
  if(next==='utility'&&previous!==next){kind='';picked=inventory.find(e=>e.tick>=tick)?.id??inventory.at(-1)?.id??null;}
  if(previous==='utility'&&next!==previous){picked=null;camera('orbit');}
  tab=next;elPanel.scrollTop=train.scrollTop=0;
  paintEvents();
  if(previous==='info'||previous==='sense'){resetTraining(train);train.replaceChildren();$('reply').replaceChildren();$('references').replaceChildren();if(!hiddenPOV())camera('orbit');}
  if(previous==='pose'&&next!=='pose'){camera('orbit');viewer.reset();}
  if(hiddenPOV()){
    finish();clipAnchor=null;camera('pov');elPanel.replaceChildren();$('feed').replaceChildren();
    if(next==='sense'){resetTraining(train);train.replaceChildren();}
  }
  if(next==='pose'){finish();clipAnchor=null;camera('orbit');closeup=true;active($('closeup'),true);}
  if(next==='utility'&&selected())return showUtility(picked);
  draw();
}
function draw(){
  if(!viewer||!data||!replay)return;
  const observing=hiddenPOV();
  document.body.classList.toggle('observing',observing);
  const clock=playing&&visualTick>=tick&&visualTick<tick+1?visualTick:tick;
  const precise=!observing&&['pov','follow'].includes(mode);
  const sample=observing?measuredFrame(replay,tick,focusId).map(p=>({...p,name:data.names[p.id]})):states(replay,clock,data.names,playing);
  const players=precise?cameraPlayers(replay,sample,clock,playing):sample;
  const me=players.find(p=>p.id===focusId);
  const rd=data.training?.rounds[replay.n];
  const smokeRows=observing?pastSmoke(rd?.smokes,tick,data.rate):rd?.smokes;
  const smokes=(smokeRows??[]).filter(([a,b,pos])=>pos?.length===3&&tick>=a&&tick<(b??a+22*64)).map(([a,b,[x,y,z]])=>({tick:a,end_tick:b,x,y,z}));
  if(rd)for(const p of players)p.flash=queryFlashEffect(rd.flashCoverage?rd.flashes:null,p.id,tick,data.rate).remaining_s;
  const friend=id=>players.some(p=>p.id===id);
  const fire=rd?.gunfire||[],throws=rd?.throws||[];
  const actionState=observing?{}:me?.action??flagsAt(rd?.poseStates?.[focusId],me?.at);
  const frame={tick,tickRate:data.rate,round:replay.n,players,focusId,smokes,observing,classic,dual:!!pair,
    poseStates:observing?undefined:rd?.poseStates,cinematicMotion:!observing,
    actionState,bones:closeup&&tab==='pose'&&bones,rig:closeup&&tab==='pose'?rig:null,
    reelMode,visualTick:observing?tick:clock,
    previewInspectIds:preview!==null&&(reelMode||tab==='pose')?[focusId]:[],inspectProgress:preview,
    replay:observing?undefined:replay,previousPlayers:observing?(me?measuredFrame(replay,me.at-1,focusId):[]):undefined,
    gunfire:observing?fire.filter(e=>e[0]<=tick&&e[0]>=tick-32&&friend(e[1])):fire,
    throws:observing?throws.filter(e=>e[0]<=tick&&e[0]>=tick-64&&friend(e[3])):throws,
    trails:paths&&!observing&&!pair&&!closeup?trails(replay,tick):{},
    tracks:observing?[]:rd?.tracks,effects:observing?[]:rd?.utilityEffects,
    deaths:observing?[]:deathMarks(),utilityPick:tab==='utility'?selected():null,closeup,
    contacts:observing||tab==='utility'||closeup?[]:contacts()};
  viewer.setFrame(frame);
  if(pair&&mirror){const b=players.find(p=>p.id===pair.right);mirror.setFrame({...frame,focusId:pair.right,actionState:b?.action??flagsAt(rd?.poseStates?.[pair.right],b?.at)});}
  if(closeup&&me?.alive)viewActor(me);
  $('poseTag').hidden=tab!=='pose'||!closeup||!me?.alive;
  $('poseTag').textContent=$('poseTag').hidden?'':preview!==null?'手动检视演示　·　非实录':bones?'关节重建　/　左青　右橙':'姿态重建　/　动作示意';
  syncTape();
  if(reelMode)paintPlayer(me);
  narrate(observing,me);
  $('subject').className='subject '+(me?.side??'');
  $('subject').innerHTML=me?`<small>${esc(me.side)}</small><b>${esc(me.name)}</b><span>${me.alive?weapon(me.weapon):'已阵亡'}</span><small>${me.hp??'—'} HP</small>`:'此刻无选手快照';
  $('player').value=focusId;$('time').value=tick;
  $('progress').style.width=(tick-replay.start)/Math.max(1,replay.end-replay.start)*100+'%';
  $('clock').textContent=stamp(tick-replay.start)+' / '+stamp(replay.end-replay.start);
  $('readout').textContent='TICK '+tick+((me&&me.at!==tick&&!playing)?' · 采样 '+me.at:'');
  $('feed').innerHTML=observing?'':replay.kills.filter(e=>e[0]<=tick&&tick-e[0]<224).slice(-3).map(([,a,b,w])=>`<div>${esc(data.names[a]||'环境')}　<small>${weapon(w)}</small>　${esc(data.names[b])}</div>`).join('');
  if(reelMode||playing && performance.now()-panelTime<122)return;
  const fact=observing?`<b>本人视野</b><span>${esc(me?.name)}　·　仅显示本人和同侧模型　·　采样 ${me?.at??'未知'}</span>`:eventBar(data,summary,replay,tick,focusId,clipAnchor);
  if($('fact').innerHTML!==fact)$('fact').innerHTML=fact;
  $('clip').disabled=replay.start===replay.end;
  panelTime=performance.now();
  mark('#tabs button','tab',tab);
  const analysis=tab==='info'||tab==='aim';
  train.hidden=!analysis;elPanel.hidden=analysis;$('who').hidden=!analysis&&tab!=='pose'&&tab!=='sense';
  if(analysis){
    renderTraining(train,{tab,playing,match:observing?undefined:data,datasetId:data.match_id,mapId:data.map,hz:data.rate,data:data.training,replay,names:data.names,round:replay.n,tick,focusId,players,seek,select,
      inspectPosition:(t,n)=>{
        const id=focusId;
        if(n!==replay.n)setRound(n);
        focusId=id;camera('pov');seek(t);
      },
      inspectInfo:(t,n=replay.n)=>target(n,t,focusId,'info','pov'),getWorld:()=>viewer?.getWorld?.()});
  }else if(tab==='pose'||tab==='sense'){
    const html=tab==='pose'?poseUI({frame,me,rd,view:poseView,rigName,classic,recording:tape&&tape.label}):
      senseUI({snapshot:observeAt(),rd,replay,tick,focusId,hz:data.rate,mapId:data.map,reveal:reviewKey===scopeKey()});
    if(elPanel.innerHTML!==html){
      const top=elPanel.scrollTop,open=$('rigNotes')?.open;
      elPanel.innerHTML=html;
      if(open&&$('rigNotes'))$('rigNotes').open=true;
      elPanel.scrollTop=top;
    }
  }else if(tab==='round')roundPanel(players);
  else if(tab==='utility'){
    const html=utilityUI(data,replay,inventory,kind,picked,viewer?.getWorld?.());
    if(elPanel.innerHTML!==html)elPanel.innerHTML=html;
  }
  else {
    const html=matchPanel(data,summary,{filter,matchPage,filterPlayer,round:replay.n,focusId});
    if(elPanel.innerHTML!==html)elPanel.innerHTML=html;
  }
}
function killLine([t,a,b,w,hs],lastTick){
  return `<button class="timeline ${t===lastTick?'active':''}" data-t="${t}" data-owner="${esc(a)}" title="回到 tick ${t}"><em>${stamp(t-replay.start)}</em><b>${esc(data.names[a]||'环境')}</b><span>${weapon(w)}${hs?' · HS':''} →</span>${esc(data.names[b])}</button>`;
}
function roundPanel(players){
  const sides=['CT','T'].map(side=>{
    const team=players.filter(p=>p.side===side).sort((a,b)=>a.id.localeCompare(b.id));
    return `<div class="team ${side}"><h4>${side==='CT'?'CT　防守':'T　进攻'}<span>${team.filter(p=>p.alive).length} / ${team.length}</span></h4>${team.map(p=>`<button data-p="${esc(p.id)}" class="${p.alive?'':'dead'} ${p.id===focusId?'sel':''}" title="${esc(p.name)} · ${weapon(p.weapon)}"><span>${esc(p.name)}</span><small>${p.alive?(p.hp??'—'):'OUT'}</small><i style="width:${p.alive?Math.max(0,Math.min(100,p.hp||0)):0}%"></i></button>`).join('')}</div>`;
  }).join('');
  const lastTick=replay.kills.filter(e=>e[0]<=tick).at(-1)?.[0];
  const html=storyUI(story,replay,tick,data.rate)+renderInfoReview({data,replay,tick,focusId})+
    `<div class="phase"><strong>此刻在场</strong><small>${stamp(tick-replay.start)}</small></div><div class="teams">${sides}</div><h3>回合事件 <small>${roundRow.kills??'—'} 次对敌击杀　·　${replay.kills.length} 条阵亡</small></h3>`+
    [...replay.kills,...(replay.plant?[[replay.plant]]:[])].sort((a,b)=>a[0]-b[0]).map(e=>e.length===1?
    `<button data-t="${e[0]}" class="timeline"><em>${stamp(e[0]-replay.start)}</em>炸弹已安装</button>`:killLine(e,lastTick)).join('')+
    `<p>${data.source==='pro'?'职业摘录 · 缺少开火、伤害和烟闪明细。':'圆点为选手，扇面为视线切片估计。'} 箭头连接击杀双方，不能用来判断弹道或穿墙。时间轴上排标出阵亡和下包，下排标记道具生效。</p>`;
  if(elPanel.innerHTML!==html){
    const keep=elPanel.querySelector('#info-review')?.open;
    const top=elPanel.scrollTop;
    elPanel.innerHTML=html;if(keep&&elPanel.querySelector('#info-review'))elPanel.querySelector('#info-review').open=true;
    elPanel.scrollTop=top;
  }
  if(reel&&$('digestPlay'))$('digestPlay').textContent='停止连看';
}
function target(n,t,id,where='round',cam='orbit',sub=''){
  if(!viewer||busy)return;
  finish();clipAnchor=null;
  if(replay.n!==n)setRound(n);
  if(id&&data.names[id])focusId=id;
  tick=Math.max(replay.start,Math.min(replay.end,t));
  if(t!==tick)toast('该事件超出位置采样区间，已定位到最近一帧');
  resetTraining(train);
  camera(cam);showTab(where);composition();
  if(mode!==cam&&!hiddenPOV()&&where!=='pose'){camera(cam);draw();}
  if(sub){
    train.querySelector('[data-val="'+sub+'"]')?.click();
    const pivot=sub==='trade'?summary.events.find(a=>a.round===n&&a.tick===t&&a.trade)?.tradeTick:t;
    train.querySelector('[data-go="'+(pivot??t)+'"]')?.scrollIntoView({block:'nearest'});
  }
}
function inspect(e){
  const b=e.target.closest('button');if(!b||b.disabled||busy)return;
  const d=b.dataset;
  if(d.cut!=null)return operatePose(d.cut);
  if(d.actionTick!=null){ensureClose();return seek(+d.actionTick);}
  if(d.senseTime!=null)return target(replay.n,+d.senseTime,focusId,'info','pov');
  if(d.senseAim!=null)return target(replay.n,+d.senseAim,focusId,'aim','orbit','first');
  if(d.senseReveal!=null){finish();reviewKey=scopeKey();draw();elPanel.querySelector('.sn-after')?.scrollIntoView({block:'nearest'});return;}
  if(d.reel!=null)return reel?stopShow():startShow();
  if(d.dual!=null)return startPair();
  if(d.observe!=null){showTab('info');return;}
  if(d.beat!=null)return jumpBeat(story.moments[+d.beat]);
  if(d.kind!=null){kind=d.kind;tab='utility';return showUtility(inventory.find(e=>!kind||e.type===kind)?.id);}
  if(d.utility!=null)return showUtility(+d.utility);
  if(d.flight!=null)return flight();
  if(d.uTime!=null){
    const who=d.observer;
    if(who&&data.names[who]){focusId=who;camera('pov');}
    else {camera('orbit');}
    seek(+d.uTime);
    if(!who&&selected())fit(utilityView(data,replay,selected()));return;
  }
  if(d.uPov){const item=selected();if(!item)return;focusId=d.uPov;camera('pov');seek(item.launch?.tick??item.tick);return;}
  if(d.p){if(pair)camera('orbit');return select(d.p);}
  if(d.page||d.filter||d.scope!=null){
    if(d.page)matchPage=d.page;
    if(d.filter)filter=d.filter;
    if(d.scope!=null){filterPlayer=d.scope;filter='kill';matchPage='events';}
    elPanel.scrollTop=0;draw();return;
  }
  if(d.goto){
    const ref=summary.rounds.find(r=>r.n===+d.goto);
    if(ref)return target(ref.n,ref.opening?.tick??ref.start,ref.opening?.id);
  }
  if(d.t!=null){
    if(d.where)return target(+d.n||replay.n,+d.t,d.owner,d.where,d.cam,d.sub);
    if(tab==='round'&&d.owner&&data.names[d.owner])return jumpBeat(story.moments.find(m=>m.tick===+d.t));
    if(d.owner&&data.names[d.owner]){if(pair)camera('orbit');focusId=d.owner;viewer.setCamera(mode);}
    seek(+d.t);
  }
}
elPanel.onclick=inspect;$('fact').onclick=inspect;
function segment(){
  if(!viewer||busy)return;
  const anchor=clipAnchor??tick;
  finish();clipAnchor=anchor;
  tick=Math.max(replay.start,anchor-3*64);
  const end=Math.min(replay.end,anchor+2*64);
  draw();if(end>tick)play(end);
}
$('export').onclick=()=>{
 if(!data||busy)return;
 finish();stopPreview();draw();
 let cover;
 try{cover={image:viewer.capture('image/jpeg',.87,true),caption:'R'+pad(replay.n)+'　/　TICK '+tick+'　·　'+(pair?'左侧视角':hiddenPOV()?'本人视角':closeup?'动作示意':'沙盘重建')};}catch{}
 downloadReport(data,summary,cover,viewer.getWorld());toast('已导出全场赛后报告，含双方信息。');
};
function composition(){
  if(hiddenPOV()||tab==='pose'||mode!=='orbit')return;
  const scene=story.moments.find(m=>m.tick===tick);
  if(scene)fit(frameScene(data,replay,scene.tick,scene.ids));
  if(tab!=='info'&&mode==='orbit'&&data.source==='sample'&&replay.n===1&&focusId==='p8'&&tick>=2800&&tick<=3500)
    viewer.setView({azimuth:126,elevation:45,distance:$('sandbox').clientWidth<500?3640:3090,target:[-700,-970,-160],cut:-30});
}
async function load(src,file=null){
  if(busy)return;
  if(reelMode)leavePlayer();
  busy=true;finish();$('busy').hidden=false;$('busy').textContent=file?'本机正在解析录像…':'读取回合与选手位置…';
  source.disabled=$('load').disabled=true;
  try {
    let incoming;
    if(src==='local'&&!file)incoming=local;
    else {
      const res=file?await fetch('/import',{method:'POST',body:file}):await fetch('assets/'+(src==='pro'?'pro':'studio')+'.json.gz');
      if(!res.ok)throw new Error((await res.json()).error||'无法读取录像');
      incoming=await res.json();
    }
    if(!incoming?.rounds?.length)throw new Error('录像没有可用回合');
    removeTape();mirrorOff();viewer?.destroy();viewer=null;
    viewer=await mountSandbox($('sandbox'),{map:incoming.map,onSelect:select,onStatus:s=>{if(busy)$('busy').textContent=s;else toast(s)}});
    data=incoming;source.value=src;$('cases').hidden=src!=='sample';
    if(file){
      local=incoming;
      if(!source.querySelector('[value=local]'))source.add(new Option('我的录像','local'));
      source.querySelector('[value=local]').textContent=mapName[data.map]+' · '+file.name;
      source.value='local';
    }
    summary=buildSummary(data);activeSource=src;resetTraining(train);
    tab='round';filter=summary.totals.openings?'opening':'kill';matchPage='events';filterPlayer='';clipAnchor=null;
    $('map').textContent=mapName[data.map];$('round').replaceChildren(...data.rounds.map(r=>new Option('回合 '+pad(r.n),r.n)));
    const first=summary.rounds.find(r=>r.opening)??summary.rounds[0];
    focusId=first.opening?.id??Object.keys(data.names)[0];setRound(first.n);
    tick=Math.min(replay.end,Math.max(replay.start,first.opening?.tick??first.start));
    $('export').disabled=false;
    draw();
    composition();
    $('busy').hidden=true;
  }catch(e){
    source.value=activeSource;
    if(viewer){$('busy').hidden=true;toast(e.message);}
    else $('busy').textContent='无法打开沙盘 · '+e.message+'　请检查浏览器 WebGL 支持。';
  }finally{busy=false;source.disabled=$('load').disabled=false;}
}
function expand(){
  $('full').textContent=document.body.classList.toggle('expand')?'收起':'全景';viewer?.resize();
}
$('load').onclick=()=>$('file').click();
$('file').onchange=()=>{const file=$('file').files[0];$('file').value='';if(file)load('local',file)};
source.onchange=()=>load(source.value);
window.ondragover=e=>e.preventDefault();
window.ondrop=e=>{
  e.preventDefault();if(busy)return;
  const f=e.dataTransfer.files[0];if(f?.name.toLowerCase().endsWith('.dem'))load('local',f);
  else toast('请拖入一个 .dem 录像文件。');
};
$('dual').onclick=startPair;
$('closeup').onclick=()=>{if(!viewer||busy||tab==='info')return;if(closeup){camera('orbit');draw();composition();return;}enterClose();};
$('tabs').onclick=e=>{if(e.target.dataset.tab)showTab(e.target.dataset.tab)};
$('cams').onclick=e=>{if(e.target.dataset.mode){clearReel();camera(e.target.dataset.mode);draw();}};
$('reset').onclick=()=>{viewer?.reset();camera('orbit');draw();};$('full').onclick=expand;
$('paths').onclick=()=>{if(viewer){paths=!paths;active($('paths'),paths);draw()}};
$('speed').onchange=()=>{if(playing){origin=tick;clock0=performance.now()}};
$('clip').onclick=segment;$('play').onclick=()=>play();$('prev').onclick=()=>seek(tick-1);$('next').onclick=()=>seek(tick+1);
$('time').oninput=e=>seek(+e.target.value);
$('events').onclick=e=>{
  const t=+e.target.dataset.t;if(!Number.isFinite(t)||tab==='info')return;
  if(reelMode)return seek(t);
  if(e.target.classList.contains('util')){const item=inventory.find(x=>x.tick===t);if(item){kind='';return showUtility(item.id);}}
  const beat=story.moments.find(m=>m.tick===t);
  if(beat&&tab==='round')jumpBeat(beat);else seek(t);
};
$('round').onchange=e=>{if(!busy&&viewer){setRound(+e.target.value);
  if(reelMode){camera('pov');draw();return;}
  if(hiddenPOV()){draw();return;}
  if(tab==='pose'){ensureClose();draw();return;}
 if(tab==='utility'&&selected())return showUtility(picked);
 if(!['aim','utility'].includes(tab)){tab='round';if(story.highlights.length)return jumpBeat(story.highlights[0]);}
 draw()}};
$('player').onchange=e=>select(e.target.value);
$('cases').onchange=()=>{
  const key=$('cases').value;$('cases').value='';
  if(!key||busy||data?.source!=='sample')return;
  document.body.classList.remove('expand');$('full').textContent='全景';
  if(key==='scope5'||key==='focus5'){
    const sniper=key==='scope5';
    target(sniper?6:3,sniper?34525:20286,sniper?'p8':'p1','aim','pov');
    train.querySelector('[data-val="position"]')?.click();
    train.querySelector(sniper?'[data-val="sniper"]':'[data-val="rifle"]')?.click();
    train.scrollTop=0;return;
  }
  if(key==='throw5'||key==='lens5'){
    const toss=key==='throw5';
    target(toss?1:6,toss?2597:34482,toss?'p10':'p8','round','pov');
    enterPlayer();$('speed').value='.5';return play(toss?2698:34592);
  }
  if(key==='rig'){
    setRound(1);tick=2918;focusId='p8';bones=true;poseView='angle';showTab('pose');return loadRig();
  }
  if(key==='multiflash'||key==='shortflash'){
    setRound(key==='multiflash'?1:9);kind='flashbang';
    $('toast').hidden=true;
    const evt=inventory.find(i=>i.type==='flashbang'&&i.tick===(key==='multiflash'?4213:54050));
    if(!evt)return toast('此录像未找到对应闪光记录');
    showUtility(evt.id);
    const card=elPanel.querySelector('.sf-card');
    if(card)elPanel.scrollTop=Math.max(0,card.offsetTop-elPanel.offsetTop-14);
    return;
  }
  if(key==='sense'){setRound(1);focusId='p8';tick=3953;return showTab('sense');}
  if(['dual','ball','action','intel'].includes(key)){
    setRound(key==='ball'?2:1);showTab('round');
    if(key==='ball'){kind='';return showUtility(inventory.find(i=>i.tick===11620)?.id);}
    if(key==='dual'){focusId='p8';tick=3086;draw();return startPair();}
    if(key==='intel'){focusId='p8';tick=3953;return showTab('info');}
    focusId='p8';tick=2850;enterClose();return play(3086);
  }
  const [n,id,t,target,cam]={
    first:[1,'p8',3086,'aim','orbit'],
    burst:[4,'p6',24004,'aim','orbit'],
    smoke:[1,'p2',3325,'info','pov'],flash:[1,'p3',4214,'info','pov'],
    trade:[6,'p1',36633,'aim','orbit']
  }[key];
  document.body.classList.remove('expand');$('full').textContent='全景';
  setRound(n);focusId=id;tick=t;resetTraining(train);showTab(target);camera(cam);composition();
  if(key==='trade'){
    viewer.setView({azimuth:143,elevation:53,distance:1930,target:[-858,-746,-179],cut:-59});
    train.querySelector('[data-val=trade]')?.click();
    train.querySelector('[data-go="36633"]')?.scrollIntoView({block:'nearest'});
  }
  if(key==='burst'){
    const obs=train.querySelector('[data-inspect-info="24003"]');
    if(obs)train.scrollTop+=obs.getBoundingClientRect().top-train.getBoundingClientRect().top-22;
  }
  if(key==='smoke'||key==='flash')train.scrollTop=0;
};
function openJump(){
  if(busy||!viewer)return;
  finish();$('exact').value=tick;
  $('bounds').textContent=`当前回合 ${replay.start} – ${replay.end}。也可输入本场其他回合的 tick。`;
  $('jump').showModal();$('exact').select();
}
$('readout').onclick=openJump;
function deathMarks(){
  return replay.kills.filter(e=>e[0]<=tick&&tick-e[0]<80).flatMap(([at,,id])=>{
    const p=states(replay,at-1,data.names).find(x=>x.id===id&&x.alive);
    return p&&at-p.at<=8&&[p.x,p.y,p.z].every(Number.isFinite)?[p]:[];
  });
}
let searchId=0;
async function inspectNow(q=''){
  const version=++searchId;
  const snapshot=queryObservation({datasetId:data.match_id,mapId:data.map,round:replay.n,replay,tick,focusId,hz:data.rate,data:data.training,getWorld:()=>viewer.getWorld()});
  const record=snapshot.record;
  $('inspectTitle').textContent=(data.names[focusId]||'选手')+'　·　R'+replay.n+'　·　tick '+tick;
  $('verification').textContent='正在与本机观测接口核对…';
  const status=compareRecord(record);
  let query={kind:'view',method:'本机证据'};
  if(q){
    try{query=await (await import('./studio-intent.mjs')).classifyQuestion(q);}
    catch{query={kind:'unknown',method:'本机检索不可用'};}
  }
  if(version!==searchId)return;
  const {lines,refs}=describe(query.kind,snapshot,q);
  $('reply').replaceChildren(...lines.map(line=>{const p=document.createElement('p');p.textContent=line;return p;}));
  $('references').replaceChildren(...refs.map(ref=>{
    const el=document.createElement('button');el.textContent=ref.label+'　#'+ref.tick+' ↗';
    el.onclick=()=>{$('inspector').close();seek(ref.tick);};return el;
  }));
  const check=await status;
  if(version!==searchId)return;
  $('verification').textContent=query.method+'　·　'+({verified:'本机服务与页面的原始观测一致',different:'两端原始观测不同，请以导出的采样记录为线索复核',unavailable:'未连上核对接口，仅显示页面本机记录'})[check]+'。几何和声音均为估算。';
}
$('verify').onclick=()=>{finish();draw();$('question').value='';$('inspector').showModal();inspectNow();};
$('queryForm').onsubmit=e=>{e.preventDefault();inspectNow($('question').value.trim());};
$('dismiss').onclick=()=>$('inspector').close();
$('back').onclick=()=>$('jump').close();
$('jumpForm').onsubmit=e=>{
  e.preventDefault();
  const t=Number($('exact').value),r=data.rounds.find(r=>r.start<=t&&r.end>=t);
  if(!r){$('bounds').textContent='该时刻不在可回放区间，请避开冻结和换局时间。';return;}
  $('jump').close();seek(t,r.n);
};
$('help').onclick=()=>{finish();$('guide').showModal()};$('close').onclick=()=>$('guide').close();
document.addEventListener('keydown',e=>{
  if(busy||!viewer||document.querySelector('dialog[open]')||e.ctrlKey||e.altKey||e.metaKey||e.target.matches('select,input,textarea,video'))return;
  if(e.key.toLowerCase()==='v'&&!hiddenPOV()){e.preventDefault();return reelMode?leavePlayer():enterPlayer();}
  if(reelMode&&e.key==='Escape')return leavePlayer();
  if(reelMode&&e.key.toLowerCase()==='i')return previewHands();
  if(reelMode&&/^[1-4]$/.test(e.key))return;
  if(e.key===' ' && (reelMode||!e.target.matches('button')||e.target.id==='play')){e.preventDefault();play();}
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();seek(tick+(e.key==='ArrowLeft'?-1:1)*(e.shiftKey?64:1));}
  else if(/^[1-4]$/.test(e.key)){camera(['orbit','top','follow','pov'][+e.key-1]);draw();}
  else if(e.key.toLowerCase()==='g')openJump();
  else if(e.key.toLowerCase()==='f'&&reelMode)$('widePlayer').click();
  else if(e.key.toLowerCase()==='f'||(document.body.classList.contains('expand')&&e.key==='Escape'))expand();
});
train.addEventListener('click',e=>{
 if(!e.target.closest('[data-review-now]')||tab!=='info')return;
 e.stopImmediatePropagation();finish();showTab('round');
 const detail=$('info-review');if(detail){detail.open=true;detail.scrollIntoView({block:'nearest'});}
},true);
function ensureClose(){
 if(!closeup){camera('orbit');closeup=true;active($('closeup'),true);}
}
function stopPreview(){cancelAnimationFrame(spin);preview=null;}
function real(which){
  finish();stopPreview();$('povVideo').pause();
  opener.pause();openReal(which);
  document.querySelector('.real-room')?.addEventListener('close',()=>{
    if(cover.open&&!matchMedia('(prefers-reduced-motion: reduce)').matches)opener.play().catch(()=>{});
  },{once:true});
}
function enterPlayer(){
  if(busy||!viewer||hiddenPOV())return;
  finish();camera('pov');reelMode=true;
  document.body.classList.add('rm-watch');$('replayHud').hidden=false;
  $('actorPick').replaceChildren(...Object.entries(data.names).map(([k,v])=>new Option(v,k)));
  viewer.resize();draw();
}
function leavePlayer(){
  finish();stopPreview();reelMode=false;$('povVideo').muted=true;$('povVideo').pause();
  if(document.fullscreenElement===document.documentElement)document.exitFullscreen().catch(()=>{});
  $('replayHud').hidden=true;document.body.classList.remove('rm-watch','rm-tape');
  if(tab==='pose')ensureClose();
  viewer.resize();draw();
}
function previewHands(){
  if(!reelMode)return;
  if(!$('localScreen').hidden)return toast('当前为本地原片，检视以录屏为准。');
  if(classic)classic=false;
  operatePose('flip');
}
function paintPlayer(me){
  const video=!$('localScreen').hidden;
  document.body.classList.toggle('rm-tape',video);
  $('actorPick').value=focusId;
  $('ammo').textContent=video?'':me?.alive?[me.hp+' HP',me.weapon,me.clip!=null&&me.clip>0?me.clip+' 发':''].filter(Boolean).join('  ·  '):'已离场';
  $('replayStatus').textContent=video?(tape?.subject?'本地同步实录':'定位相同画面后点击对齐'):preview!=null?'检视演示 · 录像暂停':me?.highRate?'沙盘重建 · 逐 tick':'沙盘重建 · 采样';
  $('inspectHands').hidden=video;$('inspectHands').textContent=preview==null?'检视':'收起';
  $('filmSound').hidden=!video;$('filmSound').textContent=$('povVideo').muted?'开原声':'静音';
  $('usePov').textContent=video?(tape?.subject?'卸下原片':'对齐此帧'):'载入原片';
}
$('immersive').onclick=enterPlayer;$('leavePlayer').onclick=leavePlayer;
$('inspectHands').onclick=previewHands;$('seeReal').onclick=()=>real('inspect');
$('actorPick').onchange=e=>select(e.target.value);
function cyclePlayer(direction){
  const people=states(replay,tick,data.names).filter(p=>p.alive);
  if(!people.length)return;
  const i=people.findIndex(p=>p.id===focusId);
  select(people[(Math.max(0,i)+direction+people.length)%people.length].id);
}
$('whoLeft').onclick=()=>cyclePlayer(-1);$('whoRight').onclick=()=>cyclePlayer(1);
$('filmSound').onclick=()=>{const v=$('povVideo');v.muted=!v.muted;draw();};
$('widePlayer').onclick=async()=>{
  try{if(!document.fullscreenElement)await document.documentElement.requestFullscreen();else await document.exitFullscreen();}
  catch{toast('此窗口不支持全屏，请使用浏览器全屏模式。');}
};
document.addEventListener('fullscreenchange',()=>{$('widePlayer').textContent=document.fullscreenElement?'退出全屏':'全屏';});
$('usePov').onclick=()=>{
 if($('localScreen').hidden){finish();$('povFile').click();return;}
 if(tape?.subject){removeTape();draw();return;}
 operatePose('align');
};
async function loadRig(file=null){
 const n=++serialRig;
 try{
  if(file&&file.size>48*1024*1024)throw Error('GLB 超过 48 MiB');
  const bytes=file?await file.arrayBuffer():await (await fetch('assets/studio-rm16.glb')).arrayBuffer();
  if(n!==serialRig)return;
  const next=parseRig(bytes);
  rig=next;rigName=file?file.name:'RM-16';
  if(tab==='pose'){ensureClose();draw();if(file)toast('已绑定 '+rig.matched+' 个主关节');}
 }catch(e){toast('模型未切换 · '+String(e.message).slice(0,95));}
}
function operatePose(k){
 if(tab!=='pose'&&!reelMode)return;
 if(k==='real')return real('inspect');
 if(k==='video')return $('povFile').click();
 if(k==='import')return $('glbFile').click();
 if(k==='align'){
   const v=$('povVideo');
   if(!tape||!(v.readyState>=1))return toast('请先读取本地视频');
   finish();v.pause();tape.anchor=tick;tape.start=v.currentTime;tape.subject=focusId;tape.round=replay.n;
   tape.label=data.names[focusId]+' · R'+replay.n+'　#'+tick+' ↔ '+tape.start.toFixed(2)+' s';
   v.controls=false;draw();return;
 }
 if(k==='unload'){removeTape();draw();return;}
 if(!reelMode)ensureClose();
 if(k==='rm')return loadRig();
 if(k==='flip'){
   if(preview!==null){stopPreview();draw();return;}
   if(!states(replay,tick,data.names).some(p=>p.id===focusId&&p.alive))return toast('请先跳回存活时刻');
   finish();const then=performance.now();
   const step=now=>{
     if(!reelMode&&(tab!=='pose'||!closeup))return stopPreview();
     const t=(now-then)/2600;
     preview=t>=1?null:Math.max(0,t);draw();
     if(t<1)spin=requestAnimationFrame(step);
   };step(then);return;
 }
 if(k==='plain'){serialRig++;rig=null;rigName='';}
 if(k==='skin')classic=!classic;
 if(k==='bones')bones=!bones;
 if(['profile','front','back'].includes(k))poseView=k;
 if(k==='former'||k==='latter'){
   const list=eventList(data.training?.rounds?.[replay.n],focusId);
   const event=k==='former'?list.filter(v=>v[0]<tick).at(-1):list.find(v=>v[0]>tick);
   if(!event)return toast('这个方向没有其他动作记录');
   return seek(event[0]);
 }
 draw();
}
$('glbFile').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)loadRig(file);};
function removeTape(){
 const v=$('povVideo');
 if(tape){v.pause();v.muted=true;v.removeAttribute('src');v.load();URL.revokeObjectURL(tape.url);}
 tape=null;$('localScreen').hidden=true;
}
$('povFile').onchange=e=>{
 const file=e.target.files[0];e.target.value='';if(!file)return;
 finish();removeTape();
 tape={url:URL.createObjectURL(file),label:'拖动视频进度，停在同一时刻，再点「对齐当前帧」'};
 const v=$('povVideo');v.controls=true;v.muted=true;v.src=tape.url;
 v.onerror=()=>{if(tape){removeTape();toast('浏览器无法解码该视频，请尝试 H.264 MP4。');draw();}};
 draw();
};
function syncTape(){
 const box=$('localScreen'),v=$('povVideo');
 box.hidden=!tape||!reelMode&&tab!=='pose'||!!pair||!!tape.subject&&(focusId!==tape.subject||tape.round!==replay.n);
 if(box.hidden){if(tape&&!v.paused)v.pause();return;}
 $('povTitle').textContent='本地实录 · '+(tape.subject?'手动同步':'待对齐');
 if(!tape.subject)return;
 const s=tape.start+(tick-tape.anchor)/data.rate;
 if(s<0||s>=v.duration){box.hidden=true;v.pause();return;}
 if(playing){
   v.playbackRate=Number($('speed').value);
   if(Math.abs(v.currentTime-s)>.085)v.currentTime=s;
   if(v.paused)v.play().catch(()=>{});
 }else{v.pause();if(Math.abs(v.currentTime-s)>.008)v.currentTime=s;}
}
const opener=$('film'),cover=$('cinematic');
function openCover(){
 finish();stopPreview();if(viewer){draw();syncTape();}
 cover.showModal();
 opener.currentTime=0;
 if(!matchMedia('(prefers-reduced-motion: reduce)').matches)opener.play().catch(()=>{});
}
function movieState(){
 $('pauseCover').textContent=opener.paused?'▶':'Ⅱ';
 $('pauseCover').setAttribute('aria-label',opener.paused?'播放背景':'暂停背景');
}
$('brand').onclick=openCover;
{
 const curated=['dual','first','ball','multiflash','trade','action','scope5','focus5'];
 let bag=[],lastPick='';
 $('randomMoment').onclick=()=>{
  if(busy||!data||!viewer)return;
  if(activeSource==='sample'){
   if(!bag.length){
    bag=curated.slice();
    for(let i=bag.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[bag[i],bag[j]]=[bag[j],bag[i]];}
    if(bag[0]===lastPick&&bag.length>1)[bag[0],bag[1]]=[bag[1],bag[0]];
   }
   const key=bag.shift();lastPick=key;
   $('cases').value=key;$('cases').onchange();
   if(['first','trade'].includes(key)){mode='follow';viewer.setCamera('follow');mark('#cams button','mode','follow');$('clip').click();}
   return;
  }
  const pool=summary?.rounds?.flatMap(r=>r.events.filter(e=>e.kind==='kill').map(e=>({r:r.n,e})))??[];
  if(!pool.length)return;
  const pick=pool[Math.floor(Math.random()*pool.length)];
  target(pick.r,pick.e.tick,pick.e.id,'round','follow');
  $('clip').click();
 };
}
$('premiere').onclick=()=>real('intro');
$('surprise').onclick=()=>real('intro');
$('endFilm').onclick=$('exitCover').onclick=()=>cover.close();
$('openFromCover').onclick=()=>{if(busy)return;cover.close();$('file').click();};
opener.onpause=opener.onplay=movieState;movieState();
$('pauseCover').onclick=()=>opener.paused?opener.play().catch(()=>{}):opener.pause();
cover.onclose=()=>{opener.pause();if(location.hash==='#reel')history.replaceState(null,'',location.pathname+location.search);};
cover.addEventListener('click',async e=>{
 const key=e.target.closest('[data-sample]')?.dataset.sample;
 if(!key||busy)return;
 if(activeSource!=='sample')await load('sample');
 if(activeSource!=='sample'||!viewer)return;
 cover.close();$('cases').value=key;$('cases').onchange();
});
setInterval(()=>fetch('/alive',{cache:'no-store'}).catch(()=>{}),60000);
load('sample').then(()=>{if(location.hash==='#reel'&&viewer)openCover();});

function fit(options){
 if(mode==='orbit'&&!pair&&options){
   const aspect=$('sandbox').clientWidth/Math.max(1,$('sandbox').clientHeight);
   viewer.setView({...options,distance:Math.min(9000,options.distance*Math.max(1,1.07/aspect))});
 }
}
function contacts(){
 if(!['round','match','aim'].includes(tab)||mode!=='orbit'&&mode!=='top')return [];
 const list=roundRow.events.filter(m=>m.kind==='kill'&&m.tick<=tick&&tick-m.tick<65&&!/hegrenade|inferno|fire|molotov|c4/i.test(m.weapon));
 return list.flatMap(m=>{
   const earlier=states(replay,m.tick-1,data.names),a=earlier.find(x=>x.id===m.id),b=earlier.find(x=>x.id===m.victim);
   if(!a?.alive||!b?.alive||m.tick-a.at>8||![a.x,a.y,a.z,b.x,b.y,b.z].every(Number.isFinite))return [];
   return [{side:a.side,start:[a.x,a.y,a.z+54],end:[b.x,b.y,b.z+48]}];
 });
}
function jumpBeat(m,inReel=false){
 if(!m||busy)return;
 finish(inReel);clipAnchor=null;
 if(m.id&&data.names[m.id])focusId=m.id;
 tick=Math.max(replay.start,Math.min(replay.end,m.tick));
 camera('orbit');draw();
 const planted=replay.bomb?.find(b=>b.action==='bomb_planted')?.position;
 const ext=m.bomb&&planted?[planted]:[];
 fit(frameScene(data,replay,m.tick,m.kind==='爆炸'?[]:m.ids,ext));
}
function stopShow(){finish();clipAnchor=null;draw();}
function startShow(){
 if(!story.highlights.length)return;
 finish();reel={index:0,items:story.highlights};playScene(0);
}
function playScene(i){
 if(!reel||!reel.items[i])return;
 reel.index=i;const m=reel.items[i];
 jumpBeat(m,true);
 clipAnchor=m.tick;
 tick=Math.max(replay.start,m.tick-2*data.rate);
 const end=Math.min(replay.end,m.tick+data.rate);
 draw();
 if(end>tick)play(end);else if(i+1<reel.items.length)autoNext=setTimeout(()=>playScene(i+1),750);else stopShow();
}
function showUtility(id){
 if(!viewer||busy||tab==='info'&&$('inspector').open)return;
 const e=inventory.find(v=>v.id===id);if(!e)return;
 finish();clipAnchor=null;
 tab='utility';paintEvents();camera('orbit');
 picked=id;elPanel.scrollTop=0;
 if(e.actor_id&&data.names[e.actor_id])focusId=e.actor_id;
 tick=Math.max(replay.start,Math.min(replay.end,e.tick));draw();fit(utilityView(data,replay,e));
}
function flight(){
 const e=selected();if(!e)return;
 showUtility(e.id);
 tick=Math.max(replay.start,(e.launch?.tick??e.track?.points[0]?.[0]??e.tick-48)-15);
 clipAnchor=e.tick;draw();
 play(Math.min(e.tick+84,replay.end));
}
function viewActor(p){
 const yaw=p.yaw??0;
 const delta=tab==='pose'?({angle:146,front:90,profile:180,back:270})[poseView]:146;
 viewer.setView({target:[p.x,p.y,p.z+32-9*(p.duck||0)],azimuth:yaw+delta,elevation:tab==='pose'?9:16,distance:tab==='pose'?139:198,cut:p.z+117});
}
function enterClose(){
 if(tab==='info')return;
 const p=states(replay,tick,data.names).find(p=>p.id===focusId&&p.alive);
 if(!p){toast('这名选手已离场，请跳回交火前。');return;}
 finish();clipAnchor=null;camera('orbit');closeup=true;active($('closeup'),true);draw();
}
async function startPair(){
 if(!viewer||busy||hiddenPOV())return;
 if(pair){camera('orbit');draw();composition();return;}
 const link=tab==='utility'?utilityPair(data,replay,selected(),focusId,states):duelPair(data,replay,roundRow,tick,focusId);
 if(!link&&tab==='utility'){toast('这颗道具没有可核对的投掷者与受影响对手的同帧存活视角。');return;}
 if(!link){toast('未找到交火双方同时存活的近邻采样。');return;}
 finish();camera('orbit');clipAnchor=null;const serial=++pairRequest;
 const box=document.createElement('div');box.className='mirror-root';$('mirror').append(box);
 $('dual').textContent='加载中';
 try{
  const view=await mountSandbox(box,{map:data.map,pixelBudget:1540000});
  if(serial!==pairRequest||tab==='info'){view.destroy();box.remove();return;}
  pair=link;mirror=view;tick=link.at;focusId=link.left;
  document.body.classList.add('dual');$('mirror').hidden=false;$('pairKeys').hidden=false;
  viewer.resize();mirror.resize();mode='pov';viewer.setCamera('pov');mirror.setCamera('pov');mark('#cams button','mode','dual');active($('dual'),true);
  draw();
 }catch(e){
   box.remove();mirrorOff();toast('对照视角未能载入，请切换为单人第一视角。');
 }finally{$('dual').textContent='双方视角';}
}
function narrate(observing,me){
 const show=tab==='round'&&!pair&&!closeup&&['top','orbit'].includes(mode);
 $('subtitle').hidden=true;$('roundline').hidden=true;
 $('closeup').hidden=observing||!!pair;
 if(!show){
   $('subtitle').replaceChildren();$('roundline').replaceChildren();
   if(pair){
     const list=states(replay,tick,data.names);
     const name=(id,label)=>{const p=list.find(x=>x.id===id);return `<span class="${p?.side||''}"><i>${label} · ${esc(p?.side)}</i> ${esc(data.names[id])}　${p?.alive?esc(p.hp)+' HP':'已离场'}<button data-pov-info="${esc(id)}">只看此人信息 ↗</button></span>`;};
     const html=name(pair.left,'观察方')+name(pair.right,'对手');
     if($('pairKeys').innerHTML!==html)$('pairKeys').innerHTML=html;
   }
   return;
 }
 const m=momentAt(story,tick);
 const beat=reel?.items[reel.index]??(m&&tick-m.tick<150?m:null);
 const count=m?m.after:story.initial;
 $('roundline').hidden=false;
 $('roundline').innerHTML=count?`<b>进攻　${count.T}</b><em>存活</em><strong>${count.CT}　防守</strong>`:'人数缺失';
 if(beat){
   $('subtitle').hidden=false;
   const lead=tick<beat.tick;
   $('subtitle').innerHTML=`<small>${reel?String(reel.index+1).padStart(2,'0')+' / '+reel.items.length+'　':''}${lead?'即将发生 · ':''}${beat.kind}</small><b>${esc(beat.title)}</b>`;
 }
}
$('pairKeys').onclick=e=>{
 const id=e.target.closest('[data-pov-info]')?.dataset.povInfo;
 if(!pair||!id||![pair.left,pair.right].includes(id))return;
 focusId=id;showTab('info');
};
