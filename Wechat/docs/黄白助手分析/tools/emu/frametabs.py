"""Static scan of a flattened function for the dispatcher table pointers its prologue stores into the stack-resident table
(frame base register = x19 + 0x1000 + 0x4a8). Writes {offset: table pointer} to data/dec/frametables-<fn>.pkl"""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import re, collections, pickle
def scan(G):
    ins = G.ins
    base = set(); pend = {}; consts = {}; stores = collections.defaultdict(collections.Counter); pages = {}
    direct = collections.defaultdict(collections.Counter)      # str <table pointer>, [x19, #off] : dispatcher tables held directly in frame slots
    for a in G.addrs:
        m, o = ins[a]
        x = re.match(r'^(x\d+), #(0x[0-9a-f]+)$', o)
        if m == 'adrp' and x: pages[x.group(1)] = int(x.group(2), 16); continue
        if m == 'add':
            y = re.match(r'^(x\d+), (x\d+), #(?:0x)?1, lsl #12$', o)
            if y and y.group(2) == 'x19': pend[y.group(1)] = True; base.discard(y.group(1)); continue
            x = re.match(r'^(x\d+), (x\d+), #(0x[0-9a-f]+)$', o)
            if not x: continue
            if x.group(2) in pend and x.group(3) == '0x4a8': base.add(x.group(1)); pend.pop(x.group(2)); consts.pop(x.group(1), None); continue
            if x.group(2) in pages and x.group(1) != 'x19': consts[x.group(1)] = pages[x.group(2)] + int(x.group(3), 16); pages.pop(x.group(2), None)
            elif x.group(1) in consts or x.group(1) in base: consts.pop(x.group(1), None)
            continue
        x = re.match(r'^(x\d+), \[(x\d+), #(0x[0-9a-f]+)\]$', o)
        if m == 'str' and x and x.group(1) in consts and x.group(1) != x.group(2):
            if x.group(2) in base: stores[int(x.group(3), 16)][consts[x.group(1)]] += 1
            elif x.group(2) == 'x19': direct[int(x.group(3), 16)][consts[x.group(1)]] += 1
            continue
        x = re.match(r'^(x\d+)', o)
        if x and m not in ('cmp', 'cmn', 'tst', 'str', 'stur', 'strb', 'strh', 'stp', 'stlr', 'stxr', 'add', 'adrp'):
            r = x.group(1); base.discard(r); consts.pop(r, None); pend.pop(r, None)
    use = collections.Counter()
    for o, c in stores.items():
        for k in c: use[k] += 1
    if use: DEFAULTS.add(use.most_common(1)[0][0])
    tabs = {o: list(c)[0] for o, c in stores.items() if len(c) == 1}
    for o, c in direct.items():
        if len(c) == 1 and min(c) not in DEFAULTS: tabs[('x19', o)] = list(c)[0]     # direct frame slots are keyed by a tuple
    return tabs, {o: c for o, c in list(stores.items()) + list(direct.items()) if len(c) > 1}
DEFAULTS = set()      # table pointers that stand for "not configured"; filled on the first scan
