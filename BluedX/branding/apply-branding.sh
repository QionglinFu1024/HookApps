#!/bin/bash
# Apply 遇见pro branding to the REPACKED app, never the original IPA/dylib.
# This phase runs after MonkeyDev's pack phase and before codesigning.
set -euo pipefail

: "${SRCROOT:?SRCROOT is missing}"
: "${BUILT_PRODUCTS_DIR:?BUILT_PRODUCTS_DIR is missing}"
: "${FULL_PRODUCT_NAME:?FULL_PRODUCT_NAME is missing}"

APP="${BUILT_PRODUCTS_DIR}/${FULL_PRODUCT_NAME}"
BRAND="${SRCROOT}/资源"
STORYBOARD="${SRCROOT}/branding/LaunchScreen.storyboard"
PLIST="${APP}/Info.plist"
ICON="${BRAND}/AppIcon/ios_bear_centered_appicon_1024.png"
SPLASH="${BRAND}/LaunchScreen/熊叔出品：彩虹日落欢聚.png"
PB=/usr/libexec/PlistBuddy

# Branding is applied to the repacked App only, before codesigning.
/bin/bash "${SRCROOT}/branding/rename-plugin.sh" "$APP"

for required in "$PLIST" "$ICON" "$SPLASH" "$STORYBOARD"; do
  [[ -f "$required" ]] || { echo "Branding: missing file: $required" >&2; exit 1; }
done

# Give both the image and storyboard new names when the artwork changes, so an
# update does not keep referring to the previous launch screen's resource names.
SPLASH_HASH="$(/usr/bin/shasum -a 256 "$SPLASH")"
SPLASH_VERSION="${SPLASH_HASH:0:12}"
LAUNCH_IMAGE="MeetProLaunch_${SPLASH_VERSION}"
LAUNCH_STORYBOARD="MeetProLaunchScreen_${SPLASH_VERSION}"
LAUNCH_TEMP="$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/meetpro-launch.XXXXXX")"
trap '/bin/rm -rf "$LAUNCH_TEMP"' EXIT

# Preserve unrelated compiled assets and storyboards from the original IPA.
# Aspect-fill preserves the artwork's aspect ratio and crops the edge overflow.
/bin/cp -f "$SPLASH" "${APP}/${LAUNCH_IMAGE}.png"
/usr/bin/sed "s/MeetProLaunch/${LAUNCH_IMAGE}/g" "$STORYBOARD" > "${LAUNCH_TEMP}/${LAUNCH_STORYBOARD}.storyboard"
rm -rf "${APP}/${LAUNCH_STORYBOARD}.storyboardc"
/usr/bin/xcrun ibtool --compile "${APP}/${LAUNCH_STORYBOARD}.storyboardc" "${LAUNCH_TEMP}/${LAUNCH_STORYBOARD}.storyboard"
"$PB" -c "Set :UILaunchStoryboardName ${LAUNCH_STORYBOARD}" "$PLIST"
echo "Branding: launch image ${SPLASH} -> ${APP}/${LAUNCH_IMAGE}.png"
echo "Branding: launch storyboard ${LAUNCH_STORYBOARD}, artwork SHA-256 ${SPLASH_HASH%% *}"

# Filesystem icon fallback avoids replacing the original Assets.car (used by
# thousands of application images). The named AppIcon asset must be disabled in
# Info.plist, otherwise iOS keeps using the original compiled catalog icon.
/usr/bin/sips -s format png -z 120 120 "$ICON" --out "${APP}/MeetProIcon60x60@2x.png"
/usr/bin/sips -s format png -z 180 180 "$ICON" --out "${APP}/MeetProIcon60x60@3x.png"
# Also cover the older, non-Retina icon filename lookup.
/usr/bin/sips -s format png -z 60 60 "$ICON" --out "${APP}/MeetProIcon60x60.png"
echo "Branding: app icon source ${ICON}"

"$PB" -c "Delete :CFBundleIcons:CFBundlePrimaryIcon:CFBundleIconName" "$PLIST" 2>/dev/null || true
"$PB" -c "Delete :CFBundleIcons:CFBundlePrimaryIcon:CFBundleIconFiles" "$PLIST" 2>/dev/null || true
"$PB" -c "Add :CFBundleIcons:CFBundlePrimaryIcon:CFBundleIconFiles array" "$PLIST"
"$PB" -c "Add :CFBundleIcons:CFBundlePrimaryIcon:CFBundleIconFiles:0 string MeetProIcon60x60" "$PLIST"

"$PB" -c "Delete :CFBundleIconName" "$PLIST" 2>/dev/null || true
"$PB" -c "Delete :CFBundleIconFiles" "$PLIST" 2>/dev/null || true
"$PB" -c "Add :CFBundleIconFiles array" "$PLIST"
"$PB" -c "Add :CFBundleIconFiles:0 string MeetProIcon60x60" "$PLIST"

echo "Branding: MeetPro splash and app icon installed in ${APP}"
