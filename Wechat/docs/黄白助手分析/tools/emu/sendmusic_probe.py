"""Does +[HBHelperUtil SendMusicXMl:] really send, depending on who/where? Runs it with a scripted message wrap.
usage: sendmusic_probe.py   (several cases, prints whether AddAppMsg was reached)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys
sys.path.insert(0, EMU); import sim, scenarios
S0 = sim.Sim()
CASES = [('陌生群，自己发的', 'wxid_self_000', '12345@chatroom', 1), ('名单里的群，自己发的', 'wxid_self_000', '21313895016@chatroom', 1),
         ('陌生群，别人发的', 'wxid_sender_abc', '12345@chatroom', 1), ('名单里的群，别人发的', 'wxid_sender_abc', '21313895016@chatroom', 1),
         ('名单里的群，别人发的，消息类型 49', 'wxid_sender_abc', '21313895016@chatroom', 49)]
for label, frm, to, typ in CASES:
    S = sim.Sim(); scenarios.diange(S); S.policy = 'nil'
    sent = []
    S.script['CMessageMgr']['AddAppMsg:MsgWrap:Data:Scene:'] = (lambda S, recv, a: (sent.append((S.sval(a[2]), S.sval(a[3]), a[4])), 0)[1])
    wrap = S.newobj('CMessageWrap', m_uiMessageType=typ, m_nsFromUsr=frm, m_nsToUsr=to, m_nsRealChatUsr=to, m_nsContent='<msg><appmsg><title>t</title></appmsg></msg>')
    r = S.call(0x27127c, args=(S.classref_named('HBHelperUtil'), S.selref('SendMusicXMl:'), wrap))
    f = S.objs[wrap].fields
    print('%-28s -> %-8s AddAppMsg 调用 %d 次 %s | 发送后 wrap: from=%r to=%r type=%r' % (label, r['err'] or 'returned', len(sent), sent[:1], f.get('m_nsFromUsr'), f.get('m_nsToUsr'), f.get('m_uiMessageType')))
    if len(sys.argv) > 1:
        for e in S.log: print('      ', e[1], e[2], e[3], e[4])
