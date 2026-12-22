"""Score a decrypted image against the emulated ground truth. usage: checkdec.py <image.dylib> [writes.pkl]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, pickle
truth = pickle.load(open(DEC + '/truth.pkl', 'rb'))
start = open(DEC + '/HB.emulated.dylib', 'rb').read()
img = open(sys.argv[1], 'rb').read()
wr = pickle.load(open(sys.argv[2], 'rb')) if len(sys.argv) > 2 else None
wrote = {}
if wr:
    for w in wr:
        src, dst, size, key = w[:4]
        for k in range(size): wrote[dst + k] = (img[dst + k] if dst + k < len(img) else None)
ok = miss = wrong = same = 0; bad = []
for a, v in truth.items():
    if a in wrote:
        if wrote[a] == v: ok += 1
        else: wrong += 1; bad.append(a)
    elif start[a] == v: same += 1          # unchanged by the run as well (flag etc.)
    else: miss += 1
print('truth bytes %d: explained+right %d, explained+wrong %d, not written but identical to start %d, missed %d' % (len(truth), ok, wrong, same, miss))
if bad: print('wrong at', ' '.join('%x' % a for a in bad[:12]))
