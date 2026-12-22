"""What does the plugin's 4th start-up constructor (0x381a28, the one that installs most hooks) write into NSUserDefaults,
depending on the settings it starts from? usage: ctor_probe.py"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, copy
sys.path.insert(0, EMU); import sim, scn
GATE = 'hbcKUbvbJKCbhjtgGfvkBcbjhkVClzjBCV'
def run(label, mutate):
    S = sim.Sim(); S.policy = 'nil'
    d = dict(scn.load_prefs()); mutate(d); before = copy.deepcopy(d)
    defaults = scn.use_defaults(S, d); S.enabled = False
    r = S.call(0x381a28, args=(0, 0, 0))
    after = S.objs[defaults].fields['map']
    changed = {k: (before.get(k, '<absent>'), after.get(k, '<absent>')) for k in set(before) | set(after) if before.get(k, '<absent>') != after.get(k, '<absent>')}
    writes = sorted(S.hit)
    print('%-34s -> %-10s gate before=%r after=%r | changed keys: %d | setter calls: %s' % (
        label, r['err'] or 'returned', before.get(GATE, '<absent>'), after.get(GATE, '<absent>'), len(changed),
        {s: n for (c, s), n in S.hit.items() if s.startswith('set') and 'ForKey' in s}))
    for k, v in list(changed.items())[:12]:
        if k != GATE and 'Voice' in k or k == GATE or k in ('isVIPMode', 'GetTwoWenAnFromServer', 'UserInfoFromWeChatMD5', 'NetWorkGoodINHB'): print('      %s: %r -> %r' % (k if 'Sond' not in k and 'Voice' not in k else '(voice key)', str(v[0])[:60], str(v[1])[:60]))
    for e in S.E.handler_errors[:2]: print('      handler error:', e.split('\n')[0][:160])
    return S
run('旧安装的设置（闸门=2）', lambda d: None)
run('去掉闸门', lambda d: d.pop(GATE))
run('空设置（全新安装）', lambda d: d.clear())
