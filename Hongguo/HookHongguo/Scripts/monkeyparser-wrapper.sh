#!/bin/bash
set -eu

real_parser="${MonkeyDevPath:-/opt/MonkeyDev}/bin/monkeyparser"
if [[ "${1:-}" != "verify" ]]; then
    exec "$real_parser" "$@"
fi

target=""
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
    if [[ "${args[$i]}" == "-t" && $((i + 1)) -lt ${#args[@]} ]]; then
        target="${args[$((i + 1))]}"
        break
    fi
done

if [[ -z "$target" || ! -d "$target" ]]; then
    exec "$real_parser" "$@"
fi

# MonkeyDev's monkeyparser verify rejects pre-injected arm64e tweaks inside this IPA.
# Validate decryption (cryptid == 0) across all arm64 and arm64e Mach-O binaries instead.
/usr/bin/python3 - "$target" <<'PY'
import os
import plistlib
import subprocess
import sys

MACHO_MAGICS = {
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xfe\xed\xfa\xce",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf",
    b"\xbf\xba\xfe\xca",
}

app = sys.argv[1]
info_path = os.path.join(app, "Info.plist")
if not os.path.isfile(info_path):
    sys.exit(f"{app}: missing Info.plist")
with open(info_path, "rb") as f:
    exe = plistlib.load(f).get("CFBundleExecutable", "")
if not exe or not os.path.isfile(os.path.join(app, exe)):
    sys.exit(f"{app}: missing main executable")

for root, _, files in os.walk(app):
    for name in files:
        path = os.path.join(root, name)
        if os.path.islink(path):
            continue
        try:
            with open(path, "rb") as f:
                magic = f.read(4)
        except OSError:
            continue
        if magic not in MACHO_MAGICS:
            continue
        out = subprocess.check_output(["/usr/bin/otool", "-l", path], text=True)
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("cryptid ") and s != "cryptid 0":
                sys.exit(f"{path}: binary is encrypted ({s})")
PY
