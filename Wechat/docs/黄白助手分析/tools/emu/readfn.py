"""Readable summary of blocks of a flattened function (needs cfg.Graph built with the frame).
usage: import readfn; readfn.back(G, 0x3dd87c)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re
from hbemu import *

class Reader:
    def __init__(self, G):
        self.G = G; S = G.S; E = S.E
        self.sel = {}; self.cls = {}
        for sn in ('__objc_selrefs', '__objc_classrefs', '__objc_superrefs'):
            sa, ss, _ = E.sect[sn]
            for o in range(sa, sa + ss, 8):
                v = G.rd(BASE + o)
                if STUB <= v < STUB + STUBSZ: self.cls[o] = E.stubs[v].replace('OBJC_CLASS_$_', '').replace('OBJC_METACLASS_$_', '+')[:60]
                elif v in S.classes: self.cls[o] = S.classes[v]
                else:
                    s = S.cstr(v, 200)
                    if s: (self.sel if sn == '__objc_selrefs' else self.cls)[o] = s[:110]
        self.consts = {}
        a, sz, _ = E.sect['__data']
        for o in range(0x180cdb0, 0x1b86000, 8):          # constant NSString records {isa, flags, data, length}
            try:
                ln = G.rd(BASE + o + 24); dp = G.rd(BASE + o + 16)
                if ln and 0 < ln < 300 and dp and BASE <= dp < BASE + E.total:
                    raw = bytes(E.uc.mem_read(dp, ln * 2 + 4))
                    t = raw.split(b'\0')[0].decode('utf-8', 'replace')
                    if len(t) == ln: self.consts[o] = t
            except Exception: pass
        self.cstrs = {}
    def what(self, off):
        G = self.G
        if off in self.sel: return '@sel(%s)' % self.sel[off]
        if off in self.cls: return 'class %s' % self.cls[off]
        if off in self.consts: return '"%s"' % self.consts[off][:80]
        if off in G.imp2name: return 'CALL %s' % ' | '.join(G.imp2name[off])[:100]
        if G.start <= off < G.end: return 'loc %x' % off
        if STUB <= off < STUB + STUBSZ: return self.G.E.stubs[off]
        s = self.G.S.cstr(BASE + off, 160)
        if s is not None and s.isprintable() and 0 < len(s) < 160: return '"%s"' % s[:80]
        return None
    def block(self, e, full=False):
        """annotated, compact listing of the block ending with transfer e"""
        G = self.G; out = []
        ins = G.blocks[e]; pages = {}; regs = {}
        last = None
        for k, a in enumerate(ins):
            m, o = G.ins[a]
            x = re.match(r'^(x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'adrp' and x: pages[x.group(1)] = int(x.group(2), 16); continue
            x = re.match(r'^(x\d+), \[(x\d+), #(-?0x[0-9a-f]+|\d+)\]$', o)
            note = None
            if m == 'ldr' and x and x.group(2) in pages:
                addr = pages[x.group(2)] + int(x.group(3), 0)
                note = self.what(addr - BASE)
                if note: regs[x.group(1)] = note
            x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+)$', o)
            if m == 'add' and x and x.group(2) in pages:
                note = self.what(pages[x.group(2)] + int(x.group(3), 16) - BASE)
                if note: regs[x.group(1)] = note
            if m == 'bl':
                t = int(o.lstrip('#'), 16)
                note = G.E.stubs.get(t) or ('fn %s' % self.what(t - BASE) if self.what(t - BASE) else 'sub_%x' % (t - BASE))
            if m == 'blr': note = '  <<< %s' % last if last else None
            if note and note.startswith('@sel') or (note and note.startswith('class')) or (note and note.startswith('"')):
                last = note
            if note is None and (m.startswith('b') and not m.startswith('b.') and m not in ('b',) or m in ('stp', 'ldp', 'mov x29, x29', 'adrp', 'ret')): continue
            if note is None and not full and m in ('ldr', 'str', 'stur', 'ldur', 'ldrsw', 'ldursw', 'ldrb', 'strb', 'sturb', 'add', 'mov') : continue
            if m in ('blr',) and not full and not note: continue
            line = '  %x: %-7s %-40s' % (a, m, o.replace('#0x100000000', '#'))
            if note: line = '%-56s; %s' % (line, note)
            if m in ('cmp', 'subs', 'cset', 'and', 'eor', 'orr', 'lsl', 'lsr', 'ubfx', 'sbfx', 'tst', 'fmov', 'scvtf', 'ucvtf', 'fcmp') and note is None:
                line = '%-56s; (compute)' % line
            out.append(line[:250])
        s = G.succ.get(e, [])
        if s:
            if G.kind[e] == 'br':
                # what fed the index
                idx = [i for i in ins[-6:-1] if G.ins[i][0] in ('cset', 'ldrsw', 'ldursw', 'and')]
                feed = '  '.join('%s %s' % G.ins[i] for i in idx[:2])
                out.append('  DISPATCH %s' % feed)
                out.append('     index 0 -> %s' % (self.what(s[0]) if s[0] else '?'))
                if len(s) > 1 and s[1] != s[0]: out.append('     index 1 -> %s' % (self.what(s[1]) if s[1] else '?'))
            else:
                out.append('  %s -> %s' % (G.kind[e], ' , '.join(str(self.what(t)) if t else '?' for t in s)))
        return out
    def back(self, addr, n=200, full=False, verbose=True):
        """all blocks (of the part reachable from the entry) from which the block containing addr can be reached, in forward order"""
        G = self.G
        e = G.entry_of.get(addr)
        if e is None:
            ends = [x for x in G.succ if x >= addr]; e = min(ends)
        # reverse reachability, restricted to blocks reachable from the function entry
        reach = set(); stack = [G.entry_of[G.start]]
        while stack:
            x = stack.pop()
            if x in reach: continue
            reach.add(x)
            for t in G.succ.get(x, []):
                if t is not None and t in G.entry_of: stack.append(G.entry_of[t])
        rev = set(); stack = [e]
        while stack:
            x = stack.pop()
            if x in rev: continue
            rev.add(x)
            for p in G.pred.get(G.blocks[x][0], []):
                if p in reach: stack.append(p)
        # order blocks by a forward DFS from the entry restricted to rev
        order = []; seen = set()
        def dfs(x):
            if x in seen or x not in rev: return
            seen.add(x); order.append(x)
            for t in G.succ.get(x, []):
                if t is not None and t in G.entry_of and G.entry_of[t] in rev: dfs(G.entry_of[t])
        dfs(G.entry_of[G.start])
        for x in order:
            if verbose:
                print('--- block %x..%x' % (G.blocks[x][0], x))
                for l in self.block(x, full): print(l)
        print('=== %d blocks lead from the entry to %x (whole reachable part: %d blocks)' % (len(order), addr, len(reach)))
        return order
    def flow(self):
        """print every block reachable from the entry, in address order"""
        G = self.G
        reach = set(); stack = [G.entry_of[G.start]]
        while stack:
            x = stack.pop()
            if x in reach: continue
            reach.add(x)
            for t in G.succ.get(x, []):
                if t is not None and t in G.entry_of: stack.append(G.entry_of[t])
        for x in sorted(reach, key=lambda e: G.blocks[e][0]):
            print('--- block %x..%x' % (G.blocks[x][0], x))
            for l in self.block(x): print(l)
        return reach
