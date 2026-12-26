"""Append a per-player risk profile block to the tactics page's player column.

The page already renders a player panel. Instead of annotating each card (fragile
DOM coupling), this appends one compact block under it, built from a single call to
the all-players endpoint.
"""
import pathlib

p = pathlib.Path(__file__).resolve().parents[1] / 'collector' / 'tactics.html'
s = p.read_text(encoding='utf-8')

if 'id="riskblock"' in s:
    raise SystemExit('risk block already present')

block = '''
<style>
  .riskbox{padding:12px 12px 16px;border-top:1px solid var(--line)}
  .riskbox h4{margin:0 0 8px;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim)}
  .riskrow{padding:7px 0;border-bottom:1px solid #131a23}
  .riskrow:last-child{border-bottom:none}
  .riskrow .rtop{display:flex;align-items:baseline;gap:6px}
  .riskrow b{font-size:12px;font-weight:600}
  .riskrow .rrate{font:10.5px/1 var(--mono);color:var(--dimmer);margin-left:auto}
  .riskrow .rk{font-size:10.5px;color:var(--dim);line-height:1.5;margin-top:3px}
  .riskrow .rk em{font-style:normal;color:var(--t)}
</style>
<script>
(function(){
  'use strict';
  var host = document.querySelector('.col-players .pane') || document.getElementById('players');
  if (!host) return;
  var loaded = '';

  function esc(v){ return String(v == null ? '' : v).replace(/[&<>"']/g, function(c){
    return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]; }); }

  function render(data){
    var old = document.getElementById('riskblock');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var box = document.createElement('div');
    box.className = 'riskbox';
    box.id = 'riskblock';
    var rows = (data.players || []).filter(function(p){ return p.moments > 0; }).map(function(p){
      var focus = p.focus;
      var line = focus
        ? '<div class="rk">最该练：<em>' + esc(focus.kind) + '</em> ' + esc(focus.moments) + ' 次 · '
          + esc(focus.death_rate_pct) + '% 五秒内阵亡</div>'
        : '<div class="rk">没有明显集中的风险局面</div>';
      return '<div class="riskrow"><div class="rtop"><b>' + esc(p.player.name) + '</b>'
        + '<span class="rrate">' + esc(p.death_rate_pct) + '% · 队伍 ' + esc(p.team_death_rate_pct) + '%</span></div>'
        + line + '</div>';
    }).join('');
    box.innerHTML = '<h4>个人风险画像</h4>' + rows;
    host.appendChild(box);
  }

  function load(){
    var m = new URLSearchParams(location.search).get('match') || '';
    if (!/^[a-f0-9]{64}$/.test(m) || m === loaded) return;
    loaded = m;
    fetch('/api/analysis/' + m + '/player-awareness')
      .then(function(r){ if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(render)
      .catch(function(){ /* 失败不影响报告 */ });
  }

  var tick = setInterval(function(){
    if (document.querySelector('#players .plcard') || document.querySelector('#players .player')){
      clearInterval(tick);
      load();
    }
  }, 400);
  setTimeout(function(){ clearInterval(tick); load(); }, 8000);
})();
</script>
</body>'''

if s.count('</body>') != 1:
    raise SystemExit('unexpected </body> count')
s = s.replace('</body>', block)
p.write_text(s, encoding='utf-8')
print('risk block appended')
