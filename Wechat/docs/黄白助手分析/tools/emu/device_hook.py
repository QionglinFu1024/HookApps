"""Run the plugin's receive-message hook with an incoming group message laid out the way a real device showed it
(2026-12-08 diagnostic log, WeChat 8.0.81): fromUsr = the chatroom, toUsr = not a group, realChatUsr = not a group.
The older scenarios ('text', 'diange', 'music') lay the fields out the other way round (fromUsr = sender,
toUsr = chatroom, realChatUsr = chatroom), so they never showed the hook stopping before the search.
usage: device_hook.py [variant] [tail lines]
  variants: real (default) | old | prefix | noreal
    real    fromUsr = chatroom, toUsr = me, realChatUsr = sender, content "点歌 太早"
    old     the layout the old scenarios used (fromUsr = sender, toUsr = chatroom, realChatUsr = chatroom)
    prefix  like real, but the content starts with the sender: "wxid_sender_abc:\\n点歌 太早"
    noreal  like real, but realChatUsr is empty"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import os, sys
sys.path.insert(0, EMU)
import time, importlib
import sim, scn

name = sys.argv[1] if len(sys.argv) > 1 else 'real'
tail = int(sys.argv[2]) if len(sys.argv) > 2 else 25
scenarios = importlib.import_module('scenarios')
T = 1700000000
S = sim.Sim()
scenarios.music(S)                       # plugin settings (gate 2, both 点歌 switches on) + scripted WeChat CGI layer
W = S.script['CMessageWrap']
W.update(m_uiMessageType=1, m_nsContent='点歌 太早', m_nsFromUsr=scenarios.ROOM, m_nsToUsr=scn.SELF, m_nsRealChatUsr='wxid_sender_abc',
         m_uiStatus=3, m_bNew=1, m_bIsSend=0, m_uiCreateTime=T, m_n64MesSvrID=123456789, m_nsMsgSource='')
if name == 'old':
    W.update(m_nsFromUsr='wxid_sender_abc', m_nsToUsr=scenarios.ROOM, m_nsRealChatUsr=scenarios.ROOM, m_uiStatus=0)
elif name == 'prefix':
    W['m_nsContent'] = 'wxid_sender_abc:\n点歌 太早'
elif name == 'noreal':
    W['m_nsRealChatUsr'] = ''
elif name == 'private':                 # a 点歌 command in a one-to-one chat
    W.update(m_nsFromUsr='wxid_sender_abc', m_nsToUsr=scn.SELF, m_nsRealChatUsr='')
for key, env in (('m_nsFromUsr', 'FROM'), ('m_nsToUsr', 'TO'), ('m_nsRealChatUsr', 'REAL'), ('m_nsContent', 'CONTENT'),
                 ('m_bIsSend', 'ISSEND'), ('m_bNew', 'NEW'), ('m_uiStatus', 'STATUS')):
    if os.environ.get(env) is not None: W[key] = os.environ[env] if env in ('FROM', 'TO', 'REAL', 'CONTENT') else int(os.environ[env])
# plugin settings: PREFS_FILE=<file name in data/prefs> uses a settings file pulled from a device; GROUPS / BLOCK replace
# the 点歌 group whitelist (musicGroupFiter) and the 点歌 member blacklist.
over = {}
if os.environ.get('GROUPS') is not None: over['musicGroupFiter'] = [g for g in os.environ['GROUPS'].split(',') if g]
if os.environ.get('BLOCK') is not None: over['hbMusicBlockedMemberIDs.v1'] = [g for g in os.environ['BLOCK'].split(',') if g]
if os.environ.get('PREFS_FILE') or over:
    d = dict(scn.load_prefs(os.environ['PREFS_FILE']) if os.environ.get('PREFS_FILE') else scn.load_prefs()); d.update(over)
    scn.use_defaults(S, d)
    W.update(m_uiMessageType=1, m_nsContent=W['m_nsContent'], m_bNew=1, m_bIsSend=0)
scn.clock(S, T + 1)                      # the message is one second old
mgr = S.newobj('CMessageMgr'); msg = S.newobj('CMessageWrap'); wrap = S.newobj('CMessageWrap')
r = S.call(0x3d8fc4, args=(mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap))
M = scenarios.MUSIC
compared = [args[1] for d, cls, kind, s, args in S.log if s == 'containsObject:']       # what the group list is compared with
reached = [s for d, cls, kind, s, args in S.log if s in ('rangeOfString:',) and args and args[0] == '"@chatroom"']
print('variant %-7s from=%-15s to=%-15s real=%-15s content=%-12s -> %s | fault: %s | log entries: %d | search requests: %d | compared with group list: %s | "@chatroom" checks: %d'
      % (name, W['m_nsFromUsr'], W['m_nsToUsr'], W['m_nsRealChatUsr'] or "''", W['m_nsContent'].replace('\n', '\\n'), r['err'] or 'returned normally', r.get('fault'),
         len(S.log), len(M['requests']), compared, len(reached)))
if r['err']: print('inside:', r['backtrace'])
print('--- last %d messages of the hook:' % min(tail, len(S.log)))
for d, cls, kind, s, args in S.log[-tail:]:
    recv = args[-1] if args else ''
    a = [x for x in args[:-1] if x not in ('0', '')]
    print('%s%s[%s %s]  %s' % ('   ' * min(d, 12), kind, cls, s, '  '.join(a)[:200]))
