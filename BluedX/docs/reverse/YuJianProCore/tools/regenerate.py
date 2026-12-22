#!/usr/bin/env python3
"""Regenerate every static-analysis artifact for a (new) YuJianProCore.dylib.

Usage: regenerate.py <YuJianProCore.dylib> <output-dir>

Re-runs the read-only toolchain in this directory (the dylib is only ever read
as a file, never executed or loaded) and writes the same file set as
docs/reverse/YuJianProCore/raw/. Diff the new output against raw/ to see what
a plugin update changed. Requires `xcrun dyld_info` and `xcrun llvm-objdump`.
"""
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd, stdout_path=None):
    print("[regenerate] %s" % " ".join(cmd))
    if stdout_path:
        with open(stdout_path, "w") as f:
            p = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, text=True)
    else:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.stderr.write("step failed (rc=%d): %s\n%s" % (p.returncode, " ".join(cmd), p.stderr))
        sys.exit(p.returncode if p.returncode > 0 else 1)


def py(script, args, stdout_path=None):
    run([sys.executable, "-I", os.path.join(HERE, script)] + args, stdout_path)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    dylib, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    j = lambda name: os.path.join(out, name)

    run(["xcrun", "dyld_info", "-fixups", dylib], j("fixups.txt"))
    run(["xcrun", "dyld_info", "-function_starts", dylib], j("function_starts.txt"))
    run(["xcrun", "llvm-objdump", "--macho", "-d", "--no-show-raw-insn", dylib], j("disasm.txt"))
    py("objc_dump.py", [dylib, "classes"], j("classes.txt"))
    py("objc_dump.py", [dylib, "cats"], j("categories.txt"))
    py("objc_dump.py", [dylib, "strings"], j("strings.txt"))
    py("annotate.py", [dylib, j("disasm.txt"), j("disasm.annotated.txt")])
    py("funcindex.py", [dylib, j("disasm.annotated.txt"), j("funcindex.txt")])
    py("hooks.py", [j("disasm.annotated.txt"), "auto", j("funcindex.txt")], j("hooks.txt"))

    h = hashlib.sha256()
    with open(dylib, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    print("\ndylib: %s\n  sha256: %s\n  bytes:  %d" % (dylib, h.hexdigest(), os.path.getsize(dylib)))
    for name in sorted(os.listdir(out)):
        with open(j(name), "rb") as f:
            lines = sum(1 for _ in f)
        print("  %-24s %8d lines" % (name, lines))


if __name__ == "__main__":
    main()
