# Qing（qingXHook）

MonkeyDev 注入工程：把 `qingXHookDylib` 插进 Qing iOS 1.7.4 的包，提供**私聊防撤回**和**闪照原图**两项功能。目录结构和记录方式按 [`1.Docs/ipa-workflow/README.md`](../../1.Docs/ipa-workflow/README.md)，单包项目的做法与红果、BluedX 一致。

## 当前事实

| 项 | 值 |
|---|---|
| 原包 | `qingXHook/TargetApp/Qing_1.7.4_decrypted.ipa`，原包 ID `1.7.4-1`，纯净版（无内置插件）。SHA-256 见 [`inputs/current.json`](../inputs/current.json) |
| 原包信息 | 显示名 Qing，原包名 `com.qing2000.ios`，版本 1.7.4（构建 1），arm64，最低 iOS 15.0 |
| 产出包名 | `bear.qingxhook.com`（工程里的 `PRODUCT_BUNDLE_IDENTIFIER`），显示名仍是 Qing |
| 工程 | [`qingXHook.xcodeproj`](../qingXHook.xcodeproj)。scheme `qingXHook`：打包并装机；scheme `qingXHookDylib`：只编动态库。`MONKEYDEV_INSERT_DYLIB=YES` |
| 功能源码 | [`qingXHookDylib/Logos`](../qingXHookDylib/Logos)。单编译单元，入口是 [`qingXHookDylib.xm`](../qingXHookDylib/Logos/qingXHookDylib.xm) 的 `%ctor` |
| 签名与发布 | 未接入 Fastlane，目前只用 Xcode 的开发签名装机调试。共享 Ad Hoc 描述文件在 `1.Docs/Profiles/adhoc.mobileprovision`，接入时按规范第 4、5 节 |
| 产物 | 没有发布记录，见 [`output/README.md`](../output/README.md) |

## 功能与入口

| 功能 | 实现 | 入口与作用范围 | 状态 |
|---|---|---|---|
| 私聊防撤回 | [`QingRecallGuard.h`](../qingXHookDylib/Logos/QingRecallGuard.h)（内含 `QingIncomingPhotos.h`） | 消息列表的显示变换、`cellForRowAtIndexPath:`、行高、`willDisplayCell`。只处理私聊里**对方**撤回的文字（type 1）、图片（type 2）、闪照（type 9），内容下方加一条浅黄状态行 | 真机可用。状态行第二版（12-22 10:58 构建）**待真机验收** |
| 闪照原图 | [`QingFlashPhotoCapture.h`](../qingXHookDylib/Logos/QingFlashPhotoCapture.h)、[`QingFlashPhotoConvert.h`](../qingXHookDylib/Logos/QingFlashPhotoConvert.h)、`QingPhotoStore.h`、`QingPhotoPreview.h` | 收到闪照就取详情、下载并归档；会话 cell 布局时把闪照直接显示为原图，点击查看 | 真机验证通过（12-22 09:42） |
| 辅助 | `QingSwiftString.h`：按 Swift 5 稳定 ABI 解码宿主内存里的 String。`Tools/`、`Trace/`、`fishhook/` 是 MonkeyDev 模板自带 | — | — |

普通代码修改只做编译检查，用户再用 Xcode 的 `qingXHook` scheme 装机：

```bash
cd Qing
xcodebuild -project qingXHook.xcodeproj -scheme qingXHookDylib -configuration Debug \
  -sdk iphoneos -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build
```

## 文档索引

- 版本分析与变更记录：[`analysis/1.7.4-1/IPA.md`](analysis/1.7.4-1/IPA.md)、[`analysis/1.7.4-1/CHANGELOG.md`](analysis/1.7.4-1/CHANGELOG.md)；[`analysis/1.7.2-1-51d79e1d/IPA.md`](analysis/1.7.2-1-51d79e1d/IPA.md)（旧版的第三方合并版，只归档）
- 专题记录：[闪照原图-踩坑记录](闪照原图-踩坑记录.md)（签名桥、接口、日志排错）、[防撤回提示-记录](防撤回提示-记录.md)（宿主 cell 事实、状态行机制）
- 预期效果：[状态行-浅色](防撤回状态行-预期效果-浅色.png)、[状态行-深色](防撤回状态行-预期效果-深色.png)（模拟器渲染）
- 本机验证台：`docs/harness/run.sh`（签名桥，末行 `HARNESS OK`）、`docs/harness/pill/run.sh`（状态行，末行 `PILLCHECK OK`）
- 输入与产物：[`inputs/README.md`](../inputs/README.md)、[`output/README.md`](../output/README.md)

## 目录

```text
Qing/
  docs/                 本页、analysis/<原包ID>/、专题记录、harness/
  inputs/               原件归档与当前输入清单；ipa/ 按原包 ID 分目录
  资源/                 品牌素材，目前是空骨架
  output/signed/        发布产物，目前为空
  work/                 临时解包、分析中间文件
  qingXHook.xcodeproj/  MonkeyDev 工程
  qingXHook/            打包 target：Info.plist、TargetApp/（只放当前这一个 IPA）
  qingXHookDylib/       动态库源码，Logos/ 下是全部功能
  build/、LatestBuild   构建输出，git 忽略。LatestBuild 是 MonkeyDev 指向 Xcode DerivedData 的软链接
```

单包项目不建 `variants/`，组合信息记在 `inputs/current.json`。每个重要节点追加到 `analysis/<原包ID>/CHANGELOG.md`，当前事实变化时更新本页。

## 已知限制

- 群聊、盒子会话、自己撤回的消息不处理，保留宿主原来的"撤回了一条消息"提示。
- 已撤回且本地没有原图的闪照补取不到：服务端对已撤回的闪照回 `消息不存在或不可查看`。原图只能在收到时取。
- "收到即取详情"是否被服务端计为一次查看，没有核实。
- 工程依赖的符号和结构偏移只对 Qing 1.7.4 有效，换版本必须重新核对。
- `qingXHook/Config/MDConfig.plist` 是 MonkeyDev 模板自带的方法追踪配置，里面残留的是微信的类名，与 Qing 无关，目前未启用。

## 下一步

1. 真机验收第二版状态行：**重启 App 之后**进会话页，看已撤回闪照是否显示原图、状态行与内容之间是否有缝、浅黄标签是否一致。
2. 接入 Fastlane（`resign_ipa` / `pgy`），按规范第 4、5 节，参考红果的 Fastfile。
3. 可选清理：`build/DerivedData`（234MB，12-21 的 Release 构建，无引用）和 `inputs/ipa/1.7.4-1/` 的重复原件（与 `TargetApp` 里的字节相同，留一份是为了"原件只读保留"）。
