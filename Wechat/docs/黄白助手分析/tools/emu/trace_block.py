"""Instruction trace of the CGI completion block of hb_searchOfficialMusic (invoke 0x25209c) inside the music scenario.
usage: trace_block.py [max lines] [response json]"""
import sys, struct, json
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
sys.path.insert(0, EMU); import sim, scenarios, refclasses
from hbemu import *
from capstone import *
S = sim.Sim(); scenarios.music(S)
if len(sys.argv) > 2: scenarios.MUSIC['response'] = json.loads(sys.argv[2])
md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
pcs = []; on = [False]
S.E.uc.hook_add(UC_HOOK_CODE, lambda uc, address, size, ud: pcs.append(address - BASE) if on[0] else None)
orig = scenarios.call_block
def patched(S_, blk, extra, what):
    on[0] = True; return orig(S_, blk, extra, what)
scenarios.call_block = patched
r = S.call(0x250498, args=(S.classref_named('HBHelperUtil'), S.selref('GetXmlMusic:totext:toUser:fromUser:'), S.mkstr('点歌 黄昏'), S.mkstr('黄昏'), S.mkstr('12345@chatroom'), S.mkstr('wxid_sender_abc')))
print('run', r['err'] or 'ok', 'instructions traced', len(pcs), 'log entries', len(S.log), 'handler errors', len(S.E.handler_errors))
for e in S.E.handler_errors[:3]: print('ERR', e[:400])
print('MUSIC', [x for x in scenarios.MUSIC['log'] if not x.startswith('MusicLiveSearchReq')])
E = S.E; sm = refclasses.stubmap(E)
n = int(sys.argv[1]) if len(sys.argv) > 1 else 140
start = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0
for pc in pcs[start:start + n]:
    code = bytes(E.uc.mem_read(BASE + pc, 4)); i = next(md.disasm(code, pc))
    ann = sm.get(pc, '') if i.mnemonic == 'bl' else ''
    print('%x: %-7s %s   %s' % (pc, i.mnemonic, i.op_str, ann))
