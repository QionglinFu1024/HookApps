"""Run one of the plugin's send-side hooks (WeChat CMessageMgr methods it replaces) with a scripted outgoing message, to see
what the 「消息小尾巴」 settings do to a message of a given type — in particular what the 「仅表情生效」(msgTailEmoticonOnly)
switch keys on.
usage: tail_hook_probe.py <hook> <m_uiMessageType> [m_uiAppMsgInnerType] [KEY=VALUE ...]
  hook: msg        -[CMessageMgr AddMsg:MsgWrap:]
        emoticon   -[CMessageMgr AddEmoticonMsg:MsgWrap:]
        appmsg     -[CMessageMgr AddAppMsg:MsgWrap:Data:Scene:]
        appmsg2    -[CMessageMgr AddAppMsg:MsgWrap:DataPath:Scene:]
  KEY=VALUE: ONLY=0|1 (msgTailEmoticonOnly)  ON=0|1 (enableMsgTail)  TAIL=<text> (msgTail)  ICO=0|1 (enableMsgTailWithIco)
            ICOID=<appid> (msgTailWithIco)  CHATON=0|1 (msgChatEnable)  CHAT=<text> (msgChatText)  CONTENT=<text>  TO=<user name>
            LINES=<n> (how many messages of the hook to print at the end)
env: PREFS_FILE=<file name in data/prefs>  start from a settings file pulled from a device"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

HOOKS = {'msg': (0x4f4fc8, 'AddMsg:MsgWrap:', 0), 'emoticon': (0x3e6890, 'AddEmoticonMsg:MsgWrap:', 0),
         'appmsg': (0x3e6230, 'AddAppMsg:MsgWrap:Data:Scene:', 2), 'appmsg2': (0x3e6070, 'AddAppMsg:MsgWrap:DataPath:Scene:', 2),
         'gen': (0x3ec9a8, 'genEmoticonMsgForEmoticonWrap:imageData:', 3)}
name = sys.argv[1]; mtype = int(sys.argv[2]); inner = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 0
opt = dict(ONLY='0', ON='1', TAIL='尾巴甲', ICO='0', ICOID='', CHATON='0', CHAT='', CONTENT='你好', TO=scenarios.ROOM, LINES='45')
for a in sys.argv[3:]:
    k, _, v = a.partition('=')
    if k in opt: opt[k] = v
S = sim.Sim()
scenarios.music(S)                       # plugin settings + scripted WeChat CGI layer
_tlv = []
def _tlv_bootstrap(E, a):                # the send-side hooks call _tlv_bootstrap() (thread-local storage) before anything else
    if not _tlv: _tlv.append(E.obj(b'fake:tlv', 0x1000))
    return _tlv[0]
S.E.handlers['tlv_bootstrap'] = _tlv_bootstrap
d = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
d.update(enableMsgTail=bool(int(opt['ON'])), msgTail=opt['TAIL'], msgTailEmoticonOnly=bool(int(opt['ONLY'])),
         enableMsgTailWithIco=bool(int(opt['ICO'])), msgTailWithIco=opt['ICOID'], isRadomMsgWeiBa=False,
         msgChatEnable=bool(int(opt['CHATON'])), msgChatText=opt['CHAT'])
scn.use_defaults(S, d)
T = 1700000000
W = S.script['CMessageWrap']
W.update(m_uiMessageType=mtype, m_uiAppMsgInnerType=inner, m_nsContent=opt['CONTENT'], m_nsFromUsr=scn.SELF, m_nsToUsr=opt['TO'], m_nsRealChatUsr='',
         m_uiStatus=1, m_bNew=1, m_bIsSend=1, m_uiCreateTime=T, m_n64MesSvrID=123456789, m_nsMsgSource='')
W['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
scn.clock(S, T + 1)
if os.environ.get('KIND') == '1':            # [x isKindOfClass:] of the tail text answers yes, as it does on a device
    S.script['*']['isKindOfClass:'] = lambda S, recv, a: 1
off, sel, extra = HOOKS[name]
if extra == 3:     # +[CEMoticonMgr genEmoticonMsgForEmoticonWrap:imageData:]: the receiver is the class, then an emoticon and its image data
    # (the sticker message is built inside; unknown messages answer blank objects so that the building can run to the end)
    S.policy = 'nonnull'
    # the sticker message WeChat's own method builds is what the hook looks at afterwards: hand back a blank message of the type
    # given on the command line
    S.origscript.setdefault('CEMoticonMgr', {})['genEmoticonMsgForEmoticonWrap:imageData:'] = lambda S, recv, a: S.newobj('CMessageWrap')
    args = [S.classref_named('CEMoticonMgr'), S.selref(sel), S.newobj('CEmoticonWrap'), S.newobj('NSData')]
else:
    # AddMsg / AddEmoticonMsg: (self, _cmd, msg, wrap); AddAppMsg:MsgWrap:Data:Scene: (self, _cmd, msg, wrap, data, scene);
    # AddAppMsg:MsgWrap:DataPath:Scene: (self, _cmd, msg, wrap, dataPath, scene) — scene 2 is what the plugin itself passes
    args = [S.newobj('CMessageMgr'), S.selref(sel), S.newobj('CMessageWrap'), S.newobj('CMessageWrap')]
    args += [S.newobj('NSData'), 2] if extra else []
r = S.call(off, args=args)
tag = '%s type=%d inner=%d only=%s on=%s ico=%s' % (name, mtype, inner, opt['ONLY'], opt['ON'], opt['ICO'])
print('%s -> %s | fault: %s | %.1fs | log entries: %d' % (tag, r['err'] or 'returned normally', r.get('fault'), r['secs'], len(S.log)))
if r['err']: print('inside:', r['backtrace'])
print('--- settings read, in order: ' + ' '.join(s for dd, cls, kind, s, a in S.log
                                                  if cls == 'HBConfigUtil' and not s.startswith('set') and s not in ('shared', 'sharedConfig')))
print('--- what was written / which types were looked at:')
for dd, cls, kind, s, a in S.log:
    if s.startswith('setM_') or 'ppend' in s or s in ('m_uiMessageType', 'm_uiAppMsgInnerType', 'initWithMsgType:', 'm_nsContent') \
            or (s.startswith('Add') and 'Msg' in s):
        print('   %s[%s]  %s  %s' % ('   ' * min(dd, 10), cls, s, ' '.join(x for x in a[:-1] if x not in ('0', ''))[:160]))
n = int(opt['LINES'])
print('--- last %d messages of the hook:' % min(n, len(S.log)))
for dd, cls, kind, s, a in S.log[-n:]:
    print('%s%s[%s %s]  %s' % ('   ' * min(dd, 12), kind, cls, s, ' '.join(x for x in a[:-1] if x not in ('0', ''))[:160]))
