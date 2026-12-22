"""Ground truth for the static decryptor: bytes of the plugin's data area that real (emulated) runs change.
Runs the message hook under several scenarios and a few plugin methods directly; saves {addr: byte} to data/dec/truth.pkl"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, pickle, time
sys.path.insert(0, EMU); from hbemu import *
import sim, scenarios, scn
LO, HI = 0x1798000, 0x1ba0000
truth = {}; runs = []
def snapshot(S, tag):
    E = S.E; now = bytes(E.uc.mem_read(BASE + LO, HI - LO))
    for a in range(LO, HI):
        if now[a - LO] != START[a - LO]: truth[a] = now[a - LO]
    runs.append((tag, len(truth)))
S = sim.Sim(); E = S.E
START = bytes(E.uc.mem_read(BASE + LO, HI - LO))
for sc in ('diange', 'env_msg_nonnull', 'defaults', 'clock_now'):
    S = sim.Sim(); E = S.E; scenarios.__dict__[sc](S)
    mgr = S.newobj('CMessageMgr')
    r = S.call(0x3d8fc4, args=(mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), S.newobj('CMessageWrap'), S.newobj('CMessageWrap')))
    print('hook %-16s %s %.1fs  msgs %d' % (sc, r['err'] or 'ok', r['secs'], len(S.log)))
    snapshot(S, 'hook ' + sc)
def direct(imp, sel, args, tag):
    S = sim.Sim(); scenarios.diange(S); S.policy = 'nonnull'
    r = S.call(imp, args=args)
    print('%-28s %s %.1fs  msgs %d' % (tag, r['err'] or 'ok', r['secs'], len(S.log)))
    snapshot(S, tag)
    return S
H = lambda: S.classref_named('HBHelperUtil') if False else None
S = sim.Sim(); scenarios.diange(S); S.policy = 'nonnull'
hb = S.classref_named('HBHelperUtil'); st = lambda t: S.mkstr(t)
for sel, off, argv, tag in (('GetXmlMusic:totext:toUser:fromUser:', 0x250498, ['search text', 'totext', 'to@chatroom', 'from'], 'GetXmlMusic'),
                            ('GetMsgToMusicXML:totext:toUser:', 0x257c1c, ['msg', 'totext', 'to@chatroom'], 'GetMsgToMusicXML'),
                            ('SendMusicXMl:', 0x27127c, ['<xml/>'], 'SendMusicXMl'),
                            ('hb_searchOfficialMusic:completion:', 0x2508b4, ['query', 0], 'hb_searchOfficialMusic'),
                            ('hb_sendOfficialMusic:toUser:fromUser:', 0x252f88, ['x', 'to@chatroom', 'from'], 'hb_sendOfficialMusic'),
                            ('hb_getXmlMusicFromCustomNetwork:totext:toUser:fromUser:', 0x254e88, ['q', 't', 'to', 'from'], 'hb_getXmlMusicFromCustomNetwork')):
    for pol in ('nil', 'nonnull'):
        S = sim.Sim(); scenarios.diange(S); S.policy = pol
        args = [S.classref_named('HBHelperUtil'), S.selref(sel)] + [st(a) for a in argv]
        r = S.call(off, args=args)
        print('%-34s %-8s %s %.1fs  msgs %d' % (tag, pol, (r['err'] or 'ok')[:60], r['secs'], len(S.log)))
        snapshot(S, '%s %s' % (tag, pol))
pickle.dump(truth, open(DEC + '/truth.pkl', 'wb'))
print('truth bytes:', len(truth), 'range %x-%x' % (min(truth), max(truth)))
