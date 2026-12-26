import pathlib
p = pathlib.Path('collector/tactics.html')
s = p.read_text(encoding='utf-8')
s = s.replace("var host = document.querySelector('.col-players .pane') || document.getElementById('players');",
              "var host = document.getElementById('playerlist');")
s = s.replace("if (document.querySelector('#players .plcard') || document.querySelector('#players .player')){",
              "if (document.querySelector('#playerlist .plcard') || document.querySelector('#playerlist .player')){")
p.write_text(s, encoding='utf-8')
print('selectors fixed')
