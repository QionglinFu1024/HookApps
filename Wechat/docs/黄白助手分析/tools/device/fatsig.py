"""For Mach-O files (thin or fat): report every byte range that differs between two same-size files and whether all of
them fall inside code-signature blobs (LC_CODESIGNATURE of each slice).
usage: fatsig.py <file A> <file B>"""
import struct, sys

a = open(sys.argv[1], 'rb').read()
b = open(sys.argv[2], 'rb').read()
print('sizes: %d / %d, magic %s' % (len(a), len(b), a[:4].hex()))

def sig_off(data, base):
    """(dataoff, datasize) of LC_CODESIGNATURE of the 64-bit Mach-O starting at base"""
    if data[base:base + 4] == b'\xce\xfa\xed\xfe':      # 32-bit
        ncmd = struct.unpack_from('<I', data, base + 16)[0]
        off = base + 28
    elif data[base:base + 4] == b'\xcf\xfa\xed\xfe':    # 64-bit
        ncmd = struct.unpack_from('<I', data, base + 16)[0]
        off = base + 32
    else:
        return None
    for _ in range(ncmd):
        cmd, size = struct.unpack_from('<II', data, off)
        if cmd == 0x1d:
            o, n = struct.unpack_from('<II', data, off + 8)
            return base + o, n
        off += size
    return None

ranges = []
magic = struct.unpack_from('>I', a)[0]
if magic == 0xcafebabe:
    n = struct.unpack_from('>I', a, 4)[0]
    for i in range(n):
        cpu, sub, off, length, align = struct.unpack_from('>IIIII', a, 8 + 20 * i)
        s = sig_off(a, off)
        print('slice %d: cpu 0x%x at %d len %d, signature at %s' % (i, cpu, off, length, s))
        if s: ranges.append(s)
else:
    s = sig_off(a, 0)
    print('thin, signature at %s' % (s,))
    if s: ranges.append(s)

def inside(pos):
    return any(o <= pos < o + n for o, n in ranges)

diff = [i for i in range(min(len(a), len(b))) if a[i] != b[i]]
outside = [i for i in diff if not inside(i)]
print('differing bytes: %d; of those outside signature blobs: %d' % (len(diff), len(outside)))
if outside:
    print('first outside offset: %d, last: %d' % (outside[0], outside[-1]))
