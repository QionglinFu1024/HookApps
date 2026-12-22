"""Run the plugin's constructors, their deferred blocks and +initialize methods under emulation with a fake Objective-C runtime.
Outputs in data/dec/: hooks.tsv, methods.tsv, props.tsv, msgs.tsv, HB.emulated.dylib (image after the run)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, time, struct, collections, re
sys.path.insert(0, EMU); from hbemu import *
import rt
E, T = rt.build(); uc = E.uc
hooks, methods, props, msgs, deferred, stage = T['hooks'], T['methods'], T['props'], T['msgs'], T['deferred'], T['stage']
def report(tag, f, r):
    if not r['err']: return
    ft = r.get('fault') or {}
    try: ctx = E.dis(ft.get('pc', 0) - BASE, 3, 4) if ft.get('pc') else []
    except UcError: ctx = []
    print('%s 0x%x: %s | %s 0x%x size %d value 0x%x | lr 0x%x | %s | hooks so far %d' % (tag, f, r['err'], ft.get('access'), ft.get('address', 0), ft.get('size', 0), ft.get('value', 0),
          (ft.get('lr', 0) - BASE) if ft.get('lr', 0) > BASE else ft.get('lr', 0), ' ; '.join(ctx)[:300], len(hooks)))
orig = {s: E.data(s)[0] for s in ('__data', '__const')}
for i, f in enumerate(E.inits):
    stage[0] = 'ctor%d' % i
    report('init[%d]' % i, f, E.run(f, args=(0, 0, 0), count=200_000_000, timeout=60))
for k, (st, kind, inv) in enumerate(list(deferred)):
    stage[0] = 'block%d (%s in %s)' % (k, kind, st)
    if inv: report('block[%d]' % k, inv, E.run(inv, args=(0,), count=200_000_000, timeout=60))
inits = [(l.split('\t')[2], int(l.split('\t')[4], 16)) for l in open(CMP + '/hb_methods.tsv', encoding='utf-8', errors='replace') if l.split('\t')[3].strip() == 'initialize']
for cls, imp in inits:
    stage[0] = '+initialize ' + cls
    report(stage[0], imp, E.run(imp, args=(0, 0), count=200_000_000, timeout=60))
img = bytearray(E.raw)
for name, vmaddr, vmsize, fileoff, filesize in E.segs:
    if filesize: img[fileoff:fileoff + filesize] = bytes(uc.mem_read(BASE + vmaddr, filesize))
open(DEC + '/HB.emulated.dylib', 'wb').write(img)
def dump(name, rows):
    with open(DEC + '/%s.tsv' % name, 'w', encoding='utf-8') as f:
        for r in rows: f.write('\t'.join('' if v is None else str(v) for v in r) + '\n')
dump('hooks', hooks); dump('methods', methods); dump('props', props); dump('msgs', msgs); dump('deferred', deferred)
print('hooks %d | methods %d | props/ivars %d | messages %d | deferred blocks %d' % (len(hooks), len(methods), len(props), len(msgs), len(deferred)))
print('other imports called:', ', '.join('%s×%d' % (k, v) for k, v in sorted(E.calls.items(), key=lambda kv: -kv[1]) if k not in E.handlers)[:600])
for s, b0 in orig.items():
    b1 = E.data(s)[0]; print('%s: %d bytes changed' % (s, sum(1 for x, y in zip(b0, b1) if x != y)))
