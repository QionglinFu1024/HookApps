#!/bin/bash
set -eu
frameworks="${TARGET_BUILD_DIR:?}/${FULL_PRODUCT_NAME:?}/Frameworks"
/usr/bin/plutil -replace CFBundleDisplayName -string "红果Pro" "$TARGET_BUILD_DIR/$FULL_PRODUCT_NAME/Info.plist"
/usr/bin/python3 "${SRCROOT:?}/scripts/install_plugins.py"
# Normalize legacy signatures that otherwise fail Apple's codesign on this IPA.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
for name in CydiaSubstrate.framework/CydiaSubstrate hongguofn.dylib libJailedShim.dylib HGDJvip.dylib; do
    if [[ -f "$frameworks/$name" ]]; then
        echo "[HookHongguo] 整理组件签名 $name"
        ldid -S "$frameworks/$name"
    fi
done
