#!/usr/bin/env python3
"""docs/harness/pill: decode the @@name@@<base64 png> lines printed by the test
app into light.png / dark.png inside the output directory given as argv[2];
REPORT / [RecallGuard] lines are echoed for the harness log."""
import base64
import os
import sys

out = open(sys.argv[1], encoding='utf-8', errors='replace').read().split('\n')
outdir = sys.argv[2]
for line in out:
    if line.startswith('REPORT ') or line.startswith('[RecallGuard]'):
        print(line)
    if line.startswith('@@') and '@@' in line[2:]:
        name, _, data = line[2:].partition('@@')
        if name in ('light', 'dark'):
            path = os.path.join(outdir, name + '.png')
            open(path, 'wb').write(base64.b64decode(data))
            print('wrote', path)
