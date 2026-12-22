# NotificationPush.appex（Blued 原版推送扩展）静态分析备忘

> 用途：评估「雾中人重签包能不能收到 APNs 推送」时查过的对象。结论：Blued 的推送内容要经过这个 Notification Service Extension 加工，而本项目打包时把整个 `PlugIns/` 删掉了。
> 以后先读这份备忘再决定要不要重解；只有 Mach-O UUID 变了才需要用第 5 节的命令重跑。
> 本备忘只做静态分析（把二进制当文件读，只看了类 / 选择器 / 字符串 / 链接库 / entitlements，没有反汇编），没有执行过它。

## 0. 分析的是哪个版本（判过期）

| 项 | 值 |
| --- | --- |
| 文件 | `bluedXHook/TargetApp/Blued X_7.50.8.ipa` 内的 `Payload/Blued.app/PlugIns/NotificationPush.appex/NotificationPush` |
| 大小 | 9689616 字节，arm64 |
| Mach-O UUID | `913687DC-11F9-323B-90FF-55359CD787C9` ← **判版本用这个** |
| 版本 | 7.50.8 (3)，MinimumOSVersion 13，Xcode 26.2 / iphoneos26.2 |
| 分析日期 | 2026-12-17 |

判过期用 UUID，不要用 sha256：重签只改签名块，UUID 不变（同 [YuJianProCore 备忘](../YuJianProCore/README.md) 第 0 节的经验）。

## 1. 它是什么

- Notification Service Extension：`NSExtensionPointIdentifier = com.apple.usernotifications.service`，`NSExtensionPrincipalClass = NotificationService`，Bundle ID `com.danlan.xiaolan.NotificationPush`。
- 宿主 App 的 Bundle ID 是 `com.danlan.xiaolan`（同一个 IPA 的 `Payload/Blued.app/Info.plist`）。
- 原签名 Team 是 `S758C73KS3`，来自扩展 entitlements 里的 `application-identifier`。
- 原签名 entitlements 全文只有三项：

```xml
<key>application-identifier</key>
<string>S758C73KS3.com.danlan.xiaolan.NotificationPush</string>
<key>com.apple.developer.team-identifier</key>
<string>S758C73KS3</string>
<key>com.apple.security.application-groups</key>
<array><string>group.bluedlite.notification</string></array>
```

## 2. 它做什么

主类（`raw/classes.txt:699`）：

```
@interface NotificationService : UNNotificationServiceExtension
- (void)didReceiveNotificationRequest:(id)arg1 withContentHandler:(CDUnknownBlockType)arg2;
- (void)serviceExtensionTimeWillExpire;
- (id)p_syncCacheImageSource:(id)arg1;
- (void)p_logReceiptDiagnoseForRequest:(id)arg1 stage:(id)arg2 errors:(id)arg3;
- (void)p_saveReceiptDiagnoseDesc:(id)arg1;
- (void)p_saveLog:(id)arg1;
```

配套类：`BDNotificationRequest`、`BDNotificationNewRequest`、`BDNotificationUtil`、`BDEncrypt`、`BDBaseEncrypt`、`BDBCSignRequestSigner`、`BDNetworkAdvanced*`、`BDLog*`。

从主 App 取会话的选择器：`setUserid:token:language:ua:hostName:newHostName:bundleVersion:idfa:systemVersion:forSuiteName:`，suite 名字符串是 `group.NotificationPush`。也就是说扩展靠主 App 事先写进共享区的 uid / token 去调接口，自己没有登录态。

按方法名和类名做的推断（没反汇编，未验证）：
- `p_syncCacheImageSource:` 是给通知准备图片附件。
- `BDNotificationRequest` / `BDNotificationNewRequest` 是请求 Blued 推送接口的模型。
- `p_logReceiptDiagnose…` 是推送送达诊断的日志。

## 3. 端点与外部依赖（`raw/strings.txt`）

- Blued 侧：`https://blued-http.irisdt.cn/push`、`live-im.blued.cn`、`argo.blued.cn`、`h8.blued.cn`、`https://orpheus-client-dev.irisgw.cn`
- HTTPDNS：`httpdns.qnydns.net`（18302 / 18443 端口）、Google 与 Cloudflare 的 DoH
- 链接库：UserNotifications（weak）、PushKit、Security、OpenSSL、gRPC + BoringSSL（静态链入）、Swift 运行时、WebKit、AdSupport / AppTrackingTransparency（weak）
- 字符串里有 ` Frame decryption failed.`，以及一个飞书机器人 webhook 地址（对方开发期遗留，没验证是否还能用）

## 4. 对「重签包收推送」的含义

