"""Statically decrypt the plugin's per-byte XOR-obfuscated strings.
The initialisers contain fully unrolled code: ldrb Wt,[Xs,#i] ; (mov WK,#k) ; eor Wt,Wt,(k|WK) ; strb Wt,[Xd,#i].
This scans __text for that pattern and writes the plaintext bytes into a copy of the image.
usage: decrypt_strings.py <in.dylib> <out.dylib> <strings.tsv>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, subprocess
src_path, out_path, tsv_path = sys.argv[1], sys.argv[2], sys.argv[3]
data = bytearray(open(src_path, 'rb').read())
L = subprocess.run(['otool', '-l', src_path], capture_output=True, text=True).stdout.split('\n')
segs = []; sect = {}; cur = None
i = 0
while i < len(L):
    s = L[i].split()
    if s[:1] == ['cmd'] and 'LC_SEGMENT_64' in s:
        segs.append((L[i+2].split()[1], int(L[i+3].split()[1], 16), int(L[i+4].split()[1], 16), int(L[i+5].split()[1], 0), int(L[i+6].split()[1], 0))); i += 7; continue
    if s[:1] == ['sectname']:
        cur = s[1]; sect[cur] = (int(L[i+2].split()[1], 16), int(L[i+3].split()[1], 16), int(L[i+4].split()[1], 0)); i += 5; continue
    i += 1
def foff(vm):
    for nm, va, vs, fo, fs in segs:
        if va <= vm < va + vs:
            return vm - va + fo
    raise ValueError('vm 0x%x outside image' % vm)
text_addr, text_size, text_off = sect['__text']
# __TEXT is identity-mapped (vmaddr == fileoff) in this dylib
assert text_addr == text_off, 'text not identity-mapped'
words = struct.unpack_from('<%dI' % (text_size // 4), data, text_off)
U32 = (1 << 32) - 1
def logimm(w):
    N = (w >> 22) & 1; immr = (w >> 16) & 0x3F; imms = (w >> 10) & 0x3F
    size = 64 if (w >> 31) & 1 else 32
    ln = (((N << 6) | ((~imms) & 0x3F)).bit_length()) - 1
    if ln < 1: return None
    esize = 1 << ln
    if esize > size: return None
    S = imms & (esize - 1); R = immr & (esize - 1)
    if S == esize - 1: return None
    welem = (1 << (S + 1)) - 1
    wmask = ((welem >> R) | (welem << (esize - R))) & ((1 << esize) - 1) if R else welem
    out = 0
    for k in range(size // esize): out |= wmask << (k * esize)
    return out
addr = [None] * 32; age = [0] * 32      # last adrp/add result per register and when it was set (index 31 = zr, never trusted)
val = [None] * 32                      # per register: int (plain byte / key) or ('src', address)
writes = 0; groups = {}; WLOG = []; ALLSTRB = []
pc0 = text_addr
for n, w in enumerate(words):
    if (w & 0x9F000000) == 0x90000000:          # adrp
        rd = w & 31
        imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
        if imm & (1 << 20): imm -= (1 << 21)
        if rd < 31:
            addr[rd] = ((pc0 + 4 * n) & ~0xFFF) + (imm << 12); age[rd] = n; val[rd] = None
        continue
    if (w & 0xFF800000) == 0x91000000:          # add Xd, Xn, #imm (64-bit, no shift)
        rn = (w >> 5) & 31; rd = w & 31
        if rd < 31:
            if rn < 31 and addr[rn] is not None and n - age[rn] < 400:
                addr[rd] = addr[rn] + ((w >> 10) & 0xFFF); age[rd] = n
            else:
                addr[rd] = None
            val[rd] = None
        continue
    if (w & 0xFFC00000) == 0x39400000:          # ldrb Wt, [Xn, #imm]
        rt = w & 31; rn = (w >> 5) & 31
        a = addr[rn] if rn < 31 else None
        val[rt] = ('src', a + ((w >> 10) & 0xFFF)) if (a is not None and n - age[rn] < 400) else None
        continue
    if (w & 0xFFE00000) == 0x52800000:          # movz Wt, #imm
        if (w & 31) < 31: val[w & 31] = (w >> 5) & 0xFF
        continue
    if (w & 0xFFE00000) == 0x12800000:          # movn Wt, #imm
        if (w & 31) < 31: val[w & 31] = (~((w >> 5) & 0xFFFF)) & 0xFF
        continue
    if (w & 0xFF800000) == 0x52000000:          # eor Wd, Wn, #imm (32-bit)
        rn = (w >> 5) & 31; rd = w & 31; imm = logimm(w)
        if rd >= 31: continue
        v = val[rn]
        if imm is not None and isinstance(v, tuple):
            plain = data[foff(v[1])] ^ (imm & 0xFF)
            val[rd] = plain
        else:
            val[rd] = None
        continue
    if (w & 0x7F200000) == 0x4A000000:          # eor Wd, Wn, Wm (32-bit)
        rn = (w >> 5) & 31; rm = (w >> 16) & 31; rd = w & 31
        if rd >= 31: continue
        a = val[rn] if rn < 31 else None; b = val[rm] if rm < 31 else None
        if isinstance(a, tuple) and isinstance(b, int):
            val[rd] = data[foff(a[1])] ^ b
        else:
            val[rd] = None
        continue
    if (w & 0xFFE0FFE0) == 0x2A2003E0:          # mvn Wd, Wm  (ORN Wd, WZR, Wm): plain = ~cipher & 0xff
        rm = (w >> 16) & 31; rd = w & 31
        if rd < 31:
            v = val[rm]
            val[rd] = ((~data[foff(v[1])]) & 0xFF) if isinstance(v, tuple) else (None if v is None else ((~v) & 0xFF))
        continue
    if (w & 0xFFC00000) == 0x39000000:          # strb Wt, [Xn, #imm]
        rt = w & 31; rn = (w >> 5) & 31; v = val[rt]
        if isinstance(v, int) and rn < 31 and addr[rn] is not None and n - age[rn] < 400:
            dst = addr[rn] + ((w >> 10) & 0xFFF)
            ALLSTRB.append((dst, pc0 + 4 * n))
            try:
                o = foff(dst)
            except ValueError:
                continue
            data[o] = v; writes += 1; WLOG.append((dst, pc0 + 4 * n, v))
            groups.setdefault(dst >> 12, []).append((dst, v))
        continue
print('decrypted bytes written: %d | pages touched: %d' % (writes, len(groups)))
import json; json.dump({'w': WLOG, 's': ALLSTRB}, open(DEC + '/writes.json', 'w'))
open(out_path, 'wb').write(data)
# dump NUL-terminated strings made of decrypted bytes
rows = []
allb = sorted(b for bs in groups.values() for b in bs)
run = []
def flush(run):
    if len(run) < 2: return
    raw = bytes(v for a, v in run)
    try: s = raw.decode('utf-8')
    except UnicodeDecodeError:
        s = raw.decode('utf-8', 'replace')
    if all((c.isprintable() or c in '\n\t') for c in s) and sum(c.isalpha() for c in s) >= 2:
        rows.append((run[0][0], s))
for a, v in allb:
    if run and a == run[-1][0] + 1: run.append((a, v))
    else: flush(run); run = [(a, v)]
flush(run)
with open(tsv_path, 'w', encoding='utf-8') as f:
    for a, s in rows: f.write('0x%x\t%s\n' % (a, s.replace('\n', '\\n')))
print('decrypted strings: %d | with CJK text: %d | ascii only: %d' % (len(rows), sum(1 for a, s in rows if any('\u4e00' <= c <= '\u9fff' for c in s)), sum(1 for a, s in rows if all(ord(c) < 128 for c in s))))
