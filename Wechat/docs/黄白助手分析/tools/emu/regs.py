"""Disassemble a range and show register values captured when each instruction executed in a scenario.
usage: regs.py <scenario> <function offset hex> <lo hex> <hi hex> [json args]"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys, struct, json
sys.path.insert(0, EMU); import sim, scenarios
from hbemu import *
S = sim.Sim(); E = S.E; uc = E.uc
getattr(scenarios, sys.argv[1])(S)
off = int(sys.argv[2], 16); lo = int(sys.argv[3], 16); hi = int(sys.argv[4], 16)
if len(sys.argv) > 5: args = tuple(S.coerce(x) for x in json.loads(sys.argv[5]))
else:
    mgr = S.newobj('CMessageMgr'); msg = S.newobj('CMessageWrap'); wrap = S.newobj('CMessageWrap')
    args = (mgr, S.selref('AsyncOnAddMsg:MsgWrap:'), msg, wrap)
caps = {}; hits = {}
def ch(uc, address, size, ud):
    k = address - BASE
    hits[k] = hits.get(k, 0) + 1
    if hits[k] <= 3: caps.setdefault(k, []).append([uc.reg_read(r) for r in X])
h1 = uc.hook_add(UC_HOOK_CODE, ch, begin=BASE + lo, end=BASE + hi - 1)
r = S.call(off, args=args)
uc.hook_del(h1)
print(r['err'] or 'returned')
for i in E.md.disasm(bytes(uc.mem_read(BASE + lo, hi - lo)), BASE + lo):
    pc = i.address - BASE
    if pc in caps or i.mnemonic in ('bl', 'blr', 'ret') or (i.mnemonic.startswith('b.') or i.mnemonic == 'b'):
        line = '%x: %-7s %s' % (pc, i.mnemonic, i.op_str.replace('#0x100000000', '#'))
        for c in caps.get(pc, [])[:2]:
            print('%-50s ; x0=%s x1=%s x2=%s x3=%s' % ((line,) + tuple(S.argname(v)[:44] for v in c[:4]))); line = ' ' * 50
        if pc not in caps: print(line)
