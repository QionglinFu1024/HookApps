"""Scenario helpers: load the plugin settings pulled from a test device as NSUserDefaults content."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import plistlib
def load_prefs(name='com.tencent.qy.xin.UDPNB3LZ37'):
    return plistlib.load(open(PREFS + '//%s.plist' % name, 'rb'))
def use_defaults(S, d):
    """NSUserDefaults answers from a plain dictionary"""
    defaults = S.newobj('NSUserDefaults', map=dict(d))
    S.script['NSUserDefaults']['standardUserDefaults'] = lambda S, recv, a: defaults
    return defaults
SELF = 'wxid_self_000'
def wechat_env(S, self_wxid=SELF, contacts=None):
    """the WeChat objects the plugin asks for: service center, contact/group managers, the logged-in account"""
    services = {}
    def get_service(S, recv, a):
        cls = S.classify(a[2])[0]
        if cls not in services: services[cls] = S.newobj(cls)
        return services[cls]
    S.script['MMServiceCenter']['defaultCenter'] = S.newobj('MMServiceCenter')
    S.script['MMServiceCenter']['getService:'] = get_service
    S.script['MMServiceCenter']['getDefaultCenter'] = S.newobj('MMServiceCenter')
    me = S.newobj('CContact', m_nsUsrName=self_wxid, m_nsNickName='我', m_uiType=0)
    S.script['CContactMgr']['getSelfContact'] = me
    S.script['CGroupMgr']['getSelfContact'] = me
    S.script['*']['isSelf'] = lambda S, recv, a: 1 if S.objs.get(recv) is not None and S.objs[recv].fields.get('m_nsUsrName') == self_wxid else 0
    def contact(S, recv, a):
        name = S.sval(a[2]); c = S.newobj('CContact', m_nsUsrName=name, m_nsNickName=name)
        if (name or '').endswith('@chatroom'): c.fields['m_uiType'] = 0; c.fields['m_nsChatRoomMem'] = ''
        return c
    S.script['CContactMgr']['getContactByName:'] = contact
    S.script['CContactMgr']['getContact:'] = contact
    S.script['*']['getContact'] = contact
    return me
def clock(S, now):
    """[NSDate date] / timeIntervalSince1970 answer with a fixed clock"""
    import time
    d = S.newobj('NSDate', num=now)
    S.script['NSDate']['date'] = lambda S, recv, a: d
    S.script['NSDate']['timeIntervalSince1970'] = lambda S, recv, a: S.objs[recv].fields['num']
    S.script['NSDate']['timeIntervalSinceNow'] = lambda S, recv, a: 0
