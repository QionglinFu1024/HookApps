"""Find ADRP instructions whose page is inside an address range; print pc, register and the function it belongs to.
usage: adrpxref.py <lo_hex> <hi_hex>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, bisect
sys.path.insert(0, STATIC); import plugdb
db = plugdb.load(); data = db['data']
lo = int(sys.argv[1], 16); hi = int(sys.argv[2], 16)
starts = [int(x, 16) for x in open(DEC + '/fstarts.txt').read().split()]
a, s, o = db['sect']['__text']
hits = []
for k in range(0, s, 4):
    w = struct.unpack_from('<I', data, o + k)[0]
    if w & 0x9F000000 != 0x90000000: continue
    pc = a + k
    imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
    if imm & (1 << 20): imm -= 1 << 21
    page = (pc & ~0xFFF) + (imm << 12)
    if lo <= page < hi: hits.append((pc, w & 31, page))
print('%d adrp sites in [0x%x, 0x%x)' % (len(hits), lo, hi))
funcs = {}
for pc, rd, page in hits:
    f = starts[bisect.bisect_right(starts, pc) - 1]; funcs.setdefault(f, []).append((pc, rd))
for f in sorted(funcs):
    print('func 0x%x: %d sites; first pcs: %s' % (f, len(funcs[f]), ' '.join('%x' % h[0] for h in funcs[f][:6])))
