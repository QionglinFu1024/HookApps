#!/usr/bin/env python3
"""arrays.py <mach-o> <ann.txt> <fidx.txt> [filter-substring]
Print NSArray/NSDictionary literal objects with resolved element strings and code references."""
import re, struct, sys, os, bisect, importlib.util
spec = importlib.util.spec_from_file_location("objc_dump", os.path.join(os.path.dirname(os.path.abspath(__file__)), "objc_dump.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
img = m.Image(sys.argv[1]); ann = sys.argv[2]; fidx = sys.argv[3]
flt = sys.argv[4] if len(sys.argv) > 4 else None
cf = dict(img.cfstrings())
starts = []
for line in open(fidx):
    mm = re.match(r"=== fn_([0-9a-f]+) \.\. fn_([0-9a-f]+) ?(.*)", line)
    if mm: starts.append((int(mm.group(1), 16), line.strip()))
starts.sort()
def fn_of(a):
    i = bisect.bisect_right(starts, (a, "\xff")) - 1
    return starts[i][1][:90]
refs = {}
rx = re.compile(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$")
pages = {}
for line in open(ann, errors="replace"):
    mm = rx.match(line)
    if not mm: continue
    a = int(mm.group(1), 16); mn, ops = mm.group(2), mm.group(3).split(";")[0].strip()
    parts = [p.strip() for p in ops.split(",")]
    if mn == "adrp" and len(parts) >= 2:
        pg = re.search(r";\s*(0x[0-9a-f]+)", line)
        if pg: pages[parts[0]] = int(pg.group(1), 16)
    elif mn == "add" and len(parts) == 3 and parts[1] == parts[0] and parts[2].startswith("#") and parts[0] in pages:
        refs.setdefault(pages[parts[0]] + int(parts[2][1:], 0), []).append(a)

def val(va):
    if va in cf: return cf[va]
    p = img.ptr(va)
    if isinstance(p, tuple): return p[1]
    if isinstance(p, int) and p in cf: return "@" + cf[p]
    return "0x%x->%r" % (va, p)

for sect in ("__objc_arrayobj", "__objc_dictobj"):
    s = img.section("__DATA_CONST", sect)
    if not s: continue
    _, _, addr, size, off = s
    step = 24 if sect == "__objc_arrayobj" else 40
    for i in range(0, size, step):
        try:
            o = off + i
            isa = img.ptr(addr + i)
            if sect == "__objc_arrayobj":
                cnt = struct.unpack_from("<Q", img.data, o + 8)[0]
                data = img.ptr(addr + i + 16)
                if not isinstance(data, int): continue
                elems = [val(img.ptr(data + k * 8)) for k in range(min(cnt, 60))]
                text = "@[%s]" % ", ".join(elems)
            else:
                cnt = struct.unpack_from("<Q", img.data, o + 8)[0]
                keys = img.ptr(addr + i + 16); vals = img.ptr(addr + i + 24)
                if not isinstance(keys, int): continue
                elems = ["%s: %s" % (val(img.ptr(keys + k * 8)), val(img.ptr(vals + k * 8))) for k in range(min(cnt, 60))]
                text = "@{%s}" % ", ".join(elems)
            if flt and flt not in text: continue
            code = "; ".join("0x%x %s" % (a, fn_of(a)) for a in refs.get(addr + i, []))
            print("obj@0x%x %s\n    refs: %s" % (addr + i, text[:700], code))
        except Exception:
            continue  # unparseable literal: skip instead of aborting the whole listing
