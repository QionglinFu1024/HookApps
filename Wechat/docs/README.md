# Wechat · 8.0.81 工程索引

保留熊叔助手二开和黄白加美琴两个工程。两个工程的 Scheme 均为 wechatpro，App 身份保持原样。

| 用途 | Xcode 工程 | Bundle ID | 状态 |
|---|---|---|---|
| 黄白助手 + 美琴 | [WechatPro2.xcodeproj](../projects/熊叔2_黄白美琴/wechatpro/WechatPro2.xcodeproj) | bear.WechatPro6.com | 待真机验收，需确认启动、两个入口及功能共存 |
| 熊叔助手 | [WechatPro1.xcodeproj](../projects/熊叔1_黄白/wechatpro/WechatPro1.xcodeproj) | bear.WechatPro3.com | 保留黄白二开，见 [定制源码](../projects/熊叔1_黄白/wechatpro/wechatproDylib) 中的 HBAlias.m、HBHomeMinimal.m 等 |

## 目录与入口

| 位置 | 用途 |
|---|---|
| [projects](../projects) | 熊叔助手、黄白美琴及输入清单 |
| [inputs](../inputs) | ipa 存放 8.0.81，plugins 保留全部插件原件，dependencies 存放运行库，profiles 存放项目签名文件 |
| [output](../output) | legacy 保留历史 IPA，playwright 保留页面截图 |
| [scripts](../scripts) | 发布、签名、Cloudflare 管理和依赖清单 |
| [local_admin](../local_admin)、[worker](../worker)、workspace | 本地管理平台、Cloudflare 服务及本机运行数据 |
| docs | [设计规范](DESIGN.md)、[页面预览](preview/v2/README.md)、[验收记录](验收记录/验收记录.md)、[发布说明](README-cloudflare.md) |

从 Wechat 根目录使用 `scripts/release_pgy.py`、`scripts/release_cf.py`、`scripts/cloudflare_admin.py`。默认发布输入为 `output/signed/Wechat-8.0.81.ipa`。请放入已验收且符合渠道签名要求的成品，或用 `--ipa` 指定。不会自动选取纯净包、历史包或待验收的双插件包。发布前确认目标包名、签名与实际 IPA。项目专用签名、平台工作区和历史记录保持独立。

## 输入与更新

- [纯净包](../inputs/ipa/) 仅保留 网络_8.0.81.ipa。[插件原件](../inputs/plugins/) 全部保留。各工程使用自身 plugins 下的二进制，清单见 [current.json](../projects/current.json)。
- 每个工程的 wechatpro/wechatpro/TargetApp 与纯净包为同一文件的硬链接。不要原地写入任何一个副本。换包时先另存新文件，再重新建立两个硬链接，更新清单和本文。单独替换一个路径不会自动更新其余链接。
- 平台受管产物、历史发布和验收记录独立保留。历史包不作为当前构建输入。详见 [真机测试历史](真机测试工程说明.md)。

## 2026-12-22 整理记录

将 aaatestTemp-huangbai、temp20261217黄白、temp20261217黄白美琴 分别迁至 projects/熊叔1_黄白、projects/黄白、projects/熊叔2_黄白美琴。同步工程容器和分析工具路径。单独美琴测试工程及其 Git 历史保存在 .archive/aaatestTemp。此次未构建、安装或发布。

后续移除黄白单插件工程 WechatPro5，保留共享原包和插件原件。

根目录整理后，旧的纯净ipas、插件、签名、产物ipas 分别归到 inputs/ipa、inputs/plugins、inputs/profiles 和 output/legacy。签名目录中的运行库独立放在 inputs/dependencies。旧配置说明移入 .secrets。已调整平台素材扫描和脚本路径，未修改平台数据库。若整理前已启动平台，重启并重新扫描后再查看新路径。仅做语法检查，未运行发布或部署。

已移除本机 8.0.80 安装包，保留历史发布记录。两个工程共用 8.0.81 原包。未执行构建或发布。

工程容器编号与外层目录对应。熊叔1_黄白使用 WechatPro1.xcodeproj，熊叔2_黄白美琴使用 WechatPro2.xcodeproj。Scheme、Target、Bundle ID 和应用显示名称保持原配置。仅检查语法，未编译安装。
