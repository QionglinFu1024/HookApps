"""Summarise one page of session messages: cursor, user messages, and assistant/user lines matching keywords.
usage: sesspage.py <page.json> [keyword ...]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import json, sys
d = json.load(open(sys.argv[1], encoding='utf-8'))
msgs = d.get('messages', [])
print('KEYS:', sorted(k for k in d.keys() if k not in ('session', 'messages')), '| nextCursor:', repr(d.get('nextCursor'))[:60], '| messages:', len(msgs))
kws = sys.argv[2:] or ['网络请求']
for i, m in enumerate(msgs):
    t = (m.get('text') or '').strip()
    role = m.get('role')
    if role == 'user' and t:
        print('  [U %d] %s' % (i, t.replace('\n', ' ')[:260]))
    elif role == 'assistant' and t and any(k in t for k in kws):
        hit = [k for k in kws if k in t]
        pos = min(t.index(k) for k in hit)
        print('  [A %d] …%s…' % (i, t[max(0, pos - 160):pos + 320].replace('\n', ' ')))
