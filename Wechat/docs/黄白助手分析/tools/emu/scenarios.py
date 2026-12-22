"""Scenarios: each one scripts the WeChat side (settings, the incoming message, contacts) before the message hook runs."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, scn
def nil(S):
    S.policy = 'nil'
def defaults(S):
    S.policy = 'nil'
    scn.use_defaults(S, scn.load_prefs())
ROOM = '12345@chatroom'
def text(S):
    """a text message in a group: 点歌 黄昏"""
    S.policy = 'nil'
    scn.use_defaults(S, scn.load_prefs())
    W = S.script['CMessageWrap']
    W['m_uiMessageType'] = 1; W['m_nsContent'] = '点歌 黄昏'; W['m_nsFromUsr'] = 'wxid_sender_abc'
    W['m_nsToUsr'] = ROOM; W['m_nsRealChatUsr'] = ROOM; W['m_uiStatus'] = 0; W['m_nsMsgSource'] = ''
    W['m_uiCreateTime'] = 1700000000; W['m_n64MesSvrID'] = 123456789; W['m_bNew'] = 1; W['m_bIsSend'] = 0

def ga(S):
    """text scenario; then call +[HBConfigUtil groupAutomationSettings:] with "kick" (for regs.py)"""
    S.policy = 'nil'
def defaults_msg(S):
    """plugin settings from the test device + a group text message 点歌 黄昏"""
    S.policy = 'nil'
    scn.use_defaults(S, scn.load_prefs())
    W = S.script['CMessageWrap']
    W['m_uiMessageType'] = 1; W['m_nsContent'] = '点歌 黄昏'; W['m_nsFromUsr'] = 'wxid_sender_abc'
    W['m_nsToUsr'] = ROOM; W['m_nsRealChatUsr'] = ROOM; W['m_uiStatus'] = 0; W['m_nsMsgSource'] = ''
    W['m_uiCreateTime'] = 1700000000; W['m_n64MesSvrID'] = 123456789; W['m_bNew'] = 1; W['m_bIsSend'] = 0
def env_msg(S):
    """settings from the test device + a WeChat environment + a group text message 点歌 黄昏; unknown messages answer nil"""
    S.policy = 'nil'
    scn.use_defaults(S, scn.load_prefs())
    scn.wechat_env(S)
    msg(S)
# NOTE (2026-12-08): the group-message scenarios below (text, defaults_msg, env_msg, msg, diange, music) lay the fields out
# like a message the account itself posted into the group: fromUsr = sender, toUsr = chatroom. A group message that
# ARRIVES on a device has fromUsr = chatroom, toUsr = me, realChatUsr = sender. The plugin checks m_nsFromUsr against the
# 点歌 group whitelist and for "is it a group", so those checks never bite in these scenarios. Use device_hook.py for the
# real layout (see 功能/点歌.md).
def msg(S):
    W = S.script['CMessageWrap']
    W['m_uiMessageType'] = 1; W['m_nsContent'] = '点歌 黄昏'; W['m_nsFromUsr'] = 'wxid_sender_abc'
    W['m_nsToUsr'] = ROOM; W['m_nsRealChatUsr'] = ROOM; W['m_uiStatus'] = 0; W['m_nsMsgSource'] = ''
    W['m_uiCreateTime'] = 1700000000; W['m_n64MesSvrID'] = 123456789; W['m_bNew'] = 1; W['m_bIsSend'] = 0
    S.now = 1700000060
def env_msg_nonnull(S):
    """same, but unknown messages return blank objects instead of nil"""
    env_msg(S); S.policy = 'nonnull'
import time
def clock_now(S):
    """the current time as the emulation's clock"""
    scn.clock(S, int(time.time()) - 5)
def diange(S):
    """everything on: settings from the test device + 点歌 switch + WeChat environment + group text 点歌 黄昏"""
    S.policy = 'nil'
    d = dict(scn.load_prefs()); d['openMusicXmlSend'] = True
    scn.use_defaults(S, d)
    scn.wechat_env(S)
    msg(S)
    scn.clock(S, 1700000045)            # message is 45 s old
    S.script['HBHelperUtil']['shared'] = S.newobj('HBHelperUtil')

MUSIC = dict(response=None, resp_class='FlutterCgiResponse', log=[], requests=[])      # knobs and what the run observed
def call_block(S, blk, extra, what):
    """run a block right now on the simulator's own call stack (the caller's frame is still alive)"""
    from hbemu import REDIRECT, BASE, reg, UC_ARM64_REG_X0, UC_ARM64_REG_LR, UC_ARM64_REG_PC
    uc = S.E.uc; inv = S.u64(blk + 16)
    saved = [uc.reg_read(reg(i)) for i in range(19)] + [uc.reg_read(UC_ARM64_REG_LR)]
    S.frames.append((saved, what, inv - BASE))
    for i, v in enumerate([blk] + list(extra)): uc.reg_write(reg(i), v)
    uc.reg_write(UC_ARM64_REG_LR, S.RET1); uc.reg_write(UC_ARM64_REG_PC, inv)
    return REDIRECT
