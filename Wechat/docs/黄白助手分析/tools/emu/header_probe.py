"""What does the plugin home header show for each value of the gate setting? usage: header_probe.py"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys
sys.path.insert(0, EMU); import sim, scn
GATE = 'hbcKUbvbJKCbhjtgGfvkBcbjhkVClzjBCV'
for gate in ('<absent>', 0, 1, 2, 3):
    S = sim.Sim(); S.policy = 'nonnull'
    d = dict(scn.load_prefs())
    if gate == '<absent>': d.pop(GATE, None)
    else: d[GATE] = gate
    scn.use_defaults(S, d); scn.wechat_env(S)
    S.script['HBHelperUtil']['WechatUserName'] = lambda S, recv, a: S.mkstr('wxid_self_000')
    ctrl = S.newobj('NewHBALLSettingController')
    r = S.call(0xe1f904, args=(ctrl, S.selref('hb_refreshHomeHeaderContent')))
    texts = []
    for e in S.log:
        sel, args = e[3], e[4]
        if sel in ('stringWithFormat:', 'setText:', 'isEqualToString:', 'setTitle:forState:', 'setTitle:', 'arrayWithObjects:count:'):
            for x in args:
                if isinstance(x, str) and len(x) > 1 and x not in texts and not x.startswith('<'): texts.append(x)
    print('gate=%-9s -> %-9s texts used: %s' % (gate, r['err'] or 'returned', ' | '.join(t[:26] for t in texts[:14])))
