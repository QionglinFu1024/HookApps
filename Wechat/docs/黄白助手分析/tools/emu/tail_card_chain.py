"""Chain check for 「点歌的小尾巴和消息的小尾巴是不是分开的」: build a 点歌 card with +[HBHelperUtil hb_sendOfficialMusic:toUser:fromUser:]
(AppID from musicNewEditWeiBaID), then let that same card run through the plugin's own hook on
-[CMessageMgr AddAppMsg:MsgWrap:Data:Scene:] (0x3e6230, the hook where the 「消息小尾巴」 settings are applied — every app message
the 点歌 card included is sent through this method). Prints the AppID written while the card is built and the one it carries
when the hook hands it to WeChat's own method.
usage: tail_card_chain.py [KEY=VALUE ...]
  MUSIC=<appid> (musicNewEditWeiBaID)  ON=0|1 (enableMsgTail)  ONLY=0|1 (msgTailEmoticonOnly)  ICO=0|1 (enableMsgTailWithIco)
  ICOID=<appid> (msgTailWithIco, '' for none)  TAIL=<text> (msgTail)
env: PREFS_FILE=<file name in data/prefs>   KIND=1 (isKindOfClass: answers yes, as on a device)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

opt = dict(MUSIC='wx281a70a3d390bdf2', ON='1', ONLY='0', ICO='1', ICOID='wx115bcff956fd0905', TAIL='助手OvO')
for a in sys.argv[1:]:
    k, _, v = a.partition('=')
    if k in opt: opt[k] = v


def run(label):
    S = sim.Sim(); scenarios.music(S); S.policy = 'nonnull'          # unknown messages get blank objects: the builder runs to the end
    prefs = dict(scn.load_prefs(os.environ['PREFS_FILE'])) if os.environ.get('PREFS_FILE') else {}
    prefs.update(openMusicXmlSend=True, openradomAppIDMsg=False, musicNewEditWeiBaID=opt['MUSIC'], enableMsgTail=bool(int(opt['ON'])),
                 msgTail=opt['TAIL'], msgTailEmoticonOnly=bool(int(opt['ONLY'])), enableMsgTailWithIco=bool(int(opt['ICO'])),
                 msgTailWithIco=opt['ICOID'], isRadomMsgWeiBa=False, msgChatEnable=False)
    scn.use_defaults(S, prefs)
    tlv = []
    S.E.handlers['tlv_bootstrap'] = lambda E, a: tlv[0] if tlv else (tlv.append(E.obj(b'fake:tlv', 0x1000)) or tlv[0])   # the send hook needs it
    S.script['SettingUtil']['getLocalUsrName:'] = lambda S, recv, a: S.mkstr('wxid_self_000')
    # The app-message part of a wrap: one per wrap, kept on the wrap so that the card builder and the send hook see the same
    # object. Setters are no-ops in the emulator unless scripted, so the ones that matter are scripted to store the value.
    def extend_of(S, recv, a):
        o = S.objs[recv]
        if not o.fields.get('ext'): o.fields['ext'] = S.newobj('CExtendInfoOfAPP')
        return o.fields['ext']
    S.script['CMessageWrap']['m_extendInfoWithMsgType'] = extend_of
    S.script['CExtendInfoOfAPP']['setM_nsAppID:'] = lambda S, recv, a: S.objs[recv].fields.update(m_nsAppID=S.sval(a[2]) if a[2] else '')
    S.script['CExtendInfoOfAPP']['m_nsAppID'] = lambda S, recv, a: S.objs[recv].fields.get('m_nsAppID', 0)
    for name in ('setM_uiMessageType:', 'setM_uiAppMsgInnerType:'):
        S.script['CMessageWrap'][name] = (lambda name: (lambda S, recv, a: S.objs[recv].fields.update({'m' + name[4:-1]: a[2]})))(name)
    S.script['CMessageMgr']['GetUserService'] = lambda S, recv, a: S.newobj('CMessageMgr')
    sent = []                                   # (selector, wrap handle, scene) of what the card builder hands to WeChat's send method
    for sel in ('AddAppMsg:MsgWrap:Data:Scene:', 'AddAppMsg:MsgWrap:DataPath:Scene:'):
        S.script['CMessageMgr'][sel] = (lambda S, recv, a: (sent.append((sel, a[3], a[5])), 0)[1])
    def appid_writes(log):
        return [a[0] for d, cls, kind, s, a in log if s == 'setM_nsAppID:']
    if os.environ.get('KIND') == '1': S.script['*']['isKindOfClass:'] = lambda S, recv, a: 1
    song = S.newobj('NSDictionary', map={'songName': '黄昏', 'singerName': '周传雄', 'musicDataUrl': 'https://example/song.mp3', 'cover': 'https://example/cover.jpg',
                                          'lyric': 'l', 'detail': 'd', 'musicInfo': 'm', 'jumpUrl': 'https://example/song', 'url': 'https://example/song'})
    r = S.call(0x252f88, args=(S.classref_named('HBHelperUtil'), S.selref('hb_sendOfficialMusic:toUser:fromUser:'), song,
                               S.mkstr('12345@chatroom'), S.mkstr('wxid_sender_abc')))
    if r['err'] or not sent:
        print('%s -> card builder: %s, handed to WeChat %d time(s), fault %s' % (label, r['err'] or 'returned', len(sent), r.get('fault')))
        if r['err']: print('   inside:', r['backtrace'])
        return
    log1 = S.log[:]
    sel, wrap, scene = sent[0]
    w = S.objs[wrap]
    # The builder leaves the type to WeChat's own send method; a music card is an app message (49), inner type 76 is what the
    # builder wrote into the card's app part. Tell the hook so when it asks.
    S.script['CMessageWrap']['m_uiMessageType'] = lambda S, recv, a: 49 if S.objs.get(recv) is w else 0
    S.script['CExtendInfoOfAPP']['m_uiAppMsgInnerType'] = lambda S, recv, a: 76
    ext = w.fields.get('ext')
    built = S.objs[ext].fields.get('m_nsAppID') if ext else None
    S.policy = 'nil'                            # the hook was probed on its own with this setting (tail_hook_probe.py)
    r2 = S.call(0x3e6230, args=[S.newobj('CMessageMgr'), S.selref(sel), S.newobj('CMessageWrap'), wrap, S.newobj('NSData'), scene])
    print('%s' % label)
    print('   card built with AppID:        %r   (handed to WeChat as %s)' % (built, sel))
    print('   AppID written by the hook:    %s   (hook %s%s)' % (', '.join(repr(x) for x in appid_writes(S.log)) or 'none', r2['err'] or 'returned normally',
          ', fault %s' % r2.get('fault') if r2.get('fault') else ''))
    print('   AppID on the card afterwards: %r' % (S.objs[ext].fields.get('m_nsAppID') if ext else None,))
    if os.environ.get('DBG'):
        print('   --- send-method calls made while building: %s' % [(s, S.argname(d)) for s, _, d in sent])
        print('   --- what the builder set on the card:')
        for d, cls, kind, s, a in log1:
            if s.startswith('setM_'): print('      ', cls, s, ' '.join(x for x in a[:-1] if x not in ('0', ''))[:100])
        print('   --- hook log:')
        S.dump(0, 6, maxlines=70)


if len(sys.argv) > 1:
    run('given on the command line')
else:
    base = dict(opt)
    for label, change in [('phone now: 消息小尾巴 on, 仅表情生效 off, 应用尾巴 on', {}),
                          ('消息小尾巴 off', dict(ON='0')),
                          ('仅表情生效 on', dict(ONLY='1')),
                          ('应用尾巴 switch off, its AppID still filled in', dict(ICO='0')),
                          ('应用尾巴 switch off and its AppID empty', dict(ICO='0', ICOID=''))]:
        opt = dict(base); opt.update(change)
        run(label)
