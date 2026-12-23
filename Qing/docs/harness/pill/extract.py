#!/usr/bin/env python3
"""docs/harness/pill: extract the unified status-line code from the live
QingRecallGuard.h VERBATIM (constants, helper, palette, label / tap-target
classes, content builder and QingRecallGuardApplyBadge's build section) into
pill.inc and install.inc, which the simulator harness app (main.m, run by
run.sh) #includes."""
import re
import sys

src = open(sys.argv[1], encoding='utf-8').read().split('\n')
out = sys.argv[2]


def find(pattern, start=0):
    for i in range(start, len(src)):
        if re.match(pattern, src[i]):
            return i
    sys.exit('marker not found: ' + pattern)


def block(start_pat, end_pat):
    s = find(start_pat)
    e = find(end_pat, s)
    return src[s:e + 1]


parts = ['// ---- extracted verbatim from QingRecallGuard.h by extract.py ----']
parts += [l for l in src if re.match(r'^static const CGFloat kQingRecallFooterHeight = ', l)]
parts += [l for l in src if re.match(r'^static char kQingRecall(Badge|Bottom|Inset|LineMsgId|LineGesture)Key;$', l)]
parts += [l for l in src if re.match(r'^static NSString \*const kQingRecallBadgeText = ', l)]
parts += block(r'^static UIView \*QingRecallSubview\(UITableViewCell \*cell, const char \*name\) \{', r'^\}$')
parts += ['']
parts += block(r'^typedef NS_ENUM\(NSInteger, QingRecallLineAction\) \{', r'^\};')
parts += ['']
s = find(r'^// Status line palette:')
e = find(r'^// Install before self-sizing\.')
parts += src[s:e]
parts += ['// ---- end of verbatim extract ----']
open(out + '/pill.inc', 'w', encoding='utf-8').write('\n'.join(parts) + '\n')

s = find(r'^    UIView \*content = cell\.contentView;$')
if 'QingRecallSubview(cell, "rootView")' not in src[s + 1]:
    sys.exit('install block marker matched the wrong function')
e = s
while 'shifted ? 1 : 0);' not in src[e]:
    e += 1
open(out + '/install.inc', 'w', encoding='utf-8').write('\n'.join(src[s:e + 1]) + '\n')
print('pill.inc lines:', len(parts), ' install.inc lines:', e - s + 1)
