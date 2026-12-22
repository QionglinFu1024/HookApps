"""Call the plugin's own tail-setting function (0x5c0758, the one that writes 「来自 …」/ the AppID into an app message) directly with
blank messages of every type, and report in which cases it writes something — with the 「仅表情生效」(msgTailEmoticonOnly) switch off / on.
Found 2026-12-08: it only acts on app messages (m_uiMessageType 49). Switch off: every app message. Switch on: only m_uiAppMsgInnerType 8
(GIF-style 动图表情). With 「消息应用尾巴」on it clears the custom source name and writes the AppID; otherwise it writes msgTail as the
source name (and the AppID too, if msgTailWithIco is non-empty).
usage: tail_setter_scan.py     env: ONLY=0|1 (msgTailEmoticonOnly)  ICO=0|1 (enableMsgTailWithIco)  PREFS_FILE=<file name in data/prefs>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

only = os.environ.get('ONLY') == '1'; ico = os.environ.get('ICO') == '1'
S = sim.Sim()
scenarios.music(S)
W = S.script['CMessageWrap']
W.update(m_nsContent='', m_nsFromUsr=scn.SELF, m_nsToUsr=scenarios.ROOM, m_uiStatus=1, m_bIsSend=1, m_uiCreateTime=1700000000, m_n64MesSvrID=1, m_nsMsgSource='')
W['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
scn.clock(S, 1700000001)
S.policy = 'nonnull'
S.script['*']['isKindOfClass:'] = lambda S, recv, a: 1          # the simulator's default answer for class checks is no; on a device these are yes
S.script['*']['respondsToSelector:'] = lambda S, recv, a: 1
d = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
d.update(enableMsgTail=True, msgTail='尾巴甲', msgTailEmoticonOnly=only, enableMsgTailWithIco=ico, msgTailWithIco='wxccac4ab14315add3', isRadomMsgWeiBa=False)
scn.use_defaults(S, d)

def run(mtype, inner):
    W.update(m_uiMessageType=mtype, m_uiAppMsgInnerType=inner)
    r = S.call(0x5c0758, args=(S.newobj('CMessageWrap'),))
    out = []
    for dd, cls, kind, s, a in S.log:
        if s.startswith('setM_'):
            v = ' '.join(x for x in a[:-1] if x not in ('0', ''))
            item = '%s=%s' % (s[5:].rstrip(':'), v[:22] or '""')
            if item not in out: out.append(item)
    return '; '.join(out) or '(nothing set)', r['err']

print('仅表情生效=%s 应用尾巴=%s' % ('开' if only else '关', '开' if ico else '关'))
print('--- by message type (inner type 0):')
for t in (1, 3, 34, 43, 47, 49, 62, 10000):
    sets, err = run(t, 0)
    print('   type=%-5d -> %s%s' % (t, sets[:150], ('  ERR ' + err[:40]) if err else ''))
print('--- app messages (type 49) by inner type:')
rng = list(range(0, 256)) + list(range(1000, 1010)) + list(range(2000, 2030)) + list(range(3000, 3010)) + [5000, 5001, 6000, 6001, 10000, 10001, 65535]
hits = []
for inner in rng:
    sets, err = run(49, inner)
    if sets != '(nothing set)' or err: hits.append(inner)
if len(hits) == len(rng): print('   all %d inner types tried -> tail written' % len(rng))
elif hits: print('   tail written only for inner types: %s' % hits)
else: print('   no inner type gets a tail')
