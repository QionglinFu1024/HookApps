#!/usr/bin/env python3
"""Extract the host-signer bridge section from QingFlashPhotoCapture.h.

The section starts at the ARC runtime declarations that precede the Swift
calling-convention typedefs and ends at the closing brace of
QingHostApplySignature. Output is verbatim except for the two ARC entry points,
which are redirected to the harness wrappers (see main.mm).

usage: extract.py <QingFlashPhotoCapture.h> <output section.inc>
"""
import sys


def main():
    source, output = sys.argv[1], sys.argv[2]
    lines = open(source, encoding="utf-8").read().split("\n")

    start = next(i for i, line in enumerate(lines) if line.startswith("extern \"C\" void *objc_retain(void *object);"))
    apply_index = next(i for i, line in enumerate(lines) if line.startswith("static BOOL QingHostApplySignature(NSMutableURLRequest *request) {"))
    end = next(i for i in range(apply_index, len(lines)) if lines[i] == "}")

    section = []
    for line in lines[start:end + 1]:
        if line.startswith("extern \"C\" void objc_release(void *object);") or line.startswith("extern \"C\" void *objc_retain(void *object);"):
            continue
        section.append(line.replace("objc_retain(", "harness_retain(").replace("objc_release(", "harness_release("))
    open(output, "w", encoding="utf-8").write("\n".join(section) + "\n")
    print(f"extracted lines {start + 1}-{end + 1} ({end - start + 1} lines)")


if __name__ == "__main__":
    main()
