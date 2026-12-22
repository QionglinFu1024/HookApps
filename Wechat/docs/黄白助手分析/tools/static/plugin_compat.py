"""两个插件能不能一起装的静态检查（2026-12-17 为黄白助手 + 美琴写的）。

usage: plugin_compat.py <dylib A> <dylib B>（用 python3 -I 跑）

Prints, per dylib: ObjC class names, category-like strings, constant CFStrings.
Then prints the intersections, and whether either binary contains the other's
class names (UTF-8 and UTF-16LE) or file stem.
Read-only. Structured fields only; no bulk string dumps.
"""
import re
import struct
import sys

LC_SEGMENT_64 = 0x19


def slice_offset(data):
    """Return the file offset of the arm64 slice (0 for a thin arm64 file)."""
    if data[:4] == b"\xca\xfe\xba\xbe":
        narch = struct.unpack_from(">I", data, 4)[0]
        for i in range(narch):
            cputype, cpusub, off, size, align = struct.unpack_from(">IIIII", data, 8 + 20 * i)
            if cputype == 0x0100000C:
                return off
    return 0


class Image:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        self.base_file = slice_offset(self.data)
        d = self.data
        b = self.base_file
        magic, cputype, cpusub, filetype, ncmds, sizeofcmds, flags, _ = struct.unpack_from("<IiiIIIII", d, b)
        assert magic == 0xFEEDFACF and cputype == 0x0100000C, (hex(magic), hex(cputype))
        self.segments = []  # (name, vmaddr, vmsize, fileoff, filesize, prot)
        self.sections = {}  # (seg, sect) -> (addr, size, offset)
        off = b + 32
        for _ in range(ncmds):
            cmd, cmdsize = struct.unpack_from("<II", d, off)
            if cmd == LC_SEGMENT_64:
                segname = d[off + 8:off + 24].rstrip(b"\0").decode()
                vmaddr, vmsize, fileoff, filesize, maxprot, initprot, nsects, sflags = struct.unpack_from(
                    "<QQQQiiII", d, off + 24
                )
                self.segments.append((segname, vmaddr, vmsize, fileoff, filesize, initprot))
                so = off + 72
                for _s in range(nsects):
                    sectname = d[so:so + 16].rstrip(b"\0").decode()
                    segname2 = d[so + 16:so + 32].rstrip(b"\0").decode()
                    addr, size, soff = struct.unpack_from("<QQI", d, so + 32)
                    sflags = struct.unpack_from("<I", d, so + 64)[0]
                    self.sections[(segname2, sectname)] = (addr, size, soff, sflags)
                    so += 80
            off += cmdsize
        self.ncmds = ncmds
        self.lc_types = None

    def section_bytes(self, seg, sect):
        if (seg, sect) not in self.sections:
            return b""
        addr, size, soff, sflags = self.sections[(seg, sect)]
        if size == 0 or soff == 0:
            return b""
        b = self.base_file + soff
        return self.data[b:b + size]

    def vmaddr_to_file(self, addr):
        for name, vmaddr, vmsize, fileoff, filesize, prot in self.segments:
            if prot and vmaddr <= addr < vmaddr + vmsize:
                return self.base_file + fileoff + (addr - vmaddr)
        return None

    def read_ptr(self, vmaddr):
        fo = self.vmaddr_to_file(vmaddr)
        if fo is None:
            return None
        raw = struct.unpack_from("<Q", self.data, fo)[0]
        if raw >> 63:
            return None  # chained bind: not a plain data pointer
        for cand in (raw, (raw & 0xFFFFFFFFF), (raw & 0xFFFFFFFFF) + 0x100000000):
            if self.vmaddr_to_file(cand) is not None:
                return cand
        return None

    def read_cstr(self, vmaddr):
        fo = self.vmaddr_to_file(vmaddr)
        if fo is None:
            return None
        end = self.data.find(b"\0", fo, fo + 512)
        if end < 0:
            return None
        return self.data[fo:end].decode("utf-8", "replace")

    def _list_names(self, seg, sect, chase):
        """chase(entry_vmaddr) -> name or None, for every pointer in the list section."""
        raw = self.section_bytes(seg, sect)
        out = []
        for i in range(0, len(raw) - 7, 8):
            entry = struct.unpack_from("<Q", raw, i)[0]
            if entry >> 63:
                continue
            for cand in (entry, (entry & 0xFFFFFFFFF), (entry & 0xFFFFFFFFF) + 0x100000000):
                name = chase(cand) if self.vmaddr_to_file(cand) is not None else None
                if name is not None:
                    out.append(name)
                    break
        return out

    def defined_classes(self):
        def chase(cls):
            data = self.read_ptr(cls + 32)  # class_t.bits -> class_ro_t
            if data is None:
                return None
            namep = self.read_ptr((data & ~7) + 24)  # class_ro_t.name
            return self.read_cstr(namep) if namep is not None else None
        return sorted(set(self._list_names("__DATA", "__objc_classlist", chase)))

    def defined_protocols(self):
        def chase(proto):
            namep = self.read_ptr(proto + 8)  # protocol_t.name (isa, mangledNameOrDot...)
            if namep is None:
                return None
            name = self.read_cstr(namep)
            return name.lstrip("\x01") if name else None
        return sorted(set(self._list_names("__DATA", "__objc_protolist", chase)))

    def defined_categories(self):
        def chase(cat):
            namep = self.read_ptr(cat)  # category_t.name = "Class (Category)"
            return self.read_cstr(namep) if namep is not None else None
        return sorted(set(self._list_names("__DATA", "__objc_catlist", chase)) |
                      set(self._list_names("__DATA", "__objc_nlcatlist", chase)))

    def class_names(self):
        raw = self.section_bytes("__TEXT", "__objc_classname")
        return sorted({s.decode("utf-8", "replace") for s in raw.split(b"\0") if s})

    def cstrings(self):
        raw = self.section_bytes("__TEXT", "__cstring")
        return [s.decode("utf-8", "replace") for s in raw.split(b"\0") if s]

    def category_like(self):
        pat = re.compile(r"^[A-Za-z_][A-Za-z0-9_]* \([^()]+\)$")
        return sorted({s for s in self.cstrings() if pat.match(s)})

    def cfstrings(self):
        raw = self.section_bytes("__DATA", "__cfstring")
        out = []
        for i in range(0, len(raw) - 31, 32):
            _isa, flags, ptr, length = struct.unpack_from("<QQQQ", raw, i)
            if ptr >> 63:
                ptr &= 0xFFFFFFFFF
                if self.vmaddr_to_file(ptr) is None:
                    ptr += 0x100000000
            fo = self.vmaddr_to_file(ptr)
            if fo is None or length > 4096:
                out.append("<unresolved %x len=%d>" % (ptr, length))
                continue
            nb = self.data[fo:fo + length * (2 if flags & 0x10 else 1)]
            out.append(nb.decode("utf-16-le" if flags & 0x10 else "utf-8", "replace"))
        return out

    def contains(self, text):
        return text.encode("utf-8") in self.data, text.encode("utf-16-le") in self.data


