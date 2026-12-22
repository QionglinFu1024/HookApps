"""Control-flow paths from the hook's entry to the blocks that call a given plugin method.
usage: paths.py <method selector substring> [max paths]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, collections
sys.path.insert(0, EMU); import sim, cfg, scenarios, hookcfg
from hbemu import *
S, G = hookcfg.build()
unk = [a for a, k in G.succ.items() if None in k]
print('control transfers: %d, unresolved: %d' % (len(G.succ), len(unk)))
# blocks containing a call (bl) whose target is a thunk that ends in objc_msgSend with a given selector are found by
# looking for the selector's selref slot loaded right before the call
needle = sys.argv[1]
slot = None
sa, ss, _ = S.E.sect['__objc_selrefs']
for o in range(sa, sa + ss, 8):
    s = S.cstr(G.rd(BASE + o), 200)
    if s == needle: slot = o
print('selector %s -> selref slot 0x%x' % (needle, slot or 0))
calls = []
for a in G.addrs:
    m, o = G.ins[a]
    x = re.match(r'^x\d+, \[x\d+, #(0x[0-9a-f]+)\]$', o)
    if m == 'ldr' and x and a + 8 in G.ins:
        # adrp page of the previous instruction + offset
        pm, po = G.ins[a - 4]
        y = re.match(r'^x\d+, #(0x[0-9a-f]+)$', po)
        if pm == 'adrp' and y:
            imm = int(y.group(1), 16); imm = imm - (1 << 21) if imm & (1 << 20) else imm
            page = (a - 4 - 4 * 0) & ~0xFFF
            # capstone prints the absolute (relocated) page; subtract the image base of the assembled address
            real = (imm << 12) - ((a - 4) & ~0xFFF) + page
            if real + int(x.group(1), 16) == slot: calls.append(a)
print('loads of this selector in the hook: %s' % [hex(c) for c in calls])
# forward DFS from the entry to any block containing one of those loads (bounded)
starts = set(G.entry_of[b[0]] for b in G.blocks.values() if any(c in b for c in calls))
print('blocks calling it:', [hex(G.blocks[e][0]) for e in starts])
entry = G.entry_of[0x3d8fc4]
maxp = int(sys.argv[2]) if len(sys.argv) > 2 else 20
paths = []; seen_pairs = set()
def dfs(e, path, budget):
    if len(paths) >= maxp or budget <= 0: return
    if e in starts:
        paths.append(path + [e]); return
    for t in G.succ.get(e, []):
        if t is None: continue
        n = G.entry_of.get(t)
        if n is None or n in path: continue
        if (e, n) in seen_pairs and len(path) > 3: continue
        seen_pairs.add((e, n))
        dfs(n, path + [e], budget - 1)
dfs(entry, [], 400)
print('paths found: %d (lengths %s)' % (len(paths), [len(p) for p in paths]))
for k, p in enumerate(paths):
    print('=== path %d: %s' % (k + 1, ' > '.join('%x' % G.blocks[e][0] for e in p)))
