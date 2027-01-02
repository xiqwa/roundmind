// Opening the room never connects to a third party. Only the play button
// creates a frame. Switching chapters or leaving the room destroys it.
const chapters=[
  {name:'P250',kind:'手枪',start:22,end:29},
  {name:'AK-47',kind:'步枪',start:167,end:172},
  {name:'闪光弹',kind:'投掷物',start:258,end:269}
];
// Fixed public links only. No previews, analytics, or Demo state in the URL.
const references=[
  ['Mirage','ESL · 11:26:50','Falcons vs NAVI','手枪局，A 点烟边交火','https://www.youtube.com/watch?v=WjkcbItqZTg&t=41210s'],
  ['Inferno','ESL · 5:27:23','FURIA vs Falcons','科隆 Major，第三图开场','https://www.youtube.com/watch?v=AlOwMEAtD0Q&t=19643s'],
  ['AWP','BLAST · 伦敦','ZywOo 三连狙','看每一枪之间的重新架点','https://www.youtube.com/watch?v=rRFsdrKhZ-0'],
  ['步枪','BLAST · Rivals','donk 一打五','看 AK 转火和急停节奏','https://www.youtube.com/watch?v=gl9mnEUwop4'],
  ['闪光弹','BLAST · Vertigo','sjuush 闪白 zont1x','看失去视野后的移动','https://www.youtube.com/watch?v=uvAMS9UpLHc'],
  ['烟雾弹','Valve · 官方演示','动态烟雾','看枪弹和爆炸怎样改变烟幕','https://www.youtube.com/watch?v=_y9MpNcAitQ&t=9s']
];
const time=t=>Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
const external=(url,label)=>`<a href="${url}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${label} <i aria-hidden="true">↗</i></a>`;
let room;

function stopMedia(dialog){
  const video=dialog.querySelector('video');
  if(video){
    video.onerror=null;
    video.pause();
    video.removeAttribute('src');
    video.load();
  }
  dialog.querySelector('.real-screen').replaceChildren();
}

export function closeReal(){
  const dialog=room;
  if(!dialog)return;
  room=null;
  stopMedia(dialog);
  dialog.close();
  dialog.remove();
}

export function openReal(which='intro'){
  closeReal();
  const dialog=room=document.createElement('dialog');
  dialog.className='real-room';
  dialog.setAttribute('aria-labelledby','real-title');
  dialog.innerHTML=`
    <div class="real-top">
      <h2 id="real-title">惊喜 <span>SURPRISE</span></h2>
      <div class="real-menu" role="group" aria-label="影像类型">
        <button data-film="intro">产品首映</button>
        <button data-film="inspect">实机检视</button>
        <button data-film="league">比赛参考</button>
      </div>
      <button class="real-close" aria-label="关闭放映窗" autofocus>×</button>
    </div>
    <div class="real-screen"></div>
    <div class="real-selection" role="group" aria-label="检视片段" hidden></div>
    <div class="real-info" aria-live="polite"></div>`;
  const screen=dialog.querySelector('.real-screen');
  const info=dialog.querySelector('.real-info');
  const selection=dialog.querySelector('.real-selection');
  const menu=dialog.querySelectorAll('[data-film]');
  function poster(kicker,title,action){
    screen.innerHTML=`<div class="real-poster"><span>${kicker}</span>
      <strong>${title}</strong>${action}</div>`;
  }
  function premiere(){
    info.textContent='RoundMind 产品短片 · 独立剪辑，与当前 Demo 不同步。';
    const video=document.createElement('video');
    video.controls=true;
    video.playsInline=true;
    video.setAttribute('aria-label','RoundMind 产品首映');
    video.onerror=()=>{
      poster('ROUNDMIND  /  01','首映暂时无法播放','<button>重新加载</button>');
      screen.querySelector('button').onclick=premiere;
    };
    video.src='assets/studio-surprise.mp4';
    screen.replaceChildren(video);
    video.play().catch(()=>{/* Native controls remain available if autoplay is blocked. */});
  }
  function inspect(index){
    stopMedia(dialog);
    const {name,kind,start,end}=chapters[index];
    const canEmbed=/^https?:$/.test(location.protocol)&&navigator.onLine;
    const url='https://www.youtube.com/watch?v=4L_OSgrzKFE&t='+start+'s';
    const button='<button class="real-launch">▶　播放实机片段</button>';
    poster(`HOPY　/　CS2 · ${kind}　${time(start)} – ${time(end)}`,name,
      canEmbed?button:external(url,'联网后在 YouTube 观看'));
    selection.querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',i===index));
    info.innerHTML=`<span>仅供动作参考，与当前 Demo 不同步。${canEmbed?'点击播放后连接 YouTube，默认静音。':'离线版或未联网时无法内嵌播放。'}</span>
      ${canEmbed?external(url,'Hopy 原片'):''}`;
    if(canEmbed)screen.querySelector('button').onclick=()=>{
      const frame=document.createElement('iframe');
      frame.title='Hopy · CS2 '+name+' 检视';
      frame.allow='autoplay; fullscreen';
      frame.allowFullscreen=true;
      frame.referrerPolicy='strict-origin-when-cross-origin';
      frame.src=`https://www.youtube-nocookie.com/embed/4L_OSgrzKFE?start=${start}&end=${end}&mute=1&playsinline=1&autoplay=1`;
      screen.replaceChildren(frame);
      frame.focus();
    };
  }
  function show(key){
    stopMedia(dialog);
    screen.classList.toggle('real-library',key==='league');
    menu.forEach(b=>b.setAttribute('aria-pressed',b.dataset.film===key));
    selection.hidden=key!=='inspect';
    if(key==='intro')premiere();
    else if(key==='inspect')inspect(0);
    else{
      screen.innerHTML=references.map(([topic,source,title,note,url])=>external(url,
        `<span>${topic} <small>${source}</small></span><strong>${title}</strong><em>${note}</em>`
      )).join('');
      info.textContent='仅供实机对照，与当前 Demo 不同步。'+(navigator.onLine?'点击后在 YouTube 新窗口观看，需联网。':'当前离线，联网后可点击前往 YouTube 观看。');
    }
  }
  chapters.forEach(({name},index)=>{
    const b=document.createElement('button');
    b.textContent=name;
    b.onclick=()=>inspect(index);
    selection.append(b);
  });
  menu.forEach(b=>b.onclick=()=>show(b.dataset.film));
  dialog.querySelector('.real-close').onclick=closeReal;
  dialog.oncancel=e=>{e.preventDefault();closeReal()};
  dialog.onclose=()=>{if(dialog===room)closeReal()};
  dialog.onclick=e=>{
    const r=dialog.getBoundingClientRect();
    if(e.target===dialog&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))closeReal();
  };
  (document.fullscreenElement||document.body).append(dialog);
  dialog.showModal();
  show(which==='inspect'||which==='league'?which:'intro');
}
