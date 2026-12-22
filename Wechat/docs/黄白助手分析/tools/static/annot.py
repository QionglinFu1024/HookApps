"""Annotated disassembly of one function of the plugin.
usage: annot.py <addr_hex|function_start_hex> [max_bytes] [grep_regex]
Resolves: adrp/add addresses, pointer slots (selector / class / cstring / decrypted string), stubs (imports),
          method IMPs, and indirect jump tables."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, struct, subprocess, tempfile, bisect
sys.path.insert(0, STATIC)
import plugdb
db = plugdb.load(); data = db['data']
# function starts from LC_FUNCTION_STARTS
L = open(plugdb.PLUGIN, 'rb').read()
ncmds = int.from_bytes(L[16:20], 'little'); off = 32; fstarts = None
for _ in range(ncmds):
    cmd = int.from_bytes(L[off:off+4], 'little'); size = int.from_bytes(L[off+4:off+8], 'little')
    if cmd == 0x26: fstarts = (int.from_bytes(L[off+8:off+12], 'little'), int.from_bytes(L[off+12:off+16], 'little'))
    off += size
blob = L[fstarts[0]:fstarts[0] + fstarts[1]]
starts = []; cur = 0; i = 0; shift = 0; delta = 0
while i < len(blob):                      # LC_FUNCTION_STARTS is a list of ULEB128 *deltas*
    b = blob[i]; i += 1; delta |= (b & 0x7F) << shift; shift += 7
    if not b & 0x80:
        if delta == 0: break
        cur += delta; starts.append(cur); delta = 0; shift = 0
starts.sort()
exact = sys.argv[1].startswith('@')
addr = int(sys.argv[1].lstrip('@'), 16)
k = bisect.bisect_right(starts, addr) - 1
fs = addr if exact else (starts[k] if k >= 0 else addr)
fe = starts[k + 1] if (k + 1 < len(starts) and not exact) else fs + int(sys.argv[2], 0) if len(sys.argv) > 2 else fs + 0x400
if len(sys.argv) > 2: fe = min(fe, fs + int(sys.argv[2], 0))
grep = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None
d = tempfile.mkdtemp(prefix='wcp-dis.'); src = os.path.join(d, 'x.s'); obj = os.path.join(d, 'x.o')
body = data[fs:fe]
with open(src, 'w') as f:
    f.write('.text\n')
    for i in range(0, len(body) - len(body) % 4, 4):
        f.write('.byte ' + ', '.join(str(b) for b in body[i:i+4]) + '\n')
subprocess.run(['xcrun', 'clang', '-arch', 'arm64', '-c', src, '-o', obj], check=True, capture_output=True)
out = subprocess.run(['xcrun', 'otool', '-tV', obj], capture_output=True, text=True).stdout
print('functions: %d, last start 0x%x | function 0x%x – 0x%x (%d bytes)%s' % (len(starts), starts[-1], fs, fe, fe - fs, ('  [IMP %s]' % db['imps'][fs]) if fs in db['imps'] else ''))
FSTARTS = set(starts)
val = [None] * 32; age = [0] * 32; lines = []; idx = 0
def note(pc, mnem, ops):
    global idx
    idx += 1
    ann = []
    m = re.match(r'^(x\d+), (\d+)(?: ; 0x[0-9a-f]+)?$', ops) if mnem == 'adrp' else None
    if m:
        rd = int(m.group(1)[1:]); A = pc - fs
        # otool's decimal operand is the destination page in object space; convert back to real addresses
        obj_page = int(m.group(2)) << 12
        real_page = obj_page - (A & ~0xFFF) + (pc & ~0xFFF)
        val[rd] = real_page; age[rd] = idx
    m = re.match(r'^(x\d+), (x\d+), #0x([0-9a-f]+)(?:, lsl #12)?$', ops) if mnem in ('add',) else None
    if m and int(m.group(2)[1:]) < 31:
        rd, rn, imm = int(m.group(1)[1:]), int(m.group(2)[1:]), int(m.group(3), 16)
        val[rd] = (val[rn] + imm) if (isinstance(val[rn], int) and idx - age[rn] < 120) else None; age[rd] = idx
        if isinstance(val[rd], int):
            what = plugdb.describe(db, val[rd])
            if what: ann.append('= %s' % what[:110])
            elif val[rd] in FSTARTS: ann.append('= code at function 0x%x' % val[rd])
    m = re.match(r'^(x\d+), (x\d+)$', ops) if mnem == 'mov' else None
    if m and int(m.group(2)[1:]) < 31:
        rd, rn = int(m.group(1)[1:]), int(m.group(2)[1:]); val[rd] = val[rn]; age[rd] = age[rn]
    m = re.match(r'^(x\d+), \[(x\d+|sp)(?:, #(-?0x[0-9a-f]+|\d+))?\]$', ops) if mnem == 'ldr' else None
    if m:
        rd = int(m.group(1)[1:]); rn = m.group(2); imm = int(m.group(3), 0) if m.group(3) else 0
        base = val[int(rn[1:])] if rn != 'sp' and int(rn[1:]) < 31 else None
        if isinstance(base, int) and idx - age[int(rn[1:])] < 120:
            a = base + imm
            what = plugdb.describe(db, a)
            if what: ann.append('@0x%x = %s' % (a, what[:120]))
            val[rd] = ('mem', a); age[rd] = idx
        else:
            val[rd] = None
    m = re.match(r'^(x\d+), \[(x\d+), (x\d+), lsl #3\]$', ops) if mnem == 'ldr' else None
    if m:
        rd, rb, ri = int(m.group(1)[1:]), int(m.group(2)[1:]), int(m.group(3)[1:])
        tb = val[rb] if rb < 31 else None
        if tb is not None and idx - age[rb] < 120:
            base = tb[1] if isinstance(tb, tuple) else tb
            tg = []
            for j in range(16):
                st = db['slots'].get(base + 8 * j)
                if not st: break
                tg.append(st[1])
            if tg: ann.append('table@0x%x -> %s' % (base, ' '.join('0x%x' % t for t in tg)))
    if mnem == 'blr':
        r = int(ops[1:]) if ops.startswith('x') else None
        if r is not None and isinstance(val[r], tuple):
            ann.append('call %s' % (plugdb.describe(db, val[r][1]) or ('sub_0x%x' % val[r][1])))
    if mnem in ('bl', 'b') and ops.startswith('0x'):
        t = fs + int(ops, 16); what = plugdb.describe(db, t)      # otool prints targets relative to the start of the assembled bytes
        ann.append(('%s' % what) if what else ('loc_%x%s' % (t, ' (same function)' if fs <= t < fe else '')))
    if mnem == 'br':
        r = int(ops[1:]) if ops.startswith('x') else None
        if r is not None and isinstance(val[r], tuple):
            what = plugdb.describe(db, val[r][1]); ann.append('-> %s' % (what or '0x%x' % val[r][1]))
    if val and isinstance(val[0], tuple) and mnem in ('blr',) and False: pass
    # show x0 (often the receiver of the next msgSend) when it is a class ref or string
    txt = '+0x%-8x %-8s %s' % (pc, mnem, ops)
    if ann: txt += '    ; ' + ' | '.join(ann)
    if grep is None or grep.search(txt): lines.append(txt)
for line in out.split('\n'):
    parts = [p.strip() for p in line.split('\t') if p.strip()]
    if len(parts) < 3: continue
    try: a = int(parts[0], 16)
    except ValueError: continue
    note(fs + a, parts[1], ' '.join(parts[2:]))
print('\n'.join(lines[:700]))
