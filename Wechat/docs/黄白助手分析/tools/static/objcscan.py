"""Filter `otool -ov` output: report which class/category declares the wanted selectors.
usage: objcscan.py <out.tsv> <selector> [<selector> ...]   (reads otool output on stdin)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re
out, want = sys.argv[1], set(sys.argv[2:])
hdr = re.compile(r'^[0-9a-f]{16} 0x[0-9a-f]+\s*$')
name = re.compile(r'^\s*name\s+0x[0-9a-f]+ (\S+)\s*$')
cls_line = re.compile(r'^\s*cls\s+0x[0-9a-f]+ (\S+)\s*$')
kind = 'other'; cur = None; catcls = None; last_sel = None; seen = set()
rows = []
for l in sys.stdin:
    if l.startswith('Contents of ('):
        kind = 'class' if '__objc_classlist' in l else ('category' if '__objc_catlist' in l else 'other'); cur = None; last_sel = None; continue
    if kind == 'other': continue
    if hdr.match(l):
        cur = None; catcls = None; last_sel = None; continue
    m = cls_line.match(l)
    if m and kind == 'category':
        catcls = m.group(1); last_sel = None; continue
    m = name.match(l)
    if m:
        nm = m.group(1)
        if cur is None:
            cur = nm if kind == 'class' else (catcls or nm)
        else:
            last_sel = nm
        continue
    if l.startswith('            types') and last_sel is not None:
        if last_sel in want and cur is not None:
            key = (kind, cur, last_sel)
            if key not in seen:
                seen.add(key); rows.append('%s\t%s\t%s' % key)
        last_sel = None
with open(out, 'w') as f:
    f.write('\n'.join(rows) + ('\n' if rows else ''))
