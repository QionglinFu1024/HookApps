# Read-only recon: who calls a given Objective-C selector (or method IMP) in a stripped arm64 Mach-O.
# Usage: python3 -I callers.py <Mach-O> <otool -ov output> <query> [<query>...]
#   query = selector             调用点 = 分支到它的消息桩（__objc_stubs），或自己装 x1 后 blr x16 直接发
#           imp:Class selector   分支到这个方法 IMP 的调用点（同类的直接调用不走消息桩）；shell 里要加引号当成一个参数
#           0xADDRESS            分支到任意地址的调用点
#           --stubmap=FILE       （单独用）把全部「消息桩地址 选择器」写到 FILE，给 dis.py 做注释用
import bisect, struct, sys

path, ov_path, queries = sys.argv[1], sys.argv[2], sys.argv[3:]
data = open(path, 'rb').read()
ncmds = struct.unpack_from('<I', data, 16)[0]
off, sections, func_starts_off, func_starts_size = 32, [], 0, 0
text_base = None
for _ in range(ncmds):
    cmd, size = struct.unpack_from('<II', data, off)
    if cmd == 0x19:  # LC_SEGMENT_64
        segname = data[off + 8:off + 24].rstrip(b'\0').decode()
        vmaddr, vmsize, fileoff = struct.unpack_from('<QQQ', data, off + 24)
        if segname == '__TEXT':
            text_base = vmaddr
        nsects = struct.unpack_from('<I', data, off + 64)[0]
        for i in range(nsects):
            s = off + 72 + i * 80
            sectname = data[s:s + 16].rstrip(b'\0').decode()
            addr, ssize, soff = struct.unpack_from('<QQI', data, s + 32)
            sections.append((segname, sectname, addr, ssize, soff))
    elif cmd == 0x26:  # LC_FUNCTION_STARTS
        func_starts_off, func_starts_size = struct.unpack_from('<II', data, off + 8)
    off += size

def sect(seg, name):
    for s in sections:
        if s[0] == seg and s[1] == name:
            return s
    raise SystemExit(f'missing section {seg},{name}')

def va2off(va):
    for _, _, addr, ssize, soff in sections:
        if addr <= va < addr + ssize:
            return soff + (va - addr)
    return None

def adrp(insn, pc):
    imm = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 3)
    if imm & (1 << 20): imm -= 1 << 21
    return ((pc >> 12) + imm) << 12

def branch_target(w, a):
    op = w & 0xFC000000
    if op != 0x94000000 and op != 0x14000000:
        return None
    imm = w & 0x03FFFFFF
    if imm & 0x02000000: imm -= 0x04000000
    return a + (imm << 2)

def cstr(va):
    o = va2off(va)
    if o is None: return None
    e = data.index(b'\0', o)
    s = data[o:e]
    return s.decode('ascii') if s and all(32 <= c < 127 for c in s) else None

def selref_name(selref):
    o = va2off(selref)
    if o is None: return None
    raw = struct.unpack_from('<Q', data, o)[0]
    for tgt in (raw & 0xFFFFFFFFFF, text_base + ((raw >> 15) & 0xFFFFFFFFF), text_base + ((raw >> 9) & 0xFFFFFFFFF)):
        name = cstr(tgt)
        if name: return name
    return None

