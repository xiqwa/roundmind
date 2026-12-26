"""Add a coach panel to the awareness page: story, ranked reads, question, gaps."""
import pathlib

p = pathlib.Path(__file__).resolve().parents[1] / 'collector' / 'awareness.html'
s = p.read_text(encoding='utf-8')

# --- CSS -------------------------------------------------------------------
css_anchor = "  .dsec{padding:13px 14px;border-bottom:1px solid var(--line)}"
css = """  .dsec{padding:13px 14px;border-bottom:1px solid var(--line)}
  .coachsec .story{font-size:12.5px;line-height:1.75;color:var(--txt);margin:0 0 12px}
  .coachsec .read{border-left:2px solid rgba(94,234,212,.45);padding:5px 0 5px 9px;margin:0 0 9px}
  .coachsec .read b{display:block;font-size:12.5px;font-weight:600;margin-bottom:3px}
  .coachsec .impact{float:right;font:10px/1 var(--mono);color:var(--dimmer)}
  .coachsec .why{font-size:11.5px;color:var(--dim);line-height:1.6}
  .coachsec .alt{font-size:11px;color:var(--dimmer);line-height:1.6;margin-top:2px}
  .coachsec .q{margin-top:10px;padding:9px 11px;border-radius:9px;background:rgba(94,234,212,.09);
               border:1px solid rgba(94,234,212,.22);font-size:12px;line-height:1.6}
  .coachsec .unknowns{font-size:10.5px;color:var(--dimmer);line-height:1.7;margin-top:9px}"""
assert s.count(css_anchor) == 1
s = s.replace(css_anchor, css)

# --- JS --------------------------------------------------------------------
js_anchor = "  function renderDetail(){"
js = """  let coachToken = 0;
  async function renderCoach(){
    const only = ++coachToken;
    const player = (cur && cur.kill && cur.kill.victim_id) || focusPlayer;
    if(!cur || !player) return;
    const round = cur.kill.round;
    const at = Math.round(tick);
    const box = document.createElement('div');
    box.className = 'dsec coachsec';
    box.innerHTML = '<h3>教练视角</h3><p class="hint">正在读取这一刻的分析…</p>';
    $('detail').prepend(box);
    try{
      const d = await j(`/api/analysis/${ID}/insight?round_number=${round}&tick=${at}&player=${encodeURIComponent(player)}`);
      if(only !== coachToken || !document.body.contains(box)) return;
      const focus = (d.focus || []).map(r => `<div class="read"><span class="impact">${esc(r.impact)}</span>`
        + `<b>${esc(r.claim)}</b><div class="why">${esc(r.why)}</div>`
        + `<div class="alt">另一种可能：${esc(r.alternative)}</div></div>`).join('');
      box.innerHTML = '<h3>教练视角</h3>'
        + `<p class="story">${esc(d.story || d.situation || '')}</p>`
        + (focus || '<p class="hint">这一刻没有够强的推断。</p>')
        + (d.question ? `<div class="q">${esc(d.question)}</div>` : '')
        + (d.unknowns && d.unknowns.length
            ? `<div class="unknowns">${d.unknowns.map(u => '· ' + esc(u)).join('<br>')}</div>` : '');
    }catch(error){
      if(only !== coachToken || !document.body.contains(box)) return;
      box.innerHTML = '<h3>教练视角</h3><p class="hint">这一刻没有可用的分析：' + esc(String(error.message || error)) + '</p>';
    }
  }

  function renderDetail(){"""
assert s.count(js_anchor) == 1
s = s.replace(js_anchor, js)

# 在每次刷新详情后补一次教练面板
call_anchor = "draw(); syncClock(); renderDetail(); syncSeek();"
assert s.count(call_anchor) == 2, s.count(call_anchor)
s = s.replace(call_anchor, "draw(); syncClock(); renderDetail(); syncSeek(); void renderCoach();")
p.write_text(s, encoding='utf-8')
print('awareness.html: coach panel added')
