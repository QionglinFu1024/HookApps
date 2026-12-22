# Read-only recon: which function / ObjC method contains each given code address.
# Usage: python3 -I owner.py <Mach-O> <otool -ov output> <0xADDRESS>...
import bisect, struct, sys

path, ov_path, addrs = sys.argv[1], sys.argv[2], [int(a, 16) for a in sys.argv[3:]]
data = open(path, 'rb').read()
ncmds = struct.unpack_from('<I', data, 16)[0]
off, base, func_starts_off, func_starts_size = 32, None, 0, 0
for _ in range(ncmds):
    cmd, size = struct.unpack_from('<II', data, off)
    if cmd == 0x19 and data[off + 8:off + 24].rstrip(b'\0') == b'__TEXT':
        base = struct.unpack_from('<Q', data, off + 24)[0]
    elif cmd == 0x26:
        func_starts_off, func_starts_size = struct.unpack_from('<II', data, off + 8)
    off += size

starts, pc, val, shift = [], func_starts_off, 0, 0
while pc < func_starts_off + func_starts_size:
    b = data[pc]; pc += 1
    val |= (b & 0x7F) << shift
    if b & 0x80:
        shift += 7; continue
    if val == 0: break
    starts.append((starts[-1] if starts else base) + val)
    val, shift = 0, 0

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
by_imp = {imp: f'{c} {s}' for imp, c, s in methods}

for a in addrs:
    i = bisect.bisect_right(starts, a) - 1
    fs = starts[i] if i >= 0 else None
    end = starts[i + 1] if i + 1 < len(starts) else None
    print(f'{a:#x}: 所在函数 {fs:#x}' + (f' ～ {end:#x}' if end else '') + f'  {by_imp.get(fs, "<非 ObjC 函数>")}')
