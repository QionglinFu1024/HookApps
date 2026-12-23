#!/usr/bin/env bash
# Simulator harness for the unified status line (the pale-yellow pill) in
# qingXHookDylib/Logos/QingRecallGuard.h: it extracts that code VERBATIM from
# the live header (extract.py), builds the mock chat-cell test app (main.m)
# and renders light / dark PNGs into an output directory.
#
# Simulator quirks that cost real time to find (do not simplify away):
#   - iOS 27 refuses to launch an app without a UIScene lifecycle
#     (EXC_BREAKPOINT at startup), hence the scene delegate and the
#     UIApplicationSceneManifest in Info.plist.
#   - drawViewHierarchyInRect:afterScreenUpdates: hangs when called in the
#     same run-loop turn as an interface-style switch, hence the delayed dark
#     pass in main.m.
#   - simctl launch --console blocks forever if the app never exits, hence
#     the 20 s watchdog inside the app (main.m) and the 60 s kill loop below.
set -euo pipefail

# 1. Resolve paths: script dir, project root, live header.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$HERE/../../.."
HEADER="$PROJECT/qingXHookDylib/Logos/QingRecallGuard.h"
if [ ! -f "$HEADER" ]; then
  echo "ERROR: header not found: $HEADER" >&2
  exit 1
fi

# 2. Fresh temp work directory (extracted code, app bundle, console log live
#    there) and the EXIT cleanup. A simulator we booted ourselves is shut
#    down again; one that was already running is left running.
WORK="$(mktemp -d /tmp/qing-pill-harness.XXXXXX)"
UDID=""
BOOTED_BEFORE=YES
cleanup() {
  if [ -n "$UDID" ] && [ "$BOOTED_BEFORE" = "NO" ]; then
    xcrun simctl shutdown "$UDID" >/dev/null 2>&1 || true
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

# 3. Output directory: $1 if given, else inside the work directory.
OUT="${1:-$WORK/out}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

# 4. Pick the first available iPhone simulator (runtime lookup, no hard-coded
#    UDID) and remember whether it was already booted.
PICKED="$(xcrun simctl list devices available -j | python3 -I -c '
import json, sys
devices = json.load(sys.stdin)["devices"]
for runtime in devices:
    for device in devices[runtime]:
        if device["name"].startswith("iPhone"):
            print(device["udid"], device["state"])
            sys.exit(0)
sys.exit("no iPhone simulator available")
')" || {
  echo "ERROR: no available iPhone simulator found (run: xcrun simctl list devices available)" >&2
  exit 1
}
UDID="${PICKED%% *}"
STATE="${PICKED##* }"
if [ "$STATE" = "Booted" ]; then
  BOOTED_BEFORE=YES
else
  BOOTED_BEFORE=NO
fi
echo "=== simulator $UDID ($STATE)"
if [ "$BOOTED_BEFORE" = "NO" ]; then
  xcrun simctl boot "$UDID" >/dev/null 2>&1 || true
fi
xcrun simctl bootstatus "$UDID" -b >/dev/null

# 5. Extract the live status-line code from the header (prints what
#    extract.py prints).
mkdir -p "$WORK/inc"
python3 -I "$HERE/extract.py" "$HEADER" "$WORK/inc"

# 6. Build the test app (main.m #includes pill.inc / install.inc, hence
#    -I "$WORK/inc"). Fixed bundle id: com.qing.pilltest.
mkdir -p "$WORK/PillTest.app"
cp "$HERE/Info.plist" "$WORK/PillTest.app/Info.plist"
SDK="$(xcrun --sdk iphonesimulator --show-sdk-path)"
xcrun -sdk iphonesimulator clang -arch arm64 -target arm64-apple-ios15.0-simulator -isysroot "$SDK" \
      -fobjc-arc -fmodules -O0 -Wall -I"$WORK/inc" "$HERE/main.m" -o "$WORK/PillTest.app/PillTest"

# 7. Uninstall before, launch with a 60 s kill loop (--console blocks forever
#    if the app never exits; the app's own watchdog exits after 20 s), then
#    uninstall again.
xcrun simctl uninstall "$UDID" "com.qing.pilltest" >/dev/null 2>&1 || true
xcrun simctl install "$UDID" "$WORK/PillTest.app"
xcrun simctl launch --console "$UDID" "com.qing.pilltest" > "$WORK/app.out" 2>&1 &
launcher=$!
waited=0
while kill -0 "$launcher" 2>/dev/null && [ "$waited" -lt 60 ]; do sleep 1; waited=$((waited + 1)); done
if kill -0 "$launcher" 2>/dev/null; then
  echo "pill test: launch still running after ${waited}s, killing" >&2
  kill "$launcher" >/dev/null 2>&1 || true
fi
wait "$launcher" 2>/dev/null || true
xcrun simctl uninstall "$UDID" "com.qing.pilltest" >/dev/null 2>&1 || true

# 8. Decode the REPORT lines and the rendered PNGs into the output directory.
python3 -I "$HERE/decode.py" "$WORK/app.out" "$OUT"

# 9. Success criterion: no watchdog, both PNGs written.
if grep -q "@@WATCHDOG@@" "$WORK/app.out"; then
  echo "FAILED: test app hit its watchdog (no render within 20s)" >&2
  exit 1
fi
if [ ! -f "$OUT/light.png" ] || [ ! -f "$OUT/dark.png" ]; then
  echo "FAILED: expected $OUT/light.png and $OUT/dark.png" >&2
  exit 1
fi
echo "$OUT/light.png"
echo "$OUT/dark.png"
echo "PILLCHECK OK"
