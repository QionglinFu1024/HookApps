"""Build the hook's control-flow graph and print a status summary."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, collections, pickle
sys.path.insert(0, EMU); import sim, cfg, scenarios, hookcfg, readfn, frametabs
from hbemu import *
def status(G, S):
    T = getattr(G, 'tables', {})
    unk = [a for a, k in G.succ.items() if None in k]
    targets = set(t for k in G.succ.values() for t in k if t is not None)
    bad = sum(1 for e, k in G.succ.items() for t in k if t is not None and not (G.start <= t < G.end))
    reach = set(); stack = [G.entry_of[0x3d8fc4]]
    while stack:
        e = stack.pop()
        if e in reach: continue
        reach.add(e)
        for t in G.succ.get(e, []):
            if t is not None and t in G.entry_of: stack.append(G.entry_of[t])
    print('dispatcher tables configured for this hook: %d | control transfers: %d, unresolved: %s' % (len(T), len(G.succ), [hex(a) for a in unk]))
    print('blocks reachable from the entry: %d; edges leaving the function (to the not-configured handler): %d' % (len(reach), bad))
    return reach
if __name__ == '__main__':
    S, G = hookcfg.build(); status(G, S)
    R = readfn.Reader(G)
    for site in (0x3dd87c, 0x3df268):
        print('\n##### history of the call at %x' % site)
        R.back(site, n=80)
