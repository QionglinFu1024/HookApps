# 开屏广告流程分析用的三个只读脚本

配合 [BluedSplashAd 备忘](../README.md) 第 9 节。Blued 主程序是脱了符号的 arm64 Mach-O，这三个脚本直接读文件，回答三个问题：**谁调用了某个方法**、**某个地址属于哪个方法**、**某个地址范围的反汇编长什么样**。

三个都只读，不改二进制。输入是从 IPA 里解出来的文件，按不可信数据处理：用 `python3 -I` 跑，脚本放在解包目录之外，路径当参数传。

## 1. 准备中间产物（不入库，重跑 Blued 新版本时重新生成）

```sh
D=$(mktemp -d)
unzip -q -j "bluedXHook/TargetApp/Blued X_7.50.8.ipa" "Payload/Blued.app/Blued" -d "$D"

xcrun otool -arch arm64 -ov  "$D/Blued" > /tmp/blued-ov.txt     # 类 / 方法 / IMP 表，约 190MB
xcrun otool -arch arm64 -tV "$D/Blued" > /tmp/blued-text.S      # __text 全量反汇编，约 1.1GB、2600 万行，要跑几分钟
python3 -I docs/reverse/BluedSplashAd/tools/callers.py "$D/Blued" /tmp/blued-ov.txt \
    --stubmap=/tmp/blued-stubmap.txt                             # 全部「消息桩地址 选择器」，9 万多行
```

`llvm-objdump` 对这个 160MB 的二进制不认 `--start-address`，每次还要跑几十秒，不要用；`otool -tV` 每次要扫整个 `__text`，所以整份存下来再按地址取。

## 2. callers.py：谁调用了某个选择器

```sh
python3 -I docs/reverse/BluedSplashAd/tools/callers.py "$D/Blued" /tmp/blued-ov.txt \
    getSplashAdForColdLaunch getSplashAdForHotLaunch: 'imp:AppDelegateModel p_getSplashAdvertisementForColdLaunch' 0x10075613c
```

一个 `<query>` 有三种写法：

| 写法 | 找的是什么 |
| --- | --- |
| `selector` | 分支到它消息桩的 `bl` / `b`，以及自己装 `x1` 后 `blr x16` 直接发的调用点 |
| `'imp:Class selector'` | 直接分支到这个方法 IMP 的调用点（同类的直接调用不走消息桩）；有空格，shell 里要加引号当成一个参数 |
| `0xADDRESS` | 直接分支到任意地址的调用点 |

期望输出（Blued 7.50.8 build 3，节选）：

```
消息桩 92943 个
=== getSplashAdForColdLaunch：消息桩 ['0x1065f75e0']，调用点 1 处 ===
  0x1000087a0 bl 消息桩  所在函数 0x1000085dc  AppDelegate p_application:didFinishLaunchingWithOptions:sceneDelegateBlock:
=== getSplashAdForHotLaunch:：消息桩 ['0x1065f7600']，调用点 3 处 ===
  0x10000c758 bl 消息桩  所在函数 0x10000c540  AppDelegateModel p_handleWhichViewToEnterWindow:
  0x10000c980 bl 消息桩  所在函数 0x10000c8e8  AppDelegateModel showAppMainView:
  0x1000203f8 bl 消息桩  所在函数 0x100020168  AppDelegate applicationWillEnterForeground:
```

每行：调用点地址、`bl` 还是 `b`（`b` 多半是尾调用）、所在函数的起始地址和名字。一次运行约一分钟（要扫一遍 `__text` 和 190MB 的 `ov.txt`），多个选择器合并成一次跑。

## 3. owner.py：某个地址属于哪个方法

```sh
python3 -I docs/reverse/BluedSplashAd/tools/owner.py "$D/Blued" /tmp/blued-ov.txt 0x10075613c 0x100756454
```

```
0x10075613c: 所在函数 0x10075613c ～ 0x10075620c  AppDelegateModel p_getSplashAdvertisementForColdLaunch
0x100756454: 所在函数 0x100756454 ～ 0x1007564e4  <非 ObjC 函数>
```

`<非 ObjC 函数>` 多半是 block：函数起始地址就是 block 的 `invoke` 地址，在构造 block 的地方（`__NSConcreteStackBlock` 后面的 `adrp/add`）能对回它所属的方法。

## 4. dis.py：带选择器注释的反汇编

```sh
python3 -I docs/reverse/BluedSplashAd/tools/dis.py /tmp/blued-text.S /tmp/blued-stubmap.txt 0x100756024 0x10075613c
```

按地址范围从整份反汇编里取（二分查找，秒出），`bl` / `b` 到消息桩的行尾加上 `; 选择器名`，`adrp` / `ldr` 取类引用的行 otool 本来就注释了 `; Objc class ref: …`。地址写 16 位十六进制或 `0x` 开头都行。备忘里的 `raw/splash-flow-disasm.txt` 就是这么生成的。

## 5. 读结果时要知道的几件事

- **消息桩的布局**：`__TEXT,__objc_stubs` 里每个桩固定 32 字节——`adrp x1` / `ldr x1, [x1, off]` 装选择器引用，`adrp x16` / `ldr x16, [x16, off]` 取 `_objc_msgSend`，`br x16` 跳过去，再补 3 条 `brk #1`。要按 32 字节一格来扫，按 12 字节步进会漏掉三分之二。
- **selref 是普通绝对指针**：这个二进制没有 chained fixups 的标志位，脚本先按普通指针解，解不出再按 fixups 布局试。
- **12 字节的小函数只有一条 `b` 到消息桩**：那是 linker 放的「分支岛」（调用点离桩超过 128MB），真正的调用方在跳到它的那条 `bl` 所在函数里。
- **`ov.txt` 里的类名是 `name` 那一行的值**：类方法和实例方法各有一段，同名；`imp:` 查询两者都会列出来。
- 找「谁引用了某个通知名 / 字符串常量」不在脚本覆盖范围内：`otool` 对这类常量只给 `bad cfstring ref`，要自己按 `adrp` 页地址 + `ldr` 偏移在 `text.S` 里搜，再读那个 8 字节指针指向的 `CFString`。
