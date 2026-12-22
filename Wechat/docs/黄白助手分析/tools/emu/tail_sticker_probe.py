"""Run the plugin's hook of +[CEMoticonMgr genEmoticonMsgForEmoticonWrap:imageData:] (the WeChat method that builds the message for a
sticker taken from the emoji panel) and show what it does to the sticker message it builds, with the 「消息小尾巴」settings.
This hook is where the function that sets the message's source (「来自 …」) is called from — see tail_hook_probe.py for the others.
usage: tail_sticker_probe.py [m_uiMessageType=49] [m_uiAppMsgInnerType=57] [KEY=VALUE ...]
  KEY=VALUE: ONLY=0|1 (msgTailEmoticonOnly)  ON=0|1 (enableMsgTail)  TAIL=<text> (msgTail)  ICO=0|1 (enableMsgTailWithIco)
            ICOID=<appid> (msgTailWithIco)  DATALEN=<n> (size of the sticker's image data)  RANDOM=0|1 (isRadomMsgWeiBa)
env: PREFS_FILE=<file name in data/prefs>
In the emulator the checks [x isKindOfClass:] of the tail text and of the image data answer yes, as they do on a device."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

opt = dict(mtype='49', inner='57', ONLY='0', ON='1', TAIL='尾巴甲', ICO='0', ICOID='', DATALEN='200000', RANDOM='0', ETYPE='', SELFIE='0', GTYPE='0', WXAM='', DATA='1', EINFO='blank', EMD5='', MD5='-', RESP='1')
for a in sys.argv[1:]:
    k, _, v = a.partition('=')
    k = 'mtype' if k == 'TYPE' else 'inner' if k == 'INNER' else k
    if k in opt: opt[k] = v
S = sim.Sim()
scenarios.music(S)
_tlv = []
def _tlv_bootstrap(E, a):                # the send-side hooks call _tlv_bootstrap() (thread-local storage) before anything else
    if not _tlv: _tlv.append(E.obj(b'fake:tlv', 0x1000))
    return _tlv[0]
S.E.handlers['tlv_bootstrap'] = _tlv_bootstrap
d = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
d.update(enableMsgTail=bool(int(opt['ON'])), msgTail=opt['TAIL'], msgTailEmoticonOnly=bool(int(opt['ONLY'])),
         enableMsgTailWithIco=bool(int(opt['ICO'])), msgTailWithIco=opt['ICOID'], isRadomMsgWeiBa=bool(int(opt['RANDOM'])))
scn.use_defaults(S, d)
T = 1700000000
W = S.script['CMessageWrap']
W.update(m_uiMessageType=int(opt['mtype']), m_uiAppMsgInnerType=int(opt['inner']), m_nsContent='', m_nsFromUsr=scn.SELF, m_nsToUsr=scenarios.ROOM, m_uiStatus=1,
         m_bIsSend=1, m_uiCreateTime=T, m_n64MesSvrID=1, m_nsMsgSource='')
W['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
scn.clock(S, T + 1)
S.policy = 'nonnull'
# the sticker message WeChat's own method builds: a blank message of the type given on the command line
S.origscript.setdefault('CEMoticonMgr', {})['genEmoticonMsgForEmoticonWrap:imageData:'] = lambda S, recv, a: S.newobj('CMessageWrap')
S.script['NSData']['length'] = int(opt['DATALEN'])
E = S.script['CEmoticonWrap']                   # what kind of sticker the emoji panel is sending (CEmoticonWrap's own fields)
E['m_uiGameType'] = int(opt['GTYPE']); E['isSelfieEmoticon'] = int(opt['SELFIE'])
if opt['ETYPE'] != '': E['m_uiType'] = int(opt['ETYPE'])
if opt['EINFO'] == 'nil': E['m_emojiInfo'] = lambda S, recv, a: 0            # the sticker has no emoji info (not one of WeChat's own)
if opt['EINFO'] == 'md5':
    S.script['CEmoticonInfo']['md5'] = lambda S, recv, a, v=opt['EMD5']: S.mkstr(v) if v else 0     # the sticker's md5, as WeChat keeps it
    E['m_emojiInfo'] = lambda S, recv, a: S.newobj('CEmoticonInfo')
if opt['MD5'] != '-': E['md5'] = lambda S, recv, a, v=opt['MD5']: S.mkstr(v) if v else 0
if opt['RESP'] == '0': S.script['CEmoticonWrap']['respondsToSelector:'] = lambda S, recv, a: 0
if opt['WXAM'] != '': S.script['EmoticonUtil']['isWxAMData:'] = int(opt['WXAM'])     # is the sticker WeChat's own animated format
checks = []
dataobj = S.newobj('NSData')
def iskind(S, recv, a):
    # DATA=0: WeChat hands the sticker's image data in as nil (nothing to answer for), so the check of it fails
    yes = 0 if (opt['DATA'] == '0' and recv == dataobj.addr) else 1
    checks.append('%s isKindOfClass %s' % (S.E.name(recv)[:22], S.E.name(a[2])[:16]))
    return yes
S.script['*']['isKindOfClass:'] = iskind
args = [S.classref_named('CEMoticonMgr'), S.selref('genEmoticonMsgForEmoticonWrap:imageData:'), S.newobj('CEmoticonWrap'), dataobj]
r = S.call(0x3ec9a8, args=args)
print('sticker type=%s inner=%s only=%s on=%s ico=%s random=%s datalen=%s -> %s | fault: %s | entries: %d'
      % (opt['mtype'], opt['inner'], opt['ONLY'], opt['ON'], opt['ICO'], opt['RANDOM'], opt['DATALEN'], r['err'] or 'returned normally', r.get('fault'), len(S.log)))
print('hook returned: %s' % S.E.name(r.get('x0', 0))[:80])
if r['err']: print('inside:', r['backtrace'])
print('--- settings read, in order: ' + ' '.join(s for dd, cls, kind, s, a in S.log
                                                  if cls == 'HBConfigUtil' and not s.startswith('set') and s not in ('shared', 'sharedConfig')))
print('--- class checks (all answered yes): ' + ' | '.join(checks))
print('--- the hook, without the settings lookups%s:' % (' (from the point where WeChat\'s own method has built the message)' if os.environ.get('AFTER') else ''))
after = False
for dd, cls, kind, s, a in S.log:
    if 'NSUserDefaults' in cls or s == 'hasPrefix:' or (cls == 'HBConfigUtil' and kind == 'C'): continue
    if os.environ.get('AFTER'):                  # only what happens once WeChat's own method has built the message
        if s.startswith('«original»'): after = True
        if not after: continue
    print('   %s%s[%s %s]  %s' % ('   ' * min(dd, 10), kind, cls, s, ' '.join(x for x in a[:-1] if x not in ('0', ''))[:150]))
