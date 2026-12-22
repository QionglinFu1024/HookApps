"""Summarise a devicectl console capture of the two-plugin diagnostic run (fast-diagnostic format).

usage: analyze_console.py <console.log>
"""
import collections
import re
import sys

lines = open(sys.argv[1], errors="replace").read().splitlines()
print("total log lines: %d" % len(lines))

AUTH = re.compile(r"卡密|授权|到期|激活|会员|注册码|试用|expire|licen|activ", re.I)


def show(title, rows, limit=60, width=220):
    print("\n== %s (%d)" % (title, len(rows)))
    for r in rows[:limit]:
        print("   " + AUTH.sub("[auth-related omitted]", r)[:width])


show("dlopen results", [l.split(" ", 2)[-1] if False else l[l.find("[MonkeyDev]"):] for l in lines if "[MonkeyDev] dlopen" in l], 20)
show("failure signals", [l for l in lines if re.search(r"Symbol not found|Library not loaded|due to signal|terminated|hookExit|EXC_|unrecognized selector|abort\(", l)], 30)
both = [l for l in lines if "implemented in both" in l and "HBWechatHelper" in l and "MikotoHelper" in l]
dup_hb = [l for l in lines if "implemented in both" in l and "HBWechatHelper" in l]
dup_mk = [l for l in lines if "implemented in both" in l and "MikotoHelper" in l]
print("\n== 'implemented in both' lines: total %d, mentioning HBWechatHelper %d, mentioning MikotoHelper %d, both %d" % (
    sum(1 for l in lines if "implemented in both" in l), len(dup_hb), len(dup_mk), len(both)))
show("  HB ones", dup_hb, 20)
show("  MK ones", dup_mk, 20)

cmp = [l.split("[MonkeyDev] cmp", 1)[1].strip() for l in lines if "[MonkeyDev] cmp" in l]
print("\n== cmp lines: %d" % len(cmp))

show("summary lines", [c for c in cmp if " summary " in c or c.startswith(("hb-new-classes", "mk-new-classes")) or " delta " in c], 40, 900)

rows = []  # (tag, owner, kind, sign, cls, [sels])
for c in cmp:
    p = c.split(" ", 4)
    if len(p) == 5 and p[1] in ("HB", "MK") and p[2] in ("HOOK", "ADD", "OWN") and p[3][:1] in "+-" and p[3][1:]:
        rows.append((p[0], p[1], p[2], p[3][0], p[3][1:], p[4].split()))

overlap = sorted({c.split(" ", 1)[1] for c in cmp if c.startswith("OVERLAP ")})
show("OVERLAP: same existing method taken over by HB first, then wrapped by MK", overlap, 400)

for tag, who in (("after-hb", "HB"), ("after-mk", "MK")):
    for kind in ("HOOK", "ADD"):
        sel_rows = [r for r in rows if r[0] == tag and r[1] == who and r[2] == kind]
        per = collections.Counter()
        for r in sel_rows:
            per[r[4]] += len(r[5])
        print("\n== %s %s %s: %d methods on %d classes" % (tag, who, kind, sum(per.values()), len(per)))
        limit = 400 if who == "MK" else 140
        for i, (cls, n) in enumerate(sorted(per.items())):
            if i >= limit:
                print("   ... %d more classes" % (len(per) - limit))
                break
            sels = [s for r in sel_rows if r[4] == cls for s in r[5]]
            print("   %-60s %s" % (cls[:60], " ".join(sorted(sels))[:700]))

hb_still = [r for r in rows if r[0] == "after-mk" and r[1] == "HB" and r[2] != "OWN"]
hb_first = {(r[3], r[4], s) for r in rows if r[0] == "after-hb" and r[1] == "HB" and r[2] != "OWN" for s in r[5]}
hb_after = {(r[3], r[4], s) for r in hb_still for s in r[5]}
print("\n== HB methods on existing classes: after-hb %d, still HB after MK loaded %d, moved to MK %d" % (
    len(hb_first), len(hb_after), len(hb_first - hb_after)))

# are MK's targets HB classes or WeChat classes?
hb_own = {r[4] for r in rows if r[0] == "after-hb" and r[1] == "HB" and r[2] == "OWN"}
mk_targets = {r[4] for r in rows if r[0] == "after-mk" and r[1] == "MK" and r[2] in ("HOOK", "ADD")}
print("== MK's existing-class targets: %d classes; of which HB-defined classes: %d -> %s" % (
    len(mk_targets), len(mk_targets & hb_own), sorted(mk_targets & hb_own)[:40]))
mk_own = {r[4] for r in rows if r[0] == "after-mk" and r[1] == "MK" and r[2] == "OWN"}
print("== HB-labeled methods on MK-defined classes (swizzle side effects): %s" % sorted(
    r[4] for r in rows if r[0] == "after-mk" and r[1] == "HB" and r[2] == "OWN" and r[4] in mk_own)[:40])

for tag in ("t+10s", "t+40s"):
    show("%s changes" % tag, [c for c in cmp if c.startswith(tag + " NEW") or c.startswith(tag + " CHANGED")], 220)

other = [l for l in lines if "[MonkeyDev]" not in l and "objc[" not in l and re.search(r"Mikoto|Misaka|HBWechat|黄白|美琴", l)]
print("\n== other log lines naming a plugin: %d (auth-related among them: %d)" % (
    len(other), sum(1 for l in other if AUTH.search(l))))
show("  sample", other, 40, 240)

ts = [m.group(0) for l in lines for m in [re.search(r"\d{2}:\d{2}:\d{2}", l)] if m]
if ts:
    print("\n== log time span: %s .. %s" % (ts[0], ts[-1]))
