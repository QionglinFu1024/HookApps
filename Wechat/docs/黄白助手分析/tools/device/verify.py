"""Compare a freshly signed app bundle with the published one, file by file.
usage: verify.py <published app dir> <new app dir>
Lists files that exist in only one of them and files whose bytes differ. For Mach-O files it says whether the
bytes outside the code-signature blob (LC_CODESIGNATURE) are identical, i.e. whether only the signature changed.
(Used to check that the diagnostic package differs from the published one in the injected library only.)"""
import sys, hashlib, struct
from pathlib import Path


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def sig_range(data):
    """(dataoff, datasize) of LC_CODESIGNATURE in a thin 64-bit little-endian Mach-O, else None"""
    if len(data) < 32 or data[:4] != b'\xcf\xfa\xed\xfe':
        return None
    ncmd = struct.unpack_from('<I', data, 16)[0]
    off = 32
    for _ in range(ncmd):
        cmd, size = struct.unpack_from('<II', data, off)
        if cmd == 0x1d:
            return struct.unpack_from('<II', data, off + 8)
        off += size
    return None


a, b = Path(sys.argv[1]), Path(sys.argv[2])
fa = sorted(p.relative_to(a) for p in a.rglob('*') if p.is_file())
fb = sorted(p.relative_to(b) for p in b.rglob('*') if p.is_file())
only_a, only_b = sorted(set(fa) - set(fb)), sorted(set(fb) - set(fa))
print('files: published %d, new %d; only in published: %d; only in new: %d' % (len(fa), len(fb), len(only_a), len(only_b)))
for r in only_a: print('   only in published:', r)
for r in only_b: print('   only in new:      ', r)
same = 0
for r in sorted(set(fa) & set(fb)):
    pa, pb = a / r, b / r
    if sha(pa) == sha(pb):
        same += 1
        continue
    if pa.stat().st_size != pb.stat().st_size:
        print('DIFFERENT SIZE   %s (%d -> %d)' % (r, pa.stat().st_size, pb.stat().st_size))
        continue
    x, y = pa.read_bytes(), pb.read_bytes()
    s = sig_range(x)
    if s and s == sig_range(y):
        o, n = s
        outside = x[:o] == y[:o] and x[o + n:] == y[o + n:]
        print('DIFFERENT        %s  code signature at %d+%d; bytes outside it %s' % (r, o, n, 'IDENTICAL (only the signature changed)' if outside else 'DIFFER TOO'))
    else:
        first = next(i for i in range(len(x)) if x[i] != y[i])
        last = len(x) - 1 - next(i for i in range(len(x)) if x[-1 - i] != y[-1 - i])
        print('DIFFERENT        %s  %d bytes, differing from %d to %d (not a Mach-O signature-only change)' % (r, len(x), first, last))
print('identical files: %d of %d common' % (same, len(set(fa) & set(fb))))
