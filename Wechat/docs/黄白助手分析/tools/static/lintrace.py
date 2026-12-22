"""Linear (fall-through) register-value trace over one function; records every `bl` with what x0..x3 hold.
usage: lintrace.py <func_start_hex> [max_bytes]     -> prints 'pc  bl target  x0=.. x1=.. x2=.. x3=..'
Values: adrp/add/mov tracked; `ldr xN,[sp,#imm]` is ignored (stack) unless it is a known slot. Caches the otool listing."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, subprocess, tempfile, bisect
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
fs = int(sys.argv[1], 16); n = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x400
cache = DEC + '/dis_%x_%x.txt' % (fs, n)
if not os.path.exists(cache):
    d = tempfile.mkdtemp(prefix='wcp-dis.'); src = os.path.join(d, 'x.s'); obj = os.path.join(d, 'x.o')
    body = data[fs:fs + n]
    with open(src, 'w') as f:
        f.write('.text\n')
        for i in range(0, len(body) - len(body) % 4, 4):
            f.write('.byte ' + ', '.join(str(b) for b in body[i:i+4]) + '\n')
    subprocess.run(['xcrun', 'clang', '-arch', 'arm64', '-c', src, '-o', obj], check=True, capture_output=True)
    open(cache, 'w').write(subprocess.run(['xcrun', 'otool', '-tV', obj], capture_output=True, text=True).stdout)
val = [None] * 32; age = [0] * 32; idx = 0; out = []
def A(rd, v, k=None):
    if rd < 31:
        val[rd] = v; age[rd] = idx if k is None else k
for line in open(cache):
    parts = [p.strip() for p in line.split('\t') if p.strip()]
    if len(parts) < 3: continue
    try: a = int(parts[0], 16)
    except ValueError: continue
    pc = fs + a; mnem = parts[1]; ops = ' '.join(parts[2:]); idx += 1
    m = re.match(r'^(x\d+), (-?\d+)(?: ; 0x[0-9a-f]+)?$', ops) if mnem == 'adrp' else None
    if m:
        A(int(m.group(1)[1:]), (int(m.group(2)) << 12) - (a & ~0xFFF) + (pc & ~0xFFF)); continue
    m = re.match(r'^(x\d+), (x\d+), #0x([0-9a-f]+)(?:, lsl #12)?$', ops) if mnem in ('add', 'sub') else None
    if m and int(m.group(2)[1:]) < 31:
        rd, rn, imm = int(m.group(1)[1:]), int(m.group(2)[1:]), int(m.group(3), 16)
        if isinstance(val[rn], int) and idx - age[rn] < 400:
            A(rd, val[rn] + (imm if mnem == 'add' else -imm), age[rn])
        else: val[rd] = None
        continue
    m = re.match(r'^(x\d+), (x\d+)$', ops) if mnem == 'mov' else None
    if m:
        rd, rn = int(m.group(1)[1:]), int(m.group(2)[1:])
        if rn < 31: A(rd, val[rn], age[rn])
        else: val[rd] = None
        continue
    m = re.match(r'^(x\d+), (xzr|wzr)$', ops) if mnem == 'mov' else None
    if m: A(int(m.group(1)[1:]), 0); continue
    m = re.match(r'^(x\d+), #(-?0x[0-9a-f]+|-?\d+)$', ops) if mnem in ('mov', 'movz') else None
    if m: A(int(m.group(1)[1:]), int(m.group(2), 0)); continue
    m = re.match(r'^([xw]\d+), \[(x\d+|sp)(?:, #(-?0x[0-9a-f]+|\d+))?\]$', ops) if mnem == 'ldr' else None
    if m:
        rd = int(m.group(1)[1:]); rn = m.group(2); imm = int(m.group(3), 0) if m.group(3) else 0
        if rn != 'sp' and int(rn[1:]) < 31 and isinstance(val[int(rn[1:])], int) and idx - age[int(rn[1:])] < 400:
            ad = val[int(rn[1:])] + imm; st = db['slots'].get(ad)
            if st and st[0] == 'rebase': A(rd, st[1])
            else: val[rd] = None
        else: val[rd] = None
        continue
    if mnem in ('bl',):
        t = fs + int(ops, 16); what = plugdb.describe(db, t) or ''
        def d(r):
            v = val[r]
            if v is None: return '-'
            w = plugdb.describe(db, v)
            if w: return '0x%x(%s)' % (v, w[:70])
            return '0x%x' % v
        out.append('%x  bl %x %s | x0=%s x1=%s x2=%s x3=%s' % (pc, t, what[:40], d(0), d(1), d(2), d(3)))
        for r in range(19): val[r] = None        # caller-saved clobbered
        continue
    if mnem == 'blr':
        for r in range(19): val[r] = None
        continue
    # any other write to a register invalidates it
    m = re.match(r'^([xw]\d+)[,\s]', ops) if mnem not in ('stp', 'str', 'stur', 'strb', 'strh', 'sturb', 'sturh', 'cmp', 'cmn', 'tst', 'b', 'b.', 'cbz', 'cbnz', 'tbz', 'tbnz', 'ret', 'br', 'blr', 'stlr', 'stxr', 'ldar', 'prfm', 'cb', 'strw') else None
    if m and not mnem.startswith('st') and mnem not in ('ldar', 'ldxr', 'ldp'):
        r = int(m.group(1)[1:])
        if r < 31: val[r] = None
print('\n'.join(out))
