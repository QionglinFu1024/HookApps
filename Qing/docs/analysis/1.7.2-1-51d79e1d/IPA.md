# Qing 1.7.2 (1) · 第三方合并版 IPA 分析

- 分析日期：2026-12-22，静态分析，没有安装
- 原文件名：`Qing-1.7.2.ipa`
- 来源：2026-12-14 取得，渠道没有记录。包里有 `.Dump_GBLW.txt`（X 和 Telegram 的推广链接），是第三方二次打包的版本
- 授权范围：同 1.7.4。本包只用于留档和对比，不安装、不发布
- 文件大小：70,347,846 字节
- SHA-256：`51d79e1dc5a1a4a12961c17c58ef7fd90031492c5a96704eaac34d501679324d`
- 原包 ID：`1.7.2-1-51d79e1d`。版本和构建号与纯净的 1.7.2 (1) 相同但内容不同，按规范在后面追加 SHA-256 的前八位（与 BluedX 对带插件包的做法一致）

## 包信息

| 项目 | 结果 | 证据位置 |
|---|---|---|
| 显示名、Bundle ID | Qing；`com.qing2000.ios`。主程序 `Qing_ios` | `Payload/Qing_ios.app/Info.plist` |
| 短版本、构建号 | 1.7.2 (1) | 同上 |
| 主程序、架构、最低系统 | 仅 arm64，iOS 10.0 起。`cryptid 0`，已解密 | `lipo -archs`、`otool -l` |
| 签名类型、团队、到期日 | 签名块仍是 App Store 团队 `5P3K42CMLQ` 的，但 `.app` 顶层没有 `_CodeSignature` 目录，包内容也被改过：**现在的签名无效，安装前必须重签**。没有 `embedded.mobileprovision` | `codesign -dvv`、目录列表 |
| 权限、App Groups、钥匙串组 | entitlements 与 1.7.4 相同：`application-identifier`、`aps-environment = production`、两个 associated-domains。没有 App Groups 和钥匙串组 | `codesign -d --entitlements` |
| 扩展、URL Scheme、资源包 | 没有 PlugIns。URL Scheme 和后台模式与 1.7.4 相同 | `Info.plist` |

## 组件清单

与 1.7.4 的 `Frameworks/` 逐项对比，多出下面四个组件。主程序的加载命令**都不包含**它们，说明靠运行时注入；是否真的被加载，静态上确认不了。

| 组件路径 | 类别 | 加载方与方式 | 功能或推断 | 证据与置信度 | 专项报告 |
|---|---|---|---|---|---|
| `Frameworks/QingMerged.dylib` | 功能插件，arm64e，155,683 字节 | 依赖 CydiaSubstrate；由谁加载未知 | 日志前缀 `[QMG]`，字符串里有 `SessionDelegate=%@, hooking for flash-photo`：针对闪照的注入功能 | 静态线索（`strings`、`otool -L`） | [`plugins/QingMerged.dylib.md`](plugins/QingMerged.dylib.md) |
| `Frameworks/CydiaSubstrate.framework` | 注入运行库，arm64e | `QingMerged.dylib` 依赖它 | tweak 的 hook 运行库 | 静态 | — |
| `Frameworks/libJailedShim.dylib` | 越狱环境垫片，arm64 | 未知 | 非越狱环境下的 shim，按名称推断 | 静态线索 | — |
| `Frameworks/libusbiertate.dylib` | 越狱环境垫片，arm64e | 未知 | 按名称推断与证书签名安装（usbiertate）有关 | 静态线索 | — |
| 其余 73 个 Frameworks | 同 1.7.4 | 主程序直接加载 | 见 [`../1.7.4-1/IPA.md`](../1.7.4-1/IPA.md) | 静态 | — |

## 接入结论

- **检查范围与未确认项**：静态分析。四个多出来的组件没有在真机上运行过，是否加载、各自做什么都没有运行证据。
- **与上版相比**：相对 1.7.4，最低系统是 10.0（1.7.4 是 15.0），并多出上表的四个组件。
- **可复用功能、冲突与依赖**：**不当纯净版复用。** 本工程的 `qingXHookDylib` 不依赖其中任何组件。如果把它装到带这些组件的包上，闪照相关的 hook 可能和 `QingMerged.dylib` 冲突，这一点没有验证。
- **工程、目标包名、签名材料**：无。本包不进 `TargetApp`。
- **用户需求与待验收项**：没有，只做归档。
