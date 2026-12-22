"""List the methods of one ObjC class in a chained-fixup arm64 Mach-O main executable, with type encodings and IMP
addresses (so a method body can be disassembled afterwards). Also lists super class and member variables.
usage: objcimp.py <binary> <ClassName> [selector-substring]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, mmap, subprocess

path, want = sys.argv[1], sys.argv[2]; sub = sys.argv[3] if len(sys.argv) > 3 else ''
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
    if r >> 63 & 1: return None
    t = BASE + (r & ((1 << 36) - 1))
    return t if in_data(t) else None
def cstr(vm, n=400):
    if vm is None: return None
    try: o = off(vm)
    except ValueError: return None
    e = mm.find(b'\0', o, o + n)
    return mm[o:e].decode('utf-8', 'replace') if e > o else None
a, sz = sects[('__DATA', '__objc_classlist')] if ('__DATA', '__objc_classlist') in sects else sects[('__DATA_CONST', '__objc_classlist')]
found = None
for k in range(sz // 8):
    c = ptr(a + 8 * k)
    if c is None: continue
    ro = ptr(c + 32)
    if ro is None: continue
    if cstr(ptr((ro & ~7) + 24)) == want: found = (c, ro & ~7); break
if not found: print('class %s not found in %s' % (want, path)); sys.exit(1)
c, ro = found
sup = ptr(c + 8); sname = cstr(ptr((ptr(sup + 32) & ~7) + 24)) if sup else None
print('class %s  (object 0x%x, ro 0x%x)  superclass: %s  instance size %d' % (want, c, ro, sname, u32(ro + 8)))
def methods(lst, kind):
    if lst is None: return
    try: ec = u32(lst); cnt = u32(lst + 4)
    except (ValueError, struct.error): return
    es = ec & 0xFFFC
    if cnt == 0 or cnt > 20000 or es not in (12, 24): return
    for k in range(cnt):
        ent = lst + 8 + k * es
        if ec & 0x80000000:
            rel = struct.unpack_from('<i', mm, off(ent))[0]
            name_vm = ent + (rel & ~1) if rel & 1 else ptr(ent + rel)
            trel = struct.unpack_from('<i', mm, off(ent + 4))[0]; irel = struct.unpack_from('<i', mm, off(ent + 8))[0]
            types = cstr(ent + 4 + trel) if trel else None; imp = ent + 8 + irel
        else:
            name_vm = ptr(ent); types = cstr(ptr(ent + 8)); imp = raw64(ent + 16)
        n = cstr(name_vm)
        if n and sub in n: print('  %s 0x%x  %s   %s' % (kind, imp - BASE, n, types or ''))
print('instance methods:'); methods(ptr(ro + 32), '-')
print('class methods:'); methods(ptr((ptr(ptr(c) + 32) & ~7) + 32), '+')
lst = ptr(ro + 48)
if lst is not None:
    es = u32(lst) & 0xFFFC; cnt = u32(lst + 4)
    if es == 32:
        print('ivars:')
        for j in range(cnt):
            e = lst + 8 + j * es
            print('  %-40s %-28s offset %d' % (cstr(ptr(e + 8)) or '', cstr(ptr(e + 16)) or '', raw64(ptr(e)) & 0xFFFFFFFF if ptr(e) is not None else -1))
