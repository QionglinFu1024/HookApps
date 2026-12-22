# Hongguo · 红果Pro

当前只维护 **7.4.9 (7.4.9.32)**，唯一原包为 `HookHongguo/TargetApp/红果短剧-7.4.9.ipa`。三份外部插件和依赖已独立归档，原包保留不变。构建使用 [独立插件](../inputs/plugins)、[配套依赖](../inputs/dependencies) 和本次编译的自研插件。

[当前清单](../inputs/current.json) · [更新约定](../inputs/README.md) · [原包分析](analysis/7.4.9-7.4.9.32/IPA.md) · [变更记录](analysis/7.4.9-7.4.9.32/CHANGELOG.md) · [交付索引](../output/README.md)

## 工程与功能

- 打开 [HookHongguo.xcodeproj](../HookHongguo.xcodeproj)。入口为「我的 → 左上角右侧第一个按钮 → 设置 → 红果净化」。
- [自研功能](../HookHongguoDylib/HookHongguoDylib.m) 处理净化页面的分组、署名和编译时间。[签名前处理](../HookHongguo/Scripts/prepare-signing.sh) 调用 [插件组装脚本](../scripts/install_plugins.py) 安装清单组件并移除旧过滤器。
- [资源](../资源) 按 AppIcon、LaunchScreen、UI、Icons、Originals 分类。AppIcon/icon.png 相对链接指向工程原文件，实际桌面图标以打包结果为准。新增图片需要单独接入构建。
- 源码或输入变化后先生成 Release 真机产物。仅重签使用 `fastlane ios resign_ipa`，明确发布时使用 `fastlane ios pgy desc:"更新内容"`。

## Fastlane 签名路径调整

共享目录从 docs 更名为 1.Docs 后，已将 fastlane/resign_ipa.py 和 fastlane/.env.example 的默认描述文件路径同步到 `/Users/bear/Desktop/HookApps/1.Docs/Profiles/adhoc.mobileprovision`。指定 IOS_PROFILE 可单次覆盖。现有流程复用 LatestBuild，不会自动重编译。路径调整后尚未重新打包。

[公共目录与发布规范](../../1.Docs/ipa-workflow/README.md)
