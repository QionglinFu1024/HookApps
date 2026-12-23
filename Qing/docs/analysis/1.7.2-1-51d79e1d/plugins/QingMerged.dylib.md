# QingMerged.dylib 功能分析

所属 IPA：`1.7.2-1-51d79e1d`（第三方合并版）。相对路径 `Payload/Qing_ios.app/Frameworks/QingMerged.dylib`，155,683 字节，SHA-256 `1f4e4585db8e918ede0c949caa34336a5171f5dacaf2aeb389eba5f86dcef5e1`，arm64e。主程序没有直接加载它；它一共 10 条依赖，其中一条是 `CydiaSubstrate.framework`。

| 功能 | 用户操作路径 | 触发条件 | 观察结果 | 证据位置 | 状态 |
|---|---|---|---|---|---|
| 闪照相关的 hook | 未知 | 会话页的 SessionDelegate 就绪时安装 hook | 无，没有运行过 | `strings` 里的 `[QMG] SessionDelegate=%@, hooking for flash-photo` 和 `[QMG] hooked: %@ - %@` | 静态线索 |

## 工程处理建议

- 不接入，不复用。本项目已经在 `qingXHookDylib` 里自行实现了闪照原图（收到即取），不依赖这个插件。
- 以后要分析它的实现，从反汇编里 `[QMG]` 日志的调用点入手。目前只有静态线索。
