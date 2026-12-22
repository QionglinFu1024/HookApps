"""Build the control flow of the AsyncOnAddMsg hook. usage: import buildflow; S, F, R = buildflow.get()"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, pickle, os
sys.path.insert(0, EMU); import sim, cfg, scenarios, frametabs, cfg2, read2
from hbemu import *
def get(scenario=None):
    S = sim.Sim()
    (scenarios.__dict__[scenario] if scenario else scenarios.text)(S)
    G0 = cfg.Graph(S, 0x3d8fc4)
    pk = DEC + '/flowtabs.pkl'
    if os.path.exists(pk): d = pickle.load(open(pk, 'rb')); tabs, direct = d['tabs'], d['direct']
    else:
        tabs, multi = frametabs.scan(G0)
        tabs = {k: v for k, v in tabs.items() if isinstance(k, int) and 0x18ee000 <= v - BASE < 0x18f0000}; direct = {}
        pickle.dump(dict(tabs=tabs, direct=direct), open(pk, 'wb'))
    got = cfg.capture(S, 0x3d8fc4, (S.newobj('CMessageMgr'), S.selref('AsyncOnAddMsg:MsgWrap:'), S.newobj('CMessageWrap'), S.newobj('CMessageWrap')), 0x3e4878)
    x19 = got['x19']; frame = dict(got['slots']); frame[0x13e0] = x19 + 0x14a8; frame[-1] = x19
    F = cfg2.Flow(S, 0x3d8fc4, frame, tabs, direct).run(follow_dummy=True)
    return S, F, read2.R2(F)
