"""Who writes the plugin's gate setting, and when.
Runs the plugin's own code in the simulator with a scripted NSUserDefaults (writes are recorded) and a scripted network
layer, so that the report request of the plugin home page and its server-reply handler can be replayed with chosen replies.
  mode agree | decline   the agreement page's buttons (methods the plugin adds to WeChat's MinimizeViewController)
  mode home              -[NewHBALLSettingController viewDidAppear:] -> report request -> server-reply handler
  mode reload            -[NewHBALLSettingController reloadTableData]
  mode agreementpage     the plugin's hook of MinimizeViewController viewDidLoad (draws the agreement page)
env: REPLY='{"status":200,"headers":{},"body":"{}"}'   "error":true = the request failed (no response)
     GATE=<int> initial gate value (default: not set), AGREED=<0|1>, NETGOOD=<0|1>, PREFS=<plist name in data/prefs>
     MAXL=<lines of message log to print>, SHOW=<regex> only log lines matching it
usage: gate_writer_probe.py [mode]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, json, base64, plistlib, urllib.parse
sys.path.insert(0, EMU); import sim, scn, scenarios
from hbemu import BASE, M64, UC_ARM64_REG_SP

GATE = 'hbcKUbvbJKCbhjtgGfvkBcbjhkVClzjBCV'; AGREED = 'cBuBChjbzjbLKlnqinklsgdhiobB'
WATCH = (GATE, AGREED, 'isVIPMode', 'DisableVersionReason', 'DisablePluginReason', 'BlackListReason', 'DoubleOne', 'NetWorkGoodINHB')

def fmt(S, recv, a):
    """[NSString stringWithFormat:] for %@, %d/%ld/%lld, %u/%lu, %x, %c, %s (floats are shown as <float>)"""
    f = S.sval(a[2]) or ''; out = []; i = 0; n = 0          # args of objc_msgSend: receiver, selector, format, then the values
    def arg(n):
        if n + 3 < len(a): return a[n + 3]
        return S.u64(S.E.uc.reg_read(UC_ARM64_REG_SP) + 8 * (n + 3 - len(a)))
    while i < len(f):
        c = f[i]
        if c != '%': out.append(c); i += 1; continue
        j = i + 1
        while j < len(f) and f[j] in '-+ #0123456789.*lhzjtq': j += 1
        conv = f[j] if j < len(f) else ''; spec = f[i:j + 1]; wide = any(t in spec for t in 'lzjtq')
        if conv == '%': out.append('%'); i = j + 1; continue
        v = arg(n); n += 1
        if conv == '@':
            if v == 0: out.append('(null)')
            else:
                s = S.sval(v); out.append(s if s is not None else S.argname(v))
        elif conv in 'di':
            x = v & M64; bits = 64 if wide else 32; x &= (1 << bits) - 1; x = x - (1 << bits) if x >> (bits - 1) else x; out.append(str(x))
        elif conv in 'uxXo':
            out.append(format(v & (M64 if wide else 0xFFFFFFFF), {'x': 'x', 'X': 'X', 'o': 'o'}.get(conv, 'd')))
        elif conv in 'fFeEgG': out.append('<float>')
        elif conv == 'c': out.append(chr(v & 0xFF))
        elif conv == 's': out.append((S.cstr(v, 300) or b'').decode('utf-8', 'replace') if v else '')
        else: out.append(spec)
        i = j + 1
    if os.environ.get('DBG'): print('DBG fmt %r -> %r  args %s' % (f, ''.join(out), [S.argname(x) for x in a[2:5]]))
    return S.mkstr(''.join(out))

def build(mode):
    S = sim.Sim(); S.policy = 'nil'
    d = {}
    if os.environ.get('PREFS'): d = dict(plistlib.load(open(os.path.join(PREFS, os.environ['PREFS'] + '.plist'), 'rb')))
    d.pop(GATE, None); d.pop(AGREED, None)
    if os.environ.get('GATE', '') != '': d[GATE] = int(os.environ['GATE'])
    if os.environ.get('AGREED', '') != '': d[AGREED] = bool(int(os.environ['AGREED']))
    st = dict(d=d, writes=[], obj=0); st['obj'] = S.newobj('NSUserDefaults')
    def key(a, i): return S.sval(a[i])
    def rd(f):
        def h(S, recv, a):
            v = st['d'].get(key(a, 2)); return f(v)
        return h
    def wr(sel):
        def h(S, recv, a):
            k = keyname(pending[0]) if pending[0] else key(a, 3); pending[0] = ''
            v = a[2] if not sel.startswith('setObject') and not sel.startswith('setValue') else S.pyval(a[2])
            st['d'][k] = bool(v) if sel == 'setBool:forKey:' else v; st['writes'].append((sel, k, v)); return 0
        return h
    for sel, f in (('integerForKey:', lambda v: int(v or 0)), ('boolForKey:', lambda v: 1 if v not in (None, 0, False, '', '0') else 0),
                   ('floatForKey:', lambda v: 0), ('doubleForKey:', lambda v: 0)):
        S.script['NSUserDefaults'][sel] = rd(f)
    for sel in ('objectForKey:', 'stringForKey:', 'arrayForKey:', 'dictionaryForKey:', 'dataForKey:'):
        S.script['NSUserDefaults'][sel] = rd(lambda v: S.coerce(v) if v is not None else 0)
    for sel in ('setInteger:forKey:', 'setBool:forKey:', 'setObject:forKey:', 'setValue:forKey:', 'setDouble:forKey:', 'setFloat:forKey:'):
        S.script['NSUserDefaults'][sel] = wr(sel)
    S.script['NSUserDefaults']['standardUserDefaults'] = lambda S, recv, a: st['obj']
    S.script['NSUserDefaults']['synchronize'] = lambda S, recv, a: 1
    S.script['NSString']['stringWithFormat:'] = fmt
    S.bysel['stringByReplacingPercentEscapesUsingEncoding:'] = lambda S, recv, a: S.mkstr(urllib.parse.unquote(S.sval(recv) or ''))
    def data_of(recv): return S.objs[recv].fields.get('data', b'') if recv in S.objs else b''
    S.bysel['base64EncodedStringWithOptions:'] = lambda S, recv, a: S.mkstr(base64.b64encode(data_of(recv)).decode()) if recv in S.objs else 0
    S.bysel['base64EncodedDataWithOptions:'] = lambda S, recv, a: S.newobj('NSData', data=base64.b64encode(data_of(recv))) if recv in S.objs else 0
    S.bysel['base64DecodedData'] = lambda S, recv, a: S.newobj('NSData', data=base64.b64decode(S.sval(recv) or '')) if recv else 0
    def jsonobj(S, recv, a):
        try: return S.mkdict(json.loads(data_of(a[2]).decode('utf-8'))) if a[2] else 0
        except Exception: return 0
    S.bysel['JSONObjectWithData:options:error:'] = jsonobj
    S.bysel['JSONObjectWithData:options:error:'] = jsonobj
    def valid(S, recv, a): return 0
    NET = dict(requests=[], completion=0)
    S.script['NSURLSessionConfiguration']['defaultSessionConfiguration'] = lambda S, recv, a: S.newobj('NSURLSessionConfiguration')
    S.script['NSURLSessionConfiguration']['setRequestCachePolicy:'] = lambda S, recv, a: (S.writefield(recv, 'cachePolicy', a[2]), 0)[1]
    S.script['NSURLSession']['sessionWithConfiguration:delegate:delegateQueue:'] = lambda S, recv, a: S.newobj('NSURLSession')
    S.script['NSURLSession']['sharedSession'] = lambda S, recv, a: S.newobj('NSURLSession')
    S.script['NSURL']['URLWithString:'] = lambda S, recv, a: S.newobj('NSURL', url=S.sval(a[2]))
    def newreq(S, recv, a): return S.newobj('NSMutableURLRequest', url=S.objs[a[2]].fields.get('url') if a[2] in S.objs else '?')
    S.bysel['requestWithURL:'] = newreq; S.bysel['requestWithURL:cachePolicy:timeoutInterval:'] = newreq
    def setf(name, pick):      # store a scripted value on a stand-in request object
        def h(S, recv, a):
            o = S.objs.get(recv)
            if o is not None: o.fields[name] = pick(S, a)
            return 0
        return h
    S.bysel['setHTTPMethod:'] = setf('method', lambda S, a: S.sval(a[2]))
    S.bysel['setHTTPBody:'] = setf('body', lambda S, a: data_of(a[2]))
    S.bysel['setValue:forHTTPHeaderField:'] = setf('header', lambda S, a: (S.sval(a[3]), S.sval(a[2])))
    def task(S, recv, a):
        o = S.objs.get(a[2]); NET['requests'].append(dict(o.fields) if o else {}); NET['completion'] = a[3]
        return S.newobj('NSURLSessionDataTask')
    S.bysel['dataTaskWithRequest:completionHandler:'] = task
    def resume(S, recv, a):
        reply = json.loads(os.environ.get('REPLY', '{"status":200,"headers":{},"body":"{}"}'))
        if not NET['completion']: return 0
        data = S.newobj('NSData', data=reply['body'].encode()) if reply.get('body') is not None else 0
        resp = 0 if reply.get('error') else S.newobj('NSHTTPURLResponse', num=int(reply.get('status', 200)), hdr=dict(reply.get('headers') or {}))
        err = S.newobj('NSError', num=int(reply.get('code', -1009))) if reply.get('error') else 0
        return scenarios.call_block(S, NET['completion'], [data, resp, err], 'server reply handler')
    S.bysel['resume'] = resume
    S.script['NSHTTPURLResponse']['statusCode'] = lambda S, recv, a: S.objs[recv].fields['num'] if recv in S.objs else 0
    S.script['NSHTTPURLResponse']['allHeaderFields'] = lambda S, recv, a: S.mkdict(dict(S.objs[recv].fields['hdr'])) if recv in S.objs else 0
    S.script['NSError']['code'] = lambda S, recv, a: S.objs[recv].fields['num'] if recv in S.objs else 0
    S.script['NSError']['domain'] = lambda S, recv, a: S.mkstr('NSURLErrorDomain')
    S.script['NSError']['localizedDescription'] = lambda S, recv, a: S.mkstr('offline')
    def run_now(e, a):      # dispatch_async / dispatch_after / dispatch_barrier_async: run the block right now
        blk = a[1] if e.cur_sym in ('dispatch_async', 'dispatch_barrier_async') else (a[2] if len(a) > 2 else 0)
        if not blk or not S.u64(blk + 16): return 0
        return scenarios.call_block(S, blk, [], e.cur_sym)
    for n in ('dispatch_async', 'dispatch_after', 'dispatch_barrier_async'): S.E.handlers[n] = run_now
    for n in ('objc_alloc', 'objc_allocWithZone', 'objc_alloc_init', 'objc_allocWithZoneInit'):      # [Class alloc] → a fresh stand-in
        S.E.handlers[n] = (lambda e, a: S.newobj(S.classify(a[0])[0]))
    # The plugin's generic setters build their key from the selector with a helper the simulator does not get right (the
    # key is the selector without "set", first letter lower-case, without the colon - the rule all 1,091 accessors follow),
    # so remember which setter was called and derive the key from its name.
    pending = ['']
    def keyname(sel): return sel[3:-1][:1].lower() + sel[3:-1][1:]
    def send(e, a):
        sel = S.sname(a[1]) or ''
        if sel.startswith('set') and sel.endswith(':') and S.classify(a[0]) == ('HBConfigUtil', 'C'): pending[0] = sel
        return S.send(e, a)
    for n in ('objc_msgSend', 'objc_msgSendSuper', 'objc_msgSendSuper2'): S.E.handlers[n] = send
    # NetWorkGoodINHB is a flag (byte at +0x1a) of the config singleton, not a setting: answer it from the environment
    S.reg[('HBConfigUtil', 'I')].pop('NetWorkGoodINHB', None)
    S.script['HBConfigUtil']['NetWorkGoodINHB'] = lambda S, recv, a: int(os.environ.get('NETGOOD', '1'))
    scn.wechat_env(S)
    return S, st, NET

def body_summary(b):
    """form body: field names with value lengths (the values are the account's id, not to be printed)"""
    if not isinstance(b, (bytes, bytearray)): return repr(b)[:60]
    try: parts = [p.split('=', 1) if '=' in p else [p, ''] for p in b.decode('utf-8', 'replace').split('&')]
    except Exception: return '%d bytes' % len(b)
    return ' '.join('%s=<%d chars>' % (p[0], len(p[1])) if p[0] != 'Ver' else 'Ver=%s' % p[1] for p in parts)

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'home'
    S, st, NET = build(mode)
    if mode in ('agree', 'decline'):
        r = S.call(S.reg[('MinimizeViewController', 'I')]['agreeButtonTapped' if mode == 'agree' else 'declineButtonTapped'], args=(S.newobj('MinimizeViewController'), S.selref('agreeButtonTapped'), 0))
    elif mode == 'home':
        r = S.call(S.reg[('NewHBALLSettingController', 'I')]['viewDidAppear:'], args=(S.newobj('NewHBALLSettingController'), S.selref('viewDidAppear:'), 1))
    elif mode == 'reload':
        r = S.call(S.reg[('NewHBALLSettingController', 'I')]['reloadTableData'], args=(S.newobj('NewHBALLSettingController'), S.selref('reloadTableData')))
    else:
        r = S.call(0x402c7c, args=(S.newobj('MinimizeViewController'), S.selref('viewDidLoad')))
    print('mode %s -> %s | %.2fs | %d log entries' % (mode, r['err'] or 'returned', r['secs'], len(S.log)))
    if r['err']: print('inside:', r['backtrace'], r.get('fault'))
    for e in S.errors[:5]: print('ERR', e)
    if S.E.handler_errors: print('handler errors:', len(S.E.handler_errors)); print(S.E.handler_errors[0][:600])
    for q in NET['requests']:
        print('request:', q.get('method'), q.get('url'), '| body:', body_summary(q.get('body', b'')))
    print('settings written: %d' % len(st['writes']))
    for sel, k, v in st['writes']:
        mark = '   <==' if k in WATCH else ''
        print('   %-22s %-44s %s%s' % (sel, k, str(v)[:60], mark))
    print('watched keys now:', {k[:22]: st['d'][k] for k in WATCH if k in st['d']})
    S.dump(maxlines=int(os.environ.get('MAXL', '60')))
    print('--- most used: ' + ', '.join('%s[%s]×%d' % (c, s, n) for (c, s), n in S.hit.most_common(25)))
