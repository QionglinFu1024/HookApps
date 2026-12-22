#!/usr/bin/env python3
"""who.py <fixups.txt> <ann.txt> <funcindex.txt> <hexaddr>...
For each address: list fixup slots that point to it, the containing NSArray/NSDictionary literal object, and code references."""
import re, sys, bisect
fix, ann, fidx = sys.argv[1:4]
targets = [int(x, 16) for x in sys.argv[4:]]
slot = {}
for line in open(fix):
    p = line.split()
    if len(p) >= 5 and p[3].endswith("rebase"):
        slot.setdefault(int(p[4], 16), []).append(int(p[2], 16))
starts = []
for line in open(fidx):
    m = re.match(r"=== fn_([0-9a-f]+) \.\. fn_([0-9a-f]+) ?(.*)", line)
    if m:
        starts.append((int(m.group(1), 16), line.strip()))
starts.sort()


def fn_of(a):
    i = bisect.bisect_right(starts, (a, "\xff")) - 1
    return starts[i][1][:100]


refs = []
rx = re.compile(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$")
pages = {}
for line in open(ann, errors="replace"):
    m = rx.match(line)
    if not m:
        continue
    a = int(m.group(1), 16)
    mn, ops = m.group(2), m.group(3).split(";")[0].strip()
    parts = [p.strip() for p in ops.split(",")]
    if mn == "adrp" and len(parts) >= 2:
        pg = re.search(r";\s*(0x[0-9a-f]+)", line)
        if pg:
            pages[parts[0]] = int(pg.group(1), 16)
    elif mn == "add" and len(parts) == 3 and parts[1] == parts[0] and parts[2].startswith("#") and parts[0] in pages:
        refs.append((pages[parts[0]] + int(parts[2][1:], 0), a))

for t in targets:
    print("== 0x%x: slots pointing here: %s" % (t, [hex(s) for s in slot.get(t, [])]))
    for s in slot.get(t, []):
        obj = s - 16
        if obj in slot:
            print("   array/dict literal object at 0x%x (first slot)" % obj)
            for va, at in refs:
                if va == obj:
                    print("      referenced by code @0x%x in %s" % (at, fn_of(at)))
    for va, at in refs:
        if va == t:
            print("   direct code ref @0x%x in %s" % (at, fn_of(at)))
