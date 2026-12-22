"""Feature-code references to decrypted strings (direct or via a pointer slot in __data), grouped by 64KB block.
Decryptor code is interleaved with feature code, so mask out the neighbourhoods of the decrypt instructions."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, collections, json
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
dec = set(db['dec']); slots = db['slots']
ta, ts, to = db['sect']['__text']
nw = ts // 4
mask = bytearray(nw)
pcs = sorted(set(pc for a, pc, v in json.load(open(DEC + '/writes.json'))['w']))
clusters = []; start = prev = pcs[0]
for pc in pcs[1:]:
    if pc - prev > 0x2000: clusters.append((start, prev)); start = pc
    prev = pc
clusters.append((start, prev))
print('decryptor code clusters: %d, covering %.1f MB of the %.1f MB text' % (len(clusters), sum(b - a for a, b in clusters) / 1e6, ts / 1e6))
for a, b in clusters:
    lo = max(0, (a - ta) // 4 - 16); hi = min(nw, (b - ta) // 4 + 16); mask[lo:hi] = b'\1' * (hi - lo)
words = struct.unpack_from('<%dI' % nw, data, to)
hits = []; page = [None] * 32
for n, w in enumerate(words):
    if mask[n]:
        page = [None] * 32; continue
    pc = ta + 4 * n
    if (w & 0x9F000000) == 0x90000000:
        rd = w & 31
        if rd < 31:
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
            if imm & (1 << 20): imm -= (1 << 21)
            page[rd] = (pc & ~0xFFF) + (imm << 12)
        continue
    if (w & 0xFF800000) == 0x91000000:
        rn = (w >> 5) & 31; rd = w & 31
        if rn < 31 and rd < 31:
            page[rd] = (page[rn] + ((w >> 10) & 0xFFF)) if page[rn] is not None else None
            if page[rd] in dec: hits.append((pc, page[rd], 'add'))
        continue
    if (w & 0xFFC00000) == 0xF9400000:
        rn = (w >> 5) & 31
        if rn < 31 and page[rn] is not None:
            a = page[rn] + ((w >> 10) & 0xFFF) * 8
            if a in dec: hits.append((pc, a, 'ldr'))
            st = slots.get(a)
            if st and st[0] == 'rebase' and st[1] in dec: hits.append((pc, st[1], 'slot'))
        continue
by = collections.defaultdict(list)
for pc, a, how in hits: by[a >> 16].append((pc, a, how))
print('feature-code refs to decrypted strings: %d, covering %d distinct strings, in %d blocks' % (len(hits), len({a for pc, a, how in hits}), len(by)))
json.dump(hits, open(DEC + '/dec_xrefs.json', 'w'))
if len(sys.argv) > 1:
    lo, hi = int(sys.argv[1], 16), int(sys.argv[2], 16)
    for pc, a, how in sorted(hits):
        if lo <= a < hi: print('  code 0x%-8x -> 0x%-8x %-4s %r' % (pc, a, how, db['dec'][a][:80]))
