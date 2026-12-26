import pathlib
p = pathlib.Path('collector/tactics.html')
s = p.read_text(encoding='utf-8')
old = "    host.appendChild(box);"
new = "    host.insertBefore(box, host.firstChild);   // 置顶，避免要滚到底才看见"
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('risk block now prepended')
