#!/usr/bin/env python3
"""Per-function index built from the annotated disassembly.

Usage: funcindex.py <mach-o> <annotated_disasm.txt> <out.txt>

For every function (boundaries come from `dyld_info -function_starts`) it lists the
ObjC method name when the function is an IMP, the strings it references, the selectors
it sends and the named functions it calls. Addresses are `fn_XXXX` (image-relative).

Read-only: the binary is never executed.
"""
import bisect
import importlib.util
import os
import re
import subprocess
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("objc_dump", os.path.join(_here, "objc_dump.py"))
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def function_starts(path):
    starts = []
    out = subprocess.run(["xcrun", "dyld_info", "-function_starts", path], capture_output=True, text=True).stdout
    for line in out.splitlines():
        mm = re.match(r"\s*0x([0-9A-Fa-f]+)\s", line)
        if mm:
            starts.append(int(mm.group(1), 16))
    return sorted(set(starts))


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    macho, ann_path, out_path = sys.argv[1:]
    img = m.Image(macho)
    starts = function_starts(macho)

    names = {}
    for c in img.classes():
        for sel, _typ, imp in c["methods"]:
            names.setdefault(imp, "-%s %s" % (c["name"], sel))
        try:
            meta = img.ptr(c["addr"])
            if isinstance(meta, int):
                for sel, _typ, imp in img.methods(img.ptr(img.ptr(meta + 32) + 32)):
                    names.setdefault(imp, "+%s %s" % (c["name"], sel))
        except Exception:
            pass
    for name, cname, inst, meta in img.categories():
        for sel, _typ, imp in inst:
            names.setdefault(imp, "-[%s(%s) %s]" % (cname, name, sel))
        for sel, _typ, imp in meta:
            names.setdefault(imp, "+[%s(%s) %s]" % (cname, name, sel))

    text_lo = min(starts) if starts else 0
    text_hi = max(starts) + 0x100000 if starts else 0
    for seg, sect, addr, size, _off in img.sections:
        if seg == "__TEXT" and sect == "__text":
            text_lo, text_hi = addr, addr + size

    funcs = [[s, [], [], set()] for s in starts]  # start, strings, selectors, call targets
    addr_re = re.compile(r"^\s*([0-9a-f]+):")
    string_re = re.compile(r'; (?:cfstring|cstring|ustring|methname) "((?:[^"\\]|\\.)*)"$')
    xor_re = re.compile(r'; xor[0-9a-f]+="((?:[^"\\]|\\.)*)"$')
    sel_re = re.compile(r"objc_msgSend\$([^\s;]+)")
    call_re = re.compile(r"\b(?:bl|b)\s+0x([0-9a-f]+)")

    with open(ann_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            ma = addr_re.match(line)
            if not ma:
                continue
            a = int(ma.group(1), 16)
            i = bisect.bisect_right(starts, a) - 1
            if i < 0:
                continue
            fn = funcs[i]
            mx = xor_re.search(line)
            ms = string_re.search(line)
            if mx:
                fn[1].append(mx.group(1))
            elif ms:
                fn[1].append(ms.group(1))
            mm = sel_re.search(line)
            if mm:
                fn[2].append(mm.group(1))
            mc = call_re.search(line)
            if mc:
                fn[3].add(int(mc.group(1), 16))

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("# mach-o: %s\n# functions: %d\n" % (macho, len(funcs)))
        for i, fn in enumerate(funcs):
            end = funcs[i + 1][0] if i + 1 < len(funcs) else text_hi
            f.write("=== fn_%x .. fn_%x %s\n" % (fn[0], end, names.get(fn[0], "")))
            strs, sels, callees = [], [], []
            for s in fn[1]:
                if s not in strs:
                    strs.append(s)
            for s in fn[2]:
                if s not in sels:
                    sels.append(s)
            for c in sorted(fn[3]):
                if c == fn[0]:
                    continue
                if c in names:
                    callees.append(names[c])
                elif text_lo <= c < text_hi:
                    callees.append("fn_%x" % c)
            if strs:
                f.write("  strings: %s\n" % " | ".join(strs))
            if sels:
                f.write("  selectors: %s\n" % " ".join(sels))
            if callees:
                f.write("  calls: %s\n" % ", ".join(callees))
    print("functions: %d, named: %d" % (len(funcs), sum(1 for fn in funcs if fn[0] in names)))


if __name__ == "__main__":
    main()
