"""Turn the actual Studio and its anonymous sample into a file:// viewer."""
from pathlib import Path
from base64 import b64encode
import json,re,gzip,posixpath,sys
v=Path(__file__).resolve().parent
app=v.parents[1]
root=app/'RoundMind-Inferno'
out=Path(sys.argv[1]) if len(sys.argv)>1 else v/'RoundMind.html'
def b64(x):return b64encode(x).decode('ascii')
def src(f):return (root/f).read_text('utf8')
def once(page,k,s):
 assert page.count(k)==1,(k[:66],page.count(k))
 return page.replace(k,s)
def compileModule(path):
 s=src(path)
 def adjust(r):
    orig=r[2]
    href=posixpath.normpath(posixpath.join(posixpath.dirname(path),orig))
    assert (root/href).exists(),(path,orig)
    return r[1]+'rm/'+href+r[1]
 s=re.sub(r"""(['"])(\./(?:vendor/)?[\w.\-]+\.m?js)\1""",adjust,s)
 if path=='sandbox.mjs':
    s=once(s,"fetch(new URL('./assets/'+map+'.mesh',import.meta.url))","globalThis.RMasset(map+'.mesh')")
 if path=='studio-evidence.mjs':
    s=s[:s.index('export async function compareRecord')]+"export async function compareRecord(){return 'unavailable'}\n"+s[s.index('function same('):]
 if path=='studio-real.mjs':
    s=once(s,"video.src='assets/studio-surprise.mp4';","video.src=document.getElementById('rmPremiere').src;")
 if path=='studio.mjs':
    s=once(s,"file?await fetch('/import',{method:'POST',body:file}):await fetch('assets/'+(src==='pro'?'pro':'studio')+'.json.gz')","await globalThis.RMasset('studio.json')")
    s=once(s,"fetch('assets/studio-rm16.glb')","globalThis.RMasset('studio-rm16.glb')")
    s=once(s,"setInterval(()=>fetch('/alive',{cache:'no-store'}).catch(()=>{}),60000);","")
    s=once(s,"if(location.hash==='#reel'&&viewer)","if(viewer)")
    s=once(s,"$('load').onclick=()=>$('file').click();","$('load').onclick=()=>{$('guide').showModal()};")
    s=once(s,"if(f?.name.toLowerCase().endsWith('.dem'))load('local',f);","if(f?.name.toLowerCase().endsWith('.dem'))$('guide').showModal();")
    s=once(s,"cover.close();$('file').click();","cover.close();$('guide').showModal();")
    s=s.replace('未连上核对接口，仅显示页面本机记录','单文件版 · 仅核对已封装的样例')
    s=s.replace('正在与本机观测接口核对…','正在读取本地样例…')
    s=once(s,"source.disabled=$('load').disabled=false;","source.disabled=true;$('load').disabled=false;")
 return s
modules=[f.name for f in root.glob('studio*.mjs')]+['collision.mjs','smoke.mjs','sandbox.mjs','training.mjs','vendor/three.module.min.js','vendor/three.core.min.js']
js={p:compileModule(p) for p in modules}
im={'rm/'+p:'data:text/javascript;base64,'+b64(text.encode('utf8')) for p,text in js.items()}
im['three']=im['rm/vendor/three.module.min.js']
assets={}
for f in ['studio.json.gz','de_mirage.mesh','studio-rm16.glb']:
 a=(root/'assets'/f).read_bytes()
 assets[f.removesuffix('.gz')]=b64(a if f.endswith('.gz') else gzip.compress(a,mtime=0))
script="""<script>(()=>{const a="""+json.dumps(assets)+""";
globalThis.RMasset=async function(k){if(!Object.hasOwn(a,k))throw Error('缺少资源');const s=atob(a[k]),u=new Uint8Array(s.length);for(let i=0;i<s.length;i++)u[i]=s.charCodeAt(i);return new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip')))};})();</script>"""
page=src('studio.html')
page=once(page,'<title>RoundMind · Demo 分析</title>','<title>RoundMind · 回到枪响之前</title>')
page=re.sub(r'<link rel="stylesheet" href="([^"]+)">',lambda m:'<style>'+src(m[1])+'</style>',page)
page=page.replace('src="studio-mark.svg"','src="data:image/svg+xml;base64,'+b64((root/'studio-mark.svg').read_bytes())+'"').replace('href="studio-mark.svg"','href="data:image/svg+xml;base64,'+b64((root/'studio-mark.svg').read_bytes())+'"')
page=once(page,'<script type="importmap">{"imports":{"three":"./vendor/three.module.min.js"}}</script>',script+'<script type="importmap">'+json.dumps({'imports':im})+'</script>')
page=once(page,'<script type="module" src="studio.mjs"></script>','<script type="module">import "rm/studio.mjs";</script>')
page=once(page,'<option value="pro">Inferno　·　FURIA × Falcons</option>','')
page=once(page,'<select id="source"','<select disabled id="source"')
page=page.replace('<span>＋</span> 导入 Demo','桌面版说明').replace('＋ 导入 Demo','如何导入 Demo')
page=once(page,'<h2>查看 Demo 分析</h2>','<h2>如何导入自己的 Demo</h2><p><b>当前是单文件体验版。</b>　内置匿名 Mirage 的 9 个回合。导入其他比赛请完整解压 Windows 包，在 RoundMind 文件夹双击 RoundMind.exe，点击「导入 Demo」。单文件版保留实战回放、姿态和本地 POV 对齐，数据不上传。</p>')
page=page.replace('内置匿名 Mirage 样例和 Inferno 职业摘录','桌面版内置匿名 Mirage 样例和 Inferno 职业摘录')
page=page.replace('点「查证据」可核对原始采样，并按内容检索。','点「查证据」可追溯匿名样例的原始采样。')
for ext,mime in [('mp4','video/mp4'),('jpg','image/jpeg')]:
 path='assets/studio-opener.'+ext
 page=once(page,path,'data:'+mime+';base64,'+b64((root/path).read_bytes()))
page=once(page,'</body>', '<video hidden id="rmPremiere" preload="none" src="data:video/mp4;base64,'+b64((root/'assets/studio-surprise.mp4').read_bytes())+'"></video></body>')
page+='<!-- '+((root/'vendor/LICENSE').read_text('utf8')+'\n'+(app/'LICENSE').read_text('utf8')).replace('--','—')+' -->'
out.write_text(page,'utf8')
print(out.name,out.stat().st_size,'bytes',len(js),'modules')
