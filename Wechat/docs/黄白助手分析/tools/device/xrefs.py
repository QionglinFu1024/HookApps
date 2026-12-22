"""Count the calls to a function inside a dylib's own code.
usage: xrefs.py <dylib> <symbol> [<symbol> ...]
Symbols are the names printed by `nm` (with the leading underscore). Shows for each symbol its address and how many
`bl` / `b` instructions in the same dylib target it. (Used to check that a routine is no longer called.)"""
import re, subprocess, sys

dylib, names = sys.argv[1], sys.argv[2:]
symbols = {}
for line in subprocess.check_output(['nm', '-n', dylib], text=True).splitlines():
    parts = line.split()
    if len(parts) == 3:
        symbols.setdefault(parts[2], int(parts[0], 16))
dis = subprocess.check_output(['otool', '-tvV', dylib], text=True)
targets = []
for line in dis.splitlines():
    m = re.match(r'^([0-9a-f]+)\s+(bl|b)\s+(0x[0-9a-f]+)', line)
    if m:
        targets.append((m.group(2), int(m.group(3), 16)))
for name in names:
    if name not in symbols:
        print('%-28s not in symbol table' % name)
        continue
    addr = symbols[name]
    calls = [(op, a) for op, a in targets if a == addr]
    print('%-28s at 0x%x, called by %d instruction(s) %s' % (name, addr, len(calls), ' '.join('%s@0x%x' % (op, a) for op, a in calls if op == 'bl')))
