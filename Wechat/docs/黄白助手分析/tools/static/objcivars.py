"""Read-only map of ObjC classes -> instance variables (name, type encoding, offset) for a chained-fixup arm64 Mach-O
main executable. Companion of objcmap.py (classes -> selectors).
usage: objcivars.py <binary> <out.tsv>   (rows: ClassName<TAB>ivarName<TAB>typeEncoding<TAB>offset ; summary on stdout)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, struct, mmap, subprocess, collections, time

path, outp = sys.argv[1], sys.argv[2]; t0 = time.time()
f = open(path, 'rb'); mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
segs = []; sects = {}
lines = subprocess.run(['otool', '-l', path], capture_output=True, text=True).stdout.split('\n')
i = 0
while i < len(lines):
    l = lines[i]
    if l.strip() == 'cmd LC_SEGMENT_64':
        segs.append((lines[i+2].split()[1], int(lines[i+3].split()[1], 16), int(lines[i+4].split()[1], 16), int(lines[i+5].split()[1], 0), int(lines[i+6].split()[1], 0))); i += 7; continue
    if l.strip().startswith('sectname '):
        sects[(lines[i+1].split()[1], l.split()[1])] = (int(lines[i+2].split()[1], 16), int(lines[i+3].split()[1], 16)); i += 4; continue
    i += 1
BASE = min(s[1] for s in segs if s[0] != '__PAGEZERO')
def off(vm):
    for name, va, vs, fo, fs in segs:
        if va <= vm < va + vs:
            if vm - va >= fs: raise ValueError('zero-fill')
            return vm - va + fo
    raise ValueError('outside')
def u32(vm): return struct.unpack_from('<I', mm, off(vm))[0]
def raw64(vm): return struct.unpack_from('<Q', mm, off(vm))[0]
def in_data(vm): return any(nm not in ('__PAGEZERO', '__LINKEDIT') and va <= vm < va + vs for nm, va, vs, fo, fs in segs)
def ptr(vm):
    try: r = raw64(vm)
    except (ValueError, struct.error): return None
    if r >> 63 & 1: return None                      # bind (symbolic): not a pointer we can follow on disk
    t = BASE + (r & ((1 << 36) - 1))
    return t if in_data(t) else None
def cstr(vm, n=300):
    if vm is None: return None
    try: o = off(vm)
    except ValueError: return None
    e = mm.find(b'\0', o, o + n)
    return mm[o:e].decode('utf-8', 'replace') if e > o else None
a, sz = sects[('__DATA', '__objc_classlist')] if ('__DATA', '__objc_classlist') in sects else sects[('__DATA_CONST', '__objc_classlist')]
nclass = nivar = 0
with open(outp, 'w', encoding='utf-8') as out:
    for k in range(sz // 8):
        c = ptr(a + 8 * k)
        if c is None: continue
        ro = ptr(c + 32)
        if ro is None: continue
        ro &= ~7
        name = cstr(ptr(ro + 24))
        if not name: continue
        nclass += 1
        lst = ptr(ro + 48)
        if lst is None: continue
        try:
            ec = u32(lst); cnt = u32(lst + 4)
        except (ValueError, struct.error): continue
        es = ec & 0xFFFC
        if cnt == 0 or cnt > 4000 or es != 32: continue
        for j in range(cnt):
            e = lst + 8 + j * es
            try:
                op = ptr(e); nmp = ptr(e + 8); tp = ptr(e + 16)
                o = (raw64(op) & 0xFFFFFFFF) if op is not None else -1      # low 32 bits are the byte offset
                nm = cstr(nmp); ty = cstr(tp)
            except (ValueError, struct.error): continue
            if not nm: continue
            out.write('%s\t%s\t%s\t%d\n' % (name, nm, ty or '', o)); nivar += 1
print('%s: classes %d, ivars %d -> %s  (%.0fs)' % (os.path.basename(path), nclass, nivar, outp, time.time() - t0))
