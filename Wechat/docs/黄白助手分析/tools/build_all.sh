#!/bin/bash
# Regenerate everything under docs/黄白助手分析 from the plugin file and the two WeChat executables.
#   usage: tools/build_all.sh <微信8.0.80主程序> <微信8.0.81主程序>
# The two executables are the files Payload/WeChat.app/WeChat inside the IPAs
#   (output/legacy/网络_微信_8.0.80_多开_无Watch.ipa and inputs/ipa/网络_8.0.81.ipa): unzip them into a scratch folder first.
# Steps 1-2 are skipped when no executables are given (the class / ivar maps in data/compare are then left as they are).
# Everything is read-only with respect to the project: outputs go to data/, 类和方法/, 字符串/ and 微信80-81差异/.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=tools/.venv/bin/python
OLD="${1:-}"; NEW="${2:-}"; L0=8.0.80; L1=8.0.81
step() { printf '\n=== %s\n' "$*"; }

if [ -n "$OLD" ] && [ -n "$NEW" ]; then
  step "1/7 parse the two WeChat executables (class -> selector, class -> ivar)"
  $PY -I tools/static/objcmap.py   "$OLD" data/compare/objcmap_$L0.tsv
  $PY -I tools/static/objcmap.py   "$NEW" data/compare/objcmap_$L1.tsv
  $PY -I tools/static/objcivars.py "$OLD" data/compare/objcivars_$L0.tsv
  $PY -I tools/static/objcivars.py "$NEW" data/compare/objcivars_$L1.tsv
  step "2/7 differences between the two WeChat builds"
  $PY -I tools/static/wechat_diff.py --old data/compare/objcmap_$L0.tsv --new data/compare/objcmap_$L1.tsv --out 微信80-81差异 --labels $L0 $L1
else
  echo "no WeChat executables given: steps 1-2 skipped"
fi

step "3/7 decrypt the plugin's on-use strings (static; needs data/dec/HB.emulated.dylib from tools/emu/analyze.py)"
$PY -I -X faulthandler -u tools/emu/decrypt3.py
$PY -I tools/emu/stringstat.py data/dec/HB.emulated3.dylib data/dec/invalid_strings.tsv
$PY -I tools/emu/checkdec.py data/dec/HB.emulated3.dylib data/dec/decrypt3_writes.pkl

step "4/7 function index (classes / strings / selectors / imports per plugin function)"
$PY -I -X faulthandler -u tools/emu/findex.py

step "5/7 export the plugin's classes, methods, hooks, settings, strings"
$PY -I -X faulthandler -u tools/emu/export_meta.py --maps data/compare/objcmap_$L0.tsv data/compare/objcmap_$L1.tsv --labels $L0 $L1
$PY -I -X faulthandler -u tools/emu/export_strings.py

step "6/7 check everything the plugin uses of WeChat against the two builds"
$PY -I -X faulthandler -u tools/emu/refdeps.py --selmaps data/compare/objcmap_$L0.tsv data/compare/objcmap_$L1.tsv --ivarmaps data/compare/objcivars_$L0.tsv data/compare/objcivars_$L1.tsv --labels $L0 $L1

step "7/7 done"