def main():
    a, b = Image(sys.argv[1]), Image(sys.argv[2])
    info = {}
    for label, img in (("A", a), ("B", b)):
        info[label] = {
            "classes": img.defined_classes(),
            "protocols": img.defined_protocols(),
            "cats": img.defined_categories(),
            "cf": img.cfstrings(),
        }
        print("== %s: %s" % (label, sys.argv[1 if label == "A" else 2]))
        print("   load commands: %d; defined classes: %d; defined protocols: %d; categories: %d; constant CFStrings: %d" % (
            img.ncmds, len(info[label]["classes"]), len(info[label]["protocols"]),
            len(info[label]["cats"]), len(info[label]["cf"])))

    ca, cb = set(info["A"]["classes"]), set(info["B"]["classes"])
    print("\n== duplicate ObjC class names: %d" % len(ca & cb))
    for n in sorted(ca & cb):
        print("   ", n)
    pa, pb = set(info["A"]["protocols"]), set(info["B"]["protocols"])
    print("== protocol names defined in both: %d" % len(pa & pb))
    for n in sorted(pa & pb)[:60]:
        print("   ", n)
    print("== categories of A (%d), sample:" % len(info["A"]["cats"]))
    for n in info["A"]["cats"][:400]:
        print("   ", n)
    print("== categories of B (%d), sample:" % len(info["B"]["cats"]))
    for n in info["B"]["cats"][:400]:
        print("   ", n)
    ka, kb = set(info["A"]["cats"]), set(info["B"]["cats"])
    print("== duplicate category names (Class (Category)): %d" % len(ka & kb))
    for n in sorted(ka & kb):
        print("   ", n)
    ca_classes = set()
    for n in ka | kb:
        ca_classes.add(n.split(" (")[0])
    both = {c for c in ca_classes if any(x.startswith(c + " (") for x in ka) and any(x.startswith(c + " (") for x in kb)}
    print("== classes that BOTH images have a category on: %d" % len(both))
    for n in sorted(both)[:80]:
        print("   ", n, "| A:", sorted(x for x in ka if x.startswith(n + " ("))[:6], "| B:", sorted(x for x in kb if x.startswith(n + " ("))[:6])
    fa, fb = set(info["A"]["cf"]), set(info["B"]["cf"])
    print("== duplicate constant CFStrings: %d" % len(fa & fb))
    for n in sorted(fa & fb):
        print("   ", n)

    print("\n== constant CFStrings of A (%d):" % len(info["A"]["cf"]))
    for n in info["A"]["cf"]:
        print("   ", n)
    print("== constant CFStrings of B (%d):" % len(info["B"]["cf"]))
    for n in info["B"]["cf"]:
        print("   ", n)

    print("\n== does A contain B's class names?")
    hits = [(n, u, w) for n in sorted(cb) for u, w in [a.contains(n)] if u or w]
    print("   %d of %d" % (len(hits), len(cb)))
    for n, u, w in hits[:40]:
        print("    ", n, "utf8" if u else "", "utf16" if w else "")
    print("== does B contain A's class names?")
    hits = [(n, u, w) for n in sorted(ca) for u, w in [b.contains(n)] if u or w]
    print("   %d of %d" % (len(hits), len(ca)))
    for n, u, w in hits[:40]:
        print("    ", n, "utf8" if u else "", "utf16" if w else "")

    import os
    stem_a = os.path.basename(sys.argv[1]).rsplit(".", 1)[0]
    stem_b = os.path.basename(sys.argv[2]).rsplit(".", 1)[0]
    for needle, img, label in ((stem_b, a, "A"), (stem_a, b, "B")):
        u, w = img.contains(needle)
        print("== %s contains %r: utf8=%s utf16=%s" % (label, needle, u, w))

    print("\n== class-name prefixes (count by leading token)")
    for label in ("A", "B"):
        pref = {}
        for n in info[label]["classes"]:
            m = re.match(r"^(HB|Mikoto|MK|Misaka|NewHB|WC|MM|UI|NS|_", n)
            key = m.group(1) if m else n[:3]
            pref[key] = pref.get(key, 0) + 1
        top = sorted(pref.items(), key=lambda kv: -kv[1])[:12]
        print("   %s: %s" % (label, ", ".join("%s=%d" % kv for kv in top)))


if __name__ == "__main__":
    main()
