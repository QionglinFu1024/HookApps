"""Build the control-flow graph of the message hook (needs one emulated run to capture its stack-resident dispatcher table)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, pickle, os
sys.path.insert(0, EMU); import sim, cfg, scenarios
from hbemu import *
def build(S=None, start=0x3d8fc4, probe=0x3e4878):
    if S is None: S = sim.Sim()
    scenarios.text(S)
    G = cfg.Graph(S, start)
    mgr = S.newobj('CMessageMgr'); msg = S.newobj('CMessageWrap'); wrap = S.newobj('CMessageWrap')
    args = (mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap)
    got = cfg.capture(S, start, args, probe)
    x19 = got['x19']
    frame = dict(got['slots']); frame[0x13e0] = x19 + 0x14a8; frame[-1] = x19
    # the dispatcher table pointers are written by the prologue; take them from a static scan rather than from the frame snapshot
    import frametabs, pickle, os
    pk = DEC + '/frametables-%x.pkl' % start
    if os.path.exists(pk): tabs = pickle.load(open(pk, 'rb'))
    else: tabs = frametabs.scan(G)[0]; pickle.dump(tabs, open(pk, 'wb'))
    G.tables = tabs          # offset in the frame table -> pointer to the 2-entry target table (absolute)
    G.build(frame)
    return S, G
if __name__ == '__main__':
    S, G = build()
    unk = [a for a, k in G.succ.items() if None in k]
    print('control transfers: %d, unknown targets: %d' % (len(G.succ), len(unk)))
    for a in unk[:10]: print('   unknown at %x: %s' % (a, G.text(a)))
    reach = set(); stack = [G.entry_of[0x3d8fc4]]
    while stack:
        e = stack.pop()
        if e in reach: continue
        reach.add(e)
        for t in G.succ.get(e, []):
            if t is not None and t in G.entry_of: stack.append(G.entry_of[t])
    print('blocks reachable from entry: %d of %d' % (len(reach), len(G.succ)))
