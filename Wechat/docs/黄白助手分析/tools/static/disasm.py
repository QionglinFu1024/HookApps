"""Disassemble a byte range of an arm64 Mach-O by hand-assembling it into a temp object.
usage: disasm.py <binary> <file_offset_hex> <length_bytes> <label_base_hex> [branch_base_hex]
label_base is added to each address label; branch_base is added to each branch target label."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, subprocess, tempfile, os, re
binary, off, length, base = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3]), int(sys.argv[4], 16)
bbase = int(sys.argv[5], 16) if len(sys.argv) > 5 else base
with open(binary, 'rb') as f:
    f.seek(off); data = f.read(length)
d = tempfile.mkdtemp(prefix='wcp-dis.')
src = os.path.join(d, 'x.s'); obj = os.path.join(d, 'x.o')
with open(src, 'w', 'w') if False else open(src, 'w') as f:
    f.write('.text\n')
    for i in range(0, len(data), 4):
        f.write('.byte ' + ', '.join(str(b) for b in data[i:i+4]) + '\n')
subprocess.run(['xcrun', 'clang', '-arch', 'arm64', '-c', src, '-o', obj], check=True)
out = subprocess.run(['xcrun', 'otool', '-tV', obj], capture_output=True, text=True).stdout
for line in out.split('\n'):
    parts = line.split('\t')
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) < 3:
        continue
    try:
        addr = int(parts[0], 16)
    except ValueError:
        continue
    mnem, ops = parts[1], '\t'.join(parts[2:])
    # branch targets are printed relative to the object (base 0): shift them so they read as image offsets
    def fix(m):
        v = int(m.group(0), 16)
        v = v - (1 << 32) if v >= (1 << 31) else v
        return '0x%x' % (v + bbase)
    ops = re.sub(r'\b0x[0-9a-f]{6,16}\b', fix, ops)
    print('+0x%-9x %-8s %s' % (base + addr, mnem, ops))
