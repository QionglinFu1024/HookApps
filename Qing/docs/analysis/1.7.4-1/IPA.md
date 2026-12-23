# Qing 1.7.4 (1) IPA 分析

- 分析日期：2026-12-22，静态分析，没有安装这个原包本身
- 原文件名：`Qing_1.7.4_decrypted.ipa`
- 来源：用户提供的已解密包，取得渠道没有记录。`inputs/ipa/1.7.4-1/`（只读归档）和 `qingXHook/TargetApp/`（构建输入）各一份，字节相同
- 授权范围：有权修改和分发的测试用途，各模块头注释里标为 red-team 练习
- 文件大小：85,619,616 字节
- SHA-256：`13cb9062d5c9b633aaf74560717cdf6c6d5427b88754474003d2a6a63cbb02a7`

## 包信息

| 项目 | 结果 | 证据位置 |
|---|---|---|
| 显示名、Bundle ID | Qing；`com.qing2000.ios`。主程序 `Qing_ios`，工程产出包名改为 `bear.qingxhook.com` | `Payload/Qing_ios.app/Info.plist`；`project.pbxproj` |
| 短版本、构建号 | 1.7.4 (1) | 同上 |
| 主程序、架构、最低系统 | 仅 arm64，iOS 15.0 起。Xcode 26.6、iphoneos26.5 SDK 构建。主程序 `cryptid 0`，已解密 | `lipo -archs`、`otool -l` |
| 签名类型、团队、到期日 | App Store 分发签名（Apple iPhone OS Application Signing），团队 `5P3K42CMLQ`。没有 `embedded.mobileprovision`，不涉及到期日 | `codesign -dvv` |
| 权限、App Groups、钥匙串组 | entitlements 只有 `application-identifier`、`aps-environment = production`、两个 associated-domains（share2dlink、oplinking）、team-identifier。没有 App Groups 和钥匙串组。用途声明了相机、麦克风、相册、定位 | `codesign -d --entitlements` |
| 扩展、URL Scheme、资源包 | 没有 PlugIns 和 App Extension。URL Scheme：`qing`、`com.qing.onelink`、`wb`、`wb259303429`、`Editor`。后台模式：远程推送、音频。仅 iPhone。`PrivacyInfo.xcprivacy` 声明不跟踪 | `Info.plist`、目录列表 |

## 组件清单

`Frameworks/` 里共 73 个框架，主程序的加载命令里 `@rpath` 条目也是 73 条，一一对应：全部由主程序直接加载，其中 Agora 的四个和 `aosl` 是 weak。没有 Frameworks 之外的 dylib，没有 PlugIns，**没有发现注入或越狱类组件**，是纯净版。检查范围：`.app` 顶层、`Frameworks/`、`PlugIns/`（不存在）、主程序的 159 条加载命令。

与本项目直接相关的框架：

| 组件路径 | 类别 | 加载方与方式 | 功能或推断 | 证据与置信度 | 专项报告 |
|---|---|---|---|---|---|
| `Frameworks/QIMKit.framework` | 业务框架（Swift） | 主程序，LC_LOAD_DYLIB | 消息模型与服务：`QMessageItem`、`QMessageService`、`QMessageStore`。防撤回模块用 dlsym 调它的符号，并按结构偏移读 item | 静态（符号表、反汇编）加真机，2026-12-22 | [`../../防撤回提示-记录.md`](../../防撤回提示-记录.md) §2 |
| `Frameworks/QNetwork.framework` | 业务框架（Swift） | 同上 | 网络层和请求签名：`QNetworkClient.applySignature(to:)`、`shared` | 静态加真机（签名被服务端接受），2026-12-22 | [`../../闪照原图-踩坑记录.md`](../../闪照原图-踩坑记录.md) §3.1 |
| `Frameworks/WCDBSwift.framework`、`sqlcipher`、`sqliterk` | 开源库 | 同上 | 消息库（WCDB）。防撤回从实体里读已撤回文字的 content | 真机，2026-12-22 | 同上 §3.5 |
| `Frameworks/ScreenshotPreventing.framework` | 业务框架 | 同上 | 截屏防护，按名称推断，行为没有核实 | 静态线索 | — |
| `Frameworks/QCallingEngine`、`AgoraRtcKit` 等四个、`ATAuthSDK_D`、`PHModularArchitecture`、`PHIMMessageBus`、`QRouter`、`QCommonKit`、`QMUIKit` | 业务框架 | 同上 | 音视频通话、一键登录、模块化架构、路由、基础 UI，按名称推断 | 静态线索 | — |
| 其余（Alamofire、Moya、NIO 系列、GRPC、Kingfisher、Lottie、SnapKit、MMKV 等） | 开源库 | 同上 | 网络和 UI 基础库 | 静态 | — |

主程序另外加载 86 条系统库，其中 33 条是 Swift 运行库。

## 接入结论

- **检查范围与未确认项**：以静态检查为主。各业务框架的行为只核实过 QIMKit 和 QNetwork，见专项记录；其余按名称推断。
- **与上版相比**：手头没有纯净的 1.7.2 可比。只有一份 [`1.7.2-1-51d79e1d`](../1.7.2-1-51d79e1d/IPA.md)，是第三方合并版，不能当纯净基线。能看到的两处差异：1.7.4 的最低系统从 10.0 提到 15.0；少了对方合并进去的四个组件。
- **可复用功能、冲突与依赖**：没有内置插件，不存在冲突。工程依赖的符号和偏移只对这个包有效。
- **工程、目标包名、签名材料**：`qingXHook.xcodeproj`；产出包名 `bear.qingxhook.com`；开发签名团队 `UDPNB3LZ37`。共享 Ad Hoc 描述文件还没用到，因为没接入发布。
- **用户需求与待验收项**：防撤回和闪照原图已实现。第二版状态行待真机验收，见 [`CHANGELOG.md`](CHANGELOG.md)。
