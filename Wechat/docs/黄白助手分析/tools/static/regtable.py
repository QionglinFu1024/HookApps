"""Dynamic method table built in +[HBHelperUtil initialize]: sel_registerName(name) followed by class_replaceMethod / wrapper with (imp, types).
usage: regtable.py [regex]   -> prints all registered methods (class, selector, imp, types) sorted by imp"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, string
sys.path.insert(0, STATIC); import plugdb
db = plugdb.load(); cstr = db['cstr']; dec = db['dec']
lines = open(DEC + '/init_calls.txt', encoding='utf-8').read().split('\n')
pat = re.compile(sys.argv[1]) if len(sys.argv) > 1 else None
ok = set(string.printable)
def text(a):
    s = dec.get(a)
    if s is None: s = cstr(a, 200)
    return s
rows = []; last = None; cls = None
for l in lines:
    m = re.match(r'^([0-9a-f]+)  bl ([0-9a-f]+) (.*?) \| x0=(\S+) x1=(\S+) x2=(\S+) x3=(\S+)$', l)
    if not m: continue
    pc, tgt, what, x0, x1, x2, x3 = m.groups()
    a = lambda v: int(v.split('(')[0], 16) if v != '-' else None
    if tgt == '15ddaa0':                       # objc_getClass(name)
        s = text(a(x0)) if a(x0) else None; cls = s if s and s.isprintable() else '0x%x?' % (a(x0) or 0)
    elif tgt == '15ddc74':                     # sel_registerName(name)
        s = text(a(x0)) if a(x0) else None
        last = (pc, a(x0), s if s is not None and s.isprintable() else None)
    elif tgt in ('15dd680',) or tgt.startswith('305'):
        imp = a(x2); ty = a(x3)
        rows.append((pc, tgt, cls, last, imp, text(ty) if ty else None))
        if tgt == '15dd680' or tgt in ('305708', '305728', '305748'): last = None
n = 0
for pc, tgt, cls, sel, imp, ty in sorted(rows, key=lambda r: (r[4] or 0)):
    if imp is None or sel is None: continue
    name = sel[2]
    line = 'imp 0x%-8x %-28s %-55s types=%-28s [%s @%s]' % (imp, cls, name if name else '<undecoded 0x%x>' % sel[1], ty, tgt, pc)
    if pat and not pat.search(line): continue
    print(line); n += 1
print('rows with imp+sel: %d of %d call rows; undecoded names: %d' % (sum(1 for r in rows if r[3] and r[3][2] is None and r[4] is not None), len(rows), sum(1 for r in rows if r[3] and r[3][2] is None and r[4] is not None)))
