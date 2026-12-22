"""Build dst-address -> plaintext table from the write log (groups consecutive decrypted bytes, stops at NUL)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import json, collections
J = json.load(open(DEC + '/writes.json'))
w = collections.defaultdict(list)
for a, pc, v in J['w']: w[a] = (pc, v)
rows = []; cur = []; start = None; prev = None
for a in sorted(w):
    v = w[a][1]
    if prev is not None and a != prev + 1:
        if cur: rows.append((start, bytes(cur)))
        cur = []; start = None
    if start is None: start = a
    if v == 0:
        rows.append((start, bytes(cur))); cur = []; start = None; prev = a; continue
    cur.append(v); prev = a
if cur: rows.append((start, bytes(cur)))
out = []
for a, b in rows:
    try: s = b.decode('utf-8')
    except UnicodeDecodeError: continue
    if len(s) >= 2 and all(c.isprintable() for c in s): out.append((a, s))
with open(DEC + '/dec_strings.tsv', 'w', encoding='utf-8') as f:
    for a, s in out: f.write('0x%x\t%d\t%s\n' % (a, w[a][0], s))
print('plaintext strings (utf-8, printable, >=2 chars): %d | total bytes: %d | cjk: %d | with "http": %d | with ".php": %d' % (
    len(out), sum(len(s) for a, s in out), sum(1 for a, s in out if any('\u4e00' <= c <= '\u9fff' for c in s)),
    sum(1 for a, s in out if 'http' in s), sum(1 for a, s in out if '.php' in s)))
