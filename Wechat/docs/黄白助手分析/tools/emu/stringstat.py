"""Global quality check of a decrypted plugin image: every constant NSString record in __data
({isa, flags 0x7c8 UTF-8 / 0x7d0 UTF-16, data pointer, length}) must point at text that is valid in its encoding and
followed by its terminator. Prints the counts and writes the invalid ones to a TSV.
usage: stringstat.py <image.dylib> [invalid_out.tsv]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, struct, collections
_s.path.insert(0, EMU); from hbemu import *

def valid(img, d, L, utf16):
    if utf16:
        raw = img[d:d + 2 * L]
        if len(raw) != 2 * L or img[d + 2 * L:d + 2 * L + 2] != b'\0\0': return False
        i = 0
        while i < 2 * L:
            u = raw[i] | raw[i + 1] << 8
            if 0xD800 <= u < 0xDC00:                               # surrogate pair (emoji): must be followed by a low surrogate
                if i + 3 >= 2 * L: return False
                v = raw[i + 2] | raw[i + 3] << 8
                if not 0xDC00 <= v < 0xE000: return False
                i += 4; continue
            if u == 0 or 0xD800 <= u < 0xE000 or u >= 0xFFF0: return False
            if u < 32 and u not in (9, 10, 13): return False
            i += 2
        return True
    raw = img[d:d + L]
    if len(raw) != L or img[d + L] != 0: return False
    try: t = raw.decode('utf-8')
    except UnicodeDecodeError: return False
    return '\ufffd' not in t and all(ord(c) >= 32 or c in '\n\r\t' for c in t)

def records(E, img):
    """(record address, data address, length, encoding, text) for every constant NSString.
    A record is {isa, flags, data pointer, length} and is NOT aligned in this plugin: find the flags qword
    (0x7c8 UTF-8 / 0x7d0 UTF-16) at any offset and require the isa to be the bound NSConstantString stub."""
    a, s, o = E.sect['__data']; out = []
    for flags, u16 in ((b'\xc8\x07\x00\x00\x00\x00\x00\x00', False), (b'\xd0\x07\x00\x00\x00\x00\x00\x00', True)):
        for m in re.finditer(re.escape(flags), img[a:a + s]):
            k = a + m.start()
            if k < 8: continue
            isa = struct.unpack_from('<Q', img, k - 8)[0]
            if not (STUB <= isa < STUB + STUBSZ): continue
            p2, p3 = struct.unpack_from('<QQ', img, k + 8)
            if not (0x100000000 <= p2 < 0x100000000 + E.total) or p3 >= 100000: continue
            d = p2 - 0x100000000; L = p3
            raw = img[d:d + 2 * L] if u16 else img[d:d + L]
            out.append((k - 8, d, L, 'U16' if u16 else 'U8', raw.decode('utf-16-le', 'replace') if u16 else raw.decode('utf-8', 'replace')))
    out.sort()
    return out

if __name__ == '__main__':
    import sim
    img = open(sys.argv[1], 'rb').read()
    S = sim.Sim(); E = S.E
    recs = records(E, img); bad = [r for r in recs if not valid(img, r[1], r[2], r[3] == 'U16')]
    enc = collections.Counter(r[3] for r in recs)
    print('constant NSString records: %d (%s)   valid: %d   invalid: %d' % (len(recs), dict(enc), len(recs) - len(bad), len(bad)))
    if len(sys.argv) > 2:
        with open(sys.argv[2], 'w', encoding='utf-8') as f:
            f.write('记录地址\t数据地址\t长度\t编码\t当前内容\n')
            for rec, d, L, e, t in bad: f.write('%x\t%x\t%d\t%s\t%s\n' % (rec, d, L, e, t.replace('\t', ' ').replace('\n', '\\n')))
    for rec, d, L, e, t in bad[:int(sys.argv[3]) if len(sys.argv) > 3 else 0]:
        print('  %x -> %x len %d %s: %r' % (rec, d, L, e, t[:70]))
