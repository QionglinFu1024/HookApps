"""Find code references (adrp+add / adrp+ldr) to given addresses. usage: xrefs.py <addr_hex> [...]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
ta, ts, to = db['sect']['__text']
words = struct.unpack_from('<%dI' % (ts // 4), data, to)
targets = set(int(a, 16) for a in sys.argv[1:])
hits = {t: [] for t in targets}
page = [None] * 32
for n, w in enumerate(words):
    if (w & 0x9F000000) == 0x90000000:
        rd = w & 31
        if rd < 31:
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
            if imm & (1 << 20): imm -= (1 << 21)
            page[rd] = ((ta + 4 * n) & ~0xFFF) + (imm << 12)
        continue
    if (w & 0xFF800000) == 0x91000000:            # add Xd, Xn, #imm
        rn = (w >> 5) & 31; rd = w & 31
        if rn < 31 and rd < 31:
            v = page[rn]
            page[rd] = (v + ((w >> 10) & 0xFFF)) if v is not None else None
        continue
    if (w & 0xFFC00000) == 0xF9400000:            # ldr Xt, [Xn, #imm] (64-bit)
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 8
            if a in hits: hits[a].append(ta + 4 * n)
            st = db['slots'].get(a)                 # global data is often reached through a GOT slot that points at it
            if st and st[0] == 'rebase' and st[1] in hits: hits[st[1]].append((ta + 4 * n) | (1 << 63))
        continue
for t in sorted(targets):
    refs = hits[t]
    print('0x%x  %s\n   refs: %s' % (t, (plugdb.describe(db, t) or '')[:110], ' '.join(('viaGOT@0x%x' % (r & ~(1 << 63))) if r >> 63 else ('0x%x' % r) for r in refs[:12]) or '(none)'))
