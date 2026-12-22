"""Differences between two WeChat builds at the ObjC level, from the class -> selector maps made by objcmap.py.
usage: wechat_diff.py --old <objcmap_A.tsv> --new <objcmap_B.tsv> --out <dir> [--labels 8.0.80 8.0.81]

Input rows: ClassName<TAB>I|C<TAB>selector (no header; inherited methods included; UTF-8).
Streams both files (no large in-memory sets): classes are collected per file, rows are compared with a sort-merge
on the whole line, so equal (class, kind, selector) triples cancel out and what remains is added / removed.

Output (in --out):
  类_仅旧版有.tsv        classes only in the old build
  类_仅新版有.tsv        classes only in the new build
  方法_仅旧版有.tsv      rows of classes present in both builds whose method the new build no longer has
  方法_仅新版有.tsv      rows of classes present in both builds that are new
  汇总.md                counts and top lists (all numbers computed here)"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, argparse, collections, tempfile, subprocess, time

def classes_of(path):
    c = set(); bad = 0
    with open(path, 'rb') as f:
        for line in f:
            p = line.rstrip(b'\n').split(b'\t')
            if len(p) != 3: bad += 1; continue
            c.add(p[0])
    return c, bad

def sorted_copy(path, tmpdir, tag):
    """LC_ALL=C sort -u: byte order, duplicates removed; returns the file name and the number of rows"""
    out = os.path.join(tmpdir, tag + '.sorted')
    subprocess.run(['bash', '-c', 'LC_ALL=C sort -u < "$1" > "$2"', '_', path, out], check=True)
    with open(out, 'rb') as f: n = sum(1 for _ in f)
    return out, n

def merge(a, b):
    """yield ('-', line) / ('+', line) for lines only in a / only in b; two sorted inputs"""
    fa, fb = open(a, 'rb'), open(b, 'rb')
    x, y = fa.readline(), fb.readline()
    while x or y:
        if not y: yield '-', x; x = fa.readline()
        elif not x: yield '+', y; y = fb.readline()
        elif x == y: x = fa.readline(); y = fb.readline()
        elif x < y: yield '-', x; x = fa.readline()
        else: yield '+', y; y = fb.readline()
    fa.close(); fb.close()

def prefix(c):
    """class-name stem used for grouping: leading capital letters (2-4) followed by a lower-case letter or end"""
    letters = []
    for ch in c:
        if ch.isupper(): letters.append(ch)
        else: break
    L = ''.join(letters)
    if not L: return '(其他)'
    if L.isalpha() and L.isupper() and c[len(L):len(L) + 1].islower(): return L
    return '(其他)' if len(L) > 4 else L

def table(rows, head):
    out = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for r in rows: out.append('| ' + ' | '.join(str(x).replace('|', '\\|') for x in r) + ' |')
    return '\n'.join(out)

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old', required=True); ap.add_argument('--new', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--labels', nargs=2, default=['旧版', '新版'])
    ap.add_argument('--top', type=int, default=30)
    a = ap.parse_args(); LO, LN = a.labels; t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='wcp-diff.')
    cold, badold = classes_of(a.old); cnew, badnew = classes_of(a.new)
    common = cold & cnew
    sold, nold = sorted_copy(a.old, tmp, 'old'); snew, nnew = sorted_copy(a.new, tmp, 'new')
    print('rows %s: %d (skipped %d malformed)  %s: %d (skipped %d)' % (LO, nold, badold, LN, nnew, badnew))
    onlyold = open(os.path.join(a.out, '方法_仅旧版有.tsv'), 'wb'); onlynew = open(os.path.join(a.out, '方法_仅新版有.tsv'), 'wb')
    gone = collections.Counter(); added = collections.Counter(); rows_old = collections.Counter(); rows_new = collections.Counter()
    for c in cold: pass
    for sign, line in merge(sold, snew):
        cls = line.split(b'\t', 1)[0]
        if sign == '-':
            if cls in common:
                onlyold.write(line); gone[cls] += 1
        else:
            if cls in common:
                onlynew.write(line); added[cls] += 1
    onlyold.close(); onlynew.close()
    for p, cnt in ((a.old, rows_old), (a.new, rows_new)):
        with open(p, 'rb') as f:
            for line in f:
                p2 = line.split(b'\t', 1)
                if len(p2) == 2: cnt[p2[0]] += 1
    with open(os.path.join(a.out, '类_仅旧版有.tsv'), 'w', encoding='utf-8') as f:
        for c in sorted(cold - cnew): f.write(c.decode('utf-8', 'replace') + '\n')
    with open(os.path.join(a.out, '类_仅新版有.tsv'), 'w', encoding='utf-8') as f:
        for c in sorted(cnew - cold): f.write(c.decode('utf-8', 'replace') + '\n')
    gclasses, aclasses = sorted(cold - cnew), sorted(cnew - cold)
    gp = collections.Counter(prefix(c.decode('utf-8', 'replace')) for c in gclasses)
    apc = collections.Counter(prefix(c.decode('utf-8', 'replace')) for c in aclasses)
    tot_gone, tot_added = sum(gone.values()), sum(added.values())
    md = []
    md.append('# 微信 %s 与 %s 的类和方法差异\n' % (LO, LN))
    md.append('数据来自两份「类 → 方法」表（`tools/static/objcmap.py` 解析主程序得到，包含分类和继承来的方法）。只在两版都存在的类之间比较方法；类的消失和新增单独列出。\n')
    md.append('## 总数\n')
    md.append(table([[LO, len(cold), nold], [LN, len(cnew), nnew], ['两版共有', len(common), '—'], ['只在%s' % LO, len(gclasses), '—'], ['只在%s' % LN, len(aclasses), '—']],
                    ['范围', '类数', '方法行数（去重）']))
    md.append('\n共有类里：%s 有而 %s 没有的方法行 **%d**，%s 新增的方法行 **%d**。\n' % (LO, LN, tot_gone, LN, tot_added))
    md.append('## 消失方法最多的前 %d 个类\n' % a.top)
    md.append(table([[c.decode('utf-8', 'replace'), n, rows_old[c]] for c, n in gone.most_common(a.top)], ['类名', '消失的方法行', '该类在 %s 的方法行' % LO]))
    md.append('\n## 新增方法最多的前 %d 个类\n' % a.top)
    md.append(table([[c.decode('utf-8', 'replace'), n, rows_new[c]] for c, n in added.most_common(a.top)], ['类名', '新增的方法行', '该类在 %s 的方法行' % LN]))
    md.append('\n## 只在 %s 有的类：按类名开头分组（前 %d 组）\n' % (LO, a.top))
    md.append(table([[k, v] for k, v in gp.most_common(a.top)], ['类名开头', '类数']))
    md.append('\n## 只在 %s 有的类：按类名开头分组（前 %d 组）\n' % (LN, a.top))
    md.append(table([[k, v] for k, v in apc.most_common(a.top)], ['类名开头', '类数']))
    md.append('\n## 怎么重新生成\n')
    md.append('```sh\n# 在 docs/黄白助手分析 目录下\n# 1) 解析两个版本的微信主程序，得到「类 → 方法」表（每个约 15 秒）\nPY=tools/.venv/bin/python\n$PY -I tools/static/objcmap.py <微信8.0.80主程序> data/compare/objcmap_8.0.80.tsv\n$PY -I tools/static/objcmap.py <微信8.0.81主程序> data/compare/objcmap_8.0.81.tsv\n# 2) 比对\n$PY -I tools/static/wechat_diff.py --old data/compare/objcmap_8.0.80.tsv --new data/compare/objcmap_8.0.81.tsv --out 微信80-81差异 --labels 8.0.80 8.0.81\n```\n')
    md.append('本次实际命令：\n')
    md.append('```sh\n%s -I %s --old %s --new %s --out %s --labels %s %s\n```\n' % (sys.executable, os.path.abspath(__file__), a.old, a.new, a.out, LO, LN))
    md.append('耗时 %.0f 秒。解析时跳过的格式不对的行：%s %d 行，%s %d 行。\n' % (time.time() - t0, LO, badold, LN, badnew))
    open(os.path.join(a.out, '汇总.md'), 'w', encoding='utf-8').write('\n'.join(md))
    print('classes %s %d, %s %d, common %d, only %s %d, only %s %d; methods of common classes: gone %d, added %d; %.0fs'
          % (LO, len(cold), LN, len(cnew), len(common), LO, len(gclasses), LN, len(aclasses), tot_gone, tot_added, time.time() - t0))
    for f in sorted(os.listdir(a.out)):
        p = os.path.join(a.out, f)
        if f.endswith('.tsv'):
            with open(p, 'rb') as fh: print('  %-24s %d rows' % (f, sum(1 for _ in fh)))
    subprocess.run(['rm', '-rf', tmp])
