#!/usr/bin/env python3
"""dis.py <annotated_disasm> <start_hex> <end_hex>"""
import re, sys
path, s, e = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3], 16)
rx = re.compile(r"^\s*([0-9a-f]+):")
with open(path, encoding="utf-8", errors="replace") as f:
    for line in f:
        m = rx.match(line)
        if m and s <= int(m.group(1), 16) < e:
            sys.stdout.write(line if line.endswith("\n") else line + "\n")
