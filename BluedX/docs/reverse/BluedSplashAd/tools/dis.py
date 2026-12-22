# Print annotated disassembly for an address range of an `otool -tV` dump (sorted by address; found by binary search).
# Usage: python3 -I dis.py <text.S> <stubmap> <from> <to>    addresses: 16 hex digits or 0x-prefixed
import mmap, re, sys

text_path, map_path, lo, hi = sys.argv[1:5]
norm = lambda s: s[2:].rjust(16, '0') if s.startswith('0x') else s.rjust(16, '0')
lo, hi = norm(lo).encode(), norm(hi).encode()
stubs = {}
for line in open(map_path):
    a, _, sel = line.rstrip('\n').partition('\t')
    stubs[int(a, 16)] = sel
pat = re.compile(rb'\t(bl|b)\t0x([0-9a-f]+)')

with open(text_path, 'rb') as f:
    text = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    L, R = 0, len(text)
    while L < R:
        M = text.rfind(b'\n', 0, (L + R) // 2) + 1
        if text[M:M + 16] >= lo:
            R = M
        else:
            nl = text.find(b'\n', M)
            L = len(text) if nl < 0 else nl + 1
    pos = L
    while pos < len(text) and text[pos:pos + 16] < hi:
        nl = text.find(b'\n', pos)
        nl = len(text) if nl < 0 else nl
        line = text[pos:nl]
        m = pat.search(line)
        if m and int(m.group(2), 16) in stubs:
            line += b'   ; ' + stubs[int(m.group(2), 16)].encode()
        sys.stdout.write(line.decode('ascii', 'replace') + '\n')
        pos = nl + 1
