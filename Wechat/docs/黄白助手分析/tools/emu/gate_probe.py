"""Does the message hook reach the 点歌 branch when the plugin's gate setting is missing / 0 / 1 / 2?
usage: gate_probe.py"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys
sys.path.insert(0, EMU); import sim, scn, scenarios
GATE = 'hbcKUbvbJKCbhjtgGfvkBcbjhkVClzjBCV'
for label, gate in (('闸门不存在（新安装的默认情况）', 'MISSING'), ('闸门 = 0', 0), ('闸门 = 1', 1), ('闸门 = 2（旧安装里的值）', 2)):
    S = sim.Sim(); S.policy = 'nil'
    d = dict(scn.load_prefs()); d['openMusicXmlSend'] = True
    if gate == 'MISSING': d.pop(GATE, None)
    else: d[GATE] = gate
    scn.use_defaults(S, d); scn.wechat_env(S); scenarios.msg(S); scn.clock(S, 1700000045); S.script['HBHelperUtil']['shared'] = S.newobj('HBHelperUtil')
    S.script['HBHelperUtil']['hb_searchOfficialMusic:completion:'] = lambda S, recv, a: 0      # stop at the search step
    r = S.call(0x3d8fc4, args=(S.newobj('CMessageMgr'), S.selref('AsyncOnAddMsg:MsgWrap:'), S.newobj('CMessageWrap'), S.newobj('CMessageWrap')))
    h = S.hit
    print('%-30s -> %-8s 读点歌开关 openWYYMusic: %d 次, openMusicXmlSend: %d 次, 调到 GetXmlMusic: %d 次, 发起搜歌: %d 次 | 共 %d 条消息' % (
        label, r['err'] or 'returned', h[('HBConfigUtil', 'openWYYMusic')], h[('HBConfigUtil', 'openMusicXmlSend')], h[('HBHelperUtil', 'GetXmlMusic:totext:toUser:fromUser:')],
        h[('HBHelperUtil', 'hb_searchOfficialMusic:completion:')], len(S.log)))
