"""Find the code that loads given selectors (through their selref slots). usage: selxref.py <selector> [...]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, collections
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
want = set(sys.argv[1:])
slot_of = collections.defaultdict(list)
for a, (k, t) in db['slots'].items():
    if k == 'rebase':
        s = db['cstr'](t, 120)
        if s in want: slot_of[s].append(a)
ta, ts, to = db['sect']['__text']
words = struct.unpack_from('<%dI' % (ts // 4), data, to)
targets = {a: s for s, lst in slot_of.items() for a in lst}
hits = collections.defaultdict(list); page = [None] * 32
for n, w in enumerate(words):
    if (w & 0x9F000000) == 0x90000000:
        rd = w & 31
        if rd < 31:
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
            if imm & (1 << 20): imm -= (1 << 21)
            page[rd] = ((ta + 4 * n) & ~0xFFF) + (imm << 12)
        continue
    if (w & 0xFF800000) == 0x91000000:
        rn = (w >> 5) & 31; rd = w & 31
        if rn < 31 and rd < 31: page[rd] = (page[rn] + ((w >> 10) & 0xFFF)) if page[rn] is not None else None
        continue
    if (w & 0xFFC00000) == 0xF9400000:
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 8
            if a in targets: hits[targets[a]].append(ta + 4 * n)
        continue
for s in sys.argv[1:]:
    pcs = hits.get(s, [])
    imps = sorted(db['imps'][a] for a in pcs if a in db['imps'])
    print('%s\n   selref slots: %s | loaded at: %s\n   inside methods: %s' % (s, ' '.join('0x%x' % a for a in slot_of.get(s, [])) or '(none)', ' '.join('0x%x' % p for p in pcs[:14]) or '(none)', imps[:10] or '-'))
