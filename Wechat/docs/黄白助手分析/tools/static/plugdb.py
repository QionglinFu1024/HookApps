"""Shared read-only helpers for reading the plugin: sections, pointer slots (dyld_info -fixups), classes, IMPs, stubs, decrypted strings."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import subprocess, struct, re, bisect
DECRYPTED = DEC + '/HB.decrypted.dylib'
_cache = {}
def load():
    if 'db' in _cache: return _cache['db']
    data = open(DECRYPTED, 'rb').read()
    L = subprocess.run(['otool', '-l', PLUGIN], capture_output=True, text=True).stdout.split('\n')
    segs = []; sect = {}; cur = None; i = 0
    while i < len(L):
        s = L[i].split()
        if s[:1] == ['cmd'] and 'LC_SEGMENT_64' in s:
            segs.append((L[i+2].split()[1], int(L[i+3].split()[1], 16), int(L[i+4].split()[1], 16), int(L[i+5].split()[1], 0), int(L[i+6].split()[1], 0))); i += 7; continue
        if s[:1] == ['sectname']:
            sect[s[1]] = (int(L[i+2].split()[1], 16), int(L[i+3].split()[1], 16), int(L[i+4].split()[1], 0)); i += 5; continue
        i += 1
    def foff(vm):
        for nm, va, vs, fo, fs in segs:
            if va <= vm < va + vs: return vm - va + fo
        raise ValueError('vm 0x%x outside image' % vm)
    def cstr(vm, n=400):
        try: o = foff(vm)
        except ValueError: return None
        e = data.find(b'\0', o, o + n)
        if e <= o: return None
        return data[o:e].decode('utf-8', 'replace')
    slots = {}
    out = subprocess.run(['xcrun', 'dyld_info', '-fixups', PLUGIN], capture_output=True, text=True).stdout.split('\n')
    for l in out:
        p = l.split()
        if len(p) >= 5 and p[1] in ('__got', '__la_symbol_ptr', '__const', '__objc_selrefs', '__objc_classrefs', '__objc_superrefs', '__data', '__objc_arraydata', '__objc_dictobjects'):
            try: a = int(p[2], 16)
            except ValueError: continue
            if p[3] == 'rebase': slots[a] = ('rebase', int(p[4], 16))
            elif p[3] in ('bind', 'lazy-bind'):
                rest = p[4:]
                # format: bind [ordinal] <symbol> [addend]; the symbol is the token containing a letter and not purely numeric
                sym = [t for t in rest if re.search(r'[A-Za-z_]', t) and not re.fullmatch(r'0x[0-9a-fA-F]+', t)]
                slots[a] = ('bind', sym[-1] if sym else ' '.join(rest))
    classes = {}
    for l in open(CMP + '/hb_objc.txt', encoding='utf-8', errors='replace'):
        m = re.match(r'^[0-9a-f]{16} 0x[0-9a-f]+ _OBJC_CLASS_\$_(\S+)$', l)
        if m: classes[int(l[:16], 16)] = m.group(1)
    imps = {}
    for l in open(CMP + '/hb_methods.tsv', encoding='utf-8', errors='replace'):
        kind, cont, cls, sel, imp, types = l.rstrip('\n').split('\t')
        try: imps[int(imp, 16)] = '%s %s' % ('+' if kind == 'category' or False else '-', cls)
        except ValueError: pass
    imps = {}
    for l in open(CMP + '/hb_methods.tsv', encoding='utf-8', errors='replace'):
        kind, cont, cls, sel, imp, types = l.rstrip('\n').split('\t')
        try: a = int(imp, 16)
        except ValueError: continue
        is_class_method = types.startswith('+')
        imps[a] = '%s[%s %s]' % ('+' if is_class_method else '-', cls, sel)
    stubs = {}
    if '__stubs' in sect:
        a, s, o = sect['__stubs']
        for k in range(s // 12):
            pc = a + 12 * k
            w1 = struct.unpack_from('<I', data, o + 12 * k)[0]; w2 = struct.unpack_from('<I', data, o + 12 * k + 4)[0]
            if (w1 & 0x9F000000) == 0x90000000 and (w2 & 0xFFC00000) == 0xF9400000:
                imm = (((w1 >> 5) & 0x7FFFF) << 2) | ((w1 >> 29) & 3)
                if imm & (1 << 20): imm -= (1 << 21)
                page = (pc & ~0xFFF) + (imm << 12); slot = page + ((w2 >> 10) & 0xFFF) * 8
                st = slots.get(slot)
                stubs[pc] = st[1] if st and st[0] == 'bind' else ('slot 0x%x' % slot)
    dec = {}
    for l in open(DEC + '/dec_strings.tsv', encoding='utf-8'):
        a, pc, s = l.rstrip('\n').split('\t', 2); dec[int(a, 16)] = s
    db = dict(data=data, segs=segs, sect=sect, foff=foff, cstr=cstr, slots=slots, classes=classes, imps=imps, stubs=stubs, dec=dec)
    _cache['db'] = db
    return db
def describe(db, addr):
    """What lives at this address: decrypted string, C string, pointer slot target (symbol/selector/class)."""
    if addr in db['dec']: return 'STR "%s"' % db['dec'][addr]
    st = db['slots'].get(addr)
    if st:
        if st[0] == 'bind': return '&%s' % st[1]
        t = st[1]
        if t in db['classes']: return 'CLS %s' % db['classes'][t]
        s = db['cstr'](t)
        if s is not None and len(s) < 160 and s.isprintable(): return 'SEL/CSTR "%s"' % s
        return 'ptr 0x%x' % t
    if addr in db['classes']: return 'CLASSOBJ %s' % db['classes'][addr]
    if addr in db['imps']: return 'FUNC %s' % db['imps'][addr]
    if addr in db['stubs']: return 'STUB %s' % db['stubs'][addr]
    return None