事实：
- 现有打包会删掉整个 `PlugIns/`（`/opt/MonkeyDev/Tools/pack.sh:87`），所以雾中人的包里没有这个扩展。
- 要把它带上并让它能工作，至少要满足三件事：扩展用 `com.danlan.xiaolan.NotificationPush` 这个 App ID 的描述文件签名；主 App 和扩展的描述文件都声明 App Group `group.bluedlite.notification`；主 App 的 entitlements 里也有这个组（现有打包用的是 Xcode 为宿主生成的 entitlements，见 `pack.sh:422-426`）。
- 代码里用的 suite 名 `group.NotificationPush` 和 entitlements 里声明的 `group.bluedlite.notification` 不是同一个字符串，哪个在真正生效没查清。
- 官方 Bundle ID `com.danlan.xiaolan` 注册不到别的开发者账号：2026-12-17 用户在 Apple 后台试了，报 `An App ID with Identifier 'com.danlan.xiaolan' is not available. Please enter a different string.`。所以普通签名拿不到「官方 Bundle ID + aps-environment」的描述文件，上面三件事无法全部满足；只有巨魔 / 越狱设备（不需要 Apple 描述文件）能保留原身份。

推断（未验证）：
- 推送的原始 payload 大概率不带可直接阅读的正文，内容是扩展拿主 App 的会话调接口、解密后填进去的。不带扩展时通知栏到底显示什么，取决于服务端原始 payload，静态看不出来。
- 微信重签社区的经验是：不带扩展时只有一条普通提示、没有详情。

## 5. 重跑命令

在仓库根目录执行，产物覆盖 `raw/`：

```sh
D=$(mktemp -d)
unzip -q -j "bluedXHook/TargetApp/Blued X_7.50.8.ipa" \
  "Payload/Blued.app/PlugIns/NotificationPush.appex/NotificationPush" -d "$D"
B="$D/NotificationPush"
xcrun dwarfdump --uuid "$B"                              # 与第 0 节比对
otool -L "$B"                                            # 链接库
codesign -d --entitlements :- "$B"                       # 原签名 entitlements
strings -a "$B" > docs/reverse/BluedNotificationPush/raw/strings.txt
/opt/MonkeyDev/bin/class-dump "$B" > docs/reverse/BluedNotificationPush/raw/classes.txt 2>/dev/null
rm -rf "$D"
```

## 6. 目录

```
docs/reverse/BluedNotificationPush/
├── README.md      本文（结论 + 重跑命令）
└── raw/
    ├── strings.txt   strings -a 全量输出（44193 行）
    └── classes.txt   class-dump 全量输出（10681 行，含静态库里的类）
```

## 7. 没查的点

- 主 App `Blued` 主二进制的签名 entitlements 没用 `codesign` 导出（第 8 节的二进制内嵌 XML 是另一份来源）。
- 服务端原始推送 payload 的结构。
- 扩展各方法的具体实现。

## 8. 主程序里和 Bundle ID 有关的事实（`Payload/Blued.app/Blued`，7.50.8 build 3）

只跑了 `strings`，没有反汇编。

- 二进制里内嵌了一份 entitlements 的 XML，内容与原签名一致：`application-identifier = S758C73KS3.com.danlan.xiaolan`、`aps-environment = production`、`com.apple.security.application-groups = [group.bluedlite.notification]`、`keychain-access-groups = [S758C73KS3.com.danlan.xiaolan2015]`、iCloud 容器 `iCloud.com.danlan.xiaolan`（CloudDocuments + CloudKit）、associated domains（`native.blued.cn`、`ur.blued.cn`、`lite.blued.cn`、`nk5oy5.oplinking.com`）、Sign in with Apple、`ubiquity-kvstore-identifier`。
- `strings` 里看到的 `com.danlan.xiaolan0`、`com.danlan.xiaolan0G` 是二进制 plist 的长度字节拼出来的，不是别的 Bundle ID。
- 常量串里有一张自家 Bundle ID 清单（相邻有 `BDRemoteConfig`）：`com.bluecity.blued`、`com.blued.international`、`com.bluecity.blued.qy`、`com.blued.international.qy`、`com.bluecity.blued.hd`、`com.danlan.xiaolan`。两个 `qy` 是企业版，和微信的 `com.tencent.qy.xin` 同类。
- 这条路已验证走不通：2026-12-17 用户在 Apple 后台逐个试注册 `com.bluecity.blued.qy`、`com.blued.international.qy`、`com.bluecity.blued`，以及对照的微信 `com.tencent.xin`、`com.tencent.qy.xin`、`com.tencent.wx`，全部报 `An App ID with Identifier … is not available`。别人用过的 Bundle ID 在自己账号注册不了，微信社区帖子说的「在自己账号创建 `com.tencent.qy.xin`」对这个账号不成立。
- 重跑：

```sh
unzip -p "bluedXHook/TargetApp/Blued X_7.50.8.ipa" "Payload/Blued.app/Blued" \
  | LC_ALL=C strings -a | LC_ALL=C grep -a -n -F -C 8 "com.bluecity.blued.qy"
```
