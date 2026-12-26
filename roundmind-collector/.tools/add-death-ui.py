"""Show the death review inside the awareness page's coach panel.

When a moment is selected, the coach panel already explains the two seconds before
the death. This adds the other half a coach wants: the four recorded factors of the
death itself.
"""
import pathlib

p = pathlib.Path(__file__).resolve().parents[1] / 'collector' / 'awareness.html'
s = p.read_text(encoding='utf-8')

# 1) CSS
css_anchor = "  .coachsec .unknowns{"
css = """  .deathsec{margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}
  .deathsec .dstory{font-size:12px;line-height:1.75;color:var(--txt);margin:0 0 9px}
  .deathsec .dfac{display:flex;gap:8px;font-size:11.5px;line-height:1.6;padding:2px 0}
  .deathsec .dfac b{color:var(--teal);font-weight:600;min-width:34px}
  .deathsec .dfac span{color:var(--dim)}
  .deathsec .dfac.unrel b{color:#f59e0b}
  .coachsec .unknowns{"""
assert s.count(css_anchor) == 1
s = s.replace(css_anchor, css)

# 2) renderCoach: 并行拉取 insight + deaths，并渲染死亡回看
old = """      const d = await j(`/api/analysis/${ID}/insight?round_number=${round}&tick=${at}&player=${encodeURIComponent(player)}`);
      if(only !== coachToken || !document.body.contains(box)) return;"""
new = """      const [d, deathData] = await Promise.all([
        j(`/api/analysis/${ID}/insight?round_number=${round}&tick=${at}&player=${encodeURIComponent(player)}`),
        j(`/api/analysis/${ID}/deaths?round_number=${round}`).catch(() => ({deaths: []})),
      ]);
      if(only !== coachToken || !document.body.contains(box)) return;
      const death = (deathData.deaths || []).find(x => Math.abs(x.tick - cur.kill.tick) <= 4);
      const deathHtml = death ? '<div class="deathsec">'
        + '<h3 style="margin-bottom:8px">这一枪怎么死的</h3>'
        + `<p class="dstory">${esc(death.story)}</p>`
        + (death.factors || []).map(f => `<div class="dfac${f.kind === 'geometry-unreliable' ? ' unrel' : ''}">`
            + `<b>${esc(f.factor)}</b><span>${esc(f.value)}</span></div>`).join('')
        + '</div>' : '';"""
assert s.count(old) == 1
s = s.replace(old, new)

old2 = """        + (d.unknowns && d.unknowns.length
            ? `<div class="unknowns">${d.unknowns.map(u => '· ' + esc(u)).join('<br>')}</div>` : '');"""
new2 = """        + (d.unknowns && d.unknowns.length
            ? `<div class="unknowns">${d.unknowns.map(u => '· ' + esc(u)).join('<br>')}</div>` : '')
        + deathHtml;"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
p.write_text(s, encoding='utf-8')
print('death review wired into the coach panel')
