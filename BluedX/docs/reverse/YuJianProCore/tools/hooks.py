#!/usr/bin/env python3
"""Extract MSHookMessageEx / class_addMethod registrations from the hook constructor.

Usage: hooks.py <annotated_disasm> <start_hex> <end_hex>
       hooks.py <annotated_disasm> auto <funcindex.txt>

`auto` picks the function that calls _MSHookMessageEx most often (the plugin's constructor)
and scans [its start, next function start). The constructor loads class names with
objc_getClass, selectors from __objc_selrefs (often via stack slots) and passes the handler
plus the "original IMP" slot to MSHookMessageEx; this script replays those register moves.

Output, one row per registration:
  hook <class> <selector> handler=0x.. orig=0x.. @0x<call site>
  add  <class> <selector> handler=0x..            @0x<call site>

Read-only: the binary is never executed.
"""
import bisect
import re
import sys

ADDR = re.compile(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$")


def ctor_range_auto(ann_path, index_path):
    starts = []
    for line in open(index_path, encoding="utf-8", errors="replace"):
        mm = re.match(r"=== fn_([0-9a-f]+) \.\. fn_([0-9a-f]+)", line)
        if mm:
            starts.append((int(mm.group(1), 16), int(mm.group(2), 16)))
    starts.sort()
    counts = {}
    with open(ann_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "_MSHookMessageEx" not in line:
                continue
            ma = ADDR.match(line)
            if not ma:
                continue
            i = bisect.bisect_right(starts, (int(ma.group(1), 16), 1 << 62)) - 1
            if i >= 0:
                counts[i] = counts.get(i, 0) + 1
    if not counts:
        raise SystemExit("no _MSHookMessageEx call found in %s" % ann_path)
    i = max(counts, key=counts.get)
    return starts[i][0], starts[i][1]


def scan(ann_path, lo, hi):
    regs, pending, stack = {}, {}, {}
    last_class = None
    rows = []
    with open(ann_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            ma = ADDR.match(line)
            if not ma:
                continue
            addr = int(ma.group(1), 16)
            if not lo <= addr < hi:
                continue
            mnem, rest = ma.group(2), ma.group(3)
            ops, _, comment = rest.partition(";")
            ops = ops.strip()
            comment = comment.strip()
            parts = [p.strip() for p in ops.split(",")] if ops else []

            def setr(reg, value):
                if re.match(r"^[wx]\d+$", reg):
                    regs["x" + reg[1:]] = value

            if mnem == "adrp" and len(parts) == 2:
                page = re.search(r"(0x[0-9a-f]+)$", comment)
                setr(parts[0], None)
                pending[parts[0]] = int(page.group(1), 16) if page else None
                continue

            if mnem == "add" and len(parts) == 3 and parts[1] == parts[0] and parts[2].startswith("#"):
                text = re.search(r'literal pool for: "((?:[^"\\]|\\.)*)"', comment)
                if text:
                    setr(parts[0], ("str", text.group(1)))
                elif pending.get(parts[0]) is not None:
                    setr(parts[0], pending[parts[0]] + int(parts[2][1:], 0))
                else:
                    setr(parts[0], None)
                continue

            if mnem == "ldr" and "Objc selector ref:" in comment:
                setr(parts[0], ("sel", comment.split("Objc selector ref:")[1].strip()))
                continue

            mem = ",".join(parts[1:]) if len(parts) >= 2 else ""
            mm = re.match(r"^\[(sp|x29)(?:,\s*#(-?(?:0x[0-9a-f]+|\d+)))?\]", mem)
            if mm and mnem in ("str", "stur", "ldr", "ldur") and re.match(r"^[wx]\d+$", parts[0]):
                off = int(mm.group(2), 0) if mm.group(2) else 0
                if mm.group(1) == "x29":
                    off += 0x50  # the constructor's frame: x29 = sp + 0x50
                if mnem.startswith("st"):
                    stack[off] = regs.get(parts[0])
                else:
                    setr(parts[0], stack.get(off))
                continue

            if mnem == "mov" and len(parts) == 2 and re.match(r"^x\d+$", parts[1]):
                setr(parts[0], regs.get(parts[1]))
                continue

            if mnem == "bl":
                name = comment.split("symbol stub for:")[-1].strip() if "symbol stub for:" in comment else ""
                sel = regs.get("x1")
                handler = regs.get("x2")
                orig = regs.get("x3")
                if name == "_objc_getClass":
                    value = regs.get("x0")
                    last_class = value[1] if isinstance(value, tuple) and value[0] == "str" else "?"
                elif name == "_object_getClass":
                    last_class = "object_getClass(%s)" % _describe(regs.get("x0"))
                elif name == "_MSHookMessageEx":
                    rows.append(("hook", last_class, _describe(sel), handler, orig, addr))
                elif name == "_class_addMethod":
                    rows.append(("add", last_class, _describe(sel), handler, regs.get("x3"), addr))
                for n in range(19):
                    regs["x%d" % n] = None
                continue

            # any other instruction that writes a general-purpose register invalidates it
            dest = parts[0] if parts else ""
            if re.match(r"^[wx]\d+$", dest) and mnem not in (
                    "cmp", "cmn", "tst", "str", "strb", "strh", "stur", "sturb", "sturh", "stp", "cbz", "cbnz",
                    "tbz", "tbnz", "b", "br", "ret", "retab", "blr", "paciza", "pacia", "autia", "autiza", "prfm"):
                setr(dest, None)
    return rows


def _describe(value):
    return value[1] if isinstance(value, tuple) else value


def main():
    args = sys.argv[1:]
    if len(args) == 3 and args[1] == "auto":
        lo, hi = ctor_range_auto(args[0], args[2])
        print("# auto range: 0x%x .. 0x%x" % (lo, hi))
    elif len(args) == 3:
        lo, hi = int(args[1], 16), int(args[2], 16)
    else:
        raise SystemExit(__doc__)
    rows = scan(args[0], lo, hi)
    for kind, cls, sel, handler, orig, site in rows:
        print("%-4s %-45s %-72s handler=0x%-6x %-10s @0x%x" % (
            kind, cls, sel, handler if isinstance(handler, int) else 0,
            ("orig=0x%x" % orig) if isinstance(orig, int) else "", site))
    print("# %d hooks, %d class_addMethod" % (sum(1 for r in rows if r[0] == "hook"),
                                              sum(1 for r in rows if r[0] == "add")))


if __name__ == "__main__":
    main()
