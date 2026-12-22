#!/usr/bin/env python3
"""Static Objective-C metadata reader for a chained-fixup arm64 Mach-O.

The binary is never executed or loaded. Pointer slots are decoded from
`xcrun dyld_info -fixups`, so arm64e authenticated rebases and binds resolve too.

Usage: objc_dump.py <mach-o> <mode>
  classes     classes with ivars, properties and methods (IMP addresses)
  cats        categories
  strings     every constant NSString (8-bit and UTF-16) as "0xADDR<TAB>text"
  selectors   every selector name found in __objc_methname
  find:TEXT   constant strings containing TEXT
"""
import struct
import subprocess
import sys

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19


def cstr(data, off, limit=None):
    if limit is not None:
        end = data.find(b"\0", off, off + limit)
        if end < 0:
            end = off + limit
        return data[off:end].decode("utf-8", "replace")
    end = data.find(b"\0", off)
    if end < 0:
        end = len(data)
    return data[off:end].decode("utf-8", "replace")


class Image:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.data = f.read()
        magic = struct.unpack_from("<I", self.data, 0)[0]
        if magic != MH_MAGIC_64:
            raise SystemExit("not a 64-bit mach-o: %s" % path)
        ncmds = struct.unpack_from("<I", self.data, 16)[0]
        self.sections = []
        self.base = None
        self.fix = {}
        off = 32
        for _ in range(ncmds):
            cmd, size = struct.unpack_from("<II", self.data, off)
            if cmd == LC_SEGMENT_64:
                segname = cstr(self.data, off + 8, 16)
                vmaddr, vmsize, fileoff, filesize, maxprot, initprot, nsects, _ = struct.unpack_from(
                    "<QQQQiiII", self.data, off + 24)
                if self.base is None:
                    self.base = vmaddr
                so = off + 72
                for _s in range(nsects):
                    sectname = cstr(self.data, so, 16)
                    addr, ssize = struct.unpack_from("<QQ", self.data, so + 32)
                    offset = struct.unpack_from("<I", self.data, so + 48)[0]
                    self.sections.append((segname, sectname, addr, ssize, offset))
                    so += 80
            off += size
        self.load_fixups()

    def load_fixups(self):
        """addr -> ('rebase', target) | ('bind', symbol), straight from dyld_info."""
        try:
            out = subprocess.run(["xcrun", "dyld_info", "-fixups", self.path],
                                 capture_output=True, text=True).stdout
        except OSError:
            return
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 5 or not parts[0].startswith("__"):
                continue
            kind, val = parts[3], parts[4]
            if kind.endswith("rebase"):
                self.fix[int(parts[2], 16)] = ("rebase", int(val, 16))
            elif kind.endswith("bind"):
                self.fix[int(parts[2], 16)] = ("bind", val)

    def section(self, seg, sect):
        for s in self.sections:
            if s[0] == seg and s[1] == sect:
                return s
        return None

    def va(self, addr):
        """Virtual address -> file offset."""
        for segname, sectname, a, size, offset in self.sections:
            if size and offset and a <= addr < a + size:
                return offset + (addr - a)
        raise ValueError("unmapped va 0x%x" % addr)

    def read_va(self, addr, n):
        o = self.va(addr)
        return self.data[o:o + n]

    def ptr(self, addr):
        """Decoded pointer: int for rebases, ('bind', name) for imports, 0 for null."""
        f = self.fix.get(addr)
        if f:
            return f[1] if f[0] == "rebase" else f
        raw = struct.unpack_from("<Q", self.data, self.va(addr))[0]
        if raw == 0:
            return 0
        if raw >> 63:
            return ("bind", "?")
        target = raw & 0xFFFFFFFF
        if target < self.base:
            target += self.base
        return target

    def in_image(self, p):
        return isinstance(p, int) and self.base <= p < self.base + len(self.data) + 0x100000

    def cstr_at(self, va):
        try:
            off = self.va(va)
        except ValueError:
            return None
        return cstr(self.data, off)

    def cfstrings(self):
        """(address, text) for every __cfstring entry; flag 0x10 marks UTF-16 content."""
        sec = self.section("__DATA_CONST", "__cfstring") or self.section("__DATA", "__cfstring")
        out = []
        if not sec:
            return out
        _, _, addr, size, _ = sec
        for i in range(0, size, 32):
            p = addr + i
            try:
                flags = struct.unpack_from("<Q", self.read_va(p + 8, 8))[0]
                datap = self.ptr(p + 16)
                ln = struct.unpack_from("<Q", self.read_va(p + 24, 8))[0]
                if not self.in_image(datap) or ln > 100000:
                    continue
                if flags & 0x10:
                    text = self.read_va(datap, ln * 2).decode("utf-16-le", "replace")
                else:
                    text = self.read_va(datap, ln).decode("utf-8", "replace")
                out.append((p, text))
            except Exception:
                pass
        return out

    def classes(self):
        sec = self.section("__DATA_CONST", "__objc_classlist") or self.section("__DATA", "__objc_classlist")
        res = []
        if not sec:
            return res
        _, _, addr, size, _ = sec
        for i in range(0, size, 8):
            cls = self.ptr(addr + i)
            try:
                res.append(self.parse_class(cls))
            except Exception as e:
                res.append({"addr": cls if isinstance(cls, int) else addr + i, "name": "<err %s>" % e,
                            "super": 0, "methods": [], "ivars": [], "props": []})
        return res

    def parse_class(self, cls):
        sup = self.ptr(cls + 8)
        ro = self.ptr(cls + 32)
        if not self.in_image(ro):
            raise ValueError("ro not in image: %r" % (ro,))
        name = self.cstr_at(self.ptr(ro + 24)) or "?"
        methods = self.methods(self.ptr(ro + 32))
        ivars = []
        ip = self.ptr(ro + 48)
        if self.in_image(ip):
            cnt = struct.unpack("<i", self.read_va(ip + 4, 4))[0]
            for k in range(min(cnt, 400)):
                ent = ip + 8 + k * 32
                np = self.ptr(ent + 8)
                tp = self.ptr(ent + 16)
                ivn = self.cstr_at(np) or "?"
                ivt = self.cstr_at(tp) if self.in_image(tp) else "?"
                offp = self.ptr(ent)
                off = struct.unpack("<i", self.read_va(offp, 4))[0] if self.in_image(offp) else -1
                ivars.append((ivn, ivt, off))
        props = []
        pp = self.ptr(ro + 64)
        if self.in_image(pp):
            cnt = struct.unpack("<i", self.read_va(pp + 4, 4))[0]
            for k in range(min(cnt, 400)):
                props.append(self.cstr_at(self.ptr(pp + 8 + k * 16)) or "?")
        return {"addr": cls, "name": name, "super": sup, "methods": methods, "ivars": ivars, "props": props}

    def methods(self, ml):
        out = []
        if not self.in_image(ml):
            return out
        flags = struct.unpack_from("<I", self.read_va(ml, 4))[0]
        count = struct.unpack_from("<I", self.read_va(ml + 4, 4))[0]
        if flags & 0x80000000:  # relative method list
            direct = flags & 0x40000000
            for k in range(min(count, 2000)):
                ent = ml + 8 + k * 12
                nrel, trel, irel = struct.unpack("<iii", self.read_va(ent, 12))
                if direct:
                    sel = self.cstr_at(ent + nrel) or "?"
                else:
                    selref = self.ptr(ent + nrel)
                    sel = self.cstr_at(selref) if self.in_image(selref) else "<selref?>"
                typ = self.cstr_at(ent + 4 + trel) or "?"
                out.append((sel, typ, ent + 8 + irel))
        else:
            for k in range(min(count, 2000)):
                ent = ml + 8 + k * 24
                selref = self.ptr(ent)
                sel = self.cstr_at(selref) if self.in_image(selref) else "<selref?>"
                typ = self.cstr_at(self.ptr(ent + 8)) or "?"
                out.append((sel, typ, self.ptr(ent + 16)))
        return out

    def categories(self):
        sec = self.section("__DATA_CONST", "__objc_catlist") or self.section("__DATA", "__objc_catlist")
        res = []
        if not sec:
            return res
        _, _, addr, size, _ = sec
        for i in range(0, size, 8):
            p = self.ptr(addr + i)
            try:
                name = self.cstr_at(self.ptr(p)) or "?"
                cname = self.parse_class(self.ptr(p + 8))["name"]
                res.append((name, cname, self.methods(self.ptr(p + 16)), self.methods(self.ptr(p + 24))))
            except Exception as e:
                res.append(("<err %s>" % e, "", [], []))
        return res

    def selector_names(self):
        sec = self.section("__TEXT", "__objc_methname")
        if not sec:
            return []
        _, _, addr, size, offset = sec
        return [s.decode("utf-8", "replace") for s in self.data[offset:offset + size].split(b"\0") if s]


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    img = Image(sys.argv[1])
    mode = sys.argv[2]
    if mode == "classes":
        names = {}
        for c in img.classes():
            names[c["addr"]] = c["name"]
        for c in img.classes():
            sup = names.get(c["super"], "")
            if not sup and isinstance(c["super"], tuple):
                sup = c["super"][1].split("/")[-1].replace("_OBJC_CLASS_$_", "")
            print("\n@interface %s : %s   // class@0x%x" % (c["name"], sup or "?", c["addr"]))
            for ivn, ivt, off in c["ivars"]:
                print("   ivar %-34s %-28s offset=%d" % (ivn, ivt, off))
            for p in c["props"]:
                print("   @property %s" % p)
            for sel, typ, imp in c["methods"]:
                print("   -[%-8s %-60s] imp=0x%x  %s" % (c["name"], sel, imp, typ))
            try:
                isa = img.ptr(c["addr"])
                if isinstance(isa, int):
                    for sel, typ, imp in img.methods(img.ptr(img.ptr(isa + 32) + 32)):
                        print("   +[%-8s %-60s] imp=0x%x  %s" % (c["name"], sel, imp, typ))
            except Exception:
                pass
    elif mode == "cats":
        for name, cname, inst, meta in img.categories():
            print("\n@interface %s(%s)" % (cname, name))
            for sel, typ, imp in inst:
                print("   -[%s %s] imp=0x%x %s" % (cname, sel, imp, typ))
            for sel, typ, imp in meta:
                print("   +[%s %s] imp=0x%x %s" % (cname, sel, imp, typ))
    elif mode in ("strings", "allstrings"):
        for p, s in img.cfstrings():
            print("0x%x\t%s" % (p, s.replace("\\", "\\\\").replace("\n", "\\n")))
    elif mode == "selectors":
        for s in img.selector_names():
            print(s)
    elif mode.startswith("find:"):
        needle = mode[5:]
        for p, s in img.cfstrings():
            if needle in s:
                print("0x%x\t%s" % (p, s.replace("\n", "\\n")))


if __name__ == "__main__":
    main()
