"""Read-only map of ObjC classes -> selectors (instance + class methods, incl. categories and inheritance)
for a chained-fixup arm64 Mach-O main executable.
usage: objcmap.py <binary> <out.tsv>   (writes: ClassName<TAB>I|C<TAB>selector ; plus a summary on stdout)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, mmap, re, subprocess, collections
path, outp = sys.argv[1], sys.argv[2]
f = open(path, 'rb'); mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
segs = []; sects = {}
cur = None
lines = subprocess.run(['otool', '-l', path], capture_output=True, text=True).stdout.split('\n')
i = 0
while i < len(lines):
    l = lines[i]
    if l.strip() == 'cmd LC_SEGMENT_64':
        name = lines[i+2].split()[1]; vmaddr = int(lines[i+3].split()[1], 16); vmsize = int(lines[i+4].split()[1], 16)
        fileoff = int(lines[i+5].split()[1], 0); filesize = int(lines[i+6].split()[1], 0)   # these two are decimal
        segs.append((name, vmaddr, vmsize, fileoff, filesize)); i += 7; continue
    if l.strip().startswith('sectname '):
        sname = l.split()[1]; segname = lines[i+1].split()[1]; addr = int(lines[i+2].split()[1], 16); size = int(lines[i+3].split()[1], 16)
        sects[(segname, sname)] = (addr, size); i += 4; continue
    i += 1
BASE = min(s[1] for s in segs if s[0] != '__PAGEZERO'); TOP = max(s[1] + s[2] for s in segs)
def off(vm):
    for name, va, vs, fo, fs in segs:
        if va <= vm < va + vs:
            if vm - va >= fs: raise ValueError('vm 0x%x in zero-fill of %s' % (vm, name))
            return vm - va + fo
    raise ValueError('vm 0x%x outside image' % vm)
def u32(vm): return struct.unpack_from('<I', mm, off(vm))[0]
def u64(vm): return struct.unpack_from('<Q', mm, off(vm))[0]
def in_data(vm):
    # only pointers into __TEXT / __DATA* are ObjC pointers on disk; __LINKEDIT / __PAGEZERO are not
    return any(nm != '__PAGEZERO' and nm != '__LINKEDIT' and va <= vm < va + vs for nm, va, vs, fo, fs in segs)
def ptr(vm):
    try: raw = u64(vm)
    except (ValueError, struct.error): return None
    if raw >> 63 & 1: return None            # bind (symbolic): not an ObjC pointer we can follow on disk
    t = BASE + (raw & ((1 << 36) - 1))      # chained-fixup rebase (64_OFFSET): low 36 bits = offset from image base
    return t if in_data(t) else None
def cstr(vm, n=300):
    if vm is None: return None
    try: o = off(vm)
    except ValueError: return None
    e = mm.find(b'\0', o, o + n)
    return mm[o:e].decode('utf-8', 'replace') if e > o else None
def selptr(selref_vm):
    if selref_vm is None: return None
    try: return ptr(selref_vm)
    except ValueError: return None
def read_methods(list_vm, kind, cls, sink):
    if list_vm is None: return
    try: ec = u32(list_vm)
    except ValueError: return
    entsize = ec & 0xFFFC; count = u32(list_vm + 4)      # header is two uint32: entsizeAndFlags, then count
    if count == 0 or count > 20000 or entsize not in (12, 24): return
    relative = bool(ec & 0x80000000)
    for k in range(count):
        ent = list_vm + 8 + k * entsize
        name_vm = None
        if relative:
            try: rel = struct.unpack_from('<i', mm, off(ent))[0]
            except (ValueError, struct.error): return
            if rel & 1: name_vm = ent + (rel & ~1)          # direct selector: C string
            else: name_vm = selptr(ent + rel)
        else:
            try: name_vm = ptr(ent)
            except ValueError: return
        s = cstr(name_vm)
        if s: sink.append((kind, s))
classes = {}        # class object vm -> name
super_ = {}         # class vm -> superclass vm
inst = collections.defaultdict(list); clsm = collections.defaultdict(list)
def load_class(cvm):
    if cvm is None: return None
    if cvm in classes: return classes[cvm]
    try:
        bits = ptr(cvm + 32); sup = ptr(cvm + 8)
        if bits is None: return None
        ro = bits & ~7
        name = cstr(ptr(ro + 24)); mlist = ptr(ro + 32)
        if not name: return None
    except (ValueError, struct.error): return None
    classes[cvm] = name; super_[cvm] = sup
    load_class(sup)
    read_methods(mlist, 'I', name, inst[cvm])
    return name
ca, cs = sects.get(('__DATA_CONST', '__objc_classlist')) or sects.get(('__DATA', '__objc_classlist'))
for k in range(cs // 8):
    try: load_class(ptr(ca + 8 * k))
    except (ValueError, struct.error): continue
# class methods live on the metaclass (isa)
for cvm in list(classes):
    try:
        mro = ptr(cvm)                       # isa -> metaclass; its ro holds the class methods
        mro = ptr(mro + 32) if mro is not None else None
        read_methods(ptr((mro & ~7) + 32) if mro else None, 'C', classes[cvm], clsm[cvm])
    except (ValueError, struct.error): pass
# categories
cat = None
for key in (('__DATA_CONST', '__objc_catlist'), ('__DATA', '__objc_catlist')):
    if key in sects: cat = sects[key]
if cat:
    ca, cs = cat
    for k in range(cs // 8):
        t = ptr(ca + 8 * k)
        if t is None or not in_data(t): continue
        try:
            cvm = ptr(t + 8)
            if cvm not in classes: load_class(cvm)
            if cvm not in classes: continue
            read_methods(ptr(t + 16), 'I', classes[cvm], inst[cvm])
            read_methods(ptr(t + 24), 'C', classes[cvm], clsm[cvm])
        except (ValueError, struct.error): continue
def inherited(cvm, kind):
    seen = set(); out = set()
    while cvm is not None and cvm in classes and cvm not in seen:
        seen.add(cvm)
        for k, s in (inst[cvm] if kind == 'I' else clsm[cvm]): out.add(s)
        cvm = super_.get(cvm)
    return out
with open(outp, 'w') as out:
    for cvm, name in classes.items():
        for kind in 'IC':
            for s in sorted(inherited(cvm, kind)):
                out.write('%s\t%s\t%s\n' % (name, kind, s))
decl = collections.Counter()
for cvm in classes:
    decl['classes'] += 1; decl['inst lists'] += len(inst[cvm]); decl['cls lists'] += len(clsm[cvm])
print('%s: %s | wrote %s' % (path.rsplit('/', 1)[-1], dict(decl), outp))
