import pathlib
p = pathlib.Path('tests/test_death_review.py')
s = p.read_text(encoding='utf-8')
s = s.replace("    assert '背对凶手' in review['story']", "    assert '背对着凶手' in review['story']")
p.write_text(s, encoding='utf-8')
print('test wording fixed')
