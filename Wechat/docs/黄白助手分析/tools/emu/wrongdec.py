"""Show where the static decryption disagrees with the emulated truth. usage: wrongdec.py [n]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, pickle, collections
truth = pickle.load(open(DEC + '/truth.pkl', 'rb'))
start = open(DEC + '/HB.emulated.dylib', 'rb').read()
wr = pickle.load(open(DEC + '/decrypt3_writes.pkl', 'rb'))
by = collections.defaultdict(list)
for w in wr: by[w[1]].append(w)
wrong = sorted(a for a in truth if a != start[a] and a in by)      # addresses the emulator changed and the scanner also wrote
img = open(DEC + '/HB.emulated3.dylib', 'rb').read()
wrong = [a for a in truth if img[a] != truth[a] and any(a in range(w[1], w[1] + w[2]) for w in by.get(a, []))]
n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
# group consecutive
groups = []
for a in wrong:
    if groups and a == groups[-1][-1] + 1: groups[-1].append(a)
    else: groups.append([a])
print('wrong groups:', len(groups), 'bytes', len(wrong))
for g in groups[:n]:
    lo, hi = g[0], g[-1] + 1
    # truth string around
    s = lo
    while s > lo - 40 and truth.get(s - 1, start[s - 1]) not in (0,): s -= 1
    e = hi
    while e < hi + 60 and truth.get(e, start[e]) != 0: e += 1
    ts = bytes(truth.get(x, start[x]) for x in range(s, e)); fs = bytes(truth.get(x, start[x]) for x in range(lo, hi))
    print('--- %x-%x  truth string [%x]: %r  | static gives %r' % (lo, hi, s, ts.decode('utf-8', 'replace')[:70], bytes(img[x] for x in range(lo, hi))))
    seen = set()
    for a in range(lo, hi):
        for w in by.get(a, []):
            if w[4] in seen: continue
            seen.add(w[4]); print('     pc %x: src %s dst %x size %d key %x' % (w[4], '%x' % w[0] if w[0] is not None else '-', w[1], w[2], w[3]))
