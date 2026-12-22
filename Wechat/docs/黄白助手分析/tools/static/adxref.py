"""Which functions reference given selectors / class names / strings - by scanning the code for the address computations
(adrp + add / ldr) instead of following data flow. The function index loses references inside flattened functions
(selectors passed through stack slots); this scan does not.
usage: adxref.py <name> [more names...]      (a selector, a class name used with objc_getClass, any C string, or 0xADDRESS)
A 0xADDRESS is matched against b / bl targets and adrp + add address computations: who calls the function or takes its address.
env: MAXF=<max functions printed per name (default 40)>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys, struct, bisect, pickle

def sect(raw, want):
    """(offset, size) of a section in a Mach-O image loaded from bytes"""
    ncmds = struct.unpack_from('<I', raw, 16)[0]; off = 32
    for _ in range(ncmds):
        cmd, csize = struct.unpack_from('<II', raw, off)
        if cmd == 0x19:
            nsects = struct.unpack_from('<I', raw, off + 64)[0]; so = off + 72
            for _ in range(nsects):
                sn = raw[so:so + 16].rstrip(b'\0').decode(); ssize, fofs = struct.unpack_from('<QI', raw, so + 40)
                if sn == want: return fofs, ssize
                so += 80
        off += csize
    return None

def cells(raw, sn):
    """chained-fixup pointer cells of a section: cell offset -> target offset in the image"""
    r = sect(raw, sn)
    if not r: return {}
    a, s = r; out = {}
    for o in range(a, a + s, 8):
        v = struct.unpack_from('<Q', raw, o)[0]
        if v & (1 << 63): continue                       # a bind, not a pointer into this image
        t = v & 0xFFFFFFFFF
        if t: out[o] = t
    return out

def find_all(data, needle):
    out = []; i = data.find(needle)
    while i >= 0: out.append(i); i = data.find(needle, i + 1)
    return out

def scan(code, base, wanted, window=48):
    """functions (given as (start, name) list) whose code computes an address in `wanted`"""
    n = len(code) // 4; words = struct.unpack_from('<%dI' % n, code, 0)
    pages = {}; stamps = {}; hits = {}
    for i, op in enumerate(words):
        k = op >> 24
        if k == 0x90 or k == 0xB0 or (op & 0x9F000000) == 0x90000000:          # adrp
            if (op & 0x9F000000) != 0x90000000: continue
            rd = op & 31; immlo = (op >> 29) & 3; immhi = (op >> 5) & 0x7FFFF
            imm = (immhi << 2) | immlo
            if imm & (1 << 20): imm -= 1 << 21
            pages[rd] = (((base + 4 * i) & ~0xFFF) + (imm << 12)); stamps[rd] = i
            continue
        if (op & 0xFF800000) == 0x91000000:                                     # add (immediate), 64-bit
            rn = (op >> 5) & 31
            if rn not in pages or i - stamps[rn] > window: continue
            t = pages[rn] + (((op >> 10) & 0xFFF) << (12 if (op >> 22) & 1 else 0))
        elif (op & 0xFFC00000) == 0xF9400000:                                  # ldr (unsigned offset), 64-bit
            rn = (op >> 5) & 31
            if rn not in pages or i - stamps[rn] > window: continue
            t = pages[rn] + ((op >> 10) & 0xFFF) * 8
        elif (op & 0x7C000000) == 0x14000000:                                  # b / bl: the target itself
            t = (base + 4 * i) + (((op & 0x3FFFFFF) << 6) >> 4) * 4 if (op & 0x3FFFFFF) & (1 << 25) == 0 else None
            if t is None: t = (base + 4 * i) + (((op & 0x3FFFFFF) - (1 << 26)) << 2)
        else: continue
        if t in wanted: hits.setdefault(wanted[t], []).append(base + 4 * i)
    return hits

if __name__ == '__main__':
    names = sys.argv[1:]
    img = open(os.path.join(DEC, 'HB.emulated3.dylib'), 'rb').read()      # strings decrypted
    raw = open(PLUGIN, 'rb').read()                                       # original file: pointer cells intact
    t = sect(img, '__text'); starts = [int(x, 16) for x in open(os.path.join(DEC, 'fstarts.txt')).read().split()]
    fname = pickle.load(open(os.path.join(DEC, 'fnames.pkl'), 'rb'))
    selrefs = cells(raw, '__objc_selrefs'); clsrefs = cells(raw, '__objc_classrefs')
    def classname(off):
        try:
            ro = struct.unpack_from('<Q', img, off + 32)[0] & ~7 & 0xFFFFFFFFF
            p = struct.unpack_from('<Q', img, ro + 24)[0] & 0xFFFFFFFFF
            return img[p:img.index(b'\0', p)].decode('utf-8', 'replace')
        except Exception: return None
    refcells = {}                                                          # target string offset -> [(cell offset, kind)]
    for o, tgt in selrefs.items(): refcells.setdefault(tgt, []).append((o, 'selref'))
    for o, tgt in clsrefs.items():
        cn = classname(tgt)
        if cn: refcells.setdefault('class:' + cn, []).append((o, 'classref'))
    for name in names:
        want = {}
        if name.startswith('0x'):                                                   # a function / address: who branches to it or takes its address
            want[int(name, 16)] = name
            heads = []
        else:
                        heads = [a for a in find_all(img, name.encode() + b'\0') if a == 0 or img[a - 1:a] == b'\0']   # C strings equal to the name
        for a in heads: want[a] = name                                                 # used directly (objc_getClass / NSClassFromString)
        for a in heads:
            for (o, kind) in refcells.get(a, []): want[o] = name                       # selector reference / class reference cell
        for (o, kind) in refcells.get('class:' + name, []): want[o] = name
        if not want: print('== %s: not found' % name); continue
        hits = scan(img[t[0]:t[0] + t[1]], t[0], want)
        out = []
        for name_, addrs in hits.items():
            fs = sorted(set(starts[max(0, bisect.bisect_right(starts, a) - 1)] for a in addrs))
            for f in fs: out.append((f, len([a for a in addrs if starts[max(0, bisect.bisect_right(starts, a) - 1)] == f])))
        print('== %s: %d reference point(s) in %s, referenced from %d function(s)' % (name, len(want), ' '.join('%x' % a for a in sorted(want))[:120], len(out)))
        for f, cnt in sorted(out)[:int(os.environ.get('MAXF', '40'))]:
            print('   %x  %s  (%d)' % (f, ' | '.join(fname.get(f, []))[:100] or '(anonymous)', cnt))
