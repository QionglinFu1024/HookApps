"""Control-flow graph of a flattened plugin function, decoded from the dispatcher tables in memory.
usage: import cfg; G = cfg.Graph(S, 0x3d8fc4) ; G.chain(0x3dd87c)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, re, bisect, collections
from hbemu import *
from unicorn.arm64_const import *

def istrans(m):
    return m in ('ret', 'br', 'b', 'cbz', 'cbnz', 'tbz', 'tbnz') or m.startswith('b.')

class Graph:
    def __init__(self, S, start, end=None):
        self.S = S; self.E = S.E; self.start = start
        self.frame = None       # frame slot offset -> value, captured while the function ran (dispatcher table base etc.)
        self.switch = {}        # indexed load -> number of ways, when the index register is masked (switch statements)
        if end is None:
            st = [int(x, 16) for x in open(DEC + '/fstarts.txt').read().split()]
            end = st[bisect.bisect_right(st, start)]
        self.end = end
        code = bytes(S.E.uc.mem_read(BASE + start, end - start))
        self.ins = {}
        for i in S.E.md.disasm(code, BASE + start): self.ins[i.address - BASE] = (i.mnemonic, i.op_str)
        self.addrs = sorted(self.ins)
        self.succ = {}; self.pred = collections.defaultdict(list); self.kind = {}
        self.imp2name = {}
        for (c, kind), d in S.reg.items():
            for sel, imp in d.items(): self.imp2name.setdefault(imp, []).append('%s[%s %s]' % (kind, c, sel))
        for h in S.T['hooks']:
            if h[3]: self.imp2name.setdefault(int(h[3]), []).append('HOOK -[%s %s]' % (h[1], h[2]))
    def build(self, frame):
        """frame: {slot offset: value} captured from a live frame; needed to resolve the dispatcher tables"""
        self.frame = frame
        for a in self.addrs:
            m, o = self.ins[a]
            k = self.exits(a, m, o)
            if k: self.succ[a] = k; self.kind[a] = m
        # a block starts at the function start and at every address anything jumps to
        starts = {self.start}
        for k in self.succ.values():
            for t in k:
                if t is not None and self.start <= t < self.end: starts.add(t)
        self.targets = starts
        ends = sorted(self.succ)
        self.blocks = {}
        pos = {a: i for i, a in enumerate(self.addrs)}
        for st in starts:                                       # the block starting at st ends at the first transfer at or after st
            e = min(x for x in ends if x >= st)
            if e not in self.blocks or self.blocks[e][0] > st:   # several entries may fall into one stretch of code: keep the lowest
                self.blocks[e] = self.addrs[pos[st]:pos[e] + 1]
        self.entry_of = {v[0]: e for e, v in self.blocks.items()}
        for a, k in self.succ.items():
            for t in k:
                if t is not None and t in self.entry_of and a != self.entry_of[t]: self.pred[t].append(a)
        return self
    def exits(self, a, m, o):
        """successor addresses of the instruction at a (None = unknown indirect), or [] when it is not a block end"""
        E = self.S.E
        if m == 'ret': return []
        if m == 'br':
            r = o
            # forward pass over the basic block, tracking registers: xA = [x19,#slot] ; xA = [xA,#imm] ; r = [xA,xB,lsl#3] ; br r
            i = self.addrs.index(a); j = i
            while j > 0 and not istrans(self.ins[self.addrs[j - 1]][0]): j -= 1
            regs = {}
            for p in self.addrs[j:i + 1]:
                mm, oo = self.ins[p]
                x = re.match(r'^(x\d+), \[(x\d+), (x\d+), lsl #3\]$', oo)
                if mm == 'ldr' and x and x.group(1) == r:
                    base, idx = regs.get(x.group(2)), regs.get(x.group(3))
                    if isinstance(base, int) and base and idx in (0, 1): return [self.tgt(base + 8 * idx)]
                    if isinstance(base, int) and base:
                        k = self.switch.get(p, 2)
                        return [self.tgt(base + 8 * n) for n in range(k)]
                    return [None]
                x = re.match(r'^(x\d+), \[x19(?:, #(0x[0-9a-f]+|\d+))?\]$', oo)
                if mm == 'ldr' and x:
                    off = int(x.group(2), 0) if x.group(2) else 0
                    tabs = getattr(self, 'tables', {})
                    if ('x19', off) in tabs: regs[x.group(1)] = tabs[('x19', off)]      # a dispatcher table pointer kept directly in a frame slot
                    elif off in tabs: regs[x.group(1)] = tabs[off]
                    else: regs[x.group(1)] = self.frame.get(off) if self.frame is not None else None
                    continue
                x = re.match(r'^(x\d+), x19, #1, lsl #12$', oo)
                if mm == 'add' and x and self.frame is not None: regs[x.group(1)] = self.frame[-1] + 0x1000; continue
                x = re.match(r'^(x\d+), \[(x\d+), #(-?0x[0-9a-f]+|\d+)\]$', oo)
                if mm == 'ldr' and x:
                    b = regs.get(x.group(2))
                    # load from the frame-resident dispatcher table: use the pointer found by the static scan when there is one
                    if isinstance(b, int) and self.frame is not None and b == self.frame.get(0x13e0) and int(x.group(3), 0) in getattr(self, 'tables', {}):
                        regs[x.group(1)] = self.tables[int(x.group(3), 0)]; continue
                    regs[x.group(1)] = self.rd(b + int(x.group(3), 0)) if isinstance(b, int) and b else None; continue
                x = re.match(r'^(x\d+), \[(x\d+)\]$', oo)
                if mm == 'ldr' and x:
                    b = regs.get(x.group(2)); regs[x.group(1)] = self.rd(b) if isinstance(b, int) and b else None; continue
                x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+|\d+)$', oo)
                if mm == 'add' and x:
                    b = regs.get(x.group(2)); regs[x.group(1)] = (b + int(x.group(3), 0)) if isinstance(b, int) else None; continue
                x = re.match(r'^(x\d+), (x\d+)$', oo)
                if mm in ('mov',) and x: regs[x.group(1)] = regs.get(x.group(2)); continue
                x = re.match(r'^(x\d+), #(0x[0-9a-f]+|\d+)$', oo)
                if mm == 'mov' and x: regs[x.group(1)] = int(x.group(2), 0); continue
                x = re.match(r'^(x\d+), (x\d+), (x\d+), lsl #(\d+)$', oo)
                if mm == 'add' and x:      # add xA, xA, xIdx, lsl #3  (switch with more than two ways)
                    b = regs.get(x.group(2)); regs[x.group(1)] = ('switch', b) if isinstance(b, int) else None; continue
                x = re.match(r'^(x\d+)', oo)
                if x and mm not in ('cmp', 'cmn', 'tst', 'str', 'stur', 'strb', 'strh', 'stp', 'strw', 'stlr', 'stxr'):
                    regs[x.group(1)] = None
                    if x.group(1).startswith('w'): regs['x' + x.group(1)[1:]] = None
            return [None]
        if m == 'b': return [int(o.lstrip('#'), 16) - BASE]
        if m.startswith('b.') or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            return [int(o.rsplit('#', 1)[1], 16) - BASE, a + 4]
        return []
    def rd(self, a):
        try: return int.from_bytes(self.E.uc.mem_read(a, 8), 'little')
        except Exception: return None
    def tgt(self, a):
        v = self.rd(a)
        return v - BASE if v and BASE <= v < BASE + self.E.total else None
    def block(self, a):
        """instructions of the basic block ending with the control transfer at a"""
        i = self.addrs.index(a); j = i
        while j > 0:
            m, o = self.ins[self.addrs[j - 1]]
            if istrans(m) or (self.addrs[j - 1] in getattr(self, 'targets', ()) and self.addrs[j - 1] != self.start and self.addrs[j] in getattr(self, 'targets', ())): break
            if self.addrs[j] in getattr(self, 'targets', ()) and self.addrs[j] != self.start: break
            j -= 1
        return self.addrs[j:i + 1]
    def what(self, a):
        """meaning of an address: selector / class ref / constant string / code name"""
        S = self.S; E = S.E
        if not a: return None
        if BASE <= a < BASE + E.total:
            o = a - BASE
            if o in self.imp2name: return 'CODE ' + ' | '.join(self.imp2name[o])[:120]
            if self.start <= o < self.end: return 'loc %x' % o
            for sn in ('__objc_selrefs', '__objc_classrefs', '__objc_superrefs'):
                if sn in E.sect:
                    sa, ss, _ = E.sect[sn]
                    if sa <= o < sa + ss:
                        v = self.rd(a)
                        if STUB <= v < STUB + STUBSZ: return E.stubs[v].replace('OBJC_CLASS_$_', 'class ')[:80]
                        s = S.cstr(v, 200)
                        if s: return ('@sel(%s)' if sn == '__objc_selrefs' else 'sel %s') % s[:100]
            t = S.conststr(a)
            if t is not None: return '"%s"' % t[:100]
            s = S.cstr(a, 200)
            if s is not None and s.isprintable() and 0 < len(s) < 200: return 'cstr "%s"' % s[:100]
            if self.start <= (o) and False: return None
            return 'sub_%x' % o
        if STUB <= a < STUB + STUBSZ: return E.stubs[a][:60]
        return hex(a)
    def text(self, a):
        """one instruction of the block, annotated"""
        S = self.S; E = S.E
        m, o = self.ins[a]
        o = o.replace('#0x100000000', '#').replace(', 0x100000000', '')
        extra = []
        x = re.match(r'^(x\d+), \[(x\d+), #(0x[0-9a-f]+|\d+)\]$', o)
        if m == 'ldr' and x:
            # slot in a pointer table: selref / classref pages are known from typical adrp values; resolve using the page tracked in a mini pass
            pass
        if m == 'bl':
            t = int(o.lstrip('#'), 16) - BASE
            extra.append(E.stubs.get(BASE + t) or self.what(BASE + t) or 'sub_%x' % t)
        if m == 'br': extra.append('-> ' + ' / '.join(str(self.what(BASE + t)) if t else '?' for t in self.succ.get(a, [])))
        if m == 'b' or m.startswith('b.') or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            extra.append('-> ' + ' / '.join(str(self.what(BASE + t)) if t else '?' for t in self.succ.get(a, [])))
        return '%x: %-7s %-42s %s' % (a, m, o, '   ; '.join(extra))
    def chain(self, target, depth=60):
        """walk back from the block containing `target`, printing each block once, newest first"""
        ends = [a for a in self.succ if a >= target]; end = min(ends)
        seen = set(); order = []
        stack = [end]
        while stack and len(order) < depth:
            e = stack.pop(0)
            if e in seen or e not in self.succ: continue
            seen.add(e); order.append(e)
            for p in self.pred.get(self.block(e)[0], []): stack.append(p)
        for e in order:
            print('--- block ending at dispatcher %x (%s):' % (e, self.kind[e]))
            for a in self.block(e): print('   ' + self.text(a)[:230])
        return order


def capture(S, off, args, at):
    """run the function once and return the frame slots (first 0x1600 bytes) as they are when the instruction at `at` executes"""
    E = S.E; uc = E.uc; got = {}
    def ch(uc, address, size, ud):
        if address == BASE + at and not got:
            x19 = uc.reg_read(UC_ARM64_REG_X19)
            got['x19'] = x19; got['slots'] = {o: int.from_bytes(bytes(uc.mem_read(x19 + o, 8)), 'little') for o in range(0, 0x1500, 8)}
    S.enabled = False
    h = uc.hook_add(UC_HOOK_CODE, ch, begin=BASE + at, end=BASE + at)
    r = S.call(off, args=args)
    uc.hook_del(h); S.enabled = True
    return got
