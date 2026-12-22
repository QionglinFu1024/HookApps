"""Call one plugin method inside a scenario and show what it does.
usage: runcall.py <scenario> <Class> <+|-> <selector> [json-arg ...]   (env MAXL limits lines)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, json
sys.path.insert(0, EMU); import sim, scenarios
S = sim.Sim()
scenarios.__dict__[sys.argv[1]](S)
cls, kind, sel = sys.argv[2], sys.argv[3], sys.argv[4]
args = [json.loads(a) if a != 'nil' else None for a in sys.argv[5:]]
recv = S.classref(cls) if kind == '+' else S.newobj(cls)
S.enabled = True
r = S.call(S.reg[(cls, 'C' if kind == '+' else 'I')][sel], args=(recv, S.selref(sel)) + tuple(S.coerce(a) for a in args))
print('%s[%s %s] %s -> %s | x0 = %s | %.2fs' % (kind, cls, sel, args, r['err'] or 'returned', S.argname(r['x0']), r['secs']))
if r['err']: print('inside:', r['backtrace'], r.get('fault'))
for e in S.errors[:5]: print('ERR', e)
S.dump(maxlines=int(os.environ.get('MAXL', '300')))
print('async blocks queued:', [(k, hex(i) if i else None) for k, i in S.async_blocks])
print('--- most used: ' + ', '.join('%s[%s]×%d' % (c, s, n) for (c, s), n in S.hit.most_common(40)))
if getattr(scenarios, 'MUSIC', None): print('MUSIC log:', scenarios.MUSIC['log'][:20]); print('MUSIC requests:', scenarios.MUSIC['requests'][:4])
