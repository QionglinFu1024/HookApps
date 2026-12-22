#!/bin/zsh
# 在模拟器里看 HBTailSheet 的样子：把面板编成一个小程序，装进模拟器跑一遍时间表，定时截几张图。
# 用法：sheet_preview.sh <输出目录> [模拟器的 UDID]
# 不给 UDID 就用「Anatomy B1 · iPhone 12 Pro」那一台（和用户的手机同一个尺寸，390 x 844）。
# 模拟器里是 iOS 27.2，手机上是 iOS 18.5：布局、面板被键盘顶到哪能看，控件长相只能参考。

set -e
OUT="$1"
UDID="${2:-44AA21CF-F310-491C-A3F2-52EEB96C2624}"
HERE="$(cd "$(dirname "$0")" && pwd)"
DYLIB="$HERE/../../../../projects/熊叔1_黄白/wechatpro/wechatproDylib"
BUNDLE=bear.hbsheetpreview
WORK="$(mktemp -d /tmp/wcp-sheet-preview.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT            # 小程序只编来用这一次，用完就删
APP="$WORK/SheetPreview.app"
mkdir -p "$APP" "$OUT"

xcrun clang -target arm64-apple-ios15.0-simulator -isysroot "$(xcrun --sdk iphonesimulator --show-sdk-path)" \
    -fobjc-arc -fobjc-weak -fmodules -Wall -Wextra -Wno-unused-parameter -I"$DYLIB" \
    -framework UIKit -framework Foundation \
    "$HERE/sheet_preview/main.m" "$DYLIB/HBTailSheet.m" "$DYLIB/HBTailCatalog.m" -o "$APP/SheetPreview"

cat > "$APP/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
    <key>CFBundleExecutable</key><string>SheetPreview</string>
    <key>CFBundleIdentifier</key><string>bear.hbsheetpreview</string>
    <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
    <key>CFBundleName</key><string>SheetPreview</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>1.0</string>
    <key>CFBundleVersion</key><string>1</string>
    <key>LSRequiresIPhoneOS</key><true/>
    <key>MinimumOSVersion</key><string>15.0</string>
    <key>UIDeviceFamily</key><array><integer>1</integer></array>
    <key>UILaunchScreen</key><dict/>
    <key>UISupportedInterfaceOrientations</key><array><string>UIInterfaceOrientationPortrait</string></array>
    <key>UIApplicationSceneManifest</key>
    <dict>
        <key>UISceneConfigurations</key>
        <dict>
            <key>UIWindowSceneSessionRoleApplication</key>
            <array>
                <dict>
                    <key>UISceneConfigurationName</key><string>Default</string>
                    <key>UISceneDelegateClassName</key><string>PreviewSceneDelegate</string>
                </dict>
            </array>
        </dict>
    </dict>
</dict>
</plist>
PLIST
codesign -s - --force "$APP" 2>/dev/null

xcrun simctl boot "$UDID" 2>/dev/null || true
xcrun simctl bootstatus "$UDID" -b >/dev/null
xcrun simctl ui "$UDID" appearance light
xcrun simctl install "$UDID" "$APP"
xcrun simctl terminate "$UDID" "$BUNDLE" 2>/dev/null || true
xcrun simctl launch "$UDID" "$BUNDLE" >/dev/null
START=$(date +%s)

# 等到启动后第 N 秒再截（时间表在 main.m 里，每一格都比状态切换晚两秒左右）
shot() {
    while (( $(date +%s) - START < $1 )); do sleep 0.5; done
    xcrun simctl io "$UDID" screenshot "$OUT/$2.png" >/dev/null 2>&1
}
shot 6  01-弹出
shot 10 02-键盘
shot 14 03-搜qq
shot 18 04-搜yy
shot 24 05-输入
shot 28 06-列表滚过
shot 32 07-深色
shot 37 08-高键盘

xcrun simctl terminate "$UDID" "$BUNDLE" 2>/dev/null || true
echo "截图在 $OUT"
