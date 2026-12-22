"""Scan: for every message type (and app-message inner type), run the plugin's send-side hooks with the 「消息小尾巴」switch
on and see whether the tail is applied to that kind of message — with the 「仅表情生效」(msgTailEmoticonOnly) switch off and on.
Prints only the cases where something happened.
usage: tail_scan.py   (env: PREFS_FILE=<file name in data/prefs>, ON=0|1 enableMsgTail, ICO=0|1 enableMsgTailWithIco)
"applied" = the hook set a source name / AppID / title on the message, or turned the message into an app message."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

S = sim.Sim()
scenarios.music(S)
_tlv = []
def _tlv_bootstrap(E, a):                # the send-side hooks call _tlv_bootstrap() (thread-local storage) before anything else
    if not _tlv: _tlv.append(E.obj(b'fake:tlv', 0x1000))
    return _tlv[0]
S.E.handlers['tlv_bootstrap'] = _tlv_bootstrap
HOOKS = {'AddMsg': (0x4f4fc8, 'AddMsg:MsgWrap:', []), 'AddEmoticonMsg': (0x3e6890, 'AddEmoticonMsg:MsgWrap:', []),
         'AddAppMsg': (0x3e6230, 'AddAppMsg:MsgWrap:Data:Scene:', [S.newobj('NSData'), 2])}
TAIL = '尾巴甲'; ICOID = 'wxccac4ab14315add3'
T = 1700000000
W = S.script['CMessageWrap']
W.update(m_nsContent='你好', m_nsFromUsr=scn.SELF, m_nsToUsr=scenarios.ROOM, m_nsRealChatUsr='', m_uiStatus=1, m_bNew=1, m_bIsSend=1,
         m_uiCreateTime=T, m_n64MesSvrID=123456789, m_nsMsgSource='')
W['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
scn.clock(S, T + 1)
cases = [(h, t, 0) for h in ('AddMsg', 'AddEmoticonMsg') for t in list(range(1, 65)) + [10000, 10002]]
cases += [('AddAppMsg', 49, i) for i in list(range(0, 71)) + [2000, 2001, 3000, 3001]]
on = os.environ.get('ON', '1') == '1'; ico = os.environ.get('ICO', '1') == '1'
for only in (False, True):
    d = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
    d.update(enableMsgTail=on, msgTail=TAIL, msgTailEmoticonOnly=only, enableMsgTailWithIco=ico, msgTailWithIco=ICOID, isRadomMsgWeiBa=False,
             msgChatEnable=False, msgChatText='')
    scn.use_defaults(S, d)
    print('=== 仅表情生效 = %s | 启用消息小尾巴 = %s | 启用消息应用尾巴 = %s | %d cases' % ('开' if only else '关', on, ico, len(cases)))
    for hook, mtype, inner in cases:
        off, sel, extra = HOOKS[hook]
        W.update(m_uiMessageType=mtype, m_uiAppMsgInnerType=inner)
        args = [S.newobj('CMessageMgr'), S.selref(sel), S.newobj('CMessageWrap'), S.newobj('CMessageWrap')] + list(extra)
        r = S.call(off, args=args)
        did = []
        for dd, cls, kind, s, a in S.log:
            v = ' '.join(x for x in a[:-1] if x not in ('0', ''))
            if s in ('setM_nsSourceDisplayname:', 'setM_nsSourceUsername:', 'setM_nsAppID:', 'setM_nsTitle:', 'setM_nsDesc:', 'setM_uiAppMsgInnerType:', 'initWithMsgType:'):
                did.append('%s=%s' % (s.rstrip(':').replace('setM_', ''), v[:24]))
        keys = ' '.join(s for dd, cls, kind, s, a in S.log if cls == 'HBConfigUtil' and s in ('msgTail', 'msgTailWithIco', 'msgTailEmoticonOnly', 'enableMsgTailWithIco'))
        if did or (only and 'msgTailEmoticonOnly' in keys and hook == 'AddAppMsg'):
            print('  %-14s type=%-5d inner=%-4d -> %s | reads: %s | %s' % (hook, mtype, inner, '; '.join(did) or '(nothing set)', keys, (r['err'] or '')[:40]))
