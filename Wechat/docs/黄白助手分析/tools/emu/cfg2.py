"""Control flow of a flattened plugin function whose blocks are scattered over the code section.
Worklist expansion from the entry; indirect jumps are decoded from the stack-resident dispatcher table
(pointer per frame offset, from a static scan of the prologue) and from frame slots holding table pointers directly."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, collections, bisect
from hbemu import *

def istrans(m): return m in ('ret', 'br', 'b', 'cbz', 'cbnz', 'tbz', 'tbnz') or m.startswith('b.')

class Flow:
    def __init__(self, S, entry, frame, tables, direct, maxblocks=6000):
        """frame: {slot offset: value} from a live frame (must contain -1 -> x19); tables: {frame-table offset -> table pointer};
        direct: {frame slot offset -> table pointer} for dispatchers that keep the table pointer in a plain frame slot"""
        self.S = S; self.E = E = S.E; self.entry = entry; self.frame = frame; self.tables = tables; self.direct = direct
        self.ins = {}; self.chunk = {}; self.blocks = {}; self.succ = {}; self.kind = {}; self.pred = collections.defaultdict(list)
        self.tbase = frame[0x13e0]; self.x19 = frame[-1]
        self.imp2name = {}
        for (c, kind), d in S.reg.items():
            for sel, imp in d.items(): self.imp2name.setdefault(imp, []).append('%s[%s %s]' % (kind, c, sel))
        for h in S.T['hooks']:
            if h[3]: self.imp2name.setdefault(int(h[3]), []).append('HOOK -[%s %s]' % (h[1], h[2]))
        self.maxblocks = maxblocks
    # ---------- decoding on demand
    def at(self, a):
        if a in self.ins: return self.ins[a]
        base = a & ~0x3FF
        if base not in self.chunk:
            try: code = bytes(self.E.uc.mem_read(BASE + base, 0x400))
            except Exception: self.chunk[base] = {}; return None
            d = {}
            for i in self.E.md.disasm(code, BASE + base): d[i.address - BASE] = (i.mnemonic, i.op_str)
            self.chunk[base] = d
        self.ins.update(self.chunk[base]); return self.ins.get(a)
    def block(self, st):
        """instructions from st up to and including the first control transfer"""
        out = []; a = st
        while len(out) < 20000:
            t = self.at(a)
            if t is None: break
            out.append(a)
            if istrans(t[0]): break
            a += 4
        return out
    def rd(self, a):
        try: return int.from_bytes(self.E.uc.mem_read(a, 8), 'little')
        except Exception: return None
    def tgt(self, a):
        v = self.rd(a)
        return v - BASE if v and BASE <= v < BASE + self.E.total else None
    # ---------- successors
    def exits(self, blk):
        a = blk[-1]; m, o = self.ins[a]
        if m == 'ret': return [], 'ret'
        if m == 'br':
            r = o; regs = {}; res = None
            for p in blk:
                mm, oo = self.ins[p]
                x = re.match(r'^(x\d+), \[(x\d+), (x\d+), lsl #3\]$', oo)
                if mm == 'ldr' and x and x.group(1) == r:
                    base = regs.get(x.group(2))
                    if isinstance(base, int) and base: res = ('br', [self.tgt(base), self.tgt(base + 8)]); break
                    return [None], 'br?'
                x = re.match(r'^(x\d+), \[x19(?:, #(0x[0-9a-f]+|\d+))?\]$', oo)
                if mm == 'ldr' and x:
                    off = int(x.group(2), 0) if x.group(2) else 0
                    if off in self.direct: regs[x.group(1)] = self.direct[off]
                    elif off == 0x13e0: regs[x.group(1)] = self.tbase
                    else: regs[x.group(1)] = None
                    continue
                x = re.match(r'^(x\d+), \[(x\d+), #(-?0x[0-9a-f]+|\d+)\]$', oo)
                if mm == 'ldr' and x:
                    b = regs.get(x.group(2))
                    if isinstance(b, int) and b == self.tbase and int(x.group(3), 0) in self.tables: regs[x.group(1)] = self.tables[int(x.group(3), 0)]; continue
                    regs[x.group(1)] = self.rd(b + int(x.group(3), 0)) if isinstance(b, int) and b else None; continue
                x = re.match(r'^(x\d+), \[(x\d+)\]$', oo)
                if mm == 'ldr' and x:
                    b = regs.get(x.group(2)); regs[x.group(1)] = self.rd(b) if isinstance(b, int) and b else None; continue
                x = re.match(r'^(x\d+), x19, #1, lsl #12$', oo)
                if mm == 'add' and x: regs[x.group(1)] = self.x19 + 0x1000; continue
                x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+|\d+)$', oo)
                if mm == 'add' and x:
                    b = regs.get(x.group(2)); regs[x.group(1)] = (b + int(x.group(3), 0)) if isinstance(b, int) else None; continue
                x = re.match(r'^(x\d+), (x\d+)$', oo)
                if mm == 'mov' and x: regs[x.group(1)] = regs.get(x.group(2)); continue
                x = re.match(r'^(x\d+), #(0x[0-9a-f]+|\d+)$', oo)
                if mm == 'mov' and x: regs[x.group(1)] = int(x.group(2), 0); continue
                x = re.match(r'^(x\d+)', oo)
                if x and mm not in ('cmp', 'cmn', 'tst', 'stp', 'ldp', 'stlr', 'stxr') and not mm.startswith('st'):
                    regs[x.group(1)] = None
                    if x.group(1).startswith('w'): regs['x' + x.group(1)[1:]] = None
            if res: return res[1], 'br'
            v = regs.get(r)
            return ([self.tgt(v)] if isinstance(v, int) and v else [None]), 'br?'
        if m == 'b': return [int(o.lstrip('#'), 16) - BASE], 'b'
        if m.startswith('b.') or m in ('cbz', 'cbnz', 'tbz', 'tbnz'): return [int(o.rsplit('#', 1)[1], 16) - BASE, a + 4], m
        return [], '?'
    # ---------- expansion
    def run(self, follow_dummy=True):
        dummy = {0x349894, 0x34939c}                 # where dispatchers without a table of their own lead
        todo = [self.entry]; n = 0
        while todo and n < self.maxblocks:
            st = todo.pop()
            if st in self.blocks or st is None or not (0x4000 <= st < 0x15dc8c4): continue
            blk = self.block(st); self.blocks[st] = blk; n += 1
            k, kind = self.exits(blk); self.succ[st] = k; self.kind[st] = kind
            for t in k:
                if t is None: continue
                if t in self.blocks: self.pred[t].append(st); continue
                if not follow_dummy and t in dummy and any(x in dummy for x in k) and kind == 'br' and self.is_dummy(blk): continue
                todo.append(t)
        for st, k in self.succ.items():
            for t in k:
                if t is not None and t in self.blocks and t != st: self.pred[t].append(st)
        self.dummy = dummy
        return self
    def is_dummy(self, blk):
        for p in reversed(blk):
            mm, oo = self.ins[p]
            x = re.match(r'^(x\d+), \[(x\d+), #(0x[0-9a-f]+|\d+)\]$', oo)
            if mm == 'ldr' and x:
                off = int(x.group(3), 0)
                return off not in self.tables
        return False
    def path(self, target, avoid_dummy=False):
        """shortest block path from the entry to the block containing target"""
        pos = {st: i for st, i in enumerate(self.blocks)}
        ends = collections.defaultdict(list)
        for st, blk in self.blocks.items(): ends[blk[-1]].append(st)
        # map every address that is a block start; find the block containing `target`
        starts = sorted(self.blocks); i = bisect.bisect_right(starts, target) - 1
        if i < 0: return None
        goal = starts[i]
        prev = {self.entry: None}; q = collections.deque([self.entry])
        while q:
            st = q.popleft()
            if st == goal: break
            for t in self.succ.get(st, []):
                if t is None or t not in self.blocks or t in prev: continue
                if avoid_dummy and t in self.dummy: continue
                prev[t] = st; q.append(t)
        if goal not in prev: return None
        p = []; x = goal
        while x is not None: p.append(x); x = prev[x]
        return p[::-1]
    def back(self, target, avoid_dummy=False):
        """all blocks on any path from the entry to the block containing target (forward DFS order)"""
        p = self.path(target, avoid_dummy)
        if not p: return []
        rev = {p[-1]}; changed = True
        while changed:
            changed = False
            for st in list(rev):
                for q in self.pred.get(st, []):
                    if q not in rev and self.reaches(q, p[-1], rev | {q}): rev.add(q); changed = True
        order = []; seen = set()
        def dfs(x):
            if x in seen or x not in rev: return
            seen.add(x); order.append(x)
            for t in self.succ.get(x, []):
                if t is not None and t in rev: dfs(t)
        dfs(self.entry); return order
    def reaches(self, a, goal, limit):
        seen = set(); q = [a]
        while q:
            x = q.pop()
            if x == goal: return True
            if x in seen: continue
            seen.add(x)
            for t in self.succ.get(x, []):
                if t is not None and (t in limit or t == goal): q.append(t)
        return False
