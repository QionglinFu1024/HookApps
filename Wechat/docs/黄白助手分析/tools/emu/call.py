"""Call one plugin method in the emulator and show what it does. usage: call.py Class kind selector [json-arg ...]  (kind = + or -)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, json
sys.path.insert(0, EMU); import sim, scn, scenarios
S = sim.Sim()
S.policy = 'nil'
if len(sys.argv) > 5 or '--defaults' in sys.argv:
    scn.use_defaults(S, scn.load_prefs())
args = [json.loads(a) if a != 'nil' else None for a in sys.argv[4:]]
if sys.argv[2] == '+': recv = S.classref(sys.argv[1])
else: recv = S.newobj(sys.argv[1])
sel = sys.argv[3]
r = S.call(S.reg[(sys.argv[1], 'C' if sys.argv[2] == '+' else 'I')][sel], args=(recv, S.selref(sel)) + tuple(S.coerce(a) for a in args))
print('%s[%s %s] %s -> %s | x0 = %s' % (sys.argv[2], sys.argv[1], sel, args, r['err'] or 'returned', S.argname(r['x0'])))
if r['err']: print('inside:', r['backtrace'], r.get('fault'))
S.dump(maxlines=int(__import__('os').environ.get('MAXL', '80')))
