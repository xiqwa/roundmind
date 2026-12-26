"""Append a self-contained narrative panel to the tactics page.

The page owns its own rendering. Rather than editing its 2400 lines, this appends a
small independent block that watches which round is selected and asks the archive
for that round's narrative. It touches nothing else, so a failure here cannot break
the report.
"""
import pathlib

p = pathlib.Path(__file__).resolve().parents[1] / 'collector' / 'tactics.html'
s = p.read_text(encoding='utf-8')

if 'id="narrblock"' in s:
    raise SystemExit('narrative block already present')

block = '''
<style>
  .narr{margin:0 0 14px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;
        background:linear-gradient(180deg,rgba(56,189,248,.07),rgba(56,189,248,.02))}
  .narr h4{margin:0 0 8px;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim)}
  .narr .nstory{font-size:12.5px;line-height:1.8;color:var(--txt);margin:0 0 9px}
  .narr .npoint{display:flex;gap:8px;font-size:11.5px;color:var(--dim);line-height:1.6;padding:3px 0}
  .narr .npoint b{color:var(--teal);font-weight:600;white-space:nowrap}
  .narr .nlesson{font-size:11.5px;color:var(--dim);line-height:1.6;margin-top:8px;
                 padding-top:8px;border-top:1px solid var(--line)}
  .narr .nlesson span{display:block}
</style>
<script>
(function(){
  'use strict';
  var host = document.getElementById('stage');
  if (!host) return;
  var lastKey = '', busy = false, queued = null;

  function matchId(){
    var m = new URLSearchParams(location.search).get('match') || '';
    return /^[a-f0-9]{64}$/.test(m) ? m : '';
  }
  function selectedRound(){
    var row = document.querySelector('#roundlist .rrow.on .rnum');
    var n = row ? parseInt(row.textContent, 10) : NaN;
    return Number.isFinite(n) ? n : null;
  }
  function esc(v){ return String(v == null ? '' : v).replace(/[&<>"']/g, function(c){
    return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]; }); }

  function paint(data){
    var old = document.getElementById('narrblock');
    var box = document.createElement('div');
    box.className = 'narr';
    box.id = 'narrblock';
    var points = (data.turning_points || []).slice(0, 4).map(function(p){
      return '<div class="npoint"><b>' + esc(p.title) + '</b><span>' + esc(p.evidence) + '</span></div>';
    }).join('');
    var lessons = (data.lessons || []).slice(0, 2).map(function(t){
      return '<span>· ' + esc(t) + '</span>';
    }).join('');
    box.innerHTML = '<h4>回合叙事</h4>'
      + '<p class="nstory">' + esc(data.story || '') + '</p>'
      + points
      + (lessons ? '<div class="nlesson">' + lessons + '</div>' : '');
    if (old && old.parentNode) old.parentNode.replaceChild(box, old);
    else host.insertBefore(box, host.firstChild);
  }

  function load(){
    var id = matchId();
    var round = selectedRound();
    if (!id || round == null) return;
    var key = id + ':' + round;
    if (key === lastKey) return;
    lastKey = key;
    if (busy){ queued = key; return; }
    busy = true;
    fetch('/api/analysis/' + id + '/narrative?round_number=' + round)
      .then(function(r){ if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function(data){ if (key === lastKey) paint(data); })
      .catch(function(){ /* 叙事失败不影响主报告 */ })
      .then(function(){
        busy = false;
        if (queued && queued !== lastKey){ var next = queued; queued = null; lastKey = ''; }
      });
  }

  var list = document.getElementById('roundlist');
  if (list){
    new MutationObserver(function(){ load(); }).observe(list, {subtree: true, attributes: true, attributeFilter: ['class']});
  }
  // 报告渲染完成后补一次
  var tick = setInterval(function(){
    if (document.querySelector('#roundlist .rrow')){ clearInterval(tick); load(); }
  }, 300);
})();
</script>
</body>'''

if s.count('</body>') != 1:
    raise SystemExit('unexpected </body> count')
s = s.replace('</body>', block)
p.write_text(s, encoding='utf-8')
print('narrative panel appended to tactics.html')
