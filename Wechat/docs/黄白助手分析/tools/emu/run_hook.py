"""Run the plugin's hook of -[CMessageMgr AsyncOnAddMsg:MsgWrap:] with a scripted incoming message.
usage: run_hook.py <scenario>   scenarios are functions in scenarios.py"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, time, importlib
sys.path.insert(0, EMU); import sim, scn
t0 = time.time()
S = sim.Sim()
print('simulator ready in %.1fs' % (time.time() - t0))
name = sys.argv[1] if len(sys.argv) > 1 else 'nil'
scenarios = importlib.import_module('scenarios')
getattr(scenarios, name)(S)
mgr = S.newobj('CMessageMgr'); msg = S.newobj('CMessageWrap'); wrap = S.newobj('CMessageWrap')
r = S.call(0x3d8fc4, args=(mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap))
print('scenario %s -> %s | fault: %s | %.1fs | log entries: %d' % (name, r['err'] or 'returned normally', r.get('fault'), r['secs'], len(S.log)))
if r['err']: print('inside:', r['backtrace'])
maxl = int(sys.argv[2]) if len(sys.argv) > 2 else 300
S.dump(maxlines=maxl)
print('--- most used:'); print(', '.join('%s[%s]×%d' % (c, s, n) for (c, s), n in S.hit.most_common(30)))
