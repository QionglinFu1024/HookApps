"""Static decryptor v3 for the plugin's on-use string scheme (cipher byte(s) ^ constant key -> another address).

Linear scan of __text in address order, two passes. Register tracking restarts at every block boundary (a label that is
not the fall-through of a conditional branch, or the instruction after an unconditional transfer); frame-slot contents
survive inside a function, and the frame-base registers set up by a function's prologue survive at block starts.
Values: ('k', const) ('p', image address) ('f', frame offset) ('l', cipher loaded from the image, size)
       ('x', cipher address, size, key) = cipher ^ key ('e', expression tree) = cipher passed through other ALU ops.
An expression tree is accepted as a decryption only if sampled evaluation shows result == cipher ^ K on every sample
(this covers the "mixed boolean-arithmetic" rewrites of the xor). Pass 1 collects, per function, the frame slots that
always receive the same value; pass 2 seeds them at function start (the storing block may sit later in address order).
Every write carries its provenance: (cipher address, destination, size, key, pc); cipher address None = constant store.
usage: decrypt3.py -> data/dec/HB.emulated3.dylib + decrypt3_writes.pkl   (pcs as extra arguments: trace there)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, pickle, time, struct
_s.path.insert(0, EMU); from hbemu import *
from capstone import *

LO, HI = 0x1798000, 0x1ba0000                  # __DATA: the strings live here
COND = {'b.eq', 'b.ne', 'b.cs', 'b.hs', 'b.cc', 'b.lo', 'b.mi', 'b.pl', 'b.vs', 'b.vc', 'b.hi', 'b.ls', 'b.ge', 'b.lt', 'b.gt', 'b.le',
        'cbz', 'cbnz', 'tbz', 'tbnz'}
UNCOND = {'b', 'bl', 'blr', 'br', 'ret', 'retaa', 'retab', 'brk', 'svc', 'hvc', 'smc', 'hlt', 'eret', 'drps'}
BRANCH = {'b', 'bl', 'cbz', 'cbnz', 'tbz', 'tbnz'}
NOSTORE = ('stxr', 'stlxr', 'stxp', 'stlxp')     # "st..." that write their first operand (the status register)
DEBUG = set(); UNRESOLVED = []
M32 = 0xFFFFFFFF; M64 = 0xFFFFFFFFFFFFFFFF
SAMPLES = (0, 1, 2, 0x7F, 0x80, 0xFF, 0x100, 0x101, 0x0F0F, 0xF0F0, 0x1234, 0x1357, 0x2468, 0x5500, 0x7FFF, 0x8000, 0x9ACE, 0xA5A5, 0xF00D, 0xFFFE, 0xFFFF)
ALU = {'add', 'sub', 'mul', 'madd', 'msub', 'and', 'orr', 'eor', 'bic', 'orn', 'eon', 'lsl', 'lsr', 'asr', 'ror', 'udiv', 'sdiv'}
SHIFT = ('lsl', 'lsr', 'asr', 'ror'); EXT = ('uxtb', 'uxth', 'uxtw', 'uxtx', 'sxtb', 'sxth', 'sxtw', 'sxtx')

def disall(md, code, base):
    off = 0; n = len(code)
    while off < n:
        end = min(n, off + 0x100000); last = None
        for i in md.disasm(code[off:end], base + off):
            yield i; last = i.address + 4 - base
        off = last if last is not None else off + 4

def pass1(code, base):
    """block-boundary flags per instruction: 1 = conditional branch, 2 = unconditional transfer; labels = branch targets"""
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    n = len(code) // 4; fl = bytearray(n); labels = bytearray(n)
    for i in disall(md, code, base):
        k = (i.address - base) // 4; m = i.mnemonic
        if m in COND or m.startswith('b.'): fl[k] |= 1
        elif m in UNCOND: fl[k] |= 2
        if m in BRANCH or m.startswith('b.'):
            t = i.op_str.rfind('#')
            if t >= 0:
                try:
                    j = (int(i.op_str[t + 1:], 16) - base) // 4
                    if 0 <= j < n: labels[j] = 1
                except ValueError: pass
    return fl, labels

def rnum(t):
    if t == 'sp': return 31
    if t in ('xzr', 'wzr'): return -1
    if t and t[0] in 'wx' and t[1:].isdigit(): return int(t[1:])
    return None

def imm(t):
    try: return int(t.lstrip('#'), 0)
    except ValueError: return None

def memop(t):
    """'[xn, #d]' / '[xn, xm, lsl #s]' / '[xn, #d]!' -> (base token, displacement or (index token, shift), writeback)"""
    wb = t.endswith('!'); inner = (t[:-1] if wb else t).strip()[1:-1]
    p = [x.strip() for x in inner.split(',')]
    if len(p) == 1: return p[0], 0, wb
    v = imm(p[1])
    if v is not None: return p[0], v, wb
    sh = 0
    if len(p) >= 3 and p[2].startswith('lsl'): sh = imm(p[2].split('#')[1]) or 0
    return p[0], (p[1], sh), wb

def need(v):
    """access size a frame-slot value must be stored / reloaded with (None = any width, masked at load).
    A decrypted value ('x') lives in a 32-bit register whose upper half is irrelevant, so it needs a 4-byte access."""
    return 8 if v[0] in ('p', 'f') else 4 if v[0] == 'x' else v[2] if v[0] == 'l' else None

# ---- expression trees ---------------------------------------------------------------------------
def has_leaf(t):
    if t[0] == 'leaf': return True
    if t[0] in ('un', 'sh', 'ext'): return has_leaf(t[2])
    if t[0] == 'muladd': return has_leaf(t[2]) or has_leaf(t[3]) or has_leaf(t[4])
    if t[0] == 'bin': return has_leaf(t[2]) or has_leaf(t[3])
    return False

def ev(t, s, bits):
    """value of tree t with its leaf = s (None when an operand is unknown or the tree cannot be evaluated)"""
    M = (1 << bits) - 1; k = t[0]
    if k == 'c': return t[1] & M
    if k == 'leaf': return s & M
    if k == 'un':
        a = ev(t[2], s, bits)
        if a is None: return None
        return ~a & M if t[1] == 'mvn' else -a & M
    if k == 'sh':
        a = ev(t[2], s, bits)
        if a is None: return None
        n = t[3] % bits
        if t[1] == 'lsl': return a << n & M
        if t[1] == 'lsr': return a >> n
        if t[1] == 'asr': return ((a - (1 << bits) if a >> (bits - 1) else a) >> n) & M
        return (a >> n | a << (bits - n)) & M
    if k == 'ext':                                  # operand 2 of an add/sub with extension: the 32-bit view of the register
        a = ev(t[2], s, 32)
        if a is None: return None
        w = {'uxtb': 8, 'uxth': 16, 'uxtw': 32, 'uxtx': 64, 'sxtb': 8, 'sxth': 16, 'sxtw': 32, 'sxtx': 64}[t[1]]
        a &= (1 << w) - 1
        if t[1][0] == 's' and a >> (w - 1): a -= 1 << w
        return a & M
    if k == 'muladd':
        a, b, c = ev(t[2], s, bits), ev(t[3], s, bits), ev(t[4], s, bits)
        if a is None or b is None or c is None: return None
        return (a * b + c if t[1] == 'madd' else c - a * b) & M
    a, b = ev(t[2], s, bits), ev(t[3], s, bits)
    if a is None or b is None: return None
    op = t[1]
    if op == 'add': return a + b & M
    if op == 'sub': return a - b & M
    if op == 'mul': return a * b & M
    if op == 'and': return a & b
    if op == 'orr': return a | b
    if op == 'eor': return a ^ b
    if op == 'bic': return a & ~b & M
    if op == 'orn': return a | ~b & M
    if op == 'eon': return a ^ ~b & M
    if op == 'udiv': return a // b if b else None
    if op == 'sdiv':
        if not b: return None
        sa = a - (1 << bits) if a >> (bits - 1) else a; sb = b - (1 << bits) if b >> (bits - 1) else b
        q = abs(sa) // abs(sb)
        return (q if (sa < 0) == (sb < 0) else -q) & M
    return None

def to_tree(v):
    """register value -> tree; 'NOTREE' for values that must not go through arithmetic (pointers, frame offsets)"""
    if v is None: return None
    if v[0] == 'k': return ('c', v[1])
    if v[0] == 'l': return ('leaf', (v[1], v[2]))
    if v[0] == 'x': return ('bin', 'eor', ('leaf', (v[1], v[2])), ('c', v[3]))
    if v[0] == 'e': return v[1]
    return 'NOTREE'

def norm(tree, bits):
    """accept the tree only if it is exactly 'leaf ^ K' (checked on samples)"""
    leaves = []
    def walk(t):
        if t[0] == 'leaf':
            if t[1] not in leaves: leaves.append(t[1])
        elif t[0] == 'un': walk(t[2])
        elif t[0] in ('sh', 'ext'): walk(t[2])
        elif t[0] == 'muladd': walk(t[2]); walk(t[3]); walk(t[4])
        elif t[0] == 'bin': walk(t[2]); walk(t[3])
    walk(tree)
    if len(leaves) != 1: return None
    addr, size = leaves[0]; mask = (1 << (8 * size)) - 1
    K = ev(tree, 0, bits)
    if K is None: return None
    K &= mask                                   # only the low `size` bytes reach memory (strb / strh)
    for s in SAMPLES:
        r = ev(tree, s & mask, bits)
        if r is None or (r & mask) ^ (s & mask) != K: return None
    return ('x', addr, size, K)

def run(E):
    img = bytes(E.uc.mem_read(BASE, E.total))
    a, sz, o = E.sect['__text']
    fstarts = set(int(x, 16) for x in open(os.path.join(DEC, 'fstarts.txt')).read().split())
    fl, labels = pass1(img[a:a + sz], a)
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    fslots = {}; first = [True]

    def scan():
        regs = [None] * 32; slots = {}; persist = {}; spoff = 0; prologue = False; fstart = 0
        writes = []; unresolved = []; stats = dict(boundary=0, funcs=0, seeded=0)
        def fstore(n, size, val):
            for q in [q for q, (v, s) in slots.items() if q < n + size and n < q + s]: del slots[q]
            if val is not None and val[0] != 'e': slots[n] = (val, size)
            if first[0] and val is not None and val[0] != 'e': fslots.setdefault(fstart, {}).setdefault(n, set()).add((val, size))
        for i in disall(md, img[a:a + sz], a):
            k = (i.address - a) // 4; pc = i.address; m = i.mnemonic; o = i.op_str
            if pc in fstarts:
                slots = {}; persist = {}; spoff = 0; regs = [None] * 32; prologue = True; fstart = pc; stats['funcs'] += 1
                if not first[0]:
                    for n, vs in fslots.get(pc, {}).items():
                        if len(vs) == 1:
                            v, s = next(iter(vs)); slots[n] = (v, s); stats['seeded'] += 1
            elif (labels[k] and not fl[k - 1] & 1) or fl[k - 1] & 2:
                regs = [None] * 32
                for r, v in persist.items(): regs[r] = v
                prologue = False; stats['boundary'] += 1
            regs[31] = ('f', spoff)
            if pc in DEBUG:
                print('%x %-7s %-34s fl=%d lab=%d | %s' % (pc, m, o, fl[k - 1] if k else -1, labels[k],
                      ' '.join('%s%d=%s' % ('sp' if r == 31 else 'x', r, regs[r]) for r in (6, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 29, 31) if regs[r] is not None)))
            if m in UNCOND:
                if m == 'bl' or m == 'blr':
                    for r in range(19): regs[r] = None
                    regs[30] = None
                continue
            if m in COND or m.startswith('b.'): continue
            if m == 'adrp' or m == 'adr':                        # adrp xd, #page
                d = rnum(o[:o.index(',')]); v = imm(o[o.index('#'):])
                if d is not None and d >= 0 and v is not None: regs[d] = ('p', v)        # addresses are image-relative in this pass
                continue
            if m in ('ldrb', 'ldurb', 'ldrh', 'ldurh', 'ldr', 'ldur', 'strb', 'sturb', 'strh', 'sturh', 'str', 'stur', 'ldrsw', 'ldrsb', 'ldrsh'):
                size = 1 if m.endswith('b') else 2 if m.endswith('h') else (8 if o[0] == 'x' else 4)
                cm = o.index(','); t0 = o[:cm]; rest = o[cm + 1:].strip()
                post = None
                if rest.startswith('['):
                    pi = rest.index(']')
                    if pi + 1 < len(rest): post = imm(rest[pi + 2:])      # post-index: [xn], #imm
                    bt, disp, wb = memop(rest[:pi + 1])
                else:
                    continue
                r = rnum(t0); b = rnum(bt)
                if b is None: continue
                base = regs[b] if b >= 0 else ('k', 0)
                if isinstance(disp, tuple):                          # register index
                    ix = regs[rnum(disp[0])] if rnum(disp[0]) is not None and rnum(disp[0]) >= 0 else (('k', 0) if rnum(disp[0]) == -1 else None)
                    disp = (ix[1] << disp[1]) if ix is not None and ix[0] == 'k' else None
                if wb or post is not None:                           # writeback: the base register changes
                    delta = disp if wb else post
                    if b == 31 and isinstance(delta, int): spoff += delta
                    regs[b] = None
                if r is None: continue
                if disp is None or base is None:                     # unknown address: a load destroys its destination, a store goes nowhere
                    if m[0] == 'l': regs[r] = None
                    continue
                if m[0] == 's':                                      # store
                    val = ('k', 0) if r == -1 else regs[r]
                    if base[0] == 'p':
                        dst = base[1] + disp
                        if LO <= dst < HI:
                            if val is not None and val[0] == 'x' and val[2] == size: writes.append((val[1], dst, size, val[3], pc))
                            elif val is not None and val[0] == 'k' and size <= 4: writes.append((None, dst, size, val[1] & ((1 << (8 * size)) - 1), pc))
                            else: unresolved.append((dst, size, pc, val[0] if val is not None else None))
                    elif base[0] == 'f': fstore(base[1] + disp, size, val)
                    continue
                if m in ('ldrsw', 'ldrsb', 'ldrsh'): regs[r] = None; continue     # sign-extending loads: not used for cipher bytes
                if base[0] == 'p':
                    ad = base[1] + disp
                    if size == 8:
                        v = struct.unpack_from('<Q', img, ad)[0] if 0 <= ad <= len(img) - 8 else -1
                        regs[r] = ('p', v) if LO <= v < HI else None
                    elif LO <= ad < HI: regs[r] = ('l', ad, size)
                    else: regs[r] = None
                elif base[0] == 'f':
                    sv = slots.get(base[1] + disp)
                    if sv is None or (need(sv[0]) is not None and need(sv[0]) != size): regs[r] = None
                    elif sv[0][0] == 'k': regs[r] = ('k', sv[0][1] & ((1 << (8 * size)) - 1))
                    else: regs[r] = sv[0]
                else: regs[r] = None
                continue
            if m in ('stp', 'ldp') and o[0] in 'wx':
                cm = o.index(','); firstt = o[:cm]; rest = o[cm + 1:]
                cm2 = rest.index(','); second = rest[:cm2]; memt = rest[cm2 + 1:].strip()
                bt, disp, wb = memop(memt); b = rnum(bt)
                if b is None: continue
                base = regs[b] if b >= 0 else None
                if wb:
                    if b == 31 and isinstance(disp, int): spoff += disp
                    regs[b] = None
                r1 = rnum(firstt); r2 = rnum(second)
                if base is None or base[0] != 'f' or not isinstance(disp, int) or r1 is None or r2 is None: continue
                n = base[1] + disp
                if m == 'stp':
                    fstore(n, 8, ('k', 0) if r1 == -1 else regs[r1]); fstore(n + 8, 8, ('k', 0) if r2 == -1 else regs[r2])
                else:
                    v1 = slots.get(n); v2 = slots.get(n + 8)
                    regs[r1] = v1[0] if v1 and (need(v1[0]) in (None, 8)) else None
                    regs[r2] = v2[0] if v2 and (need(v2[0]) in (None, 8)) else None
                continue
            toks = [t.strip() for t in o.split(',')]
            d = rnum(toks[0])
            val = None; modelled = True
            if d is None or d < 0:                                 # vector / unknown destination
                modelled = False
            elif len(toks) > 1 and not toks[1].startswith('#') and rnum(toks[1]) is None:
                modelled = False                                   # operand comes from a vector register or an unsupported form
            else:
                w = toks[0][0] == 'w'; bits = 32 if w else 64; M = (1 << bits) - 1
                def rv(t): return ('k', 0) if t in ('xzr', 'wzr') else regs[rnum(t)]
                # --- pointer / frame arithmetic and register moves keep their own forms
                if m in ('add', 'sub') and len(toks) in (3, 4) and imm(toks[2]) is not None and (len(toks) == 3 or toks[3].startswith('lsl #12')):
                    sh = 4096 if len(toks) > 3 and toks[3].startswith('lsl #12') else 1
                    v = rv(toks[1]); q = imm(toks[2]) * sh; q = -q if m == 'sub' else q
                    if v is not None and (v[0] in ('p', 'f') or (v[0] == 'k' and w)):
                        val = (v[0], (v[1] + q) & M) if v[0] == 'k' else (v[0], v[1] + q)
                elif m == 'mov' and len(toks) == 2:
                    q = imm(toks[1]) if toks[1].startswith('#') else None
                    if q is not None: val = ('k', q & M) if w else None
                    elif toks[1] == 'sp': val = ('f', spoff)
                    else: val = rv(toks[1])
                elif m == 'movk' and len(toks) >= 2:
                    q = imm(toks[1]); sh = imm(toks[2].split('#')[1]) if len(toks) > 2 else 0
                    v = regs[d]
                    if v is not None and v[0] == 'k' and q is not None: val = ('k', (v[1] & ~(0xFFFF << sh)) | ((q & 0xFFFF) << sh))
                elif m in ALU or (m == 'mvn' and len(toks) == 2) or m == 'neg':
                    rest = [toks[1]] if m in ('mvn', 'neg') else toks[2:]
                    v1 = rv(toks[1]); t1 = to_tree(v1)
                    q = imm(rest[0]) if rest[0].startswith('#') else None
                    if q is not None: t2 = ('c', q & M); extra = []
                    else:
                        t2 = to_tree(rv(rest[0])); extra = rest[1:]
                    t3 = to_tree(rv(toks[3]), bits) if False else to_tree(rv(toks[3])) if m in ('madd', 'msub') and len(toks) > 3 else ('c', 0)
                    if t1 is None or t2 is None or t3 is None: val = None
                    elif t1 == 'NOTREE' or t2 == 'NOTREE' or t3 == 'NOTREE':
                        # not arithmetic on cipher bytes: plain forms only (register copy through orr, invert of a constant)
                        if m == 'orr' and rnum(toks[1]) == -1: val = rv(rest[0])
                        elif m == 'mvn' and v1 is not None and v1[0] == 'k': val = ('k', ~v1[1] & M)
                        else: val = None
                    elif extra and extra[0] in SHIFT and len(extra) > 1 and imm(extra[1]) is not None: t2 = ('sh', extra[0], t2, imm(extra[1])); val = 'go'
                    elif extra and extra[0] in EXT: t2 = ('ext', extra[0], t2); val = 'go'
                    elif extra: val = None
                    else: val = 'go'
                    if val == 'go':
                        if m == 'mvn': tree = ('un', 'mvn', t2)
                        elif m == 'neg': tree = ('un', 'neg', t2)
                        elif m in ('madd', 'msub'): tree = ('muladd', m, t1, t2, t3)
                        else: tree = ('bin', m, t1, t2)
                        nv = norm(tree, bits)
                        if nv is not None: val = nv
                        else:
                            c = ev(tree, 0, bits)
                            val = ('e', tree) if c is not None else None
                else: modelled = False
            if modelled:
                regs[d] = val
                if prologue and val is not None and val[0] == 'f': persist[d] = val
                continue
            # not modelled: the first register operand is the destination, except for stores / compare / branch-like instructions
            if m.startswith('st') and not m.startswith(NOSTORE): continue
            if m.startswith(('cmp', 'cmn', 'tst', 'ccmp', 'ccmn', 'fcmp', 'fcmpe', 'prfm')) or toks[0][0] not in 'wx': continue
            if m.startswith(('ldp', 'ldnp')) and len(toks) > 1 and rnum(toks[1]) is not None and rnum(toks[1]) >= 0: regs[rnum(toks[1])] = None
            regs[d] = None
        return writes, unresolved, stats

    first[0] = True; scan()                    # pass 1: which frame slots always hold the same value
    first[0] = False; writes, unresolved, stats = scan()
    UNRESOLVED[:] = unresolved
    return writes, stats

def apply(E, writes):
    mem = bytearray(E.uc.mem_read(BASE, E.total)); out = bytearray(mem); n = 0
    for src, dst, size, key, pc in writes:
        if not (LO <= dst < HI and dst + size <= len(mem)): continue
        c = int.from_bytes(mem[src:src + size], 'little') if src is not None else 0
        out[dst:dst + size] = (c ^ (key & ((1 << (8 * size)) - 1))).to_bytes(size, 'little'); n += 1
    return out, n

if __name__ == '__main__':
    import sim
    if len(sys.argv) > 1: DEBUG.update(int(x, 16) for x in sys.argv[1:])
    S = sim.Sim(); E = S.E
    t0 = time.time(); wr, st = run(E); print('scan %.0fs' % (time.time() - t0), st, 'writes', len(wr), 'unresolved stores', len(UNRESOLVED))
    out, n = apply(E, wr); print('applied', n)
    open(os.path.join(DEC, 'HB.emulated3.dylib'), 'wb').write(bytes(out))
    pickle.dump(wr, open(os.path.join(DEC, 'decrypt3_writes.pkl'), 'wb'))
    pickle.dump(UNRESOLVED, open(os.path.join(DEC, 'decrypt3_unresolved.pkl'), 'wb'))
