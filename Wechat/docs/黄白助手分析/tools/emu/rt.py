"""Fake Objective-C runtime for the emulator: handlers for the imports the plugin uses during startup.
Conservative: objc_getClass gives a named fake class (so hooks can be attributed), everything else behaves like nil / no-op.
build() -> (Emu, tables). tables: hooks / methods / props / msgs / blocks (lists), stage ([name]), clsname, selname, off."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, time, struct, collections, re
sys.path.insert(0, EMU); from hbemu import *

def build():
    E = Emu(); uc = E.uc
    hooks = []; methods = []; props = []; msgs = []; blocks = []; deferred = []; stage = ['ctor']
    classes = {}          # plugin's own class objects (from the ObjC metadata) so that receivers can be named
    for l in open(CMP + '/hb_objc.txt', encoding='utf-8', errors='replace'):
        m = re.match(r'^[0-9a-f]{16} 0x[0-9a-f]+ _OBJC_CLASS_\$_(\S+)$', l)
        if m: classes[int(l[:16], 16)] = m.group(1)
    def clsname(p):
        if p == 0: return 'nil'
        if BASE <= p < BASE + E.total and (p - BASE) in classes: return classes[p - BASE]
        n = E.name(p)
        for pre in ('fake:', 'CLASS ', 'META ', 'METHOD ', 'SEL '):
            if n.startswith(pre): n = n[len(pre):]
        return n
    def selname(p):
        s = E.cstr(p, 300)
        if not s: return clsname(p)               # fake SEL objects carry their name as a tag
        return s.decode('utf-8', 'replace')
    def off(p):
        return p - BASE if BASE <= p < BASE + E.total else None
    clsobjs = {}; metas = set()
    def h_getClass(e, a):   # objc_getClass / objc_getMetaClass: one stand-in per (class, is-meta)
        n = (E.cstr(a[0]) or b'?').decode('utf-8', 'replace'); meta = e.cur_sym == 'objc_getMetaClass'
        key = (meta, n)
        if key not in clsobjs:
            clsobjs[key] = e.obj(b'META ' + n.encode() if meta else b'CLASS ' + n.encode())
            if meta: metas.add(clsobjs[key])
        return clsobjs[key]
    def h_hook(e, a):       # MSHookMessageEx(cls, sel, imp, old): *old <- a stand-in for the replaced method
        cls, sel = clsname(a[0]), selname(a[1])
        hooks.append((stage[0], cls, sel, off(a[2]), ''))
        st = e.obj(b'ORIGINAL ' + sel.encode()); uc.mem_write(st, struct.pack('<I', 0xd65f03c0))      # ret
        e.orig[st] = (cls, sel)
        if a[3]: uc.mem_write(a[3], struct.pack('<Q', st))
        else: hooks[-1] = (stage[0], cls, sel, off(a[2]), 'NO-OLD-POINTER')
        return 0
    def h_addMethod(e, a):  # class_addMethod / class_replaceMethod(cls, sel, imp, types)
        kind = '+' if a[0] in metas else '-'
        methods.append((stage[0], e.cur_sym, kind, clsname(a[0]), selname(a[1]), off(a[2]), (E.cstr(a[3]) or b'').decode('utf-8', 'replace'))); return 1
    def h_addProp(e, a):    # class_addProperty(cls, name, attrs, n)
        props.append((stage[0], clsname(a[0]), (E.cstr(a[1]) or b'').decode('utf-8', 'replace'), a[3])); return 1
    def h_getMethod(e, a):  # class_getInstanceMethod / class_getClassMethod(cls, sel): fake method {sel, imp, types}
        m = E.obj(b'METHOD %s %s' % (clsname(a[0]).encode(), selname(a[1]).encode()))
        uc.mem_write(m, struct.pack('<QQ', a[1], E.ret_gadget)); return m      # +16 keeps the tag
    NONNIL = ('alloc', 'new', 'copy', 'mutableCopy', 'allocWithZone:', 'copyWithZone:', 'retain', 'class', 'superclass', 'self',
              'standardUserDefaults', 'mainBundle', 'autorelease')
    def h_msg(e, a):
        s = selname(a[1])
        msgs.append((stage[0], clsname(a[0]), s, E.name(a[2])[:60], E.name(a[3])[:60]))
        if a[0] == 0: return 0                       # message to nil -> nil
        if s in ('class', 'superclass', 'object_getClass'): return E.obj(b'CLASS ? (' + clsname(a[0]).encode() + b')')
        if s in NONNIL: return E.obj(b'any [%s %s]' % (clsname(a[0]).encode(), s.encode()))
        return 0                                     # everything else behaves as nil / NO / void
    def h_selreg(e, a):
        n = (E.cstr(a[0]) or b'?').decode('utf-8', 'replace'); return E.obj(b'SEL ' + n.encode())
    def h_once(e, a):       # dispatch_once(pred, block): run the block now, nested
        blk = a[1]
        try: inv = struct.unpack('<Q', uc.mem_read(blk + 16, 8))[0]
        except UcError: return 0
        r = e.call(inv - BASE, args=(blk,))
        if r['err']: raise RuntimeError('block 0x%x failed: %s %s' % (inv - BASE, r['err'], r.get('fault')))
        return 0
    def h_async(e, a):      # dispatch_async(q, block) / dispatch_after(when, q, block): queue the block for after the constructors
        blk = a[1] if e.cur_sym == 'dispatch_async' else a[2]
        try: inv = struct.unpack('<Q', uc.mem_read(blk + 16, 8))[0]
        except UcError: inv = 0
        deferred.append((stage[0], e.cur_sym, inv - BASE)); return 0
    def h_memcpy(e, a):
        if a[2]: uc.mem_write(a[0], bytes(uc.mem_read(a[1], a[2])))
        return a[0]
    def h_memset(e, a):
        if a[2]: uc.mem_write(a[0], bytes([a[1] & 0xFF]) * a[2])
        return a[0]
    def h_strlen(e, a):
        s = E.cstr(a[0]); return len(s) if s is not None else 0
    def h_getImp(e, a):     # method_getImplementation(m) -> the plugin's own address if m is real, else a bare `ret`
        return a[0] - BASE if BASE <= a[0] < BASE + E.total else E.ret_gadget
    def h_setImp(e, a):     # method_setImplementation(m, imp): also a hook, on a method that already exists
        tag = E.name(a[0])
        if tag.startswith('METHOD '):
            c, _, sl = tag[7:].partition(' ')
            hooks.append((stage[0], c, sl, off(a[1]), 'method_setImplementation'))
        else:
            methods.append((stage[0], 'method_setImplementation', tag, '', off(a[1]), ''))
        return E.ret_gadget
    def h_identity(e, a): return a[0]
    def h_getClassObj(e, a): return E.obj(b'CLASS ? (' + clsname(a[0]).encode() + b')')       # object_getClass: name only
    def h_className(e, a):  # class_getName(cls) -> pointer to the name bytes
        return E.obj(clsname(a[0]).encode()) + 16
    def h_strcpy(e, a):
        b = E.cstr(a[1]) or b''
        if a[0]: uc.mem_write(a[0], b + b'\0')
        return a[0]
    def h_strcmp(e, a):
        x = E.cstr(a[0]) or b''; y = E.cstr(a[1]) or b''
        return 0 if x == y else 1
    def h_snprintf(e, a):   # snprintf(buf, size, fmt, ...) -> empty string
        if a[0] and a[1]: uc.mem_write(a[0], b'\0')
        return 0
    H = {
        'objc_getClass': h_getClass, 'objc_getMetaClass': h_getClass, 'objc_getRequiredClass': h_getClass,
        'MSHookMessageEx': h_hook,
        'MSHookFunction': lambda e, a: (hooks.append((stage[0], 'FUNCTION', E.name(a[0]), off(a[1]), '')), 0)[1],
        'class_addMethod': h_addMethod, 'class_replaceMethod': h_addMethod,
        'class_addProperty': h_addProp,
        'class_addIvar': lambda e, a: (props.append((stage[0], clsname(a[0]), (E.cstr(a[1]) or b'').decode('utf-8', 'replace'), 0)), 1)[1],
        'class_getInstanceMethod': h_getMethod, 'class_getClassMethod': h_getMethod,
        'method_getName': lambda e, a: struct.unpack('<Q', uc.mem_read(a[0], 8))[0] if FAKE <= a[0] < FAKE + FAKESZ else a[0],
        'method_getImplementation': h_getImp, 'method_setImplementation': h_setImp,
        'method_exchangeImplementations': lambda e, a: (methods.append((stage[0], 'method_exchange', clsname(a[0]), clsname(a[1]), None, '')), 0)[1],
        'objc_msgSend': h_msg, 'objc_msgSendSuper': h_msg, 'objc_msgSendSuper2': h_msg,
        'sel_registerName': h_selreg, 'sel_getUid': h_selreg, 'NSSelectorFromString': h_selreg,
        'class_getSuperclass': lambda e, a: E.obj(b'CLASS SUPER of ' + clsname(a[0]).encode()), 'object_getClass': h_getClassObj,
        'objc_allocateClassPair': lambda e, a: E.obj(b'CLASS ' + (E.cstr(a[1]) or b'?').encode() + b' (dynamic)'),
        'dispatch_once': h_once, 'dispatch_sync': h_once, 'dispatch_async': h_async, 'dispatch_after': h_async,
        'memcpy': h_memcpy, 'memmove': h_memcpy, 'memset': h_memset, 'strlen': h_strlen,
        'objc_copyMethodList': lambda e, a: 0, 'class_copyMethodList': lambda e, a: 0, 'class_copyPropertyList': lambda e, a: 0,
        'protocol_getMethodDescription': lambda e, a: 0, 'protocol_copyMethodDescriptionList': lambda e, a: 0,
        'objc_retainAutoreleasedReturnValue': h_identity, 'objc_retainAutoreleaseReturnValue': h_identity, 'objc_retain': h_identity,
        'objc_retainBlock': h_identity, 'Block_copy': h_identity, 'Block_release': lambda e, a: 0, 'Block_object_dispose': lambda e, a: 0,
        '_Block_copy': h_identity, '_Block_release': lambda e, a: 0, '_Block_object_dispose': lambda e, a: 0,
        'objc_autorelease': h_identity, 'objc_autoreleasePoolPush': lambda e, a: E.obj(b'pool'), 'objc_autoreleasePoolPop': lambda e, a: 0,
        'objc_getAssociatedObject': lambda e, a: 0, 'objc_setAssociatedObject': lambda e, a: 0,
        'objc_release': lambda e, a: 0, 'objc_storeStrong': lambda e, a: 0,
        'class_getName': h_className, 'object_getClassName': h_className, 'strcpy': h_strcpy, 'strcmp': h_strcmp, 'strncmp': h_strcmp,
        'snprintf': h_snprintf, 'sprintf': h_snprintf, 'vsprintf': h_snprintf, 'vsnprintf': h_snprintf, 'strstr': lambda e, a: 0, 'strcat': lambda e, a: a[0],
        'dlopen': lambda e, a: (msgs.append((stage[0], 'dlopen', (E.cstr(a[0]) or b'').decode('utf-8', 'replace'), '', '')), 0)[1],
        'dlsym': lambda e, a: 0, 'dlclose': lambda e, a: 0,
        'CFBundleGetMainBundle': lambda e, a: E.obj(b'CFBundle main'), 'CFBundleGetIdentifier': lambda e, a: 0,
        'dispatch_time': lambda e, a: 0, 'cxa_atexit': lambda e, a: 0,
    }
    E.handlers = {k: v for k, v in H.items() if k in E.sym2stub}
    T = dict(E=E, uc=uc, hooks=hooks, methods=methods, props=props, msgs=msgs, deferred=deferred, stage=stage,
             clsname=clsname, selname=selname, off=off, classes=classes, missing=[k for k in H if k not in E.sym2stub])
    return E, T


def startup(E, T):
    """run module constructors, their deferred blocks and the +initialize methods (what happens when the plugin loads)"""
    deferred, stage = T['deferred'], T['stage']
    res = []
    for i, f in enumerate(E.inits):
        stage[0] = 'ctor%d' % i
        r = E.run(f, args=(0, 0, 0), count=200_000_000, timeout=60); res.append((stage[0], f, r))
    for k, (st, kind, inv) in enumerate(list(deferred)):
        stage[0] = 'block%d' % k
        if inv: res.append((stage[0], inv, E.run(inv, args=(0,), count=200_000_000, timeout=60)))
    inits = [(l.split('\t')[2], int(l.split('\t')[4], 16)) for l in open(CMP + '/hb_methods.tsv', encoding='utf-8', errors='replace') if l.split('\t')[3].strip() == 'initialize']
    for cls, imp in inits:
        stage[0] = '+initialize ' + cls
        res.append((stage[0], imp, E.run(imp, args=(0, 0), count=200_000_000, timeout=60)))
    return res


def startup_cached(E, T, path=DEC + '/startup.pkl'):
    """like startup(), keeping the result on disk: what the plugin does at load time does not depend on later input"""
    import os, pickle
    keys = ('hooks', 'methods', 'props', 'msgs', 'deferred')
    if os.path.exists(path):
        st = pickle.load(open(path, 'rb'))
        E.uc.mem_write(BASE, st['image']); E.uc.mem_write(FAKE, st['fake'])
        E.fake_top = st['fake_top']; E.orig = st['orig']; E.objranges = st['objranges']; E.starts = st['starts']
        for k in keys: T[k][:] = st[k]
        return []
    res = startup(E, T)
    st = dict(image=bytes(E.uc.mem_read(BASE, E.total)), fake=bytes(E.uc.mem_read(FAKE, FAKESZ)), fake_top=E.fake_top, orig=E.orig,
              objranges=E.objranges, starts=E.starts, **{k: list(T[k]) for k in keys})
    pickle.dump(st, open(path, 'wb'))
    return res
