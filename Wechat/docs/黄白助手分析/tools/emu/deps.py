"""WeChat classes / selectors / member names used by a set of plugin functions (static, on the decrypted image in the emulator).
usage: import deps; D = deps.Deps(S); D.report([function offsets])"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, struct, bisect, collections
from hbemu import *

class Deps:
    def __init__(self, S):
        self.S = S; E = S.E; self.E = E
        self.selref = {}; self.clsref = {}
        for sn in ('__objc_selrefs',):
            sa, ss, _ = E.sect[sn]
            for o in range(sa, sa + ss, 8):
                v = S.u64(BASE + o); t = S.cstr(v, 300)
                if t: self.selref[o] = t
        for sn in ('__objc_classrefs',):
            sa, ss, _ = E.sect[sn]
            for o in range(sa, sa + ss, 8):
                v = S.u64(BASE + o)
                if STUB <= v < STUB + STUBSZ: self.clsref[o] = E.stubs[v].replace('OBJC_CLASS_$_', '').replace('OBJC_METACLASS_$_', '')
                elif v in S.classes: self.clsref[o] = S.classes[v]
        self.st = [int(x, 16) for x in open(DEC + '/fstarts.txt').read().split()]
        self.stubs = {a: n for a, n in E.stubs.items()}
        self.funcs = {}
    def fname(self, off):
        names = self.S.reg
        best = None
        for (c, k), d in names.items():
            for sel, imp in d.items():
                if imp == off: return '%s[%s %s]' % (k, c, sel)
        for h in self.S.T['hooks']:
            if h[3] and int(h[3]) == off: return 'HOOK -[%s %s]' % (h[1], h[2])
        return None
    def fnrange(self, off):
        i = bisect.bisect_right(self.st, off) - 1
        return self.st[i], (self.st[i + 1] if i + 1 < len(self.st) else off + 0x400)
    def scan(self, off):
        """one function: pairs (class, selector), selector-only uses, calls, blocks"""
        lo, hi = self.fnrange(off)
        if lo in self.funcs: return self.funcs[lo]
        code = bytes(self.E.uc.mem_read(BASE + lo, min(hi - lo, 0x40000)))
        pairs = []; sels = []; calls = set(); blocks = set(); cls_names = []; ivars = []
        pages = {}; lastcls = {}; gclass = None
        ins = list(self.E.md.disasm(code, BASE + lo))
        for k, i in enumerate(ins):
            a = i.address - BASE; m = i.mnemonic; o = i.op_str
            x = re.match(r'^(x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'adrp' and x: pages[x.group(1)] = int(x.group(2), 16); continue
            x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'add' and x and x.group(2) in pages:
                addr = pages[x.group(2)] + int(x.group(3), 16)
                if addr - BASE in self.clsref: lastcls[x.group(1)] = self.clsref[addr - BASE]; cls_names.append(self.clsref[addr - BASE])
                else:
                    t = self.S.cstr(addr, 200)
                    if t and x.group(1) == 'x0':
                        # objc_getClass("X") follows?
                        nxt = [ins[j].mnemonic for j in range(k + 1, min(k + 3, len(ins)))]
                        if 'bl' in nxt: gclass = t; cls_names.append(t)
                pages.pop(x.group(2), None); continue
            x = re.match(r'^(x\d+), \[(x\d+), #(-?0x[0-9a-f]+|\d+)\]$', o)
            if m == 'ldr' and x and x.group(2) in pages:
                addr = pages[x.group(2)] + int(x.group(3), 0) - BASE
                if addr in self.selref:
                    s = self.selref[addr]; sels.append(s)
                    c = gclass or lastcls.get('x0')
                    pairs.append((c, s))
                elif addr in self.clsref: lastcls[x.group(1)] = self.clsref[addr]; cls_names.append(self.clsref[addr])
                pages.pop(x.group(2), None); continue
            if m == 'bl':
                t = int(o.lstrip('#'), 16)
                if t - BASE in self.stubs:
                    n = self.stubs[t - BASE]
                    if n not in ('objc_getClass', 'objc_msgSend', 'objc_retain', 'objc_release', 'objc_storeStrong', 'objc_retainAutoreleasedReturnValue',
                                 'objc_retainAutoreleaseReturnValue', 'objc_autoreleaseReturnValue', 'objc_autorelease', 'sel_registerName', 'objc_unsafeClaimAutoreleasedReturnValue'):
                        calls.add(('import', n))
                    if n != 'objc_getClass': gclass = None
                elif 0x4000 <= t - BASE < 0x15dc8c4: calls.add(('fn', t - BASE))
                continue
            x = re.match(r'^(x\d+), \[(x\d+)(?:, #(-?0x[0-9a-f]+|\d+))?\]$', o)
            if m == 'ldr' and x and x.group(2) in pages:
                addr = pages[x.group(2)] + (int(x.group(3), 0) if x.group(3) else 0)
                v = self.S.u64(addr) if addr else 0
                if v and 0x4000 <= v - BASE < 0x15dc8c4 and x.group(1) != 'x0': blocks.add(v - BASE)       # block invoke pointer at +16 of a block literal
                pages.pop(x.group(2), None); continue
        f = dict(lo=lo, hi=hi, pairs=pairs, sels=sels, calls=calls, blocks=blocks, classes=cls_names)
        self.funcs[lo] = f; return f
    def collect(self, roots, maxfuncs=400, maxdepth=6):
        seen = {}; todo = [(r, 0) for r in roots]
        while todo and len(seen) < maxfuncs:
            off, d = todo.pop(0)
            f = self.scan(off)
            if f['lo'] in seen: continue
            seen[f['lo']] = d
            if d >= maxdepth: continue
            for kind, t in f['calls']:
                if kind == 'fn': todo.append((t, d + 1))
            for b in f['blocks']: todo.append((b, d + 1))
        return seen
    def report(self, roots):
        seen = self.collect(roots)
        print('functions reached: %d' % len(seen))
        pairs = collections.OrderedDict()
        for lo, d in sorted(seen.items(), key=lambda kv: kv[1]):
            f = self.funcs[lo]
            for c, s in f['pairs']:
                pairs.setdefault((c, s), []).append(lo)
        return seen, pairs
