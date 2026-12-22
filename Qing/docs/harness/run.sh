#!/usr/bin/env bash
# macOS harness for the host-signer bridge in qingXHookDylib/Logos/QingFlashPhotoCapture.h;
# it extracts that section verbatim from the live header and runs it against a stand-in
# QNetwork.framework, so the Foundation side of the bridge is verified without a device.
set -euo pipefail

# 1. Resolve paths: script dir, project root, live header.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$HERE/../.."
HEADER="$PROJECT/qingXHookDylib/Logos/QingFlashPhotoCapture.h"
if [ ! -f "$HEADER" ]; then
  echo "ERROR: header not found: $HEADER" >&2
  exit 1
fi

# 2. Fresh temp work directory; framework, extracted section and binary all live there
#    (the binary locates QNetwork.framework next to itself, hence a per-run directory).
WORK="$(mktemp -d /tmp/qing-bridge-harness.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT

# 3. Build the stand-in QNetwork.framework.
mkdir -p "$WORK/QNetwork.framework"
xcrun -sdk macosx swiftc -parse-as-library -emit-library -module-name QNetwork \
  -target arm64-apple-macosx13.0 -O -o "$WORK/QNetwork.framework/QNetwork" "$HERE/FakeClient.swift"

# 4. Extract the live bridge section from the header (prints what extract.py prints).
python3 -I "$HERE/extract.py" "$HEADER" "$WORK/section.inc"

# 5. Compile the harness (main.mm does #include "section.inc", hence -I "$WORK").
xcrun clang++ -fobjc-arc -std=gnu++17 -fmodules -framework Foundation \
  -Wno-unused-function -Wno-deprecated-declarations -I "$WORK" -o "$WORK/harness" "$HERE/main.mm"

# 6. Current bridge: 200 requests must all pass with no live requests left over.
echo "=== current bridge (expect PASS and liveRequests after pools drained=0)"
"$WORK/harness" new 200

# 7. Leak check: exactly one summary line and zero leaked bytes.
echo '=== leaks (expect "0 leaks")'
LEAKS_OUTPUT="$(xcrun leaks --atExit -- "$WORK/harness" new 500 | grep -E "leaks for" || true)"
if [ "$(printf '%s\n' "$LEAKS_OUTPUT" | wc -l | tr -d ' ')" -ne 1 ] \
   || [[ "$LEAKS_OUTPUT" != *"0 leaks for 0 total leaked bytes"* ]]; then
  echo "FAILED: unexpected leaks output: $LEAKS_OUTPUT" >&2
  exit 1
fi
echo "$LEAKS_OUTPUT"

# 8. Crash recipe from 2026-12-22: the old recipe must still trap with the cast message.
echo "=== crash recipe from 2026-12-22 (expected: trap with the cast message)"
set +e
OLD_OUTPUT="$("$WORK/harness" old 2>&1)"
OLD_STATUS=$?
set -e
if [ "$OLD_STATUS" -eq 134 ] \
   && [[ "$OLD_OUTPUT" == *"Could not cast value of type 'Swift.Optional<Swift.AnyObject>'"* ]] \
   && [[ "$OLD_OUTPUT" == *"to 'NSMutableURLRequest'"* ]]; then
  MATCHED_LINE="$(printf '%s\n' "$OLD_OUTPUT" \
    | grep -F "Could not cast value of type 'Swift.Optional<Swift.AnyObject>'" | head -n 1 || true)"
  echo "old recipe trapped as expected (status=$OLD_STATUS): $MATCHED_LINE"
else
  echo "UNEXPECTED: the raw-slot recipe did not trap"
  exit 1
fi

echo "HARNESS OK"
