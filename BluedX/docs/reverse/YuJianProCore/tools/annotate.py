#!/usr/bin/env python3
"""Post-process llvm-objdump output of an obfuscated dylib so it can be read directly.

  * `bl/b <__objc_stubs>`            -> the selector the stub sends
  * adrp+add / adrp+ldr literals     -> C strings, UTF-16 strings, selector names, constant NSStrings
                                        (llvm-objdump mislabels UTF-16 constant strings; those are rewritten)
  * `bl <xor helper>` call sites     -> the obfuscated byte blob is rebuilt from the surrounding
                                        ldr/str/mov/movk/strb instructions and decoded (helper and key
                                        are auto-detected: a small byte loop `ldrb / eor / strb`)

Usage: annotate.py <mach-o> <disasm.txt> <out.txt> [--xor-fn 0xADDR --xor-key 0xNN]
The binary is only read as a file; it is never executed.
"""
import importlib.util
import os
import re
import struct
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("objc_dump", os.path.join(_here, "objc_dump.py"))
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

LINE = re.compile(r"^\s*([0-9a-f]+):\t(\S+)\s*(.*)$")
HEX = r"(-?0x[0-9a-f]+|-?\d+)"
IMM = r"(0x[0-9a-f]+|\d+)"
LOADS = ("ldr", "ldur", "ldp", "ldrsw")
STORES = ("str", "stur", "stp")
SIZE = {"q": 16, "d": 8, "s": 4, "w": 4, "x": 8}


def argv():
    args = sys.argv[1:]
    if len(args) < 3:
        raise SystemExit(__doc__)
    cfg = {"macho": args[0], "disasm": args[1], "out": args[2], "xor_fn": None, "xor_key": 0x5A}
    i = 3
    while i < len(args):
        if args[i] == "--xor-fn" and i + 1 < len(args):
            cfg["xor_fn"] = int(args[i + 1], 16)
            i += 2
        elif args[i] == "--xor-key" and i + 1 < len(args):
            cfg["xor_key"] = int(args[i + 1], 0)
            i += 2
        else:
            raise SystemExit("unknown argument %r\n%s" % (args[i], __doc__))
    return cfg


def esc(text):
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")


def stub_selectors(img):
    """__objc_stubs entries are `adrp x1, selrefs@PAGE; ldr x1, [x1, selrefs@PAGEOFF]; ...; br x16`."""
    out = {}
    stubs = img.section("__TEXT", "__objc_stubs")
    if not stubs:
        return out
    _, _, stub_addr, stub_size, stub_off = stubs
    for i in range(0, stub_size, 32):
        pc = stub_addr + i
        a1, a2 = struct.unpack_from("<II", img.data, stub_off + i)
        if (a1 & 0x9F000000) != 0x90000000:
            continue
        imm = (((a1 >> 5) & 0x7FFFF) << 2) | ((a1 >> 29) & 3)
        if imm & (1 << 20):
            imm -= 1 << 21
        selref = ((pc & ~0xFFF) + (imm << 12)) + (((a2 >> 10) & 0xFFF) << 3)
        target = img.ptr(selref)
        out[pc] = (img.cstr_at(target) if isinstance(target, int) else None) or ("?%x" % selref)
    return out


def find_xor_helper(rows):
    """Return (function start, key) of the byte-wise XOR decryptor, or (None, None)."""
    best = None
    for i, r in enumerate(rows):
        if r[1] != "eor" or not re.match(r"^w\d+, w\d+, w\d+$", r[2]):
            continue
        key, start, loads = None, None, 0
        stores = sum(1 for q in rows[i:i + 8] if q[1] == "strb")
        for j in range(i, max(-1, i - 80), -1):
            mj = rows[j][1] == "mov" and re.match(r"^w\d+, #%s$" % IMM, rows[j][2])
            if rows[j][1] == "ldrb":
                loads += 1
            if mj and key is None:
                key = int(mj.group(1), 0)
            if rows[j][1] in ("pacibsp", "pacibz", "paciasp", "pacizp"):
                start = rows[j][0]
                break
        if start is not None and key is not None and loads and stores:
            sites = sum(1 for q in rows if q[1] == "bl" and q[2] == "0x%x" % start)
            if best is None or sites > best[2]:
                best = (start, key, sites)
    return (best[0], best[1]) if best else (None, None)


