"""Per-byte view of one statically decrypted string: which write produced each byte, and the code around bytes that
look wrong (no write recorded, or the byte is not text).  usage: dbgstr.py <objc_getClass site pc hex> [context instructions]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, pickle, re, collections
_s.path.insert(0, EMU); import sim, refclasses
from hbemu import *
from capstone import *
site = int(sys.argv[1], 16); ctx = int(sys.argv[2]) if len(sys.argv) > 2 else 14
img = open(os.path.join(DEC, 'HB.emulated3.dylib'), 'rb').read()
start = open(os.path.join(DEC, 'HB.emulated.dylib'), 'rb').read()
wr = pickle.load(open(os.path.join(DEC, 'decrypt3_writes.pkl'), 'rb'))
by = collections.defaultdict(list)
for w in wr: by[w[1]].append(w)
S = sim.Sim(); E = S.E; md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
a, sz, _ = E.sect['__text']; code = bytes(E.uc.mem_read(BASE + a, sz))
def dis(lo, n):
    return ['%x: %-7s %s' % (i.address, i.mnemonic, i.op_str) for i in md.disasm(code[lo - a:lo - a + 4 * n], lo)]
for pc, addr, kind, name in refclasses.run(img):
    if pc != site: continue
    e = img.find(b'\0', addr, addr + 120)
    print('site %x: string at %x, %d bytes: %r' % (pc, addr, e - addr, img[addr:e]))
    print('cipher (start image): %s' % start[addr:e].hex(' '))
    prevpc = None
    for k in range(e - addr):
        dst = addr + k; b = img[dst]; recs = by.get(dst, [])
        r = recs[0] if recs else None
        txt = chr(b) if 32 <= b < 127 else '\\x%02x' % b
        flag = '' if (32 <= b < 127) else '   <== not text'
        print('  +%d %x %s  %s%s' % (k, dst, txt, ('src %s key %08x size %d pc %x' % ('%x' % r[0] if r[0] is not None else '-', r[3], r[2], r[4])) if r else 'NO WRITE', flag))
        if (r is None or not (32 <= b < 127)):
            lo = (prevpc + 4) if prevpc else site - 4 * ctx
            if r: hi = r[4] + 4
            else:
                nxt = by.get(dst + 1) or by.get(dst + 2)
                hi = (nxt[0][4] - 4 * 4) if nxt else site
            print('     code %x..%x:' % (lo, hi))
            for l in dis(lo, max(0, (hi - lo) // 4)): print('        ', l)
        if r: prevpc = r[4]
