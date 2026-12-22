# 7.52.2-5-092dd37d 变更记录

2026-12-22 · 整理原包与组合索引。当前工程输入，旧路径 `bluedXHook/TargetApp/Blued X_7.52.2_with_plugin.ipa`。未更改二进制内容，未构建、安装或发布。

本次按摘要区分同版本的两份 IPA。原 versions 下三份文件转入 inputs/ipa，当前 TargetApp 工作副本保持原位。历史导出 7 份、蒲公英回执 16 份，索引使用相对链接。保留工程、签名、品牌资源和发布脚本的既有路径。回退历史输入布局时按各自 CHANGELOG 中的旧路径还原三份文件。

2026-12-22 · 按单包模式整理。移除三份非当前原包、对应分析及组合清单，移除当前包的归档副本。唯一输入保留在 TargetApp，清单迁至 inputs/current.json。历史发布记录保留。未构建或发布。

2026-12-22 · 将图标、启动图分别移入 资源/AppIcon 和 资源/LaunchScreen，同步修改 branding/apply-branding.sh。原图内容不变。仅检查脚本语法，打包后的图标和启动画面待验收。
