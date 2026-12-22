"""Fields of WeChat's "dynamic" protobuf classes.
Some WeChat protobuf classes have no methods of their own: +initialize registers each field by calling a helper with
(name, type, ?, extra, field number). This lists those registrations, so two WeChat versions can be compared field by field.
usage: pbfields.py <WeChat main executable> <ClassName> [more classes...]
       pbfields.py --compare <WeChat A> <WeChat B> <ClassName> [...]      side by side
(The plugin's 点歌 search relies on the field names of MusicLiveSearchReq / MusicLiveSearchResp.)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, mmap, os
import capstone

class Image:
    def __init__(self, path):
        self.f = open(path, 'rb'); self.mm = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ); mm = self.mm
        self.segs = []; self.sects = {}
        n = struct.unpack_from('<I', mm, 16)[0]; off = 32
        for _ in range(n):
            cmd, cs = struct.unpack_from('<II', mm, off)
            if cmd == 0x19:
                vm, vs, fo, fs = struct.unpack_from('<QQQQ', mm, off + 24); self.segs.append((vm, vs, fo, fs))
                ns = struct.unpack_from('<I', mm, off + 64)[0]; so = off + 72
                for _ in range(ns):
                    sn = mm[so:so + 16].rstrip(b'\0').decode(); addr, ss = struct.unpack_from('<QQ', mm, so + 32)
                    self.sects.setdefault(sn, []).append((addr, ss)); so += 80
            off += cs
        self.base = min(s[0] for s in self.segs if s[0])
    def off(self, vm):
        for va, vs, fo, fs in self.segs:
            if va <= vm < va + vs:
                if vm - va >= fs: raise ValueError('zero-fill')
                return vm - va + fo
        raise ValueError('outside')
    def raw64(self, vm): return struct.unpack_from('<Q', self.mm, self.off(vm))[0]
    def u32(self, vm): return struct.unpack_from('<I', self.mm, self.off(vm))[0]
    def in_data(self, vm): return any(va and va <= vm < va + vs and vm - va < fs for va, vs, fo, fs in self.segs)
    def ptr(self, vm):
        """chained-fixup pointer cell -> vmaddr, or None for imports (binds)"""
        try: r = self.raw64(vm)
        except (ValueError, struct.error): return None
        if r >> 63 & 1: return None
        t = self.base + (r & ((1 << 36) - 1))
        return t if self.in_data(t) else None
    def cstr(self, vm, n=400):
        if vm is None: return None
        try: o = self.off(vm)
        except ValueError: return None
        e = self.mm.find(b'\0', o, o + n)
        return self.mm[o:e].decode('utf-8', 'replace') if e > o else None
    def string(self, vm):
        """a C string or a constant NSString record"""
        if not vm: return None
        if any(a <= vm < a + s for a, s in self.sects.get('__cfstring', [])):
            try:
                flags, data, ln = struct.unpack_from('<QQQ', self.mm, self.off(vm) + 8)
                if data >> 63 & 1: return '<bound>'
                dp = self.base + (data & ((1 << 36) - 1))
                if flags == 0x7d0: return bytes(self.mm[self.off(dp):self.off(dp) + 2 * ln]).decode('utf-16-le', 'replace')
                return self.cstr(dp)
            except (ValueError, struct.error): return None
        return self.cstr(vm)
    def find_class(self, name):
        for sn in ('__objc_classlist',):
            if sn not in self.sects: continue
            for a, s in self.sects[sn]:
              for k in range(s // 8):
                c = self.ptr(a + 8 * k)
                if c is None: continue
                ro = self.ptr(c + 32)
                if ro is not None and self.cstr(self.ptr((ro & ~7) + 24)) == name: return c, ro & ~7
        return None, None
    def class_method_imp(self, c, selector):
        """metaclass method list -> IMP vmaddr of a class method"""
        mc = self.ptr(c)
        if mc is None: return None
        lst = self.ptr((self.ptr(mc + 32) & ~7) + 32)
        if lst is None: return None
        ec = self.u32(lst); cnt = self.u32(lst + 4); es = ec & 0xFFFC
        if es not in (12, 24): return None
        for k in range(cnt):
            ent = lst + 8 + k * es
            if ec & 0x80000000:
                rel = struct.unpack_from('<i', self.mm, self.off(ent))[0]
                nvm = ent + (rel & ~1) if rel & 1 else self.ptr(ent + rel)
                irel = struct.unpack_from('<i', self.mm, self.off(ent + 8))[0]
            else:
                nvm = self.ptr(ent); irel = self.raw64(ent + 16) - ent - 16
            if self.cstr(nvm) == selector: return ent + 8 + irel
        return None

def registrations(img, imp):
    """(x0, x1, x2, x3, w4) at each tail call inside +initialize, in order"""
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    o = img.off(imp); ins = list(md.disasm(bytes(img.mm[o:o + 4 * 400]), imp))
    out = []; cur = {}
    for i in ins:
        p = [x.strip() for x in i.op_str.split(',')]
        if i.mnemonic == 'adrp' and len(p) == 2: cur[p[0]] = int(p[1][1:], 16)
        elif i.mnemonic == 'add' and len(p) == 3 and p[1] in cur and p[2].startswith('#'): cur[p[0]] = cur[p[1]] + int(p[2][1:], 16)
        elif i.mnemonic == 'mov' and len(p) == 2 and p[1].startswith('#'): cur[p[0]] = int(p[1][1:], 0)
        elif i.mnemonic == 'b' and i.op_str.startswith('#'):
            out.append(tuple(cur.get(r) for r in ('x0', 'x1', 'x2', 'x3', 'w4'))); cur = {}
        else: break
        if len(out) >= 64: break
    return out

def tables(img, imp):
    """one row per registration call: (class name, [(field name, meta)], [message type class names])"""
    out = []
    for x0, x1, x2, x3, w4 in registrations(img, imp):
        rows = []
        for k in range(w4 or 0):
            e = x1 + 16 * k
            try: rows.append((img.cstr(img.ptr(e + 8)), img.raw64(e)))
            except (ValueError, struct.error): rows.append((None, 0))
        types = []
        a = x3
        while a:
            t = img.ptr(a)
            if t is None or not img.cstr(t): break
            types.append(img.cstr(t)); a += 8
        out.append((img.cstr(x0), rows, types))
    return out

def tables_of(path, name):
    img = Image(path); c, ro = img.find_class(name)
    if c is None: return None
    imp = img.class_method_imp(c, 'initialize')
    return tables(img, imp) if imp else []

def meta_text(m):
    """field type code as two 32-bit halves plus the field number (the low byte)"""
    return 'type %08x:%08x field %d' % (m >> 32, (m >> 8) & 0xFFFFFF, m & 0xFF)

if __name__ == '__main__':
    args = sys.argv[1:]
    compare = args and args[0] == '--compare'
    bins = args[1:3] if compare else [args[0]]; classes = args[3:] if compare else args[1:]
    for name in classes:
        res = [tables_of(b, name) for b in bins]
        print('== %s: +initialize registers %s protobuf class(es)' % (name, ' / '.join(str(len(r)) if r is not None else 'class not found' for r in res)))
        if compare and None not in res:
            n = max(len(r) for r in res); same = 0
            for k in range(n):
                a = res[0][k] if k < len(res[0]) else None; c = res[1][k] if k < len(res[1]) else None
                if a == c: same += 1; continue
                print('   registration %d is DIFFERENT' % (k + 1))
                for tag, r in zip(('A', 'B'), (a, c)):
                    if r is None: print('      %s: (none)' % tag); continue
                    print('      %s: %s  fields: %s  message types: %s' % (tag, r[0], ', '.join('%s(%d)' % (f, m & 0xFF) for f, m in r[1]), r[2]))
            print('   identical registrations: %d of %d' % (same, n))
        elif not compare and res[0]:
            for k, (cls, rows, types) in enumerate(res[0]):
                print('   %2d %s' % (k + 1, cls))
                for f, m in rows: print('        %-28s %s' % (f, meta_text(m)))
                if types: print('        message types: %s' % ', '.join(types))
