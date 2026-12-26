import json, pathlib
root = pathlib.Path('.tools')
first = json.loads((root / 'pro-digests.json').read_text(encoding='utf-8'))
second = json.loads((root / 'pro-digests-2.json').read_text(encoding='utf-8'))
merged = {e['digest']: e for e in first}
for e in second:
    merged[e['digest']] = e
(root / 'pro-digests.json').write_text(json.dumps(list(merged.values()), ensure_ascii=False, indent=1), encoding='utf-8')
print('职业 demo 清单:', len(merged), '份')
