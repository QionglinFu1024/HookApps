"""Find direct callers (bl / b) of an address. usage: callers.py <addr_hex> [...]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, collections
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
targets = [int(a, 16) for a in sys.argv[1:]]
ta, ts, to = db['sect']['__text']
words = struct.unpack_from('<%dI' % (ts // 4), data, to)
hits = collections.defaultdict(list)
tset = set(targets)
for n, w in enumerate(words):
    if (w & 0x7C000000) == 0x14000000:
        imm = w & 0x3FFFFFF
        if imm & (1 << 25): imm -= (1 << 26)
        t = ta + 4 * n + imm * 4
        if t in tset: hits[t].append((ta + 4 * n, 'bl' if w >> 31 & 1 else 'b'))
starts = db['_starts'] if '_starts' in db else None
for t in targets:
    hs = hits.get(t, [])
    print('0x%x %s\n   callers: %s' % (t, db['imps'].get(t, ''), ' '.join('%s@0x%x' % (k, pc) for pc, k in hs[:20]) or '(none)'))
