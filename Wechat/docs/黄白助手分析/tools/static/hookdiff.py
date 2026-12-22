"""Compare class->selector maps of two WeChat builds, restricted to selectors the plugin references.
usage: hookdiff.py <map_old.tsv> <map_new.tsv> <plugin_strings.txt>"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, re, collections
def load(path):
    d = {}
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            c, k, s = line.rstrip('\n').split('\t', 2)
            d.setdefault(sys.intern(c), set()).add(sys.intern(k + ':' + s))
    return d
old, new = load(sys.argv[1]), load(sys.argv[2])
plug = set(l.rstrip('\n') for l in open(sys.argv[3], encoding='utf-8', errors='replace'))
print('classes: old %d, new %d | only in old: %d, only in new: %d' % (len(old), len(new), len(set(old) - set(new)), len(set(new) - set(old))))
def selname(x): return x[2:]
decl_old = collections.Counter(); decl_new = collections.Counter()
for c in old:
    for x in old[c]: decl_old[selname(x)] += 1
for c in new:
    for x in new[c]: decl_new[selname(x)] += 1
# --- Q1: the two message hooks the plugin references
for s in ('AsyncOnAddMsg:MsgWrap:', 'onNewSyncAddMessage:'):
    a = sorted(c for c in old if ('I:' + s) in old[c]); b = sorted(c for c in new if ('I:' + s) in new[c])
    print('\n[%s] responds-to count: old %d, new %d | only old: %s | only new: %s' % (s, len(a), len(b), [c for c in a if c not in new][:8], [c for c in b if c not in old][:8]))
    print('   messaging-related classes responding in NEW: %s' % [c for c in b if re.search(r'Message|Msg|Session|Chat', c)][:14])
# --- Q2: plugin-referenced selectors lost on classes that still exist, plus vanished classes
S = {s for s in decl_old if s in plug}
print('\nplugin strings that are WeChat selectors in the old build: %d' % len(S))
lost = collections.defaultdict(list)      # selector -> classes (still present in new) that no longer respond
gone = collections.defaultdict(list)      # selector -> classes that vanished entirely
for c, sels in old.items():
    for x in sels:
        s = selname(x)
        if s not in S: continue
        if c not in new: gone[x].append(c)
        elif x not in new[c]: lost[x].append(c)
msg = re.compile(r'Message|Msg|Session|Chat|Room|Group|Contact|Music|AppMsg|Xml|WCTableView|BaseMsg', re.I)
print('lost pairs on surviving classes: %d selectors, %d pairs | on vanished classes: %d selectors, %d pairs' % (len(lost), sum(map(len, lost.values())), len(gone), sum(map(len, gone.values()))))
print('\n--- lost (class still exists, no longer responds) where the class or selector looks messaging/music related:')
rows = []
for x, cs in lost.items():
    hit = [c for c in cs if msg.search(c)]
    if hit or msg.search(x): rows.append((x, hit or cs[:6], len(cs)))
for x, cs, n in sorted(rows, key=lambda r: (-len(r[1]), r[0]))[:45]:
    print('  %-52s %3d classes, e.g. %s' % (x[:52], n, ', '.join(cs[:5])[:150]))
print('\n--- selectors whose responding classes ALL vanished or were renamed (selector still exists on other classes or not at all):')
cnt = 0
for x, cs in sorted(gone.items(), key=lambda kv: -len(kv[1])):
    remaining = sum(1 for c in new if x in new[c])
    if remaining <= 2 and len(decl_old and []) == 0:
        pass
    if remaining == 0 or (len(cs) >= 2 and remaining <= 1):
        cnt += 1
        if cnt <= 40: print('  %-50s vanished classes: %s | still responds in new: %d' % (x[:50], ', '.join(sorted(cs)[:4])[:130], remaining))
print('  (total such selectors: %d)' % cnt)
