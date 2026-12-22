"""What +[HBHelperUtil hb_sendOfficialMusic:toUser:fromUser:] does with the 点歌 "tail" setting (musicNewEditWeiBaID):
which settings the card builder reads, and which AppID ends up in the card it hands to WeChat.
usage: tail_probe.py [tail appid] [random tail: 0|1] [musicAppid]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys
sys.path.insert(0, EMU)
import sim, scn, scenarios

tail = sys.argv[1] if len(sys.argv) > 1 else 'wx3858261cdede9ca0'
random_tail = bool(int(sys.argv[2])) if len(sys.argv) > 2 else False
appid = sys.argv[3] if len(sys.argv) > 3 else None
S = sim.Sim(); scenarios.diange(S); S.policy = 'nonnull'          # unknown messages get blank objects: the builder runs to the end
prefs = dict(scn.load_prefs()); prefs['openMusicXmlSend'] = True; prefs['openradomAppIDMsg'] = random_tail
if tail != '-': prefs['musicNewEditWeiBaID'] = tail
if appid: prefs['musicAppid'] = appid
scn.use_defaults(S, prefs)
sent = []
for sel in ('AddAppMsg:MsgWrap:Data:Scene:', 'AddAppMsg:MsgWrap:DataPath:Scene:'):
    S.script['CMessageMgr'][sel] = (lambda S, recv, a: (sent.append((sel, S.objs.get(a[3]))), 0)[1])
S.script['CMessageMgr']['GetUserService'] = lambda S, recv, a: S.newobj('CMessageMgr')
# the WeChat objects the builder needs before it gets to the AppID: my own user name, and the app-message part of the wrap
S.script['SettingUtil']['getLocalUsrName:'] = lambda S, recv, a: S.mkstr('wxid_self_000')
S.script['CMessageWrap']['m_extendInfoWithMsgType'] = lambda S, recv, a: S.newobj('CExtendInfoOfAPP')
S.script['CExtendInfoOfAPP']['m_nsAppID'] = lambda S, recv, a: S.objs[recv].fields.get('m_nsAppID', 0)
song = S.newobj('NSDictionary', map={'songName': '黄昏', 'singerName': '周传雄', 'musicDataUrl': 'https://example/song.mp3', 'cover': 'https://example/cover.jpg',
                                      'lyric': 'l', 'detail': 'd', 'musicInfo': 'm', 'jumpUrl': 'https://example/song', 'url': 'https://example/song'})
r = S.call(0x252f88, args=(S.classref_named('HBHelperUtil'), S.selref('hb_sendOfficialMusic:toUser:fromUser:'), song,
                           S.mkstr('12345@chatroom'), S.mkstr('wxid_sender_abc')))
print('tail=%r random=%r musicAppid=%r -> %s | fault: %s | log entries: %d | handed to WeChat: %d time(s)'
      % (tail, random_tail, appid, r['err'] or 'returned normally', r.get('fault'), len(S.log), len(sent)))
if r['err']: print('inside:', r['backtrace'])
print('--- settings read by the builder, in order:')
for d, cls, kind, s, args in S.log:
    if cls == 'HBConfigUtil' and not s.startswith('set') and s not in ('shared', 'sharedConfig'):
        print('   %s%s' % (s, ('  ' + ' '.join(x for x in args[:-1] if x not in ('0', ''))) if [x for x in args[:-1] if x not in ('0', '')] else ''))
print('--- AppID-related messages:')
for d, cls, kind, s, args in S.log:
    if any(t in s.lower() for t in ('appid', 'weiba', 'appinfo', 'appname', 'sourcedisp', 'sourceuser')):
        print('   %s%s[%s]  %s' % ('   ' * min(d, 8), kind, cls, s), ' '.join(x for x in args[:-1] if x not in ('0', ''))[:150])
for sel, w in sent:
    if w is None: print('   %s: wrap object unknown' % sel); continue
    f = S.objs[w].fields
    keep = {k: v for k, v in f.items() if isinstance(v, (str, int)) and (k.startswith('m_ns') or k in ('m_uiMessageType', 'm_uiStatus'))}
    print('--- wrap handed to %s:' % sel)
    for k in sorted(keep):
        v = keep[k]
        print('   %-22s %r' % (k, v if not isinstance(v, str) or len(v) < 160 else v[:160] + '…'))
    print('   keys set on the wrap: %s' % ', '.join(sorted(f)[:40]))
if not sent:
    print('--- the builder returned early; its messages:')
    for d, cls, kind, s, args in S.log:
        print('   %s%s[%s]  %s' % ('   ' * min(d, 8), kind, cls, s), ' '.join(x for x in args[:-1] if x not in ('0', ''))[:150], '| recv', args[-1] if args else '')
