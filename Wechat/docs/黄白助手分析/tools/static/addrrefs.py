"""Everything that refers to an address: pointer slots holding it, adrp+add / ldr code building it. usage: addrrefs.py <addr_hex> [...]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, collections
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
targets = [int(a, 16) for a in sys.argv[1:]]; tset = set(targets)
slots = collections.defaultdict(list)
for a, (k, t) in db['slots'].items():
    if k == 'rebase' and t in tset: slots[t].append(a)
ta, ts, to = db['sect']['__text']
words = struct.unpack_from('<%dI' % (ts // 4), data, to)
code = collections.defaultdict(list); page = [None] * 32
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
        if rn < 31 and rd < 31:
            page[rd] = (page[rn] + ((w >> 10) & 0xFFF)) if page[rn] is not None else None
            if page[rd] in tset: code[page[rd]].append((ta + 4 * n, 'adrp+add'))
        continue
    if (w & 0xFFC00000) == 0xF9400000:
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 8
            if a in tset: code[a].append((ta + 4 * n, 'adrp+ldr'))
        continue
for t in targets:
    print('0x%x  %s' % (t, db['imps'].get(t, '')))
    print('   pointer slots holding it: %s' % (' '.join('0x%x' % a for a in slots[t][:12]) or '(none)'))
    print('   code building the address: %s' % (' '.join('%s@0x%x' % (k, pc) for pc, k in code[t][:12]) or '(none)'))
    for a in slots[t][:6]:
        rs = [pc for pc in range(0, 4)]
