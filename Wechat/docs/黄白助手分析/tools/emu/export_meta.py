"""Export the plugin's own Objective-C surface to TSV files in 类和方法/.
Sources: the static metadata of the emulated image (classes, methods, properties, ivars, categories), the tables written
down while the plugin was loading under emulation (hooks, dynamically registered methods/properties) and the function
index (strings / classes each function uses).
usage: export_meta.py --maps <objcmap_old.tsv> <objcmap_new.tsv> --labels 8.0.80 8.0.81
The maps are only used to tell whether a hooked method exists in the two WeChat builds (streamed, filtered by class)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, pickle, struct, collections, argparse
_s.path.insert(0, EMU); import sim
from hbemu import *
from unicorn import UcError

OUT = os.path.join(ROOT, '类和方法')
DEFAULTS = {  # NSUserDefaults accessor -> (type, read/write)
    'boolForKey:': ('bool', '读'), 'setBool:forKey:': ('bool', '写'), 'integerForKey:': ('integer', '读'), 'setInteger:forKey:': ('integer', '写'),
    'objectForKey:': ('object', '读'), 'setObject:forKey:': ('object', '写'), 'arrayForKey:': ('array', '读'), 'stringForKey:': ('string', '读'),
    'floatForKey:': ('float', '读'), 'setFloat:forKey:': ('float', '写'), 'doubleForKey:': ('double', '读'), 'setDouble:forKey:': ('double', '写'),
    'dictionaryForKey:': ('dictionary', '读'), 'setValue:forKey:': ('object', '写'), 'URLForKey:': ('URL', '读'), 'setURL:forKey:': ('URL', '写'),
    'dataForKey:': ('data', '读'), 'setData:forKey:': ('data', '写'), 'stringArrayForKey:': ('array', '读')}

def tsv(name, head, rows):
    p = os.path.join(OUT, name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\t'.join(head) + '\n')
        for r in rows: f.write('\t'.join('' if v is None else str(v).replace('\t', ' ').replace('\n', '\\n').replace('\r', '') for v in r) + '\n')
    return p

def join(xs, n=12, sep=' | '):
    xs = list(xs)
    return sep.join(xs[:n]) + (' …(共%d)' % len(xs) if len(xs) > n else '')

class Meta:
    def __init__(self, S):
        self.S = S; self.E = E = S.E
    def u32(self, a):
        try: return struct.unpack('<I', self.E.uc.mem_read(a, 4))[0]
        except UcError: return 0
    def u64(self, a):
        try: return struct.unpack('<Q', self.E.uc.mem_read(a, 8))[0]
        except UcError: return 0
    def i32(self, a):
        try: return struct.unpack('<i', self.E.uc.mem_read(a, 4))[0]
        except UcError: return 0
    def cs(self, a):
        if not (BASE <= a < BASE + self.E.total): return None
        try: b = bytes(self.E.uc.mem_read(a, 400))
        except UcError: return None
        e = b.find(b'\0')
        return None if e <= 0 else b[:e].decode('utf-8', 'replace')
    def ext(self, p):
        """name of an externally bound class (bound pointer slot in the emulated image)"""
        if STUB <= p < STUB + STUBSZ: return self.E.stubs[p].replace('OBJC_CLASS_$_', '').replace('OBJC_METACLASS_$_', '')
        return None
    def methods(self, lst):
        if not lst: return []
        ec = self.u32(lst); entsize = ec & 0xFFFC; count = self.u32(lst + 4)
        if count > 6000 or entsize not in (12, 24): return []
        out = []
        for k in range(count):
            ent = lst + 8 + k * entsize
            if ec & 0x80000000:
                nr, tr, ir = self.i32(ent), self.i32(ent + 4), self.i32(ent + 8)
                name = self.cs(ent + (nr & ~1)) if nr & 1 else self.cs(self.u64(ent + nr))
                types = self.cs(ent + tr) if tr else None; imp = ent + 8 + ir
            else:
                name, types, imp = self.cs(self.u64(ent)), self.cs(self.u64(ent + 8)), self.u64(ent + 16)
            if name: out.append((name, types, imp - BASE))
        return out
    def props(self, lst):
        if not lst: return []
        es = self.u32(lst) & 0xFFFC; count = self.u32(lst + 4)
        if count > 2000 or es not in (12, 16): return []
        return [(self.cs(self.u64(lst + 8 + k * es)), self.cs(self.u64(lst + 8 + k * es + 8))) for k in range(count)]
    def protos(self, lst):
        if not lst: return []
        n = self.u64(lst)
        if n > 256: return []
        return [self.cs(self.u64(self.u64(lst + 8 + 8 * k))) or '' for k in range(n)]
    def ivars(self, lst):
        if not lst: return []
        es = self.u32(lst) & 0xFFFC; count = self.u32(lst + 4)
        if count > 2000 or es != 32: return []
        out = []
        for k in range(count):
            e = lst + 8 + k * es; offp = self.u64(e); name = self.cs(self.u64(e + 8)); typ = self.cs(self.u64(e + 16))
            off = self.u64(offp) if BASE <= offp < BASE + self.E.total else None
            out.append((name, typ, off, self.u32(e + 28)))
        return out
    def load(self):
        S = self.S; E = self.E
        self.classes = {}; self.catof = collections.defaultdict(list); self.hookedcnt = collections.Counter()
        a, s, _ = E.sect['__objc_classlist']
        for k in range(s // 8):
            c = self.u64(BASE + a + 8 * k)
            isa, sup, ro = self.u64(c), self.u64(c + 8), self.u64(c + 32) & ~7
            name = self.cs(self.u64(ro + 24))
            if not name: continue
            mro = self.u64((self.u64(isa + 32) & ~7) + 32)
            self.classes[c] = dict(name=name, sup=sup, size=self.u32(ro + 8), start=self.u32(ro + 4), flags=self.u32(ro), im=self.methods(self.u64(ro + 32)), cm=self.methods(self.u64(mro + 32)),
                                   prot=self.protos(self.u64(ro + 40)), iv=self.ivars(self.u64(ro + 48)), ip=self.props(self.u64(ro + 64)), cp=self.props(self.u64(mro + 64)))
        self.byname = {v['name']: v for v in self.classes.values()}
        a, s, _ = E.sect['__objc_catlist']
        self.cats = []
        for k in range(s // 8):
            t = self.u64(BASE + a + 8 * k)
            cname = self.cs(self.u64(t)); cls = self.u64(t + 8)
            target = self.classes[cls]['name'] if cls in self.classes else self.ext(cls)
            cat = dict(name=cname, cls=target, im=self.methods(self.u64(t + 16)), cm=self.methods(self.u64(t + 24)), ip=self.props(self.u64(t + 40)), cp=self.props(self.u64(t + 48)))
            self.cats.append(cat)
            if target in self.byname: self.catof[target].append(cname)

def key_of(sel):
    """NSUserDefaults key used by a settings accessor: the selector name; setters drop 'set' and lower-case the next letter"""
    if sel.startswith('set') and len(sel) > 3:
        k = sel[3:].rstrip(':')
        parts = k.split(':')
        return parts[0][0].lower() + parts[0][1:] if parts[0] else k
    return sel

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--maps', nargs=2); ap.add_argument('--labels', nargs=2, default=['旧版', '新版'])
    a = ap.parse_args(); L0, L1 = a.labels
    os.makedirs(OUT, exist_ok=True)
    S = sim.Sim(); T = S.T; M = Meta(S); M.load()
    F = pickle.load(open(os.path.join(DEC, 'findex.pkl'), 'rb'))
    reg = S.reg                                       # (class, 'I'|'C') -> selector -> imp  (static + categories + dynamic)
    # ---- which WeChat classes / methods exist in the two builds
    need = {h[1] for h in T['hooks']}
    maps = {L0: collections.defaultdict(set), L1: collections.defaultdict(set)}
    if a.maps:
        for lab, p in zip((L0, L1), a.maps):
            with open(p, 'rb') as f:
                for line in f:
                    c, k, sel = line.rstrip(b'\n').split(b'\t', 2)
                    if c.decode('utf-8', 'replace') in need: maps[lab][c.decode('utf-8', 'replace')].add(k.decode() + ':' + sel.decode('utf-8', 'replace'))
    def exists(lab, cls, sel):
        m = maps[lab].get(cls)
        if m is None: return '类不在表里'
        return ('实例' if 'I:' + sel in m else '') + ('类方法' if 'C:' + sel in m else '') or '无'
    # ---- function names
    fname = collections.defaultdict(list)
    for v in M.classes.values():
        for n, t, imp in v['im']: fname[imp].append('-[%s %s]' % (v['name'], n))
        for n, t, imp in v['cm']: fname[imp].append('+[%s %s]' % (v['name'], n))
    for c in M.cats:
        for n, t, imp in c['im']: fname[imp].append('-[%s %s]（分类 %s）' % (c['cls'], n, c['name']))
        for n, t, imp in c['cm']: fname[imp].append('+[%s %s]（分类 %s）' % (c['cls'], n, c['name']))
    for st, api, kind, cls, sel, imp, types in T['methods']: fname[int(imp)].append('%s[%s %s]（%s 时注册）' % (kind, cls, sel, st))
    hooks = [(st, (cls[3:-1].strip() if cls.startswith('? (') and cls.endswith(')') else cls), sel, imp, note) for st, cls, sel, imp, note in T['hooks']]   # '? (X)' = class named at run time
    pickle.dump({off: n for off, n in fname.items()}, open(os.path.join(DEC, 'fnames.pkl'), 'wb'))
    for st, cls, sel, imp, note in hooks: fname[int(imp)].append('挂钩 %s' % (('%s[%s]' % (cls, sel)) if cls != 'FUNCTION' else 'C 函数 ' + sel))
    def name_of(off): return ' ; '.join(dict.fromkeys(fname.get(off, [])))
    # ---- 1 classes
    dyn = collections.Counter(m[3] for m in T['methods'])
    rows = []
    for v in sorted(M.classes.values(), key=lambda v: v['name']):
        n = v['name']; sup = M.classes[v['sup']]['name'] if v['sup'] in M.classes else M.ext(v['sup'])
        rows.append((n, sup or '', v['size'], len(v['im']), len(v['cm']), len(v['iv']), len(v['prot']), len(v['ip']) + len(v['cp']), len(M.catof.get(n, [])), dyn.get(n, 0), v['start']))
    tsv('类.tsv', ['类名', '父类', '实例大小', '自有实例方法数', '自有类方法数', '成员变量数', '协议数', '属性数', '分类数', '动态注册的方法数', '实例变量起始偏移'], rows)
    # ---- 2 methods
    mrows = []
    for v in sorted(M.classes.values(), key=lambda v: v['name']):
        for n, t, imp in sorted(v['im']): mrows.append((v['name'], '-', n, t, '%x' % imp, '自有方法表', ''))
        for n, t, imp in sorted(v['cm']): mrows.append((v['name'], '+', n, t, '%x' % imp, '自有方法表', ''))
    for c in sorted(M.cats, key=lambda c: (c['cls'] or '', c['name'] or '')):
        for n, t, imp in sorted(c['im']): mrows.append((c['cls'], '-', n, t, '%x' % imp, '分类', c['name']))
        for n, t, imp in sorted(c['cm']): mrows.append((c['cls'], '+', n, t, '%x' % imp, '分类', c['name']))
    tsv('方法.tsv', ['类名', '类型', '方法名', '类型编码', '函数偏移', '来源', '分类名'], mrows)
    static = {(r[0], r[1], r[2]) for r in mrows}
    # ---- 3 dynamic methods
    drows = []
    for st, api, kind, cls, sel, imp, types in T['methods']:
        f = F.get(int(imp), {})
        drows.append((st, api, kind, cls, sel, types, '%x' % int(imp), '原有方法被替换' if (cls, kind, sel) in static else '新增方法',
                      join([t for _, t in f.get('strings', [])], 8), join(f.get('classes', []), 8)))
    tsv('动态注册的方法.tsv', ['注册阶段', '调用的接口', '类型', '类名', '方法名', '类型编码', '函数偏移', '与原有方法表的关系', '函数引用的字符串', '函数引用的类'], drows)
    # ---- 4 properties, ivars
    prow = []; irow = []
    for v in sorted(M.classes.values(), key=lambda v: v['name']):
        for n, at in v['ip']: prow.append((v['name'], n, at, '自有', ''))
        for n, at in v['cp']: prow.append((v['name'], n, at, '类属性', ''))
        for n, t, off, size in v['iv']: irow.append((v['name'], n, t, '' if off is None else off, size))
    for c in M.cats:
        for n, at in c['ip']: prow.append((c['cls'], n, at, '分类', c['name']))
    for st, cls, name, cnt in T['props']: prow.append((cls, name, '', '运行时添加 class_addProperty', st))
    tsv('属性.tsv', ['类名', '属性名', '属性描述', '来源', '分类名或阶段'], prow)
    tsv('成员变量.tsv', ['类名', '成员变量名', '类型编码', '偏移', '大小'], irow)
    # ---- 5 categories
    tsv('分类.tsv', ['分类名', '所属类', '所属类是', '实例方法数', '类方法数', '属性数'],
        [(c['name'], c['cls'], '插件自己的类' if c['cls'] in M.byname else '微信或系统的类', len(c['im']), len(c['cm']), len(c['ip'])) for c in sorted(M.cats, key=lambda c: (c['cls'] or '', c['name'] or ''))])
    # ---- 6 hooks
    hrows = []
    for st, cls, sel, imp, note in hooks:
        f = F.get(int(imp), {})
        if cls == 'FUNCTION': way, k80, k81 = 'MSHookFunction', '', ''
        else:
            way = 'method_setImplementation' if note == 'method_setImplementation' else 'MSHookMessageEx'
            if note == 'NO-OLD-POINTER': way += '（没有保存原函数）'
            k80 = exists(L0, cls, sel) if a.maps else ''; k81 = exists(L1, cls, sel) if a.maps else ''
        hrows.append((cls, sel, '%x' % int(imp), st, way, k80, k81, join([t for _, t in f.get('strings', [])], 8), join(f.get('classes', []), 8)))
    hrows.sort(key=lambda r: (r[0], r[1]))
    tsv('挂钩.tsv', ['被挂钩的类', '被挂钩的方法', '插件里的替换函数偏移', '注册阶段', '挂钩方式', '%s 里的类型' % L0, '%s 里的类型' % L1, '替换函数引用的字符串', '替换函数引用的类'], hrows)
    g = collections.OrderedDict()
    for r in hrows:
        if r[0] == 'FUNCTION': continue
        g.setdefault(r[0], []).append(r)
    tsv('挂钩_按类汇总.tsv', ['被挂钩的类', '挂钩数', '被挂钩的方法', '%s 里已经没有的方法' % L1, '替换函数引用的字符串'],
        [(c, len(rs), join([r[1] for r in rs], 40), join([r[1] for r in rs if r[6] == '无'], 40), join(dict.fromkeys(t for r in rs for t in r[7].split(' | ') if t and not t.startswith('…')), 25)) for c, rs in g.items()])
    # ---- 7 settings accessors (HBConfigUtil ...)
    srows = []
    callers = collections.Counter()
    for (cls, kind), d in reg.items():
        for sel in d: callers[sel] += 0
    for (cls, kind), d in sorted(reg.items()):
        if kind != 'C' or cls not in M.byname: continue
        for sel, imp in sorted(d.items()):
            f = F.get(int(imp))
            if not f: continue
            hit = [(DEFAULTS[s], s) for s in f['selectors'] if s in DEFAULTS]
            if not hit: continue
            typ = hit[0][0][0]; rw = hit[0][0][1]
            srows.append((cls, sel, key_of(sel), typ, rw, join([x[1] for x in hit], 6), '%x' % int(imp)))
    tsv('设置项.tsv', ['类名', '访问器方法', 'NSUserDefaults 里的键', '值类型', '读或写', '用到的 NSUserDefaults 方法', '函数偏移'], srows)
    # ---- 8 function index
    frows = []
    for lo, f in sorted(F.items()):
        strs = [t for _, t in f['strings']]; cs = [t for _, t in f['cstrings']]
        frows.append(('%x' % lo, f['size'], name_of(lo), join(sorted(dict.fromkeys(f['classes'])), 20), join(strs, 20), join(cs, 20), join(f['selectors'], 40),
                      join(f['imports'], 30), join(['%x:%s' % (c, name_of(c) or '匿名') for c in f['callees']], 20), join(['%x' % b for b in f['blocks']], 10)))
    tsv('函数索引.tsv', ['函数偏移', '大小', '名称', '引用的类', '引用的字符串', '引用的 C 字符串', '用到的方法选择器', '调用的导入函数', '调用或取地址的插件函数', '块'], frows)
    print('classes %d, categories %d, static methods %d, dynamic methods %d, hooks %d, properties %d, ivars %d, settings accessors %d, functions %d' % (
        len(rows), len(M.cats), len(mrows), len(drows), len(hrows), len(prow), len(irow), len(srows), len(frows)))
    if a.maps:
        gone = [(r[0], r[1], r[6]) for r in hrows if r[0] != 'FUNCTION' and r[6] == '无']
        print('hooks: class not in the %s map: %d ; method missing in %s: %d ; in %s: %d' % (
            L1, sum(1 for r in hrows if r[0] != 'FUNCTION' and r[6] == '类不在表里'), L0, sum(1 for r in hrows if r[0] != 'FUNCTION' and r[5] == '无'), L1, len(gone)))
        for c, s, k in gone[:40]: print('   missing in %s: %s / %s' % (L1, c, s))
