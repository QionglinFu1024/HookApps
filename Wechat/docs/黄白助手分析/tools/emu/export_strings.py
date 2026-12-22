"""Export every string of the plugin to TSV files in 字符串/, with the functions that reference each one.
  全部字符串.tsv   constant NSStrings (record address, data address, encoding, text, valid?, referencing functions)
  C字符串.tsv      C strings referenced from code (class names, keys, format strings)
Source: data/dec/HB.emulated3.dylib (both string schemes decrypted) and data/dec/findex.pkl.
usage: export_strings.py"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, os, pickle, collections
_s.path.insert(0, EMU); import sim, stringstat

def clean(t): return t.replace('\t', ' ').replace('\n', '\\n').replace('\r', '')

if __name__ == '__main__':
    OUT = os.path.join(ROOT, '字符串'); os.makedirs(OUT, exist_ok=True)
    S = sim.Sim(); E = S.E
    img = open(os.path.join(DEC, 'HB.emulated3.dylib'), 'rb').read()
    F = pickle.load(open(os.path.join(DEC, 'findex.pkl'), 'rb'))
    names = pickle.load(open(os.path.join(DEC, 'fnames.pkl'), 'rb'))
    def nm(off): return names.get(off) or 'sub_%x' % off
    refs = collections.defaultdict(list); crefs = collections.defaultdict(list)
    for lo, f in F.items():
        for ad, t in f['strings']:
            if len(refs[ad]) < 12: refs[ad].append('%x %s' % (lo, nm(lo)))
        for ad, t in f['cstrings']:
            if len(crefs[ad]) < 12: crefs[ad].append('%x %s' % (lo, nm(lo)))
    recs = stringstat.records(E, img)
    nvalid = 0
    with open(os.path.join(OUT, '全部字符串.tsv'), 'w', encoding='utf-8') as fo:
        fo.write('记录地址\t数据地址\t编码\t长度\t文本\t是否完整有效\t引用它的函数\n')
        for rec, d, L, enc, t in recs:
            ok = stringstat.valid(img, d, L, enc == 'U16'); nvalid += ok
            fo.write('%x\t%x\t%s\t%d\t%s\t%s\t%s\n' % (rec, d, 'UTF-16' if enc == 'U16' else 'UTF-8', L, clean(t), '是' if ok else '否（还有字节没解出来，或本身不是文字）', ' ; '.join(refs.get(rec, []))))
    cnt = collections.Counter()
    with open(os.path.join(OUT, 'C字符串.tsv'), 'w', encoding='utf-8') as fo:
        fo.write('地址\t文本\t引用它的函数\n')
        seen = set()
        for lo, f in sorted(F.items()):
            for ad, t in f['cstrings']:
                if ad in seen: continue
                seen.add(ad); cnt['cstrings'] += 1
                fo.write('%x\t%s\t%s\n' % (ad, clean(t), ' ; '.join(crefs.get(ad, []))))
    print('constant NSStrings: %d (valid %d, invalid %d) ; C strings referenced from code: %d ; functions referencing strings: %d' % (
        len(recs), nvalid, len(recs) - nvalid, cnt['cstrings'], sum(1 for f in F.values() if f['strings'] or f['cstrings'])))
