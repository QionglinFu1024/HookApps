# 红果短剧 7.4.9 (7.4.9.32)

唯一原包 `HookHongguo/TargetApp/红果短剧-7.4.9.ipa`，大小 340413881 字节。SHA-256 `05180145411759455697da071816a71c54ca258d0cdf837a819112968bd5b54a`。

原包及现有导出包均使用 `com.phoenix.video`，主程序为 Eggplant。显示名由红果短剧改为红果Pro。

| 组件 | 来源 | 现有导出包 |
|---|---|---|
| [120HZ.dylib](plugins/120HZ.dylib.md) | 原包内置 | 保留 |
| CydiaSubstrate | 原包内置 | 保留 |
| [HGDJvip.dylib](plugins/HGDJvip.dylib.md) | 原包内置 | 保留 |
| [SupportFilter.dylib](plugins/SupportFilter.dylib.md) | 原包内置 | 已移除 |
| [hongguofn.dylib](plugins/hongguofn.dylib.md) | 原包内置 | 保留 |
| libJailedShim.dylib | 原包内置 | 保留 |
| libHookHongguoDylib.dylib | 自研 | 已包含 |

对照原包与 output/signed 中现有 IPA 的文件目录。文件存在不代表运行时一定加载。具体路径和原始组件摘要见 [输入清单](../../../inputs/current.json)。
