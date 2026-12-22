"""Print the reachable part of the message hook: every block from the entry, and the history of the song-request calls."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import sys
sys.path.insert(0, EMU); import sim, cfg, scenarios, hookcfg, readfn, cfgstat
from hbemu import *
S, G = hookcfg.build(); cfgstat.status(G, S)
R = readfn.Reader(G)
mode = sys.argv[1] if len(sys.argv) > 1 else 'flow'
if mode == 'flow': R.flow()
else: R.back(int(mode, 16))
