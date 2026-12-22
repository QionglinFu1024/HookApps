"""Re-run the plugin's whole start-up (constructors, deferred blocks, +initialize) with a scripted NSUserDefaults and log
every setting the plugin writes at load time, with the stage it happens in. Answers "what writes a given key at start-up".
usage: startup_writes.py [prefs plist name in data/prefs (default: empty settings)]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, struct, plistlib, collections
sys.path.insert(0, EMU); import rt
from hbemu import *

WATCH = ('hbcKUbvbJKCbhjtgGfvkBcbjhkVClzjBCV', 'isVIPMode', 'GetTwoWenAnFromServer', 'UserInfoFromWeChatMD5', 'NetWorkGoodINHB')

def nsstr(E, p):
    """text of an NSString argument: constant record in the image, C string, or tagged stand-in"""
    if not p: return None
    if BASE <= p < BASE + E.total:
        try:
            fl, data, ln = struct.unpack('<QQQ', E.uc.mem_read(p + 8, 24))
            if fl in (0x7c8, 0x7d0) and BASE <= data < BASE + E.total and ln < 100000:
                return bytes(E.uc.mem_read(data, ln * (2 if fl == 0x7d0 else 1))).decode('utf-16-le' if fl == 0x7d0 else 'utf-8', 'replace')
        except Exception: pass
        t = E.cstr(p, 200)
        return t.decode('utf-8', 'replace') if t else None
    if FAKE <= p < FAKE + FAKESZ:
        t = E.cstr(p + 16, 200)
        return t.decode('utf-8', 'replace') if t else 'obj'
    return 'int %d' % p

if __name__ == '__main__':
    import pickle
    name = sys.argv[1] if len(sys.argv) > 1 else ''
    d = {}
    if name:
        d = plistlib.load(open(os.path.join(PREFS, name + '.plist'), 'rb'))
        if os.path.exists(os.path.join(DEC, 'startup.pkl')): os.rename(os.path.join(DEC, 'startup.pkl'), os.path.join(DEC, 'startup.pkl.keep'))
    try:
        E, T = rt.build()
        store = dict(d); writes = []; reads = collections.Counter(); holder = [E.obj(b'fake:NSUserDefaults')]
        h = E.handlers['objc_msgSend']; stage = T['stage']
        GET = ('objectForKey:', 'boolForKey:', 'integerForKey:', 'arrayForKey:', 'stringForKey:', 'floatForKey:', 'doubleForKey:', 'dictionaryForKey:', 'dataForKey:')
        def wrapped(e, a):
            s = (e.cstr(a[1], 200) or b'').decode('utf-8', 'replace')
            if s == 'standardUserDefaults': return holder[0]
            if a[0] == holder[0]:
                if s in GET:
                    k = nsstr(e, a[2]); reads[k] += 1; v = store.get(k, None if s != 'boolForKey:' and s != 'integerForKey:' else 0)
                    return e.obj(b'fake:' + repr(v).encode()) if isinstance(v, (str, list, dict)) else (int(v) if isinstance(v, bool) else (v or 0))
                if s.startswith('set') and s.endswith('ForKey:'):
                    k = nsstr(e, a[3]); val = a[2]
                    writes.append((stage[0], s, k, nsstr(e, val) if s in ('setObject:forKey:', 'setValue:forKey:') else val)); return 0
            return h(e, a)
        E.handlers['objc_msgSend'] = wrapped; E.handlers['objc_msgSendSuper2'] = wrapped
        res = rt.startup(E, T)
        bad = [(n, r['err']) for n, f, r in res if r['err']]
        print('settings at start: %d keys; stages run: %d, with errors: %d' % (len(d), len(res), len(bad)))
        for n, err in bad[:5]: print('   error in', n, err)
        print('settings written during start-up: %d' % len(writes))
        for st, s, k, v in writes:
            mark = '  <== watched' if k in WATCH else ''
            if k in WATCH or len(sys.argv) > 2: print('   %-22s %-26s %-44s %s%s' % (st, s, k, str(v)[:50], mark))
        print('watched keys read during start-up:', {k: reads[k] for k in WATCH if reads[k]})
        print('final values:', {k: store.get(k) for k in WATCH if k in store or k in d})
    finally:
        if os.path.exists(os.path.join(DEC, 'startup.pkl.keep')): os.rename(os.path.join(DEC, 'startup.pkl.keep'), os.path.join(DEC, 'startup.pkl'))
