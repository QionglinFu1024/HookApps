"""Mini Objective-C runtime on top of the emulator.
Messages to the plugin's own classes run the plugin's real code (static metadata + the methods registered at load time).
WeChat objects are scripted from Python; every message, every call to a method the plugin replaced, and every direct
read of an instance variable (by byte offset) is logged.
usage: import sim; S = sim.Sim(); r = S.call(0x3d8fc4, args=(mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap)); S.dump()"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, struct, re, bisect, collections
sys.path.insert(0, EMU); from hbemu import *
import rt

class Obj:
    def __init__(self, cls, kind='I', **fields): self.cls, self.kind, self.fields = cls, kind, fields
class Iv:
    def __init__(self, name): self.name = name
NSNOTFOUND = 0x7FFFFFFFFFFFFFFF          # NSNotFound on 64-bit (the plugin compares range.location against it)
def srange(s, sub):
    """NSRange as the real runtime returns it: x0 = location, x1 = length (set by the caller)"""
    if not sub: return 0
    i = s.find(sub)
    return i if i >= 0 else NSNOTFOUND

class Sim:
    def __init__(self, startup=True):
        self.E, self.T = rt.build(); E = self.E; uc = E.uc
        self.objs = {}; self.classes = {}; self.isize = {}; self.sup = {}; self.ivars = {}
        self.reg = collections.defaultdict(dict)          # (class, 'I'|'C') -> selector -> function offset in the plugin
        self.script = collections.defaultdict(dict)       # class -> selector -> value / callable(self, receiver, args); key '*' = any class
        self.origscript = collections.defaultdict(dict)   # class -> selector -> value / callable   (calls to the method the plugin replaced)
        self.bysel = {}
        self.policy = 'nil'; self.log = []; self.reads = []; self.enabled = True; self.hit = collections.Counter()
        self.selobjs = {}; self.errors = []; self.mem = {}; self.async_blocks = []   # mem[(cls, offset)] = value to return for direct reads
        if startup: rt.startup_cached(E, self.T)
        self.load_metadata()
        E.objs = self.objs
        E.handlers.update({
            'objc_msgSend': self.send, 'objc_msgSendSuper': self.send, 'objc_msgSendSuper2': self.send,
            'object_getClass': lambda e, a: self.classref(self.classify(a[0])[0]),
            'class_getInstanceVariable': lambda e, a: self.mkivar(self.classify(a[0])[0], self.sname(a[1])),
            'object_getInstanceVariable': self.h_getivar, 'object_getIvar': self.h_getivar2,
            'object_setIvar': self.h_setivar2, 'object_setInstanceVariable': self.h_setivar,
            'objc_getClass': lambda e, a: self.classref_named(self.sname(a[0])),
            'objc_getMetaClass': lambda e, a: self.classref_named(self.sname(a[0])),
            'class_getName': lambda e, a: self.classname_ptr(a[0]),
            'sel_registerName': lambda e, a: self.selref(self.sname(a[0])), 'sel_getUid': lambda e, a: self.selref(self.sname(a[0])),
            'NSLog': lambda e, a: (self.note('NSLog', a[0], [a[0]]), 0)[1],
            'sel_getName': lambda e, a: self.sel_cname(a[0]),
            'NSStringFromSelector': lambda e, a: self.mkstr(self.sname(a[0])),
            'NSSelectorFromString': lambda e, a: self.selref(self.sval(a[0]) or ''),
            'NSStringFromClass': lambda e, a: self.mkstr(self.classify(a[0])[0]),
            'objc_autoreleaseReturnValue': lambda e, a: a[0], 'objc_unsafeClaimAutoreleasedReturnValue': lambda e, a: a[0],
            'objc_storeStrong': self.h_storeStrong,
            'dispatch_once': self.h_once, 'dispatch_sync': self.h_once, 'dispatch_async': self.h_async, 'dispatch_after': self.h_async,
            'dispatch_barrier_async': self.h_async, 'dispatch_async_f': self.h_async, 'objc_setProperty_atomic': self.h_setprop, 'objc_setProperty_nonatomic': self.h_setprop,
            'objc_setProperty_atomic_copy': self.h_setprop, 'objc_setProperty_nonatomic_copy': self.h_setprop,
            'objc_retain_x0': lambda e, a: a[0], 'objc_retain_x1': lambda e, a: a[1], 'objc_retain_x2': lambda e, a: a[2],
            'objc_retainAutoreleasedReturnValue_x0': lambda e, a: a[0], 'objc_claimAutoreleasedReturnValue': lambda e, a: a[0],
            'NSClassFromString': lambda e, a: self.classref_named(self.sval(a[0]) or '') if self.sval(a[0]) else 0,
        })
        self.frames = []; self.RET1 = FAKE + 0x200
        uc.mem_write(self.RET1, struct.pack('<I', 0xd65f03c0))          # where a plugin method "returns" when we called it
        uc.hook_add(UC_HOOK_CODE, self._fake_hook, begin=FAKE, end=FAKE + FAKESZ - 1)
        uc.hook_add(UC_HOOK_MEM_READ, self._read_hook, begin=FAKE, end=FAKE + FAKESZ - 1)
    # ---------- small helpers
    def u64(self, a): return struct.unpack('<Q', self.E.uc.mem_read(a, 8))[0]
    def u32(self, a): return struct.unpack('<I', self.E.uc.mem_read(a, 4))[0]
    def cstr(self, a, n=600):
        if not a: return None
        try: b = bytes(self.E.uc.mem_read(a, n))
        except UcError: return None
        e = b.find(b'\0'); return b[:e].decode('utf-8', 'replace') if e >= 0 else None
    def sname(self, p):
        """selector / class name from a C string or from a stand-in selector object"""
        if BASE <= p < BASE + self.E.total:
            s = self.cstr(p, 400)
            if s is not None: return s
        n = self.E.name(p)
        return n[4:] if n.startswith('SEL ') else n
    def owner(self, a):
        i = bisect.bisect_right(self.E.starts, a) - 1
        if i < 0: return None
        p, size = self.E.objranges[i]
        return (a - p, self.objs.get(p)) if p <= a < p + size else None
    def conststr(self, p):
        """text of a constant NSString record {isa, flags, data, length} built in the plugin's data segment (UTF-8 or UTF-16)"""
        if not (BASE <= p < BASE + self.E.total): return None
        try:
            ln = self.u64(p + 24); dp = self.u64(p + 16)
            if not (0 < ln < 4096 and BASE <= dp < BASE + self.E.total): return None
            raw = bytes(self.E.uc.mem_read(dp, ln * 2 + 4))
            t = raw.split(b'\0')[0].decode('utf-8', 'replace')
            if len(t) != ln:
                t = raw[:2 * ln].decode('utf-16-le', 'replace')
                if not all(c.isprintable() or c in '\n\t' for c in t): return None
            return t
        except (UcError, struct.error, UnicodeError): return None
    def argname(self, x):
        if x == 0: return ''
        o = self.objs.get(x)
        if o is not None:
            if 'str' in o.fields: return '"%s"' % o.fields['str'][:80]
            if 'list' in o.fields: return 'array[%d]' % len(o.fields['list'])
            if 'map' in o.fields: return 'dict{%d}' % len(o.fields['map'])
            if 'num' in o.fields: return '%d' % o.fields['num']
            return '<%s%s>' % ('-' if o.kind == 'I' else '+', o.cls)
        t = self.conststr(x)
        if t is not None: return '"%s"' % t[:90]
        n = self.E.name(x)
        if n.startswith('SEL '): return '@sel(%s)' % n[4:80]
        if n.startswith('IVAR '): return 'ivar(%s)' % n[5:]
        if n.startswith('ORIGINAL '): return 'orig(-[%s])' % n[9:90]
        if n.startswith('&') and 'OBJC_CLASS_$_' in n: return '[class %s]' % n.split('OBJC_CLASS_$_')[1][:60]
        if n.startswith('&') and 'OBJC_METACLASS_$_' in n: return '[meta %s]' % n.split('OBJC_METACLASS_$_')[1][:60]
        if n.startswith('off '):
            cs = self.cstr(x, 160)
            if cs is not None and cs.isprintable() and 0 < len(cs) < 160: return '"%s"' % cs[:80]
            if STUB <= x < STUB + STUBSZ: return '&%s' % self.E.stubs[x][:50]
        return n[:60]
    def note(self, sel, recv, args):
        cls, kind = self.classify(recv)
        n = sel.count(':') if not sel.startswith('«') else (1 if ':' in sel else 0)
        shown = [self.argname(x) for x in args[:n]]
        if self.enabled: self.log.append((self.depth(), cls, kind, sel, shown + [self.argname(recv)]))
        self.hit[(cls, sel)] += 1
    # ---------- plugin metadata
    def read_methods(self, lst, cls, kind):
        if not lst: return
        try: ec = self.u32(lst)
        except UcError: return
        entsize = ec & 0xFFFC; count = self.u32(lst + 4)
        if count > 20000 or entsize not in (12, 24): return
        for k in range(count):
            ent = lst + 8 + k * entsize
            try:
                if ec & 0x80000000:
                    rel = struct.unpack('<i', self.E.uc.mem_read(ent, 4))[0]
                    name = self.cstr(ent + (rel & ~1)) if rel & 1 else self.cstr(self.u64(ent + rel))
                    imp = ent + 8 + struct.unpack('<i', self.E.uc.mem_read(ent + 8, 4))[0]
                else:
                    name = self.cstr(self.u64(ent)); imp = self.u64(ent + 16)
                if name: self.reg[(cls, kind)][name] = imp - BASE
            except (UcError, struct.error): continue
    def load_metadata(self):
        E = self.E
        a, s, _ = E.sect['__objc_classlist']
        for k in range(s // 8):
            c = self.u64(BASE + a + 8 * k)
            try:
                isa = self.u64(c); sup = self.u64(c + 8); ro = self.u64(c + 32) & ~7
                name = self.cstr(self.u64(ro + 24))
                if not name: continue
                self.classes[c] = name; self.isize[name] = self.u32(ro + 8); self.sup[name] = sup
                self.read_methods(self.u64(ro + 32), name, 'I')
                self.read_methods(self.u64((self.u64(isa + 32) & ~7) + 32), name, 'C')
            except (UcError, struct.error): continue
        for n, sup in list(self.sup.items()):
            if sup in self.classes: self.sup[n] = self.classes[sup]
            elif STUB <= sup < STUB + STUBSZ: self.sup[n] = E.stubs.get(sup, '').replace('OBJC_CLASS_$_', '')
            else: self.sup[n] = None
        a, s, _ = E.sect['__objc_catlist']
        for k in range(s // 8):
            t = self.u64(BASE + a + 8 * k)
            try:
                c = self.u64(t + 8)
                if c not in self.classes: continue
                name = self.classes[c]
                self.read_methods(self.u64(t + 16), name, 'I'); self.read_methods(self.u64(t + 24), name, 'C')
            except (UcError, struct.error): continue
        for m in self.T['methods']:                       # methods registered while the plugin loaded
            if len(m) >= 6 and m[2] in ('+', '-') and m[4] and m[5]:
                try: self.reg[(m[3], 'C' if m[2] == '+' else 'I')][m[4]] = int(m[5])
                except ValueError: pass
    # ---------- fake objects
    def newobj(self, cls, kind='I', **fields):
        size = max(256, (self.isize.get(cls, 0) + 63) & ~63)
        p = self.E.obj(b'', size=size); self.objs[p] = Obj(cls, kind, **fields); return p
    def classref(self, cls): return self.classref_named(cls)
    def classref_named(self, name, meta=False):
        key = (name, meta)
        if key not in self.selobjs: self.selobjs[key] = self.newobj(name, 'C')
        return self.selobjs[key]
    def classname_ptr(self, p):
        cls = self.classify(p)[0]
        o = self.E.obj(cls.encode()); return o + 16
    def mkstr(self, s): return self.newobj('NSString', 'I', str=s)
    def mklist(self, xs): return self.newobj('NSArray', 'I', list=xs)
    def mkdict(self, d): return self.newobj('NSDictionary', 'I', map=d)
    def mkivar(self, cls, name):
        key = (cls, name)
        if key not in self.ivars:
            p = self.E.obj(b'IVAR ' + name.encode()); self.ivars[p] = Iv(name); self.ivars[key] = p
        return self.ivars[key]
    def readfield(self, obj, name):
        o = self.objs.get(obj)
        return self.coerce(o.fields[name]) if o is not None and name in o.fields else 0
    def writefield(self, obj, name, val):
        o = self.objs.get(obj)
        if o is not None: o.fields[name] = self.pyval(val)
    def sel_cname(self, p):
        """C string address for a selector: stand-in objects carry their name as a tag at +16"""
        if FAKE <= p < FAKE + FAKESZ:
            return p + 16 if self.E.cstr(p + 16, 300) else 0
        return p
    def selref(self, name):
        if name not in self.selobjs: self.selobjs[name] = self.E.obj(b'SEL ' + name.encode())
        return self.selobjs[name]
    def classify(self, recv):
        if recv == 0: return ('nil', 'I')
        o = self.objs.get(recv)
        if o is not None: return (o.cls, o.kind)
        if recv in self.classes: return (self.classes[recv], 'C')
        n = self.E.name(recv)
        for pre in ('&OBJC_CLASS_$_', '&OBJC_METACLASS_$_'):
            if n.startswith(pre): return (n[len(pre):].split(' ')[0], 'C')
        for pre in ('CLASS ', 'META ', 'SUPER of '):
            if n.startswith(pre): return (n.split(' ', 1)[1], 'C')
        return ('?', 'I')
    def sval(self, x):
        """python string for an argument that is a scripted string, a C string in the image, or a selector stand-in"""
        if x == 0: return None
        o = self.objs.get(x)
        if o is not None: return o.fields.get('str')
        t = self.conststr(x)
        if t is not None: return t
        if BASE <= x < BASE + self.E.total:
            s = self.cstr(x, 300)
            return s if s is not None and s.isprintable() else None
        n = self.E.name(x)
        return n[4:] if n.startswith('SEL ') else None
    def coerce(self, v):
        if v is REDIRECT: return v            # a scripted handler that jumped elsewhere (see scenarios.call_block)
        if v is None: return 0
        if isinstance(v, bool): return int(v)
        if isinstance(v, int): return v & M64
        if isinstance(v, str): return self.mkstr(v)
        if isinstance(v, bytes):
            p = self.E.obj(b'', size=len(v) + 16); self.E.uc.mem_write(p, v + b'\0'); return p
        if isinstance(v, list): return self.mklist(v)
        if isinstance(v, dict): return self.mkdict(v)
        if isinstance(v, Obj): return v.fields.setdefault('__p', 0)
        return 0
    def pyval(self, x):
        if x == 0: return None
        o = self.objs.get(x)
        if o is not None:
            for k in ('str', 'list', 'map', 'num'):
                if k in o.fields: return o.fields[k]
            return o
        if BASE <= x < BASE + self.E.total:
            s = self.cstr(x, 400)
            if s is not None and s.isprintable(): return s
        return x
    def lookup_from(self, c, kind, sel):
        seen = set()
        while c and c in self.isize and c not in seen:
            seen.add(c)
            imp = self.reg.get((c, kind), {}).get(sel)
            if imp is not None: return imp
            c = self.sup.get(c)
        return None
    # ---------- instance variables
    def h_once(self, e, a):         # dispatch_once(&token, block): run the block now on our own call stack
        e.uc.mem_write(a[0], struct.pack('<Q', 1)) if a[0] else None
        blk = a[1]
        try: inv = self.u64(blk + 16)
        except UcError: return 0
        if not inv: return 0
        uc = e.uc; saved = [uc.reg_read(reg(i)) for i in range(19)] + [uc.reg_read(UC_ARM64_REG_LR)]
        self.frames.append((saved, 'dispatch_once block', inv - BASE))
        if self.enabled: self.log.append((self.depth() - 1, 'GCD', 'I', 'dispatch_once { block 0x%x }' % (inv - BASE), []))
        uc.reg_write(UC_ARM64_REG_X0, blk); uc.reg_write(UC_ARM64_REG_LR, self.RET1); uc.reg_write(UC_ARM64_REG_PC, inv)
        return None
    def h_async(self, e, a):        # dispatch_async(q, block) / dispatch_after(t, q, block): queued, not run inside the hook
        blk = a[1] if e.cur_sym == 'dispatch_async' else (a[2] if len(a) > 2 else 0)
        try: inv = self.u64(blk + 16) - BASE if blk else 0
        except UcError: inv = 0
        self.async_blocks.append((e.cur_sym, inv))
        if self.enabled: self.log.append((self.depth(), 'GCD', 'I', '%s { block 0x%x } (queued)' % (e.cur_sym, inv), []))
        return 0
    def h_storeStrong(self, e, a):  # objc_storeStrong(&slot, obj): *slot = obj
        if a[0]: e.uc.mem_write(a[0], struct.pack('<Q', a[1]))
        return 0
    def h_setprop(self, e, a):      # objc_setProperty_xxx(obj, offset, value)
        o = self.objs.get(a[0])
        if o is not None: o.fields.setdefault('props', {})[a[1]] = self.pyval(a[2])
        self.hit[(o.cls if o else '?', 'setProperty@0x%x' % a[1])] += 1
        return 0
    def h_getivar(self, e, a):     # object_getInstanceVariable(obj, name, &out)
        name = self.sname(a[1]); v = self.readfield(a[0], name)
        self.note('«ivar» ' + name, a[0], [name])
        if a[2]: e.uc.mem_write(a[2], struct.pack('<Q', v))
        return v
    def h_getivar2(self, e, a):    # object_getIvar(obj, ivar)
        name = self.ivars[a[1]].name if a[1] in self.ivars else '?'
        self.note('«ivar» ' + name, a[0], [name])
        return self.readfield(a[0], name)
    def h_setivar2(self, e, a):    # object_setIvar(obj, ivar, value)
        name = self.ivars[a[1]].name if a[1] in self.ivars else '?'
        self.note('«set ivar» ' + name, a[0], [name, a[2]]); self.writefield(a[0], name, a[2]); return 0
    def h_setivar(self, e, a):     # object_setInstanceVariable(obj, name, value)
        name = self.sname(a[1]); self.note('«set ivar» ' + name, a[0], [name, a[2]]); self.writefield(a[0], name, a[2]); return a[2]
    # ---------- calls into plugin methods (own call stack inside one emulation run), hooks' originals, direct instance-variable reads
    def depth(self): return len(self.frames)
    def call_plugin(self, e, imp, stub, what):
        """enter a plugin method from an import stub: save the caller, continue at the method, return through RET1"""
        uc = e.uc
        saved = [uc.reg_read(reg(i)) for i in range(19)] + [uc.reg_read(UC_ARM64_REG_LR)]
        self.frames.append((saved, what, imp))
        uc.reg_write(UC_ARM64_REG_LR, self.RET1)
        uc.reg_write(UC_ARM64_REG_PC, BASE + imp)
    def _fake_hook(self, uc, address, size, ud):
        if address == self.RET1:                    # a plugin method we entered has returned
            if not self.frames: return
            saved, what, imp = self.frames.pop()
            ret = uc.reg_read(UC_ARM64_REG_X0)
            for i in range(19): uc.reg_write(reg(i), saved[i])
            uc.reg_write(UC_ARM64_REG_X0, ret)
            uc.reg_write(UC_ARM64_REG_PC, saved[19])
            return
        t = self.E.orig.get(address)
        if t is None: return
        a = [uc.reg_read(r) for r in X]
        cls, kind = self.classify(a[0]); sel = t[1]
        if self.enabled: self.log.append((self.depth(), cls, kind, '«original» ' + sel, [self.argname(x) for x in a[2:2 + sel.count(':')]]))
        self.hit[(cls, '«original» ' + sel)] += 1
        v = None
        for table in (self.origscript.get(cls, {}), self.origscript.get('*', {})):
            if sel in table:
                v = table[sel]
                if callable(v): v = v(self, a[0], a)
                v = self.coerce(v); break
        uc.reg_write(UC_ARM64_REG_X0, 0 if v is None else v)
    def _read_hook(self, uc, access, address, size, value, ud):
        o = self.owner(address)
        if o is None: return
        off, obj = o; cls = obj.cls if obj is not None else '?'
        if self.enabled:
            raw = int.from_bytes(bytes(uc.mem_read(address, size)), 'little')
            extra = ''
            k = (cls, off)
            pv = (obj.fields.get('props') or {}).get(off) if obj is not None else None
            if pv not in (None, 0):
                raw = self.coerce(pv); extra = '  <prop>'
            elif k in self.mem and self.mem[k] not in (0, None):
                raw = self.mem[k]; extra = '  <scripted>'
            self.reads.append((self.depth(), cls, off, size, raw))
            self.log.append((self.depth(), cls, 'I', '+0x%x' % off, ['raw 0x%x%s' % (raw, extra), self.argname(raw)]))
        self.hit[(cls, '+0x%x' % off)] += 1
    # ---------- message dispatch
    def send(self, e, a):
        if e.cur_sym in ('objc_msgSendSuper', 'objc_msgSendSuper2'):    # struct objc_super { receiver, class }
            cur = self.classify(self.u64(a[0] + 8))[0] if self.u64(a[0] + 8) else None
            a = [self.u64(a[0])] + list(a[1:])
        else: cur = None
        recv, sel = a[0], a[1]
        s = self.sname(sel)
        cls, kind = self.classify(recv)
        self.note(s, recv, a[2:12])
        start = self.sup.get(cur) if cur is not None else cls       # super: start at the superclass of the given class
        imp = self.lookup_from(start, kind, s)
        if imp is not None:
            self.call_plugin(e, imp, 0, '%s[%s %s]' % (kind, cls, s))
            return None
        return self.extern(start if cur is not None else cls, kind, s, recv, a)
    def scripted(self, cls, kind, s, recv, a):
        for table in (self.script.get(cls, {}), self.script.get('*', {}), self.bysel):
            if s in table:
                v = table[s]
                if callable(v): v = v(self, recv, a)
                return self.coerce(v)
        return None
    def extern(self, cls, kind, s, recv, a):
        v = self.scripted(cls, kind, s, recv, a)
        if v is not None: return v
        o = self.objs.get(recv)
        if o is not None and 'str' in o.fields: return self.str_method(o.fields['str'], s, a, recv)
        if o is not None and 'list' in o.fields: return self.list_method(o.fields['list'], s, a, recv)
        if o is not None and 'map' in o.fields: return self.dict_method(o.fields['map'], s, a, recv)
        arg = self.sval(a[2]) if len(a) > 2 else None
        if s == 'init' or (kind == 'I' and s.startswith('initWith')): return recv
        if kind == 'C' and s in ('alloc', 'allocWithZone:', 'new'): return self.newobj(cls)
        if kind == 'C' and s == 'arrayWithObjects:count:': return self.mklist([self.pyval(self.u64(a[2] + 8 * i)) for i in range(min(a[3], 1000))])
        if kind == 'C' and s == 'dictionaryWithObjects:forKeys:count:': return self.mkdict({self.sval(self.u64(a[3] + 8 * i)): self.pyval(self.u64(a[2] + 8 * i)) for i in range(min(a[4], 1000))})
        if kind == 'C' and s in ('class', 'self'): return self.classref(cls)
        if kind == 'C' and s == 'superclass': return self.classref(self.sup[cls]) if self.sup.get(cls) else 0
        if s in ('respondsToSelector:', 'conformsToProtocol:') and cls in self.isize: return 1 if self.lookup_from(cls, kind, arg) is not None else 0
        if kind == 'C' and s in ('instancesRespondToSelector:', 'conformsToProtocol:'): return 1
        if s == 'respondsToSelector:': return 1                      # WeChat objects answer everything unless scripted otherwise
        if s in ('isKindOfClass:', 'isMemberOfClass:'):
            tcls, tk = self.classify(a[2])
            if tk != 'C': return 0
            x = cls
            while x:
                if x == tcls: return 1
                if s == 'isMemberOfClass:': return 0
                x = self.sup.get(x)
            return 0
        if s in ('retain', 'autorelease', 'self'): return recv
        if o is not None and 'num' in o.fields and s in ('intValue', 'integerValue', 'longValue', 'longLongValue', 'unsignedIntValue', 'unsignedIntegerValue', 'boolValue'): return o.fields['num']
        if s in ('count', 'length', 'intValue', 'integerValue', 'longValue', 'longLongValue', 'unsignedIntValue', 'unsignedIntegerValue', 'boolValue', 'compare:', 'caseInsensitiveCompare:'): return 0
        if self.policy == 'nonnull': return self.newobj(cls, kind)
        return 0
    def str_method(self, s, sel, a, recv):
        arg = self.sval(a[2]) if len(a) > 2 else None
        if sel == 'length': return len(s.encode('utf-16-le')) // 2 if False else len(s)
        if sel in ('UTF8String', 'fileSystemRepresentation'):
            p = self.E.obj(b'', size=len(s.encode()) + 16); self.E.uc.mem_write(p, s.encode() + b'\0'); return p
        if sel == 'hasPrefix:': return 1 if arg is not None and s.startswith(arg) else 0
        if sel == 'hasSuffix:': return 1 if arg is not None and s.endswith(arg) else 0
        if sel in ('containsString:', 'localizedCaseInsensitiveContainsString:', 'localizedStandardContainsString:'): return 1 if arg and arg.lower() in s.lower() else 0
        if sel in ('isEqualToString:', 'isEqual:'): return 1 if arg == s else 0
        if sel.startswith('rangeOfString:'):
            i = s.find(arg) if arg else -1
            self.E.uc.reg_write(reg(1), len(arg) if i >= 0 else 0)        # NSRange.length goes out in x1
            return srange(s, arg)
        if sel == 'componentsSeparatedByString:': return self.mklist(s.split(arg) if arg else [s])
        if sel == 'componentsSeparatedByCharactersInSet:': return self.mklist([s])
        if sel == 'substringFromIndex:': return self.mkstr(s[a[2]:])
        if sel == 'substringToIndex:': return self.mkstr(s[:a[2]])
        if sel == 'substringWithRange:': return self.mkstr(s[a[2]:a[2] + a[3]])
        if sel == 'characterAtIndex:': return ord(s[a[2]]) if a[2] < len(s) else 0
        if sel in ('lowercaseString', 'localizedLowercaseString'): return self.mkstr(s.lower())
        if sel == 'uppercaseString': return self.mkstr(s.upper())
        if sel == 'stringByTrimmingCharactersInSet:': return self.mkstr(s.strip())
        if sel in ('intValue', 'integerValue', 'longValue', 'longLongValue'):
            m = re.match(r'\s*[-+]?\d+', s); return int(m.group()) & M64 if m else 0
        if sel == 'boolValue': return 0 if s.strip().lower() in ('', '0', 'no', 'false') else 1
        if sel in ('isEqual:', 'isEqualToNumber:'): return 1 if arg == s else 0
        if sel == ' integerValue' : return 0
        if sel in ('compare:',): return (s > arg) - (s < arg) if arg is not None else 1
        if sel == 'caseInsensitiveCompare:': return (s.lower() > arg.lower()) - (s.lower() < arg.lower()) if arg is not None else 1
        if sel == 'stringByAppendingString:': return self.mkstr(s + (arg or ''))
        if sel == 'stringByAppendingPathComponent:': return self.mkstr(s.rstrip('/') + '/' + (arg or ''))
        if sel in ('stringByAppendingFormat:', 'initWithFormat:'): return self.mkstr(s)
        if sel in ('copy', 'mutableCopy', 'copyWithZone:', 'mutableCopyWithZone:'): return recv
        if sel == 'lastPathComponent': return self.mkstr(s.rsplit('/', 1)[-1])
        if sel == 'stringByDeletingLastPathComponent': return self.mkstr(s.rsplit('/', 1)[0])
        if sel in ('stringByReplacingOccurrencesOfString:withString:',): return self.mkstr(s.replace(self.sval(a[2]) or '', self.sval(a[3]) or ''))
        if sel == 'dataUsingEncoding:': return self.newobj('NSData', 'I', data=s.encode())
        if sel == 'UTF8String': return 0
        return 0
    def list_method(self, xs, sel, a, recv):
        arg = self.sval(a[2]) if len(a) > 2 else None
        if sel == 'count': return len(xs)
        if sel in ('objectAtIndex:', 'objectAtIndexedSubscript:'): return self.coerce(xs[a[2]]) if 0 <= a[2] < len(xs) else 0
        if sel == 'containsObject:': return 1 if any(self.coerce(x) == a[2] or (isinstance(x, str) and x == arg) for x in xs) else 0
        if sel == 'firstObject': return self.coerce(xs[0]) if xs else 0
        if sel == 'lastObject': return self.coerce(xs[-1]) if xs else 0
        if sel == 'componentsJoinedByString:': return self.mkstr((arg or '').join(x for x in xs if isinstance(x, str)))
        if sel in ('copy', 'mutableCopy', 'copyWithZone:', 'mutableCopyWithZone:'): return recv
        return 0
    def dict_method(self, d, sel, a, recv):
        arg = self.sval(a[2]) if len(a) > 2 else None
        if sel == 'count': return len(d)
        if sel in ('objectForKey:', 'valueForKey:', 'objectForKeyedSubscript:'): return self.coerce(d[arg]) if arg in d else 0
        if sel.endswith('ForKey:'):
            v = d.get(arg)
            if sel == 'boolForKey:': return 1 if v not in (None, False, 0, '', '0') else 0
            if sel in ('integerForKey:', 'integerForKey:'): return int(v) if isinstance(v, (int, float, bool)) and not isinstance(v, bool) else (1 if v is True else 0)
            if sel == 'floatForKey:': return 0
            if sel == 'objectIsForcedForKey:': return 0
            return self.coerce(v)
        if sel == 'allKeys': return self.mklist(list(d.keys()))
        if sel == 'allValues': return self.mklist(list(d.values()))
        if sel in ('copy', 'mutableCopy', 'copyWithZone:', 'mutableCopyWithZone:'): return recv
        return 0
    # ---------- running
    def call(self, off, args=()):
        self.log = []; self.reads = []; self.errors = []; self.frames = []
        r = self.E.run(off, args=args, count=400_000_000, timeout=240)
        if r['err']:
            r['backtrace'] = ' <- '.join('%s (0x%x)' % (w, i) for _, w, i in reversed(self.frames)) or '(top level)'
        return r
    def dump(self, lo=0, hi=10**9, maxlines=400):
        n = 0
        for d, cls, kind, s, args in self.log:
            if lo <= d <= hi:
                recv = args[-1] if args else ''
                a = [x for x in args[:-1] if x not in ('0', '')]
                if kind == 'I' and recv not in ('', '0', '<-CMessageWrap>', '<-CContact>'): cls = '%s "%s"' % (cls, recv) if recv.startswith('"') else '%s(%s)' % (cls, recv)
                print('%s%s[%s %s]  %s' % ('   ' * min(d, 12), kind, cls, s, '  '.join(a)[:200])); n += 1
                if n >= maxlines: print('... (cut)'); break

    def listing(self, off, size=0x400, grep=None):
        """annotated disassembly of plugin code as it is in memory now (after load-time decryption)"""
        import re as _re
        g = _re.compile(grep) if grep else None
        pages = {}; last = {}
        for i in self.E.md.disasm(bytes(self.E.uc.mem_read(BASE + off, size)), BASE + off):
            m = i.mnemonic; o = i.op_str; ann = []
            mm = _re.match(r'^(x\d+), #0x([0-9a-f]+)$', o)
            if m == 'adrp' and mm: pages[mm.group(1)] = int(mm.group(2), 16)
            mm = _re.match(r'^(x\d+), (x\d+), #0x([0-9a-f]+)$', o)
            if m == 'add' and mm and mm.group(2) in pages:
                t = pages[mm.group(2)] + int(mm.group(3), 16); pages[mm.group(1)] = t
                n = self.argname(t) or self.E.name(t)
                if n and not n.startswith('heap'): ann.append('= ' + n[:100])
            mm = _re.match(r'^(x\d+), \[(x\d+)(?:, #(-?0x[0-9a-f]+|\d+))?\]$', o)
            if m == 'ldr' and mm and mm.group(2) in pages:
                a = pages[mm.group(2)] + (int(mm.group(3), 0) if mm.group(3) else 0)
                try:
                    v = self.u64(a); n = self.argname(v) or self.E.name(v); last[mm.group(1)] = n
                    ann.append('@0x%x = %s' % (a - BASE, n[:100]))
                except UcError: pass
            if m == 'bl':
                t = int(o.lstrip('#'), 16) - BASE
                ann.append(self.E.stubs.get(BASE + t) or ('sub_%x' % t) + (' %s' % self.hitname(t) if self.hitname(t) else ''))
            if m == 'blr':
                r = o[1:]; ann.append('call ' + str(last.get(r, '?'))[:90])
            line = '%x: %-7s %s' % (i.address - BASE, m, o.replace('0x100000000+', '').replace('#0x100000000', '#0'))
            if ann: line = '%-50s ; %s' % (line, ' | '.join(ann))
            if grep is None or g.search(line): print(line[:230])
    def hitname(self, t):
        for (c, k), v in self.reg.items():
            pass
        for (c, k), d in self.reg.items():
            if d.get('_') == t: pass
        return ''