def main():
    cfg = argv()
    img = m.Image(cfg["macho"])
    stub_map = stub_selectors(img)

    ranges = []
    for seg, sect, addr, size, offset in img.sections:
        if seg == "__TEXT" and sect in ("__cstring", "__ustring", "__objc_methname", "__const",
                                        "__objc_methlist", "__objc_classname"):
            ranges.append((addr, addr + size, sect))
    cfstrings = dict(img.cfstrings())
    methnames = set()
    sec = img.section("__TEXT", "__objc_methname")
    if sec:
        pos = sec[2]
        for s in img.data[sec[4]:sec[4] + sec[3]].split(b"\0"):
            methnames.add(pos)
            pos += len(s) + 1

    rows = []  # [addr, mnem, ops, comment]
    with open(cfg["disasm"], encoding="utf-8", errors="replace") as f:
        for line in f:
            mt = LINE.match(line)
            if not mt:
                continue
            ops, _, comment = mt.group(3).partition(";")
            rows.append([int(mt.group(1), 16), mt.group(2), ops.strip(), comment.strip()])

    xor_fn, xor_key = cfg["xor_fn"], cfg["xor_key"]
    if xor_fn is None:
        xor_fn, found_key = find_xor_helper(rows)
        xor_key = found_key if xor_fn else xor_key

    call_re = re.compile(r"^0x([0-9a-f]+)$")
    mem_load = re.compile(r"^([qwdsx])(\d+)(?:, ([qwdsx])(\d+))?, \[(x\d+|sp|x29)(?:, #%s)?\]$" % HEX)
    mem_store = re.compile(r"^([qwdsx])(\d+)(?:, ([qwdsx])(\d+))?, \[(sp|x29)(?:, #%s)?\]$" % HEX)
    strb_re = re.compile(r"^w(\d+), \[(sp|x29), #%s\]$" % HEX)
    mov_imm = re.compile(r"^[wx](\d+), #%s$" % IMM)
    movk = re.compile(r"^[wx](\d+), #%s, lsl #(\d+)$" % IMM)
    base_add = re.compile(r"^x(\d+), (sp|x29), #%s$" % IMM)
    base_sub = re.compile(r"^x(\d+), x29, #%s$" % IMM)
    reg_re = re.compile(r"^([qwdsx])(\d+)$")

    pages, fsrc, imm, argbase = {}, {}, {}, {}
    buf = {}  # stack bytes survive calls; the helper reads what the caller assembled
    xor_sites = xor_calls = 0

    def slot(base, off):
        # sp-relative offsets are >= 0 and x29-relative ones are < 0, so one signed key space
        # keeps both ascending in address and free of collisions
        return ("sp", off)

    def stack_bytes(key, count):
        return [buf.get((key[0], key[1] + k)) for k in range(count)]

    def put(key, data):
        for k, byte in enumerate(data):
            if byte is not None and 0 <= byte < 256:
                buf[(key[0], key[1] + k)] = byte

    def describe(va):
        for lo, hi, sect in ranges:
            if lo <= va < hi:
                if sect == "__cstring":
                    s = img.cstr_at(va)
                    return ' ; cstring "%s"' % esc(s) if s is not None else ""
                if sect == "__ustring":
                    raw = img.read_va(va, 400)
                    end = raw.find(b"\0\0")
                    end += 2 if end >= 0 else len(raw)
                    return ' ; ustring "%s"' % esc(raw[:end].decode("utf-16-le", "replace"))
                if sect == "__objc_methname" and va in methnames:
                    return ' ; methname "%s"' % esc(img.cstr_at(va) or "")
                return " ; %s+0x%x" % (sect, va - lo)
        return ""

    def invalidate(dest):
        dm = reg_re.match(dest)
        if not dm:
            return
        kind, num = dm.groups()
        if kind == "x":
            for k in ("x", "w"):
                imm.pop(k + num, None)
                fsrc.pop(k + num, None)
                argbase.pop(k + num, None)
        elif kind == "w":
            imm.pop("w" + num, None)
            imm.pop("x" + num, None)
            argbase.pop("x" + num, None)
        else:
            fsrc.pop(kind + num, None)
        pages.pop(dest, None)

    out = []
    for addr, mnem, ops, comment in rows:
        line = "%6x:\t%s\t%s" % (addr, mnem, ops)
        if comment:
            line += " ; " + comment
        parts = [p.strip() for p in ops.split(",")] if ops else []

        if mnem in ("pacibsp", "pacibz", "paciasp", "pacizp"):
            buf = {}
            pages, fsrc, imm, argbase = {}, {}, {}, {}
            out.append(line)
            continue

        mt = call_re.match(ops)
        if mt and mnem in ("bl", "b"):
            target = int(mt.group(1), 16)
            if target in stub_map:
                line = "%6x:\t%s\t0x%x\t; objc_msgSend$%s" % (addr, mnem, target, stub_map[target])
            elif target == xor_fn and mnem == "bl":
                xor_calls += 1
                base, length = argbase.get("x0"), imm.get("1")
                if base is not None and length is not None and 0 < length < 4000:
                    blob = list(img.read_va(base[1], length)) if base[0] == "mem" else stack_bytes(base, length)
                    if None not in blob:
                        text = bytes(b ^ xor_key for b in blob).decode("utf-8", "replace")
                        line += ' ; xor%02x="%s"' % (xor_key, esc(text))
                        xor_sites += 1
            # x0-x18 / v0-v7 are caller-saved; x19-x28 and v8-v15 keep their source across a call
            for n in range(19):
                imm.pop(str(n), None)
                pages.pop("x%d" % n, None)
                argbase.pop("x%d" % n, None)
            for n in range(8):
                fsrc.pop(str(n), None)
            out.append(line)
            continue

        if mnem == "adrp" and len(parts) == 2 and re.match(r"^x\d+$", parts[0]):
            page = re.search(r"(0x[0-9a-f]+)$", comment)
            pages[parts[0]] = int(page.group(1), 16) if page else None
            out.append(line)
            continue

        if mnem == "add" and len(parts) == 3 and parts[1] == parts[0] and parts[2].startswith("#"):
            text = re.search(r'literal pool for: "((?:[^"\\]|\\.)*)"', comment)
            if not text and pages.get(parts[1]) is not None:
                va = pages[parts[1]] + int(parts[2][1:], 0)
                if va in cfstrings:
                    good = esc(cfstrings[va])
                    line = re.sub(r'Objc cfstring ref: @"[^"]*"', 'Objc cfstring ref: @"%s"' % good, line)
                    line += ' ; cfstring "%s"' % good
                else:
                    line += describe(va)
                    if any(lo <= va < hi and sect == "__const" for lo, hi, sect in ranges):
                        argbase[parts[0]] = ("mem", va)  # pointer straight to an obfuscated blob
            out.append(line)
            continue

        ml = mem_load.match(ops) if mnem in LOADS else None
        if ml:
            kind, r1, _, r2, base, off = ml.groups()
            off = int(off, 0) if off else 0
            size = SIZE[kind]
            if base in ("sp", "x29"):
                src = ("stack", slot(base, off), size)
            elif pages.get(base) is not None:
                src = ("mem", pages[base] + off, size)
            else:
                src = None
            for index, reg in enumerate([r1] + ([r2] if r2 else [])):
                if kind in "xw":
                    # a general-purpose load only clobbers x/w registers, never d8..d15 of the same number
                    imm.pop(reg, None)
                    argbase.pop("x" + reg, None)
                    continue
                fsrc.pop(reg, None)
                if src:
                    where = ((src[1] + index * size) if src[0] == "mem"
                             else (src[1][0], src[1][1] + index * size))
                    fsrc[reg] = (src[0], where, src[2])
            out.append(line)
            continue

        ms = mem_store.match(ops) if mnem in STORES else None
        if ms:
            kind, r1, _, r2, base, off = ms.groups()
            off = int(off, 0) if off else 0
            size = SIZE[kind]
            for index, reg in enumerate([r1] + ([r2] if r2 else [])):
                where = slot(base, off + index * size)
                src = fsrc.get(reg)
                if src:
                    take = min(size, src[2])
                    if src[0] == "mem":
                        put(where, img.read_va(src[1], take))
                    else:
                        put(where, stack_bytes(src[1], take))
                elif kind in "wx" and imm.get(reg) is not None:
                    put(where, (imm[reg] & ((1 << (8 * size)) - 1)).to_bytes(size, "little"))
            out.append(line)
            continue

        sb = strb_re.match(ops) if mnem in ("strb", "sturb") else None
        if sb:
            r, base, off = sb.groups()
            if imm.get(r) is not None:
                buf[slot(base, int(off, 0))] = imm[r] & 0xFF
            out.append(line)
            continue

        sh = strb_re.match(ops) if mnem in ("strh", "sturh") else None
        if sh:
            r, base, off = sh.groups()
            if imm.get(r) is not None:
                put(slot(base, int(off, 0)), (imm[r] & 0xFFFF).to_bytes(2, "little"))
            out.append(line)
            continue

        mi = mov_imm.match(ops) if mnem in ("mov", "movz") else None
        if mi:
            imm[mi.group(1)] = int(mi.group(2), 0)
            out.append(line)
            continue

        mk = movk.match(ops) if mnem == "movk" else None
        if mk:
            reg, value, shift = mk.group(1), int(mk.group(2), 0), int(mk.group(3), 0)
            imm[reg] = ((imm.get(reg) or 0) & ~(0xFFFF << shift)) | (value << shift)
            out.append(line)
            continue

        ba = base_add.match(ops) if mnem == "add" else None
        if ba:
            argbase["x" + ba.group(1)] = slot(ba.group(2), int(ba.group(3), 0))
            out.append(line)
            continue
        bs = base_sub.match(ops) if mnem == "sub" else None
        if bs:
            argbase["x" + bs.group(1)] = ("sp", -int(bs.group(2), 0))
            out.append(line)
            continue

        if parts and not mnem.startswith("st") and mnem not in (
                "cmp", "cmn", "tst", "cbz", "cbnz", "tbz", "tbnz", "b", "b.eq", "b.ne", "b.lo", "b.hs",
                "b.lt", "b.le", "b.gt", "b.ge", "b.hi", "b.ls", "b.mi", "b.pl", "br", "ret", "retab",
                "blr", "paciza", "pacia", "autia", "autiza", "prfm", "ldrb", "ldr", "str"):
            invalidate(parts[0])
        out.append(line)

    with open(cfg["out"], "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("stubs resolved: %d/%d; xor helper: %s key: 0x%02x; xor call sites decoded: %d/%d" % (
        sum(1 for v in stub_map.values() if not v.startswith("?")), len(stub_map),
        ("0x%x" % xor_fn) if xor_fn else "not found", xor_key, xor_sites, xor_calls))


if __name__ == "__main__":
    main()
