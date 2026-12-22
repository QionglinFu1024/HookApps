"""Instruction-level trace of one plugin function run: every instruction executed (in order), calls, and reads of the
plugin's own global variables. usage: trace.py <scenario> <function offset hex> [max lines to print from the end]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, collections, importlib
sys.path.insert(0, EMU); import sim, scenarios
from hbemu import *
S = sim.Sim(); E = S.E; uc = E.uc
getattr(scenarios, sys.argv[1])(S)
off = int(sys.argv[2], 16); tail = int(sys.argv[3]) if len(sys.argv) > 3 else 150
tr = []; glo = []
def ch(uc, address, size, ud): tr.append(address - BASE)
def gh(uc, access, address, size, value, ud):
    glo.append((len(tr), address - BASE, int.from_bytes(bytes(uc.mem_read(address, size)), 'little')))
# the plugin's writable data (__data, __thread_vars, __bss, __common): 0x180cdb0 .. end of image
h1 = uc.hook_add(UC_HOOK_CODE, ch, begin=BASE, end=BASE + E.total - 1)
h2 = uc.hook_add(UC_HOOK_MEM_READ, gh, begin=BASE + 0x180cdb0, end=BASE + E.total - 1)
h3 = uc.hook_add(UC_HOOK_MEM_WRITE, gh, begin=BASE + 0x180cdb0, end=BASE + E.total - 1)
if len(sys.argv) > 4:
    a = json.loads(sys.argv[4]); args = tuple(S.coerce(x) for x in a)
else:
    mgr = S.newobj('CMessageMgr'); msg = S.newobj('CMessageWrap'); wrap = S.newobj('CMessageWrap')
    args = (mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap)
r = S.call(off, args=args)
uc.hook_del(h1); uc.hook_del(h2); uc.hook_del(h3)
print('%s 0x%x: %s | instructions executed: %d | global reads/writes: %d' % (sys.argv[1], off, r['err'] or 'returned', len(tr), len(glo)))
gl = collections.defaultdict(list)
for n, a, v in glo: gl[n].append((a, v))
dec = {}
def line(k):
    pc = tr[k]
    if pc not in dec:
        try: i = next(E.md.disasm(bytes(uc.mem_read(BASE + pc, 4)), BASE + pc)); dec[pc] = '%-7s %s' % (i.mnemonic, i.op_str)
        except StopIteration: dec[pc] = '?'
    return dec[pc]
out = []
for k in range(len(tr)):
    s = line(k)
    extra = ''
    if k + 1 < len(tr):
        nxt = tr[k + 1]
        if s.startswith(('bl ', 'blr')) or (s.startswith('b') and not s.startswith(('bfi', 'bic', 'bfm', 'bfxil', 'brk')) and ' ' in s and s.split()[0] in ('b', 'br') or s.split()[0].startswith('b.')):
            if nxt != tr[k] + 4: extra = '-> %x' % nxt
    for a, v in gl.get(k, []):
        extra += '  | global 0x%x = 0x%x' % (a, v)
    out.append('%6d %x: %-44s %s' % (k, tr[k], s, extra))
# compress: show calls / branches / globals, plus the last `tail` instructions
keys = [l for l in out if '->' in l or 'global' in l]
print('--- branches, calls and global accesses (%d):' % len(keys))
for l in keys[-400:]: print(l[:200])
print('--- last %d instructions:' % tail)
for l in out[-tail:]: print(l[:200])
open(DEC + '/trace_last.txt', 'w').write('\n'.join(out))
