# Resolve Mach-O arm64 objc_msgSend stubs (adrp x1 / ldr x1, then adrp/ldr x16 + br x16) to selector names.
# Usage: python3 -I stubsel.py <Mach-O file> <stub-addr>...
import struct, sys

path = sys.argv[1]
addrs = [int(a, 16) for a in sys.argv[2:]]
data = open(path, 'rb').read()
ncmds = struct.unpack_from('<I', data, 16)[0]
off, segs = 32, []
for _ in range(ncmds):
    cmd, size = struct.unpack_from('<II', data, off)
    if cmd == 0x19:  # LC_SEGMENT_64
        name = data[off + 8:off + 24].rstrip(b'\0').decode()
        vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', data, off + 24)
        segs.append((name, vmaddr, vmsize, fileoff))
    off += size
base = segs[0][1]

def foff(va):
    for _, vmaddr, vmsize, fileoff in segs:
        if vmaddr <= va < vmaddr + vmsize:
            return fileoff + (va - vmaddr)
    return None

def u32(va): return struct.unpack_from('<I', data, foff(va))[0]
def u64(va): return struct.unpack_from('<Q', data, foff(va))[0]

def cstr(va):
    o = foff(va)
    if o is None: return None
    e = data.index(b'\0', o)
    s = data[o:e]
    return s.decode('ascii') if s and all(32 <= c < 127 for c in s) else None

def adrp(insn, pc):
    imm = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 3)
    if imm & (1 << 20): imm -= 1 << 21
    return ((pc >> 12) + imm) << 12

for a in addrs:
    i0, i1 = u32(a), u32(a + 4)
    if (i0 & 0x9F000000) != 0x90000000 or (i1 & 0xFFC00000) != 0xF9400000:
        print(f'{a:#x}: 不是 adrp/ldr 形式的 stub'); continue
    selref = adrp(i0, a) + ((i1 >> 10) & 0xFFF) * 8
    raw = u64(selref)
    found = None
    for shift in (-1, 15, 9):  # -1 = plain pointer; others = DYLD_CHAINED_PTR_64 layouts
        vals = (raw,) if shift < 0 else ((raw >> shift) & 0xFFFFFFFFF, base + ((raw >> shift) & 0xFFFFFFFFF))
        for tgt in vals:
            s = cstr(tgt)
            if s: found = (tgt, s); break
        if found: break
    print(f'{a:#x}: selref {selref:#x} raw {raw:#018x} -> ' + (f'{found[0]:#x} {found[1]}' if found else 'unresolved'))
