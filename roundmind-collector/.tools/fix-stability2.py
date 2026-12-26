import pathlib
p = pathlib.Path('.tools/stability-check.py')
s = p.read_text(encoding='utf-8')
s = s.replace("'⚠ 波动≥差距'", "'[!] 波动≥差距'")
# 去重：同一 digest 只算一次
s = s.replace("""def collect(entries):
    out = []
    for entry in entries:""",
"""def collect(entries):
    out = []
    seen = set()
    for entry in entries:
        if entry['digest'] in seen:
            continue
        seen.add(entry['digest'])""")
p.write_text(s, encoding='utf-8')
print('fixed encoding + dedupe')
