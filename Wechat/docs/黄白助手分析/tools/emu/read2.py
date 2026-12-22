"""Readable block summaries for a cfg2.Flow (flattened function with scattered blocks)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re
from hbemu import *

class R2:
    def __init__(self, F):
        self.F = F; S = F.S; E = S.E
        self.sel = {}; self.cls = {}
        for sn in ('__objc_selrefs', '__objc_classrefs', '__objc_superrefs'):
            sa, ss, _ = E.sect[sn]
            for o in range(sa, sa + ss, 8):
                v = F.rd(BASE + o)
                if STUB <= v < STUB + STUBSZ: self.cls[o] = E.stubs[v].replace('OBJC_CLASS_$_', '').replace('OBJC_METACLASS_$_', '+')[:60]
                elif v in S.classes: self.cls[o] = S.classes[v]
                else:
                    s = S.cstr(v, 200)
                    if s: self.sel[o] = s[:120]
        self.consts = {}
        a, sz, _ = E.sect['__data']
        for o in range(a, a + sz - 32, 8):
            try:
                ln = F.rd(BASE + o + 24); dp = F.rd(BASE + o + 16)
                if ln and 0 < ln < 300 and dp and BASE <= dp < BASE + E.total:
                    raw = bytes(E.uc.mem_read(dp, ln * 2 + 4))
                    t = raw.split(b'\0')[0].decode('utf-8', 'replace')
                    if len(t) != ln:
                        t = raw[:2 * ln].decode('utf-16-le', 'replace')
                        if not all(c.isprintable() for c in t): t = None
                    if t and len(t) == ln: self.consts[o] = t
            except Exception: pass
    def what(self, off):
        F = self.F
        if off in self.sel: return '@sel(%s)' % self.sel[off]
        if off in self.cls: return 'class %s' % self.cls[off]
        if off in self.consts: return '"%s"' % self.consts[off][:80]
        if off in F.imp2name: return 'CODE %s' % ' | '.join(F.imp2name[off])[:100]
        if off in F.blocks: return 'block %x' % off
        if 0x15dc8c4 <= off < 0x15ddd1c: return 'stub(%s)' % self.F.E.stubs.get(off, '?')
        s = self.F.S.cstr(BASE + off, 160)
        if s is not None and 0 < len(s) < 160 and '\ufffd' not in s and all(c.isprintable() for c in s) and any(c.isalnum() for c in s): return '"%s"' % s[:80]
        return None
    def block(self, st, full=False):
        F = self.F; out = []; pages = {}; regs = {}; last = None
        blk = F.blocks[st]
        for a in blk:
            m, o = F.ins[a]
            x = re.match(r'^(x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'adrp' and x: pages[x.group(1)] = int(x.group(2), 16); continue
            note = None
            x = re.match(r'^(x\d+), \[(x\d+), #(-?0x[0-9a-f]+|\d+)\]$', o)
            if m == 'ldr' and x and x.group(2) in pages:
                w = self.what(pages[x.group(2)] + int(x.group(3), 0) - BASE)
                if w: note = w; regs[x.group(1)] = w
            x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'add' and x and x.group(2) in pages:
                w = self.what(pages[x.group(2)] + int(x.group(3), 16) - BASE)
                if w and not w.startswith('"'): note = w; regs[x.group(1)] = w
            if m == 'bl':
                t = int(o.lstrip('#'), 16) - BASE
                note = self.what(t) or 'sub_%x' % t
            if m == 'blr':
                note = '  <<< msgSend %s' % last if last and last.startswith('@sel') else None
            if note and note.startswith('@sel'): last = note
            keep = note is not None and not (note.startswith('stub(objc_retain') or note.startswith('stub(objc_release') or note.startswith('stub(objc_storeStrong') or note.startswith('stub(objc_autoreleasePool'))
            if not keep:
                if full: keep = True
                elif m in ('cmp', 'subs', 'cset', 'fcmp', 'fmov d1', 'tbz', 'tbnz', 'cbz', 'cbnz'): keep = True; note = '(test)'
                elif m.startswith('b.'): keep = True
                elif m in ('ldrb', 'strb') : keep = False
                elif m in ('ldr', 'str', 'stur', 'ldur', 'ldrsw', 'ldursw') and ('x19' in o or 'sp' in o or 'x29' in o): keep = False
                elif m.startswith(('ldr', 'str', 'ldur', 'stur', 'add', 'mov', 'lsl', 'and', 'eor', 'orr', 'stp', 'ldp', 'ret')): keep = False
                else: keep = False
            line = '  %x: %-7s %-42s' % (a, m, o.replace('#0x100000000', '#'))
            if note: line = '%-58s; %s' % (line, note)
            if keep: out.append(line[:260])
        k = F.succ.get(st, []); kind = F.kind.get(st)
        if k:
            if kind == 'br':
                feed = '  '.join('%s %s' % F.ins[i] for i in blk[-7:-1] if F.ins[i][0] in ('cset', 'ldrsw', 'ldursw', 'ldrb', 'and', 'fcmp', 'cmp', 'subs'))
                out.append('  DISPATCH [%s]' % feed[:150])
                out.append('     index 0 -> %s' % (self.what(k[0]) if k and k[0] else '?'))
                if len(k) > 1 and k[1] != k[0]: out.append('     index 1 -> %s' % (self.what(k[1]) if k[1] else '?'))
            else:
                out.append('  %s -> %s' % (kind, ' , '.join(self.what(t) if t else '?' for t in k)))
        return out
    def show(self, path, full=False):
        for st in path:
            print('--- block %x..%x' % (st, self.F.blocks[st][-1]))
            for l in self.block(st, full): print(l)
