# YuJianProCore 静态分析工具

对第三方插件 `LatestBuild/bluedXHook.app/YuJianProCore.dylib`（arm64e Mach-O）做只读静态分析：脚本只把它当文件读，绝不执行/加载。插件换版本后用 regenerate.py 重新生成产物，与 `../raw/` 对比即可看出新版本改了什么。依赖 Xcode 的 `xcrun dyld_info` / `xcrun llvm-objdump`。

## 脚本职责

| 脚本 | 职责 |
|---|---|
| objc_dump.py | 从 Mach-O 解码 ObjC 元数据：类/ivar/属性/方法 IMP、分类、常量 NSString |
| annotate.py | 给 llvm-objdump 反汇编加注释：objc stub 选择器、字符串引用、XOR 混淆串现场解码 |
| funcindex.py | 按函数边界建索引：每个函数的方法名、引用字符串、发送的选择器、调用目标 |
| hooks.py | 从 hook 构造函数提取 MSHookMessageEx / class_addMethod 注册清单 |
| arrays.py | 列出 NSArray/NSDictionary 字面量对象及其元素字符串、代码引用 |
| who.py | 给定地址反查：指向它的 fixup 槽、所属字面量对象、代码引用位置 |
| dis.py | 按地址区间切片打印已注释反汇编 |
| regenerate.py | 按顺序重跑全部步骤，一键生成整套产物 |

## 一键重跑

```
python3 -I docs/reverse/YuJianProCore/tools/regenerate.py <YuJianProCore.dylib> <输出目录>
```

生成 `fixups.txt`、`function_starts.txt`、`disasm.txt`、`classes.txt`、`categories.txt`、`strings.txt`、`disasm.annotated.txt`、`funcindex.txt`、`hooks.txt`，最后打印 dylib 的 sha256、字节数和各文件行数。任一步失败即非零退出并打印该步 stderr。

注意：`funcindex.txt` 首行 `# mach-o:`、`fixups.txt`/`function_starts.txt` 首行是工具回显的二进制路径，与 `../raw/` 对比时先过滤或忽略首行（用绝对路径调用 regenerate.py 则完全一致）。

## 判断备忘是否过期

备忘（`../README.md`）记录了生成 `../raw/` 时 dylib 的 sha256（当前为 `11353c2e5e3adeb28fd7e14b78508f0c422de6d179c29f3a7bfaced1376648f6`，802000 字节）。执行：

```
shasum -a 256 LatestBuild/bluedXHook.app/YuJianProCore.dylib
```

哈希与备忘记录一致 ⇒ 备忘仍有效；不一致 ⇒ 插件已换版本、备忘过期，先用 regenerate.py 生成新产物并与 `../raw/` diff，再更新备忘。
