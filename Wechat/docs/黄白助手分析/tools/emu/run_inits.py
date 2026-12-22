"""Run the 28 module constructors under emulation and report what each one does to the data segment."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, time, struct, collections
sys.path.insert(0, EMU); from hbemu import *
E = Emu()
print('image 0x%x bytes, %d fixups, %d imports, %d init funcs' % (E.total, E.nfix, len(E.stubs), len(E.inits)))
before = {s: E.data(s)[0] for s in ('__data', '__const', '__DATA_CONST') if s in E.sect}
only = [int(a, 16) for a in sys.argv[1:]]
for i, f in enumerate(E.inits):
    if only and f not in only: continue
    E.calls = {}
    r = E.run(f, args=(0, 0, 0), count=150_000_000, timeout=90)
    ch = {}
    for s, b0 in before.items():
        b1 = E.data(s)[0]; d = [k for k in range(0, len(b0), 4096) if b0[k:k+4096] != b1[k:k+4096]]
        ch[s] = len(d); before[s] = b1
    top = ', '.join('%s×%d' % (s.lstrip('_'), n) for s, n in sorted(E.calls.items(), key=lambda kv: -kv[1])[:9])
    print('init[%2d] 0x%-8x err=%-26s pc=0x%-8x %5ss  changed pages: %s  calls: %s' % (i, f, r['err'] or 'ok', r['pc'], r['secs'], ch, top[:330]))
    sys.stdout.flush()
E.uc.mem_write(0, b'') if False else None
img = bytearray(E.raw)
for name, vmaddr, vmsize, fileoff, filesize in E.segs:
    if filesize: img[fileoff:fileoff + filesize] = bytes(E.uc.mem_read(BASE + vmaddr, filesize))
open(DEC + '/HB.emulated.dylib', 'wb').write(img)
print('wrote data/dec/HB.emulated.dylib')
