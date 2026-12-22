"""Scan: feed every combination of (sticker type, sticker format, size of the image data, the md5, the kind of message WeChat's
own method builds, the two tail switches, the emoji-only switch) to the plugin's hook of
+[CEMoticonMgr genEmoticonMsgForEmoticonWrap:imageData:] and report in which of them the hook reaches the function that sets the
message's source (0x5c0758, reached through the two thunks 0x6cb200 / 0x6cb1f0) — i.e. actually puts a tail on the sticker.
usage: tail_sticker_scan.py   (env: PREFS_FILE=<file name in data/prefs>)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys, itertools
sys.path.insert(0, EMU)
import sim, scn, scenarios
from unicorn import UC_HOOK_CODE
from hbemu import BASE

S = sim.Sim()
scenarios.music(S)
_tlv = []
def _tlv_bootstrap(E, a):                # the send-side hooks call _tlv_bootstrap() (thread-local storage) before anything else
    if not _tlv: _tlv.append(E.obj(b'fake:tlv', 0x1000))
    return _tlv[0]
S.E.handlers['tlv_bootstrap'] = _tlv_bootstrap
T = 1700000000
W = S.script['CMessageWrap']
W.update(m_nsContent='', m_nsFromUsr=scn.SELF, m_nsToUsr=scenarios.ROOM, m_uiStatus=1, m_bIsSend=1, m_uiCreateTime=T, m_n64MesSvrID=1, m_nsMsgSource='')
W['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
scn.clock(S, T + 1)
S.policy = 'nonnull'
S.origscript.setdefault('CEmoticonMgr', {})['genEmoticonMsgForEmoticonWrap:imageData:'] = lambda S, recv, a: S.newobj('CMessageWrap')
S.script['*']['isKindOfClass:'] = lambda S, recv, a: 1          # the tail text is an NSString and the image data is NSData, as on a device
E = S.script['CEmoticonWrap']
E['m_uiGameType'] = 0; E['isSelfieEmoticon'] = 0
reached = []
S.E.uc.hook_add(UC_HOOK_CODE, lambda uc, address, size, ud: reached.append(address), begin=BASE + 0x5c0758, end=BASE + 0x5c0758)
args = [S.classref_named('CEMoticonMgr'), S.selref('genEmoticonMsgForEmoticonWrap:imageData:'), S.newobj('CEmoticonWrap'), S.newobj('NSData')]
sel = 'genEmoticonMsgForEmoticonWrap:imageData:'
n = 0; hits = []; post = {}
for etype, wxam, datalen, md5, (mtype, inner), only, ico in itertools.product(
        (1, 2, 3), (0, 1), (0, 500000), ('', '0123456789abcdef0123456789abcdef'), ((47, 0), (49, 57), (49, 0), (3, 0)), (False, True), (False, True)):
    d = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
    d.update(enableMsgTail=True, msgTail='尾巴甲', msgTailEmoticonOnly=only, enableMsgTailWithIco=ico, msgTailWithIco='wxccac4ab14315add3', isRadomMsgWeiBa=False)
    scn.use_defaults(S, d)
    E['m_uiType'] = etype; S.script['EmoticonUtil']['isWxAMData:'] = wxam; S.script['NSData']['length'] = datalen
    # the plugin reads the md5 (and lensId / linkId / attachedText) off the sticker's emoji-info object
    if md5:
        S.script['CEmoticonInfo']['md5'] = lambda S, recv, a, v=md5: S.mkstr(v)
        E['m_emojiInfo'] = lambda S, recv, a: S.newobj('CEmoticonInfo')
    else:
        E['m_emojiInfo'] = lambda S, recv, a: 0
    W.update(m_uiMessageType=mtype, m_uiAppMsgInnerType=inner)
    del reached[:]
    args[2] = S.newobj('CEmoticonWrap'); args[3] = S.newobj('NSData')
    r = S.call(0x3ec9a8, args=list(args))
    n += 1
    if r['err']: post['err'] = post.get('err', 0) + 1
    after = []; seen = False
    for dd, cls, kind, s, a in S.log:
        if s.startswith('«original»'): seen = True; continue
        if seen and 'NSUserDefaults' not in cls and s != 'hasPrefix:': after.append('%s[%s] %s' % (s, cls, ' '.join(x for x in a[:-1] if x not in ('0', ''))[:20]))
    key = tuple(after)
    post[key] = post.get(key, 0) + 1
    if reached: hits.append((etype, wxam, datalen, bool(md5), mtype, inner, only, ico, after))
print('runs: %d | runs in which the source-setting function (0x5c0758) was reached: %d | emulator faults: %d' % (n, len(hits), sum(v for k, v in post.items() if k == 'err')))
for h in hits[:12]: print('   REACHED: etype=%d wxam=%d datalen=%d md5=%s type=%d inner=%d only=%s ico=%s -> %s' % h)
print('what the hook did after WeChat\'s own method returned (distinct outcomes -> number of runs):')
for k, v in sorted(post.items(), key=lambda kv: -kv[1])[:8]:
    print('   %4d × %s' % (v, '; '.join(k)[:200] or '(nothing: returned the message as it was)'))
