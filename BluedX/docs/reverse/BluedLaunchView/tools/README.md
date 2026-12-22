# stubsel.py：把 objc_msgSend 消息桩解析成选择器名

Blued 主程序（arm64）里对 ObjC 方法的调用大多是一条 `bl`，跳到 `__TEXT,__objc_stubs` 里的一个桩。每个桩固定 32 字节：`adrp x1, page` / `ldr x1, [x1, off]` / `adrp x16, page` / `ldr x16, [x16, off]` / `br x16`（跳到 `_objc_msgSend`），后面补 3 条 `brk #1`（2026-12-17 实测更正：之前这里写成「三条指令、第三条是 `b`」，不对）。前两条指令装的是 selref 的地址，selref 里是选择器字符串的指针。这个脚本直接读文件把这条链解出来，输出 `桩地址: selref … -> 目标地址 选择器名`。

要反过来查「谁调用了某个选择器」、或者看一段带选择器注释的反汇编，用 [BluedSplashAd/tools](../../BluedSplashAd/tools/README.md) 里的 `callers.py` / `dis.py` / `owner.py`。

`otool -tV` 只反汇编 `__text`，看不到这些桩；`llvm-objdump` 对这个 160MB 的二进制不认 `--start-address`，每次还要跑几十秒。所以用这个脚本。

## 用法

```sh
D=$(mktemp -d)
unzip -q -j "bluedXHook/TargetApp/Blued X_7.50.8.ipa" "Payload/Blued.app/Blued" -d "$D"
python3 -I docs/reverse/BluedLaunchView/tools/stubsel.py "$D/Blued" 0x1066d32c0 0x1067f9d80 0x106800580
rm -rf "$D"
```

期望输出（Blued 7.50.8 build 3）：

```
0x1066d32c0: selref 0x108da0e68 raw 0x00000001072aaa0d -> 0x1072aaa0d removeWaitingLogoView
0x1067f9d80: selref 0x108df7c28 raw 0x00000001073d405a -> 0x1073d405a viewWithTag:
0x106800580: selref 0x108df9ba8 raw 0x00000001073da1c3 -> 0x1073da1c3 window
```

## 注意

- 用 `python3 -I` 跑：输入是从 IPA 里解出来的二进制，按不可信数据处理。
- 脚本先按「普通绝对指针」解，解不出再按 chained fixups 的两种布局试。这个二进制里 selref 是普通指针。
- 不是 `adrp` / `ldr` 形式的地址会输出「不是 adrp/ldr 形式的 stub」，那是普通函数或运行时符号桩，不是消息桩。
