// Presentation only. Pose previews and user POV footage never feed the match model.
import {esc,stamp} from './studio-story.mjs';
import {inspectPose} from './studio-actors.mjs';
const bits=['inspect','scoped','reload','defuse','walk','airborne','held'];
const states={inspect:'检视',scoped:'开镜',reload:'换弹',defuse:'拆包',walk:'慢走',airborne:'腾空'};
export function flagsAt(rows,at){
 let lo=0,hi=rows?.length||0;
 while(lo<hi){let m=(lo+hi)>>>1;if(rows[m][0]<at)lo=m+1;else hi=m;}
 const r=rows?.[lo];
 if(!r||r[0]!==at)return {};
 return Object.fromEntries(bits.map((k,i)=>[k,r[2]&(1<<i)?!!(r[1]&(1<<i)):null]));
}
export function eventList(rd,id){
 const events=[];
 let last=0,prev=-99;
 for(const [t,value,known] of rd?.poseStates?.[id]||[]){
   const rise=value&known&~(t-prev>8?0:last);
   for(const [i,k] of bits.entries())if((rise&(1<<i))&&states[k]&&k!=='walk')events.push([t,states[k]]);
   last=value&known;prev=t;
 }
 for(const s of rd?.first||[])if(s.id===id)events.push([s.t,'首枪']);
 for(const [t,,,actor] of rd?.throws||[])if(actor===id)events.push([t,'投掷']);
 return events.sort((a,b)=>a[0]-b[0]);
}
const fmt=(n,s='',d=0)=>Number.isFinite(n)?n.toFixed(d)+s:'—';
const button=(id,title,b)=>`<button data-cut="${id}" ${b==null?'':'aria-pressed="'+b+'"'}>${title}</button>`;
export function poseUI({frame,me,rd,view,rigName,classic,recording}){
 const id=frame.focusId,t=frame.tick,r=frame.replay,pose=inspectPose(me,frame);
 const list=eventList(rd,id),pos=list.findIndex(v=>v[0]>=t),slice=Math.max(0,Math.min((pos<0?list.length:pos)-2,list.length-6));
 const btn=(s,c)=>`<button data-action-tick="${s}" title="跳回 tick ${s}"><span>${stamp(s-r.start,frame.tickRate)}　${c}</span><small>#${s} ↗</small></button>`;
 const preview=frame.previewInspectIds?.length>0;
 const meta=frame.rig;
 const active=Object.entries(states).filter(([key])=>frame.actionState?.[key]).map(([,v])=>v);
 const stat=(label,x)=>`<div><b>${x}</b><small>${label}</small></div>`;
 const inspect=rd?.poseStates?.[id]?.some(a=>a[2]&1)?list.filter(q=>q[1]==='检视').length:null;
 const block=`<div class="cut">
 <div class="phase"><strong>姿态检视</strong><small>R ${r.n}　/　采样 ${pose?.sourceTick??'—'}</small></div>
 <div class="cut-mode">${button('real','实机检视 ↗')}${button('bones','骨架',frame.bones)}${button('profile','侧面',view==='profile')}${button('front','正面',view==='front')}${button('back','背面',view==='back')}${button('flip',preview?'停止演示':'检视演示',preview)}</div>
 <div class="cut-read"><div>${pose?esc(pose.motion)+'　/　'+esc(pose.action):'此刻没有在场姿态'}</div>
 <small>${preview?'手动演示中 · 录像停在原帧':pose?esc((pose.weapon||'持物未知').replaceAll('_',' ').toUpperCase())+'　·　'+(active.join(' / ')||'位姿重建'):'请回到选手存活时刻'}</small>
 <div class="cut-stats">${stat('水平位移速度',fmt(pose?.speed,' u/s'))}${stat('转身速度',fmt(pose?.turn,'°/s'))}${stat('蹲姿量',fmt(pose?.duck==null?null:pose.duck*100,'%'))}${stat('水平朝向',fmt(pose?.yaw,'°',1))}${stat('俯仰角',fmt(pose?.pitch,'°',1))}${stat('垂直速度',fmt(pose?.vertical,' u/s'))}</div></div>
 <div class="cut-model"><div class="phase"><strong>${meta?esc(rigName):'内置关节人物'}</strong><small>${meta?meta.matched+' 个关节已映射':'轻量骨架'}</small></div>
 <div class="cut-mode">${button('rm','RM-16',rigName==='RM-16'&&!!meta)}${button('import','导入 GLB')}${button('plain','原人物',!meta)}</div>
 <small>${meta?meta.jointCount+' 根骨骼 · '+meta.triangles.toLocaleString('zh-CN')+' 个三角面 · 仅当前人物近景':'支持已授权的 Valve 或 Mixamo 常用人形骨骼'}</small>
 <details id="rigNotes"><summary>模型与动作说明</summary><p>导入不超过 48 MiB、内嵌网格和蒙皮的 GLB 2.0。官方资源须由你合法取得并先转换。当前不读 VPK 或 VMDL。忽略外部贴图和自带动画，取基础色与顶点色。左青、右橙、白色中轴。</p><p>步态与关节由录像位置、蹲姿、朝向和动作信号重建，无法用于判断原生骨骼或命中箱。速度为相邻位置差，与枪法页逐 tick 的解析器口径不同。检视演示不写入实录。</p></details></div>
 <div class="phase"><strong>本局动作</strong><small>${inspect==null?'缺少检视通道':inspect?'检视片段 '+inspect:'未采到检视标志'}</small></div>
 <div class="cut-events">${list.length?list.slice(slice,slice+6).map(([at,label])=>btn(at,label)).join(''):'<small>无可定位的动作记录</small>'}</div>
 <div class="cut-mode">${button('former','‹ 上一动作')}${button('latter','下一动作 ›')}${button('skin',classic?'切回实景':'经典材质',classic)}</div>
 <div class="cut-pov"><div class="phase"><strong>实战 POV 对照</strong><small>仅本机</small></div>
 ${recording?'<p>'+esc(recording)+'</p>':'<p>导入同一位选手的 MP4 或 WebM，找到同一事件，把视频时间与当前 tick 对齐。</p>'}
 <div class="cut-mode">${button('video','导入实拍')}${recording?button('align','对齐当前帧')+button('unload','移除'):''}</div></div></div>`;
 return block;
}
