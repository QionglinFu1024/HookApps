"""Function index of the plugin on the fully decrypted image.
One linear pass over __text; per function: WeChat/system classes looked up (objc_getClass / NSClassFromString ...),
constant strings referenced, selectors sent, imported functions called, plugin functions called, block literals.
Result: data/dec/findex.pkl  {function start: dict(lo, hi, size, classes, strings, cstrings, selectors, imports, callees, blocks)}
  strings   constant NSStrings referenced (address of the record via adrp+add or a pointer slot)
  cstrings  C strings referenced (format strings, paths, keys ...)
  classes   names passed to objc_getClass / NSClassFromString, and classes taken from __objc_classrefs
  selectors selectors loaded from __objc_selrefs (in order of first use; receivers are not tracked here)
  imports   imported functions called (message sending / ref-counting left out)
  callees   plugin functions called directly; blocks = invoke functions of block literals
usage: findex.py   (about a minute)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, pickle, time, struct, collections, bisect
_s.path.insert(0, EMU); import sim, stringstat, refclasses
from hbemu import *
from capstone import *

IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_$.]*$')
CLASS_API = ('objc_getClass', 'objc_getMetaClass', 'objc_lookUpClass', 'NSClassFromString', 'objc_allocateClassPair')
QUIET = ('objc_msgSend', 'objc_retain', 'objc_release', 'objc_storeStrong', 'objc_retainAutoreleasedReturnValue', 'objc_retainAutoreleaseReturnValue',
         'objc_autoreleaseReturnValue', 'objc_autorelease', 'sel_registerName', 'objc_unsafeClaimAutoreleasedReturnValue', 'objc_sync_enter', 'objc_sync_exit')

def printable(t):
    return t is not None and 1 <= len(t) <= 300 and all(ord(c) >= 32 or c in '\n\r\t' for c in t) and '\ufffd' not in t

def function_starts():
    """offsets of all function starts of the plugin (LC_FUNCTION_STARTS = ULEB128 deltas); cached in data/dec/fstarts.txt"""
    p = os.path.join(DEC, 'fstarts.txt')
    if not os.path.exists(p):
        raw = E_ = open(PLUGIN, 'rb').read(); ncmds = struct.unpack_from('<I', raw, 16)[0]; off = 32; blob = None
        for _ in range(ncmds):
            cmd, size = struct.unpack_from('<II', raw, off)
            if cmd == 0x26: blob = raw[struct.unpack_from('<I', raw, off + 8)[0]:][:struct.unpack_from('<I', raw, off + 12)[0]]
            off += size
        starts = []; cur = 0; i = 0; delta = 0; shift = 0
        while i < len(blob):
            b = blob[i]; i += 1; delta |= (b & 0x7F) << shift; shift += 7
            if not b & 0x80:
                if delta == 0: break
                cur += delta; starts.append(cur); delta = 0; shift = 0
        open(p, 'w').write(' '.join('%x' % x for x in starts))
    return sorted(int(x, 16) for x in open(p).read().split())

def build(E, img):
    a, sz, _ = E.sect['__text']
    st = function_starts()
    stubs = refclasses.stubmap(E)                             # plugin __stubs entry (image-relative) -> import name
    # selector / class reference slots
    selrefs = {}
    sa, ss, _ = E.sect['__objc_selrefs']
    for o in range(sa, sa + ss, 8):
        v = struct.unpack_from('<Q', img, o)[0]
        if BASE <= v < BASE + len(img):
            e = img.find(b'\0', v - BASE, v - BASE + 400)
            if e > v - BASE: selrefs[o] = img[v - BASE:e].decode('utf-8', 'replace')
    clsrefs = {}
    sa, ss, _ = E.sect['__objc_classrefs']
    for o in range(sa, sa + ss, 8):
        v = struct.unpack_from('<Q', img, o)[0]
        if STUB <= v < STUB + STUBSZ: clsrefs[o] = E.stubs[v].replace('OBJC_CLASS_$_', '').replace('OBJC_METACLASS_$_', '')
    recs = {r[0]: (r[4], r[3]) for r in stringstat.records(E, img)}     # record address -> (text, encoding)
    cstr_lo, cstr_hi = E.sect['__cstring'][0], E.sect['__cstring'][0] + E.sect['__cstring'][1]
    dlo, dhi = E.sect['__data'][0], E.sect['__data'][0] + E.sect['__data'][1]
    def isblock(ad):
        """block literal in the data area (invoke function at +16)? returns its address"""
        if not (0x1798000 <= ad < 0x1ba0000) or ad + 24 > len(img): return False
        v = struct.unpack_from('<Q', img, ad + 16)[0] - BASE
        isa = struct.unpack_from('<Q', img, ad)[0]
        if not (STUB <= isa < STUB + STUBSZ) or 'Block' not in E.stubs[isa]: return False
        return 0x4000 <= v < a + sz
    def cstr(ad):
        if ad >= len(img) or not (cstr_lo <= ad < cstr_hi or dlo <= ad < dhi): return None
        e = img.find(b'\0', ad, ad + 300)
        if e <= ad: return None
        if not (cstr_lo <= ad < cstr_hi):                         # C strings decrypted on use live in __data: be strict there
            if e - ad < 4 or not all(32 <= b < 127 for b in img[ad:e]) or sum(chr(b).isalnum() for b in img[ad:e]) < 2: return None
        try: t = img[ad:e].decode('utf-8')
        except UnicodeDecodeError: return None
        return t if printable(t) else None
    stset = set(st)
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    funcs = collections.OrderedDict(); cur = None; f_i = -1
    pages = {}; x0 = None
    def fn(pc):
        nonlocal cur
        if cur is None or not (cur['lo'] <= pc < cur['hi']):
            f_i = bisect.bisect_right(st, pc) - 1; lo = st[f_i]; hi = st[f_i + 1] if f_i + 1 < len(st) else a + sz
            cur = funcs.get(lo)
            if cur is None:
                cur = funcs[lo] = dict(lo=lo, hi=hi, size=hi - lo, classes=[], strings=[], cstrings=[], selectors=[], imports=[], callees=[], blocks=[])
            else:
                if f_i != cur.get('idx'): pass
        return cur
    last = None
    for i in md.disasm(img[a:a + sz], a):
        pc = i.address; m = i.mnemonic; o = i.op_str; f = fn(pc)
        if pc == f['lo']: pages = {}; x0 = None
        x = re.match(r'^(x\d+), #(0x[0-9a-f]+)$', o)
        if m == 'adrp' and x: pages[x.group(1)] = int(x.group(2), 16); continue
        x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+)(?:, lsl #12)?$', o)
        if m == 'add' and x and x.group(2) in pages:
            rd = x.group(1); ad = pages[x.group(2)] + int(x.group(3), 16); pages.pop(x.group(2), None)
            if isblock(ad) and ad not in f['blocks']: f['blocks'].append(ad)
            elif ad in stset and ad != f['lo'] and ad not in f['callees']: f['callees'].append(ad)
            if ad in recs:                                        # address of a constant NSString record
                if ad not in [x[0] for x in f['strings']]: f['strings'].append((ad, recs[ad][0]))
                x0 = ('s', ad) if rd == 'x0' else (None if rd == 'x0' else x0)
            else:
                t = cstr(ad)
                if t and ad not in [x[0] for x in f['cstrings']]: f['cstrings'].append((ad, t))
                if rd == 'x0': x0 = ('c', ad) if t else None
                else:
                    pages[rd] = ad
                    x0 = None if rd == 'x0' else x0
            continue
        x = re.match(r'^(x\d+), \[(x\d+)(?:, #(-?0x[0-9a-f]+|\d+))?\]$', o)
        if m == 'ldr' and x and x.group(2) in pages:
            rd = x.group(1); ad = pages[x.group(2)] + (int(x.group(3), 0) if x.group(3) else 0); pages.pop(x.group(2), None)
            if ad in selrefs:
                if not f['selectors'] or f['selectors'][-1] != selrefs[ad]: f['selectors'].append(selrefs[ad])
            elif ad in clsrefs:
                if not f['classes'] or f['classes'][-1] != clsrefs[ad]: f['classes'].append(clsrefs[ad])
            elif ad in recs:
                if ad not in [x[0] for x in f['strings']]: f['strings'].append((ad, recs[ad][0]))
                if rd == 'x0': x0 = ('s', ad)
            else:
                v = struct.unpack_from('<Q', img, ad)[0] if ad + 8 <= len(img) else 0
                if isblock(ad) and ad not in f['blocks']: f['blocks'].append(ad)
                if rd == 'x0': x0 = None
            continue
        if m in ('bl', 'b') and o.startswith('#'):
            t = int(o.lstrip('#'), 16); nm = stubs.get(t)
            if nm:
                if nm in CLASS_API and x0:
                    t2 = cstr(x0[1]) if x0[0] == 'c' else recs[x0[1]][0]
                    if t2 and t2 not in f['classes']: f['classes'].append(t2)
                    x0 = None
                if nm not in QUIET and (not f['imports'] or f['imports'][-1] != nm): f['imports'].append(nm)
            elif 0x4000 <= t < a + sz and t in st and (not f['callees'] or f['callees'][-1] != t): f['callees'].append(t)
            if m == 'bl':
                for r in list(pages): pages.pop(r)
                x0 = None
            continue
        if m == 'blr' or (m == 'br' and o == 'x8') or m == 'ret':
            pages = {}; x0 = None; continue
        # any other write to x0 or to a tracked page register loses its value
        d = o.split(',')[0].strip()
        if d.startswith(('x0', 'w0')): x0 = None
        if d in pages or d.replace('w', 'x') in pages: pages.pop(d, None); pages.pop(d.replace('w', 'x'), None)
        last = pc
    return funcs

if __name__ == '__main__':
    t0 = time.time()
    S = sim.Sim(); E = S.E
    img = open(os.path.join(DEC, 'HB.emulated3.dylib'), 'rb').read()
    E.uc.mem_write(BASE, img[:E.total])                      # analysis memory = fully decrypted image
    F = build(E, img)
    pickle.dump(F, open(os.path.join(DEC, 'findex.pkl'), 'wb'))
    print('functions %d  with classes %d  with strings %d  with selectors %d  %.0fs' % (
        len(F), sum(1 for f in F.values() if f['classes']), sum(1 for f in F.values() if f['strings']), sum(1 for f in F.values() if f['selectors']), time.time() - t0))