# 1. message stubs: fixed 32-byte slots, each = adrp x1 / ldr x1,[x1] / adrp x16 / ldr x16 / br x16 / brk x3
_, _, stub_addr, stub_size, stub_off = sect('__TEXT', '__objc_stubs')
stubs = {}
for i in range(stub_size // 32):
    a = stub_addr + i * 32
    i0, i1, i2, i3, i4 = struct.unpack_from('<5I', data, stub_off + i * 32)
    if (i0 & 0x9F00001F) != 0x90000001 or (i1 & 0xFFC003FF) != 0xF9400021 or i4 != 0xD61F0200:
        continue
    name = selref_name(adrp(i0, a) + ((i1 >> 10) & 0xFFF) * 8)
    if name: stubs.setdefault(name, []).append(a)

if queries and queries[0].startswith('--stubmap='):  # only dump "stub-address selector" for every stub
    with open(queries[0][10:], 'w') as f:
        for name, lst in stubs.items():
            for a in lst: f.write(f'{a:#x}\t{name}\n')
    print(f'消息桩 {sum(len(v) for v in stubs.values())} 个 → {queries[0][10:]}')
    sys.exit(0)

# 2. function starts
starts, pc, val, shift = [], func_starts_off, 0, 0
while pc < func_starts_off + func_starts_size:
    b = data[pc]; pc += 1
    val |= (b & 0x7F) << shift
    if b & 0x80:
        shift += 7; continue
    if val == 0: break
    starts.append((starts[-1] if starts else text_base) + val)
    val, shift = 0, 0

# 3. ObjC method IMPs from otool -ov
methods, cls, pending = [], None, None
for line in open(ov_path, errors='replace'):
    if line.startswith('        name '):
        parts = line.split()
        if len(parts) == 3: cls = parts[2]
    elif line.startswith('            name '):
        parts = line.split()
        pending = parts[2] if len(parts) == 3 else None
    elif line.startswith('            imp ') and pending:
        methods.append((int(line.split()[1], 16), cls, pending))
        pending = None
methods.sort()
imps = [m[0] for m in methods]

def owner(addr):
    i = bisect.bisect_right(starts, addr) - 1
    fs = starts[i] if i >= 0 else None
    j = bisect.bisect_left(imps, fs) if fs is not None else -1
    if fs is not None and j < len(methods) and methods[j][0] == fs:
        return fs, f'{methods[j][1]} {methods[j][2]}'
    return fs, '<非 ObjC 函数>'

# 4. queries
wanted = {q for q in queries if not q.startswith('imp:') and not q.startswith('0x')}
direct = {}
for q in queries:
    if q.startswith('imp:'):
        cls_name, _, sel = q[4:].partition(' ')
        found = sorted({m for m in methods if m[1] == cls_name and m[2] == sel})
        print(f'--- {q}：IMP {[hex(m[0]) for m in found] or "没找到"}')
        for imp, c, s in found:
            direct.setdefault(imp, []).append(q)
    elif q.startswith('0x'):
        direct.setdefault(int(q, 16), []).append(q)

# 5. scan __text for bl/b to stubs, direct targets, or objc_msgSend with x1 = selector ref
_, _, text_addr, text_size, text_off = sect('__TEXT', '__text')
words = struct.unpack_from(f'<{text_size // 4}I', data, text_off)
stub_targets = {a: name for name in wanted for a in stubs.get(name, [])}

def resolve_x1(idx):
    # 往前找最近的 `adrp x1, page` + `ldr x1, [x1, off]`（选择器引用）
    lo = max(idx - 24, 0)
    for j in range(idx - 1, lo - 1, -1):
        i1 = words[j]
        if (i1 & 0xFFC003FF) != 0xF9400021: continue
        for k in range(j - 1, lo - 1, -1):
            i0 = words[k]
            if (i0 & 0x9F00001F) != 0x90000001: continue
            return selref_name(adrp(i0, text_addr + k * 4) + ((i1 >> 10) & 0xFFF) * 8)
        return None
    return None

hits = []
for idx, w in enumerate(words):
    a = text_addr + idx * 4
    if w == 0xD63F0200 or w == 0xD61F0200:  # blr x16 / br x16：不走消息桩，自己装 x1 后直接发
        name = resolve_x1(idx)
        if name in wanted:
            hits.append((name, a, 'blr' if w & 0x00400000 else 'br ', '直发'))
        continue
    if (w & 0x7C000000) != 0x14000000:
        continue
    t = branch_target(w, a)
    kind = 'bl' if w & 0x80000000 else 'b '
    if t in stub_targets:
        hits.append((stub_targets[t], a, kind, '消息桩'))
    elif t in direct:
        hits.append((direct[t][0], a, kind, '直接'))

print(f'消息桩 {sum(len(v) for v in stubs.values())} 个')
for q in queries:
    mine = [h for h in hits if h[0] == q]
    print(f'=== {q}：消息桩 {[hex(a) for a in stubs.get(q, [])] if q in wanted else "-"}，调用点 {len(mine)} 处 ===')
    for _, a, kind, how in mine:
        fs, who = owner(a)
        print(f'  {a:#x} {kind} {how}  所在函数 {fs:#x}  {who}')