def music(S):
    """diange settings + scripts for WeChat's CGI layer so that hb_searchOfficialMusic:completion: runs end to end.
    knobs: MUSIC['response'] = list of field dicts for the song objects (field = selector the plugin sends), or {'error': n}"""
    from hbemu import BASE
    diange(S); S.policy = 'nil'
    M = MUSIC; M['response'] = None; M['resp_class'] = 'FlutterCgiResponse'; M['log'] = []; M['requests'] = []
    for k in ('errorType', 'errorCode'): S.script['FlutterCgiResponse'][k] = (lambda k: (lambda S, recv, a: S.objs[recv].fields.get(k, 0)))(k)
    S.script['FlutterCgiResponse']['data'] = lambda S, recv, a: S.objs[recv].fields.get('data', 0)
    def makedata(S, payload):                      # FlutterStandardTypedData wrapping an NSData with real bytes
        buf = S.E.obj(b'', size=len(payload) + 16); S.E.uc.mem_write(buf, payload)
        nd = S.newobj('NSMutableData', num=len(payload), buf=buf); td = S.newobj('FlutterStandardTypedData', nsdata=nd, bytes=payload)
        M['log'].append('reply data: %d bytes %s' % (len(payload), payload[:48].hex(' '))); return td
    S.script['FlutterStandardTypedData']['data'] = lambda S, recv, a: S.objs[recv].fields.get('nsdata', 0)
    S.script['NSMutableData']['bytes'] = lambda S, recv, a: S.objs[recv].fields.get('buf', 0)
    S.script['NSUUID']['UUID'] = lambda S, recv, a: S.newobj('NSUUID')
    S.script['NSUUID']['UUIDString'] = lambda S, recv, a: S.mkstr('12345678-1234-1234-1234-123456789ABC')
    def setter(name):
        def h(S, recv, a):
            v = S.sval(a[2]); S.objs[recv].fields[name] = v; M['log'].append('MusicLiveSearchReq.%s = %r' % (name, v)); return recv
        return h
    for n in ('offset', 'queryContent', 'requestId'): S.script['MusicLiveSearchReq']['set' + n[0].upper() + n[1:] + ':'] = setter(n)
    def serialized(S, recv, a):
        f = S.objs[recv].fields; payload = ('%s|%s' % (f.get('offset', 0), f.get('queryContent', ''))).encode()
        M['requests'].append(dict(request=dict(f), payload=payload)); return S.newobj('NSMutableData', num=len(payload))
    S.script['MusicLiveSearchReq']['serializedData'] = serialized
    S.script['NSMutableData']['length'] = lambda S, recv, a: S.objs[recv].fields['num']
    def typed(S, recv, a):
        M['log'].append('typedDataWithBytes: (NSData length %s)' % S.argname(a[2])); return S.newobj('FlutterStandardTypedData')
    S.script['FlutterStandardTypedData']['typedDataWithBytes:'] = typed
    def make(S, recv, a):
        fid = a[2] & 0xFFFFFFFF; fid = fid - (1 << 32) if fid >= 1 << 31 else fid
        r = dict(funcId=fid, uri=S.sval(a[3]), longPolling=a[4], longPollingTimeout=S.sval(a[5])); M['requests'].append(r)
        M['log'].append('makeWithFuncId:uri:data:longPolling:longPollingTimeout: %r' % r); return S.newobj('FlutterCgiRequest', **r)
    S.script['FlutterCgiRequest']['makeWithFuncId:uri:data:longPolling:longPollingTimeout:'] = make
    def sendreq(S, recv, a):
        M['log'].append('sendRequest: %r  completion block %s' % (S.objs[a[2]].fields if a[2] in S.objs else a[2], S.argname(a[3])))
        M['completion'] = a[3]; M['completion_invoke'] = S.u64(a[3] + 16) - BASE if a[3] else 0; M['completion_flags'] = S.u32(a[3] + 8) if a[3] else 0
        if not a[3]: return 0
        resp = S.newobj(M['resp_class']); S.objs[resp].fields.update(M['response'] or {}); S.objs[resp].fields['data'] = makedata(S, bytes.fromhex(os.environ.get('MUSIC_DATA_HEX', '08001200')))
        r = call_block(S, a[3], [resp], 'CGI completion block'); M['log'].append('completion invoked: invoke 0x%x flags 0x%x' % (M['completion_invoke'], M['completion_flags'])); return r
    S.script['FlutterCgiPlugin']['sendRequest:completion:'] = sendreq
