# BluedX · 雾中人

只维护 **7.52.2 (5) 增强版**。唯一构建输入为 `bluedXHook/TargetApp/Blued X_7.52.2_with_plugin.ipa`，已内置 BluedEnhancer 2.8.9 和 libsubstrate。不要重复加载同一插件。

[当前输入清单](../inputs/current.json) · [原包分析](analysis/7.52.2-5-092dd37d/IPA.md) · [基础包和插件更新约定](../inputs/README.md)

## 工程和发布

- 打开 [bluedXHook.xcodeproj](../bluedXHook.xcodeproj)。自研代码在 [Logos](../bluedXHookDylib/Logos) 和 [Diagnostics](../bluedXHookDylib/Diagnostics)，已有分析保留在 [reverse](reverse)。品牌脚本依赖 branding 和 资源 两个目录。
- [打包说明](../scripts/README.md) 沿用现有脚本。仅本地导出用 `./scripts/package-adhoc.sh --no-upload`。原包 ID 为 com.danlan.xiaolan，目标 ID 为 bear.bluedxhook.com，沿用项目独立 Ad Hoc 配置。
- [历史产物与回执](../output/README.md) 只索引整理时仍存在的记录。实际构建、导出和清理仍在 build/adhoc 下进行。现有脚本读取 TargetApp，未自动读取 inputs/current.json。
- [整理记录](analysis/7.52.2-5-092dd37d/CHANGELOG.md) · [公共规范](../../1.Docs/ipa-workflow/README.md)


## 切图与品牌资源

新增页面切图放在 [资源/UI](../资源/UI) 下对应的功能目录，跨页面图标放在 [Icons](../资源/Icons)，设计原稿放在 [Originals](../资源/Originals)。新增切图需要单独接入资源构建步骤。

[品牌脚本](../branding/apply-branding.sh) 从 [AppIcon](../资源/AppIcon) 读取应用图标，从 [LaunchScreen](../资源/LaunchScreen) 读取启动图。替换同名素材时保留文件名。
