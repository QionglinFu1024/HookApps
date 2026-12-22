"""Every WeChat / system class the plugin looks up with objc_getClass, read from the statically decrypted image, and whether
8.0.80 / 8.0.81 still have that class.
usage: refclasses.py <objcmap_8.0.80.tsv> <objcmap_8.0.81.tsv> <out.tsv>
Reads data/dec/HB.emulated3.dylib (both string schemes decrypted) and the emulator's import table."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, struct, collections
_s.path.insert(0, EMU); import sim
from hbemu import *
from capstone import *

def stubmap(E):
    """plugin __stubs entry -> imported symbol name"""
    a, s, _ = E.sect['__stubs']; out = {}
    code = bytes(E.uc.mem_read(BASE + a, s))
    for k in range(0, s - 11, 12):
        w1, w2 = struct.unpack_from('<II', code, k)
        if (w1 & 0x9F000000) != 0x90000000 or (w2 & 0xFFC00000) != 0xF9400000: continue
        imm = (((w1 >> 5) & 0x7FFFF) << 2) | ((w1 >> 29) & 3)
        if imm & (1 << 20): imm -= 1 << 21
        slot = ((a + k) & ~0xFFF) + (imm << 12) + ((w2 >> 10) & 0xFFF) * 8
        v = struct.unpack('<Q', E.uc.mem_read(BASE + slot, 8))[0]
        if v in E.stubs: out[a + k] = E.stubs[v]
    return out

def run(img):
    S = sim.Sim(); E = S.E
    sm = stubmap(E); want = {a for a, n in sm.items() if n in ('objc_getClass', 'objc_getMetaClass')}
    a, sz, _ = E.sect['__text']
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    page = None; addr = None; found = []
    for i in md.disasm(bytes(E.uc.mem_read(BASE + a, sz)), a):
        m = i.mnemonic; o = i.op_str
        if m == 'bl':
            t = int(o.lstrip('#'), 16)
            if t in want and addr is not None:
                e = img.find(b'\0', addr, addr + 256)
                found.append((i.address, addr, 'objc_getMetaClass' if sm[t] == 'objc_getMetaClass' else 'objc_getClass', img[addr:e].decode('utf-8', 'replace') if e > addr else ''))
            page = addr = None; continue
        if m == 'blr': page = addr = None; continue
        x = re.match(r'^x0, #(0x[0-9a-f]+)$', o)
        if m == 'adrp' and x: page = int(x.group(1), 16); addr = None; continue
        x = re.match(r'^x0, x0, #(0x[0-9a-f]+)$', o)
        if m == 'add' and x and page is not None: addr = page + int(x.group(1), 16); continue
        if o.startswith(('x0,', 'w0, ')) or o.startswith('x0,'): page = addr = None
    return found

IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
def classes_of(path):
    c = set()
    for l in open(path, encoding='utf-8', errors='replace'):
        c.add(l.split('\t', 1)[0])
    return c

if __name__ == '__main__':
    img = open(os.path.join(DEC, 'HB.emulated3.dylib'), 'rb').read()
    found = run(img)
    c80, c81 = classes_of(sys.argv[1]), classes_of(sys.argv[2])
    cnt = collections.Counter(n for _, _, _, n in found)
    rows = []
    for n, k in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])):
        ident = bool(IDENT.match(n))
        rows.append((n, k, 'Y' if n in c80 else 'N', 'Y' if n in c81 else 'N', 'ok' if ident else 'NOT-AN-IDENTIFIER',
                     ' '.join('%x' % pc for pc, _, _, m in found if m == n)))
    with open(sys.argv[3], 'w', encoding='utf-8') as f:
        f.write('类名\t出现次数\t8.0.80有\t8.0.81有\t格式\t调用点\n')
        for r in rows: f.write('\t'.join(str(x) for x in r) + '\n')
    ident = [n for n in cnt if IDENT.match(n)]
    print('objc_getClass sites: %d, distinct names: %d, identifier-shaped: %d, not identifier-shaped: %d' % (len(found), len(cnt), len(ident), len(cnt) - len(ident)))
    wx = [n for n in ident if n in c80]
    print('in WeChat 8.0.80: %d ; of those still in 8.0.81: %d' % (len(wx), sum(1 for n in wx if n in c81)))
    print('gone in 8.0.81:', ', '.join(sorted(n for n in wx if n not in c81)) or '(none)')
    other = sorted(n for n in ident if n not in c80)
    print('not WeChat classes (system or other frameworks): %d' % len(other))
    bad = sorted(n for n in cnt if not IDENT.match(n))
    print('sample of non-identifier lookups (%d):' % len(bad))
    for n in bad[:12]: print('   %r x%d' % (n[:60], cnt[n]))
