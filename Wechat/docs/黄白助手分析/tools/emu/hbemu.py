"""Offline emulation of the plugin HBWechatHelper.dylib with stubbed imports.
Runs on the Mac in a sandboxed CPU emulator (unicorn); nothing from the plugin is executed natively.
Image base slide 0x100000000: absolute = BASE + file-relative address."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import struct, subprocess, sys, re, bisect, time
from unicorn import *
from unicorn.arm64_const import *
from capstone import *

BASE = 0x100000000
STUB = 0x7000000000; STUBSZ = 0x100000
FAKE = 0x6000000000; FAKESZ = 0x1000000
STACK = 0x5000000000; STACKSZ = 0x4000000
MAGIC = 0x4000000000
M64 = (1 << 64) - 1
REDIRECT = object()
X = [UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X4, UC_ARM64_REG_X5, UC_ARM64_REG_X6, UC_ARM64_REG_X7, UC_ARM64_REG_X8]
def reg(n): return globals()['UC_ARM64_REG_X%d' % n]

class Emu:
    def __init__(self):
        uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM); self.uc = uc
        self.raw = open(PLUGIN, 'rb').read()
        L = self.raw; ncmds = struct.unpack_from('<I', L, 16)[0]; off = 32
        self.segs = []; self.sect = {}; self.inits = []
        off = 32
        for _ in range(ncmds):
            cmd, csize = struct.unpack_from('<II', L, off)
            if cmd == 0x19:
                name = L[off+8:off+24].rstrip(b'\0').decode(); vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', L, off+24)
                nsects = struct.unpack_from('<I', L, off+64)[0]
                self.segs.append((name, vmaddr, vmsize, fileoff, filesize))
                so = off + 72
                for s in range(nsects):
                    sn = L[so:so+16].rstrip(b'\0').decode(); addr, ssize = struct.unpack_from('<QQ', L, so+32); fofs = struct.unpack_from('<I', L, so+48)[0]
                    self.sect[sn] = (addr, ssize, fofs); so += 80
            off += csize
        total = max(v + s for _, v, s, _, _ in self.segs)
        self.total = (total + 0xFFFFF) & ~0xFFFFF
        uc.mem_map(BASE, self.total, UC_PROT_ALL)
        for name, vmaddr, vmsize, fileoff, filesize in self.segs:
            if filesize: uc.mem_write(BASE + vmaddr, L[fileoff:fileoff + filesize])
        uc.mem_map(STUB, STUBSZ, UC_PROT_ALL); uc.mem_map(FAKE, FAKESZ, UC_PROT_ALL); uc.mem_map(STACK, STACKSZ, UC_PROT_ALL)
        self.stubs = {}; self.sym2stub = {}; self.handlers = {}
        out = subprocess.run(['xcrun', 'dyld_info', '-fixups', PLUGIN], capture_output=True, text=True).stdout.split('\n')
        nfix = 0
        for l in out:
            p = l.split()
            if len(p) < 5 or p[0] != '__DATA': continue
            a = int(p[2], 16)
            if p[3] == 'rebase':
                uc.mem_write(BASE + a, struct.pack('<Q', BASE + int(p[4], 16))); nfix += 1
            elif p[3] in ('bind', 'lazy-bind'):
                sym = p[4].split('/')[-1]; sym = re.sub(r'\[.*?\]', '', sym).lstrip('_')
                st = self.sym2stub.get(sym)
                if st is None:
                    st = STUB + 8 * len(self.sym2stub); self.sym2stub[sym] = st; self.stubs[st] = sym
                    uc.mem_write(st, struct.pack('<I', 0xd65f03c0))
                uc.mem_write(BASE + a, struct.pack('<Q', st)); nfix += 1
        self.nfix = nfix
        a, s, o = self.sect['__mod_init_func']
        self.inits = [struct.unpack('<Q', uc.mem_read(BASE + a + 8 * k, 8))[0] - BASE for k in range(s // 8)]
        uc.hook_add(UC_HOOK_CODE, self._stub_hook, begin=STUB, end=STUB + STUBSZ - 1)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._mem_hook); self.nested = 0; self.fault = None; self.last = None
        uc.mem_write(FAKE + 0x100, struct.pack('<I', 0xd65f03c0)); self.ret_gadget = FAKE + 0x100
        self.fake_top = FAKE + 0x1000; self.calls = {}; self.trace = None; self.cstr_cache = {}
        self.orig = {}; self.objranges = []; self.starts = []      # stand-ins for the methods the plugin replaces; allocated objects
        self.handler_errors = []
        self.md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    def _stub_hook(self, uc, address, size, ud):
        sym = self.stubs.get(address)
        if sym is None: return
        args = [uc.reg_read(r) for r in X]
        self.calls[sym] = self.calls.get(sym, 0) + 1
        if self.trace is not None: self.trace.append((sym, args))
        h = self.handlers.get(sym); self.cur_sym = sym
        try:
            ret = h(self, args) if h else 0
        except Exception as ex:                       # a broken handler must not take the emulator down
            import traceback
            self.handler_errors.append('%s: %r\n%s' % (sym, ex, ''.join(traceback.format_exception(ex))[-600:]))
            ret = 0
        if ret is REDIRECT or ret is None: return      # handler redirected control flow itself
        uc.reg_write(UC_ARM64_REG_X0, ret & M64)
    def obj(self, tag=b'', size=256):
        """allocate a stand-in object in the fake heap; an optional text tag is stored at +16"""
        p = self.fake_top; self.fake_top += size
        if self.fake_top > FAKE + FAKESZ - 0x1000: raise RuntimeError('fake heap exhausted')
        if tag: self.uc.mem_write(p + 16, tag + b'\0')
        self.objranges.append((p, size)); self.starts.append(p)
        return p
    def cstr(self, a, n=4096):
        if a == 0: return None
        try: b = self.uc.mem_read(a, n)
        except UcError: return None
        e = b.find(b'\0')
        if e < 0: return None
        return bytes(b[:e])
    def name(self, a):
        """human-readable description of a pointer: scripted object, tagged stand-in, image address, import"""
        if a == 0: return '0'
        if getattr(self, 'objs', None) and a in self.objs:
            o = self.objs[a]
            if 'str' in o.fields: return '"%s"' % o.fields['str'][:90]
            if 'list' in o.fields: return 'array[%d]' % len(o.fields['list'])
            if 'map' in o.fields: return 'dict{%d}' % len(o.fields['map'])
            return '%s %s' % ('[class]' if o.kind == 'C' else '[obj]', o.cls)
        if FAKE <= a < FAKE + FAKESZ:
            t = self.cstr(a + 16, 64)
            if t:
                t = t.decode('utf-8', 'replace')
                return t[5:] if t.startswith('fake:') else t
            return 'heap 0x%x' % a
        if BASE <= a < BASE + self.total:
            s = self.cstr(a, 200)
            if s and all(32 <= c < 127 for c in s): return 'off 0x%x "%s"' % (a - BASE, s.decode()[:80])
            return 'off 0x%x' % (a - BASE)
        if STUB <= a < STUB + STUBSZ: return '&%s' % self.stubs[a]
        return hex(a)
    def run(self, off, args=(), count=400_000_000, timeout=120):
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_SP, STACK + STACKSZ - 0x20000)
        for i in range(29): uc.reg_write(reg(i), 0)
        uc.reg_write(UC_ARM64_REG_LR, MAGIC)
        for i, v in enumerate(args): uc.reg_write(reg(i), v)
        uc.reg_write(UC_ARM64_REG_NZCV, 0)
        self.fault = None
        return self._go(off, count, timeout)
    def call(self, off, args=(), count=60_000_000, timeout=40, keep=False):
        """nested call from inside a hook handler: fresh frame below the current one, all registers preserved except x0 (return value).
        keep=True: leave x0..x28 as they are (message dispatch: receiver, selector and arguments are already in place)"""
        uc = self.uc
        saved = [uc.reg_read(reg(i)) for i in range(31)] + [uc.reg_read(UC_ARM64_REG_SP), uc.reg_read(UC_ARM64_REG_NZCV)]
        sp = (uc.reg_read(UC_ARM64_REG_SP) - 0x8000) & ~0xF
        uc.reg_write(UC_ARM64_REG_SP, sp)
        if not keep:
            for i in range(29): uc.reg_write(reg(i), 0)
            for i, v in enumerate(args): uc.reg_write(reg(i), v)
        uc.reg_write(UC_ARM64_REG_LR, MAGIC)
        self.nested += 1
        try:
            self._go(off, count, timeout)
        finally:
            self.nested -= 1
            ret = uc.reg_read(UC_ARM64_REG_X0)
            for i in range(31): uc.reg_write(reg(i), saved[i])
            uc.reg_write(UC_ARM64_REG_SP, saved[31]); uc.reg_write(UC_ARM64_REG_NZCV, saved[32])
        uc.reg_write(UC_ARM64_REG_X0, ret)
        return self.last
    def _go(self, off, count, timeout):
        uc = self.uc; t0 = time.time(); self.last = dict(err=None, pc=0, secs=0)
        try:
            uc.emu_start(BASE + off, MAGIC, timeout=timeout * 1_000_000, count=count)
        except UcError as e:
            self.last = dict(err=str(e), pc=self.fault_pc - BASE if getattr(self, 'fault_pc', None) else 0, secs=round(time.time() - t0, 2), fault=getattr(self, 'fault', None), x0=uc.reg_read(UC_ARM64_REG_X0))
        else:
            self.last = dict(err=None, pc=0, secs=round(time.time() - t0, 2), fault=None, x0=uc.reg_read(UC_ARM64_REG_X0))
        return self.last
    def _mem_hook(self, uc, access, address, size, value, ud):
        self.fault = dict(access={16: 'READ', 17: 'WRITE', 18: 'FETCH', 19: 'READ_AFTER_WRITE'}.get(access, access), address=address, size=size, value=value,
                          pc=uc.reg_read(UC_ARM64_REG_PC), lr=uc.reg_read(UC_ARM64_REG_LR))
        return False
    def dis(self, off, n=8, back=0):
        code = self.uc.mem_read(BASE + off - 4 * back, 4 * (n + back))
        return ['%x: %s %s' % (i.address - BASE, i.mnemonic, i.op_str) for i in self.md.disasm(bytes(code), BASE + off - 4 * back)]
    def data(self, sect='__data'):
        a, s, o = self.sect[sect]; return bytes(self.uc.mem_read(BASE + a, s)), a
