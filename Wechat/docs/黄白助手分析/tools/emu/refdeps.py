"""Check what the plugin uses of WeChat against two WeChat builds.
Inputs: the function index (classes / selectors / strings each plugin function uses), the hook table, and the
class -> selector maps and class -> ivar maps of the two builds (tools/static/objcmap.py, objcivars.py).
Outputs (in 微信80-81差异/):
  插件引用的类_对照.tsv          every class name the plugin looks up: present in old / new build
  插件引用的方法_旧版有新版没有.tsv  (class, selector) the plugin uses that the new build no longer has (old build had it)
  插件引用的成员变量_旧版有新版没有.tsv same for member variables the plugin reads by name (KVC / runtime ivar APIs)
  插件依赖对照.md                summary
A (class, selector) pair is "used by the plugin" when one plugin function looks up that class and loads that
selector; receivers are not tracked, so the method list is a superset — only pairs that disappeared between the
builds are reported, which keeps it small.
usage: refdeps.py --selmaps <old.tsv> <new.tsv> --ivarmaps <old.tsv> <new.tsv> --labels 8.0.80 8.0.81"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, re, pickle, collections, argparse, difflib

IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
IVARISH = re.compile(r'^_?[a-z]{1,5}_[A-Za-z0-9_]{2,}$')
KVC = ('valueForKey:', 'setValue:forKey:', 'valueForKeyPath:', 'setValue:forKeyPath:', 'object_getInstanceVariable', 'object_setInstanceVariable',
       'class_getInstanceVariable', 'object_getIvar', 'object_setIvar', 'ivar_getOffset', 'object_getClassVariable', 'class_getClassVariable', 'object_setIvarWithStrongDefault')

def classes_of(path):
    c = set()
    with open(path, 'rb') as f:
        for line in f: c.add(line.split(b'\t', 1)[0].decode('utf-8', 'replace'))
    return c

def filtered(path, keep):
    """class -> set('I:sel' ...) keeping only classes in `keep`"""
    d = collections.defaultdict(set)
    with open(path, 'rb') as f:
        for line in f:
            c, k, s = line.rstrip(b'\n').split(b'\t', 2); c = c.decode('utf-8', 'replace')
            if c in keep: d[c].add(k.decode() + ':' + s.decode('utf-8', 'replace'))
    return d

def filtered_iv(path, keep):
    d = collections.defaultdict(set)
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            p = line.split('\t')
            if p[0] in keep: d[p[0]].add(p[1])
    return d

def tsv(path, head, rows):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\t'.join(head) + '\n')
        for r in rows: f.write('\t'.join(str(x).replace('\t', ' ') for x in r) + '\n')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--selmaps', nargs=2, required=True); ap.add_argument('--ivarmaps', nargs=2, required=True)
    ap.add_argument('--labels', nargs=2, default=['旧版', '新版']); a = ap.parse_args(); L0, L1 = a.labels
    OUT = os.path.join(ROOT, '微信80-81差异')
    F = pickle.load(open(os.path.join(DEC, 'findex.pkl'), 'rb')); names = pickle.load(open(os.path.join(DEC, 'fnames.pkl'), 'rb'))
    def nm(off): return names.get(off) or 'sub_%x' % off
    import csv
    hooks = list(csv.DictReader(open(os.path.join(ROOT, '类和方法', '挂钩.tsv'), encoding='utf-8'), delimiter='\t'))
    # ---- 1 classes
    use = collections.defaultdict(list)                     # class name -> functions
    for lo, f in F.items():
        for c in f['classes']:
            if len(use[c]) < 8: use[c].append(lo)
    for r in hooks:
        c = r['被挂钩的类']
        if c and IDENT.match(c) and len(use[c]) < 8: use[c].append(int(r['插件里的替换函数偏移'], 16))
    call = sorted(collections.Counter(c for f in F.values() for c in f['classes']).items(), key=lambda kv: -kv[1])
    c80, c81 = classes_of(a.selmaps[0]), classes_of(a.selmaps[1]); allc = c80 | c81
    idents = [c for c in use if IDENT.match(c)]
    fixed = {}                                              # garbled name -> best-fitting real class
    for c in use:
        if IDENT.match(c): continue
        base = re.sub(r'[^\x20-\x7e]', '\ufffd', c); base = re.sub(r'[^\x00-\x7f]+', '', base).strip()
        if len(base) < 5: continue
        cand = [x for x in difflib.get_close_matches(base, (y for y in allc if abs(len(y) - len(base)) <= 1), n=3, cutoff=0.8)]
        if len(cand) == 1 or (len(cand) > 1 and cand[0] != cand[1]): fixed[c] = cand[0]
    wx = sorted(set(idents) | set(fixed.values()) | {r['被挂钩的类'] for r in hooks if IDENT.match(r['被挂钩的类'] or '')} & allc)
    wx = [c for c in wx if c in allc]
    rows = []
    for c in sorted(use, key=lambda c: (-len(use[c]), c)):
        real = fixed.get(c, c) if IDENT.match(c) else fixed.get(c)
        p80, p81 = (('Y' if (real or c) in c80 else 'N'), ('Y' if (real or c) in c81 else 'N'))
        tag = '名称没解对' if not IDENT.match(c) else ('不是微信的类（系统库或其他插件）' if (real or c) not in allc else '微信的类')
        if real and real != c: tag += '；按相近的类名推断为 %s' % real
        rows.append((c, sum(1 for f in F.values() if c in f['classes']), p80, p81, tag, ' ; '.join('%x %s' % (lo, nm(lo)) for lo in use[c][:5])))
    tsv(os.path.join(OUT, '插件引用的类_对照.tsv'), ['类名', '引用它的函数数', '%s 有' % L0, '%s 有' % L1, '说明', '引用它的函数（最多 5 个）'], rows)
    stat = dict(total=len(use), ident=len(idents), wechat=len(wx), gone=[c for c in wx if c not in c81], new=[c for c in wx if c not in c80])
    # ---- 2 selectors
    need = set(wx) | {c for c in fixed.values() if c in allc}
    m80, m81 = filtered(a.selmaps[0], need), filtered(a.selmaps[1], need)
    v80, v81 = filtered_iv(a.ivarmaps[0], need), filtered_iv(a.ivarmaps[1], need)
    def has(m, c, s): return ('I:' + s) in m[c] or ('C:' + s) in m[c]
    miss = collections.defaultdict(list); total_pairs = set(); used = set()
    for lo, f in F.items():
        cs = [fixed.get(c, c) for c in f['classes'] if (fixed.get(c, c) in need)]
        if not cs: continue
        for c in cs:
            for s in f['selectors']:
                if has(m80, c, s): used.add((c, s))
                if has(m80, c, s) and not has(m81, c, s):     # on the class in the old build, gone from it in the new build
                    if len(miss[(c, s)]) < 8: miss[(c, s)].append(lo)
    mrows = [(c, s, '调用', ' ; '.join('%x %s' % (lo, nm(lo)) for lo in fs)) for (c, s), fs in sorted(miss.items())]
    hm = [(r['被挂钩的类'], r['被挂钩的方法'], '挂钩子（替换这个方法）', '%x %s' % (int(r['插件里的替换函数偏移'], 16), nm(int(r['插件里的替换函数偏移'], 16))))
          for r in hooks if r['被挂钩的类'] != 'FUNCTION' and r['被挂钩的类'] in need and r['%s 里的类型' % L1] == '无' and r['%s 里的类型' % L0] != '无']
    tsv(os.path.join(OUT, '插件引用的方法_旧版有新版没有.tsv'), ['类名', '方法名', '用途', '引用它的插件函数'], sorted(mrows) + sorted(hm))
    # ---- 3 ivars by name
    imiss = {}
    for lo, f in F.items():
        if not any(k in f['selectors'] or k in f['imports'] for k in KVC): continue
        cs = [fixed.get(c, c) for c in f['classes'] if fixed.get(c, c) in need]
        keys = [t for _, t in f['strings']] + [t for _, t in f['cstrings']]
        for k in keys:
            if not IVARISH.match(k): continue
            for c in cs:
                if k in v80[c] and k not in v81[c]: imiss.setdefault((c, k), []).append(lo)
    tsv(os.path.join(OUT, '插件引用的成员变量_旧版有新版没有.tsv'), ['类名', '成员变量', '引用它的插件函数'],
        [(c, k, ' ; '.join('%x %s' % (lo, nm(lo)) for lo in sorted(set(fs)))) for (c, k), fs in sorted(imiss.items())])
    # ---- 4 summary
    md = ['# 插件对微信的依赖在 %s 和 %s 里的对照\n' % (L0, L1)]
    md.append('数据来源：`tools/emu/findex.py`（插件每个函数引用了哪些类、方法选择器、字符串）、`类和方法/挂钩.tsv`、两版微信的类表（`objcmap.py`）和成员变量表（`objcivars.py`）。\n')
    md.append('## 类\n')
    md.append('| 项目 | 数量 |\n|---|---|')
    md.append('| 插件用 `objc_getClass` / `NSClassFromString` / 类引用查过的类名（去重） | %d |' % stat['total'])
    md.append('| 其中名称格式正常的 | %d |' % stat['ident'])
    md.append('| 属于微信的类 | %d |' % stat['wechat'])
    md.append('| 微信的类里，%s 没有的 | %d |' % (L1, len(stat['gone'])))
    md.append('| 微信的类里，%s 没有的 | %d |' % (L0, len(stat['new'])))
    if stat['gone']: md.append('\n%s 里已经没有的类：%s\n' % (L1, '、'.join(stat['gone'])))
    md.append('\n## 方法\n')
    md.append('插件用到的「微信类 + 方法」组合共 **%d** 对（某函数查了类 C 并用到方法选择器 S，且 %s 的 C 上有 S）。其中 %s 的 C 上已经没有的：**%d 对**（接收者没有逐条追踪，是超集，见 TSV 里的函数）。被插件直接挂钩、%s 有而 %s 没有的方法 %d 个。\n' % (len(used), L0, L1, len(mrows), L0, L1, len(hm)))
    md.append('\n## 成员变量\n')
    md.append('插件用 `valueForKey:` 等按名字读写的成员变量名里，%s 有而 %s 没有的：**%d 个**。\n' % (L0, L1, len(imiss)))
    md.append('\n## 怎么重新生成\n')
    md.append('```sh\n# 在 docs/黄白助手分析 目录下\nPY=tools/.venv/bin/python\n$PY -I tools/static/objcmap.py <微信%s主程序> data/compare/objcmap_%s.tsv\n$PY -I tools/static/objcmap.py <微信%s主程序> data/compare/objcmap_%s.tsv\n$PY -I tools/static/objcivars.py <微信%s主程序> data/compare/objcivars_%s.tsv\n$PY -I tools/static/objcivars.py <微信%s主程序> data/compare/objcivars_%s.tsv\n$PY -I tools/emu/findex.py && $PY -I tools/emu/export_meta.py --maps data/compare/objcmap_%s.tsv data/compare/objcmap_%s.tsv --labels %s %s\n$PY -I tools/emu/refdeps.py --selmaps data/compare/objcmap_%s.tsv data/compare/objcmap_%s.tsv --ivarmaps data/compare/objcivars_%s.tsv data/compare/objcivars_%s.tsv --labels %s %s\n```\n' % (
        L0, L0, L1, L1, L0, L0, L1, L1, L0, L1, L0, L1, L0, L1, L0, L1, L0, L1))
    open(os.path.join(OUT, '插件依赖对照.md'), 'w', encoding='utf-8').write('\n'.join(md))
    print('class names used: %d (identifier-shaped %d, WeChat %d; gone in %s %d, new in %s %d; garbled fixed: %d)' % (stat['total'], stat['ident'], stat['wechat'], L1, len(stat['gone']), L0, len(stat['new']), len(fixed)))
    print('(class, selector) pairs used by the plugin: %d; present in %s and missing in %s: %d (+ %d hooked methods)' % (len(used), L0, L1, len(mrows), len(hm)))
    for (c, s), fs in sorted(miss.items())[:60]: print('   %s / %s   in %s' % (c, s, ' ; '.join('%x %s' % (lo, nm(lo)) for lo in fs[:2])))
    print('ivars by name present in %s and missing in %s: %d' % (L0, L1, len(imiss)))
    for (c, k), fs in sorted(imiss.items())[:20]: print('   %s / %s   in %s' % (c, k, ' ; '.join('%x %s' % (lo, nm(lo)) for lo in sorted(set(fs))[:2])))
    print('garbled names:', fixed)
