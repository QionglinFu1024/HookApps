"""List code references (direct or via GOT) to any address in [start,end). usage: xrefrange.py <start_hex> <end_hex>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
lo, hi = int(sys.argv[1], 16), int(sys.argv[2], 16)
minpc = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0
ta, ts, to = db['sect']['__text']
words = struct.unpack_from('<%dI' % (ts // 4), data, to)
hits = []
page = [None] * 32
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
            v = page[rn]; page[rd] = (v + ((w >> 10) & 0xFFF)) if v is not None else None
            if page[rd] is not None and lo <= page[rd] < hi: hits.append((ta + 4 * n, page[rd], 'add'))
        continue
    if (w & 0xFFC00000) == 0xF9400000:
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 8
            if lo <= a < hi: hits.append((ta + 4 * n, a, 'ldr'))
            st = db['slots'].get(a)
            if st and st[0] == 'rebase' and lo <= st[1] < hi: hits.append((ta + 4 * n, st[1], 'GOT'))
        continue
    if (w & 0xFFC00000) == 0xB9400000:   # ldr Wt,[Xn,#imm]
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 4
            if lo <= a < hi: hits.append((ta + 4 * n, a, 'ldrw'))
        continue
hits = [h for h in hits if h[0] >= minpc]
for pc, a, how in hits[:50]:
    print('  code 0x%-8x -> 0x%-8x %-5s %s' % (pc, a, how, (plugdb.describe(db, a) or '')[:100]))
print('total refs into [0x%x,0x%x): %d' % (lo, hi, len(hits)))
