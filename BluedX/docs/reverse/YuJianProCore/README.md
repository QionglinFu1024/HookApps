# YuJianProCore.dylib（遇见Pro / BluedEnhancer）逆向备忘

> 用途：闪照、撤回、防撤回、"闪照厅"等逻辑**全部在第三方闭源插件 `YuJianProCore.dylib` 里**，本仓库（bluedXHook / 雾中人）自己不留存这些图片，只在单聊页取不到图时把插件的留存副本喂给原生图片缓存（第 8 节的修复）。
> 以后查这类问题**先读这份备忘**，要细节再 grep `raw/`。只有插件换了版本（sha256 变了）才需要用 `tools/` 重跑，不要从头再解一遍。
> 本备忘只做静态分析（把二进制当文件读），没有执行过该插件。

## 0. 分析的是哪个版本（判过期）

| 项 | 值 |
| --- | --- |
| 文件 | `LatestBuild/bluedXHook.app/YuJianProCore.dylib`（install name `@rpath/BluedEnhancer.dylib`） |
| 大小 | 802000 字节 |
| Mach-O UUID | `B3E9EBE2-2F15-338C-A6DD-1117B3E60865` ← **判版本用这个** |
| 分析日期 | 2026-12-16 |
| 架构 | arm64e，chained fixups（含 auth 指针），LC_FUNCTION_STARTS 1433 个函数 |

判过期：`xcrun dwarfdump --uuid LatestBuild/bluedXHook.app/YuJianProCore.dylib`，与上表不一致才说明插件换版，本文的地址（`fn_xxxx`）、hook 表都要用 `tools/` 重新生成。

**不要用 sha256 判版本**：MonkeyDev 每次构建都会重新签名，构建产物里的 dylib sha256 每次都不一样。2026-12-16 验证过：两次构建的 sha256 不同，但 UUID 相同，用 `tools/regenerate.py` 从新包重新生成的全部产物与 `raw/` 逐行一致。sha256 只在一次构建内（比如和 `LatestBuild/libbluedXHookDylib.dylib` 对账时）有意义。
注意 `build/` 下历史包里的同名 dylib 哈希各不相同（插件会随版本更新），不要拿旧包的地址套新包。

第 6、8、9 节里 Blued **原生侧**的地址对应的是 `LatestBuild/bluedXHook.app/Blued`（7.50.8 build 3，160484288 字节，Mach-O UUID `CFA9D0D1-3004-3CB5-AA5E-022C6817F940`；基底是 `bluedXHook/TargetApp/`，sha256 同样随每次签名变化，不作指纹）。Blued 换版本后这些地址会变（方法名不变），需要重新定位。

## 1. 目录

```
docs/reverse/YuJianProCore/
├── README.md              本文（结论 + 索引）
├── raw/                   本次版本的解包产物（明文，可直接 grep）
│   ├── hooks.txt                 321 个 MSHookMessageEx + 9 个 class_addMethod：类 / 选择器 / handler 地址 / 原 IMP 槽
│   ├── funcindex.txt             每个函数引用的字符串、发送的选择器、调用的函数（按 fn_ 地址查函数最快的入口）
│   ├── strings.txt               全部常量 NSString（含 UTF-16，中文已是明文）
│   ├── classes.txt               25 个 ObjC 类：ivar、属性、方法与 IMP 地址
│   ├── disasm.annotated.txt      全量带注释反汇编（3.6MB）：每条 objc_msgSend 带选择器名，字符串/XOR 块已还原
│   ├── fixups.txt                dyld_info -fixups（指针槽 → 目标 / 导入符号）
│   └── function_starts.txt       函数起始地址
└── tools/                 重跑脚本（见 tools/README.md）
```

查函数的套路：`grep -n 'BLUED_HOOK_IS_RECALLED' raw/funcindex.txt` 找到 `fn_ 地址` → `grep -n '^ *575b8:' raw/disasm.annotated.txt` 附近读代码。

## 2. 混淆方式与还原方法（已解决，不必再研究）

- 类名部分混淆成 3～4 个字母（`tjq`=设置页、`sddn`=位置追踪面板、`jdko`=虚拟定位面板、`bqn`=闪照厅浮动按钮、`klax`=闪照展览厅页），少数保留原名（`HeIsMapDemoController`）。
- "乱码"常量不是加密，是 **UTF-16LE 的 NSString 常量**（flags=0x7d0），按 UTF-16 读即得中文（如 `0xaa5c0`="照片由闪照转换而成"）。
- 另有一类内嵌字节块（类名等，如 `GJIMSessionToken`、`GJIMDBService`）用 **逐字节 XOR 0x5A** 混淆，解密函数 `fn_1cad8`，包装器 `fn_10f18(bytes,len)` → `NSString`。`annotate.py` 会自动找到该函数并把 17 处调用点全部还原。
- hook 注册集中在构造函数 `fn_31f88 .. fn_35a48`：`objc_getClass("X")` + `selref` + `MSHookMessageEx(cls, sel, handler, &orig)`。

## 3. 开关与存储

开关都在 `NSUserDefaults.standardUserDefaults`（设置页类 `tjq`）：

| key | 设置项文案 | 默认 | 作用 |
| --- | --- | --- | --- |
| `HeIsNoRecallEnabled` | 消息防撤回 | 开 | 吞掉撤回推送，保留原消息并打标记 |
| `HeIsSnapImgToNormalEnabled` | 闪照转普通照片 | 开 | type 24 → 2，写 `BLUEDHOOK_IS_SNAPIMG` |
| `HeIsSnapVideoToNormalEnabled` | 闪视频转普通视频 | 开 | type 25 → 5，写 `BLUEDHOOK_IS_DESTROYED_VIDEO` |
| `HeIsFlashTextToNormalEnabled` | 闪文转普通消息 | 开 | type 9 → 1，写 `BLUEDHOOK_IS_FLASHTXT` |
| `HeIsShowHistorySnapEnabled` | 历史闪照展示按钮 | 开 | 是否把收到的图存进本地，以及显示浮动按钮 |
| `HeIsPhotoGalleryEnabled` | 开启闪照展览厅 | — | 会话页里的"闪照展览厅"分页（类 `klax`） |
| `HeIsPhotoGallerySortNewestFirst` | 从新到旧排序 | — | 展览厅排序 |
| `HeIsHistoryButtonDockPosition` | — | — | 浮动按钮停靠位置（`side`/`height`） |
| `HeIsSnapSavedNotification` | — | — | 保存成功后发的通知名，`userInfo` 带 `identifier`（uid） |

消息类型（`messageType` / `type`）：`1` 文本、`2` 图片、`5` 视频、`9` 闪文、`24` 闪照、`25` 闪视频、`26`（与 24/25 一起按时限媒体处理）、`55 (0x37)` 撤回通知。

msgExtra 里由插件写入的标记：`BLUEDHOOK_IS_SNAPIMG`、`BLUED_HOOK_IS_RECALLED`、`BLUEDHOOK_IS_DESTROYED_VIDEO`、`BLUEDHOOK_IS_FLASHTXT`、`BLUEDHOOK_VIDEO_URL`；原生时限字段 `time_limited_status`、`time_limited_msg_read_time`（转换时被移除）。

本地留存目录（`fn_7050`）：

```
Documents/BluedHook/Sessions/<对方 uid>/
├── <md5(URL.absoluteString)>.jpg   图片（扩展名 .jpg，内容是下载到的原始字节）
├── <md5(URL.absoluteString)>.mp4   闪视频
├── .info.plist                     { name, uid, sessionId, unionUid }
└── .deleted-images.plist           用户在闪照厅删掉的文件名，命中则不再重新下载
```

## 4. 与闪照 / 撤回相关的 hook（节选，完整见 raw/hooks.txt）

| 被 hook 的方法 | handler | 作用 |
| --- | --- | --- |
| `GJIMSessionService p_handlePushPackage:` | `fn_46750` | 推送包总入口：识别撤回(55)、自己发的闪照/闪视频/闪文(24/25/9) |
| └ 撤回处理完成块 | `fn_668b8` | 查库找原消息，写 `BLUED_HOOK_IS_RECALLED`，存图；找不到则补一条提示 |
| `GJIMMessageModel initWithPushPackage:` | `fn_474e8` | 转调 `fn_575b8` 存图 |
| `BDMessageViewController setMessages:` | `fn_486fc` | 单聊页装载消息时：存图 + 把收到的闪照/闪视频/闪文原地转成普通类型并落库 |
| `BDMessageViewController viewDidAppear:` | `fn_486bc` | 转调 `fn_7b9c` |
| `BDChatBasicCell setupData` | `fn_4a51c` | 存图 + 在 cell 上加一条文字提示（tag `1069`）。**不碰图片视图** |
| `BDChatBasicCell layoutSubviews` | `fn_49d14` | 只调整 tag 1069 提示条的位置 |
| `BDChatBasicCell setLimitMessageState` | `fn_499d0` | 去掉时限提示字段 |
| `BDChatVideoCell setupData` / `layoutSubviews` / `playBtnTapped` / `goToLook` | `fn_48df8`…`fn_49610` | 闪视频转普通视频后的播放入口 |
| `GtkDbStore cleanExpireData` / `cleanExpireDataInPaylodMsg:` | `fn_4758c` / `fn_475ec` | 阻止 Blued 清理过期（闪照）消息 |
| `BDVideoFileManager deleteAllVideos` / `deleteVideoPath:` | `fn_47720` / `fn_47780` | 阻止删除闪视频文件 |
| `GCStorageManager clearExpireData` | `fn_47868` | 阻止清理过期数据 |
| (GJIMDBService) `gji_deleteAllTempMessagesForSessionWithToken:` | `fn_479ec` | 阻止删除临时消息 |
| `SDWebImageManager loadImageWithURL:…`（两个重载） | `fn_3b334` / `fn_3b5b0` | 只处理地图头像去模糊（`fuzzy_`/`!mogr`），与聊天图片无关 |

未发现任何针对聊天图片视图（`sd_setImage…`、`UIImageView+WebCache`、聊天 cell 的 image view）的 hook。

## 5. 关键函数解读（伪代码，均由反汇编核对）

### 存图总入口 `fn_575b8(id msg)`（`fn_5743c` 是对数组逐个调用它）

```
if (!HeIsShowHistorySnapEnabled || !msg) return;
from = msg.fromId;  if (from < 1 || from == 我的uid || 屏蔽名单.contains(from)) return;
if (msg.gji_isMySend) return;
type = msg.type;  isSnap = msgExtra[BLUEDHOOK_IS_SNAPIMG];  isRecalled = (type==2) && msgExtra[BLUED_HOOK_IS_RECALLED];
if (type != 2 && !(type==24 || isSnap || isRecalled)) return;      // type==2 的对方图片全部都存，不限闪照
url = normalizeURL(msg.content) ?: (isRecalled ? normalizeURL(msg.destroyUrl) : nil);
if (!url) return;
异步写 .info.plist（name / uid=from / sessionId / unionUid）;
saveMedia(url, ownerUid = from, isVideo = NO);       // fn_57edc
```

### 存图 `fn_57edc(urlString, ownerUid, isVideo)` → 下载 `fn_58768` → 完成回调 `fn_58cd0`

```
path = Documents/BluedHook/Sessions/<ownerUid>/<md5(url.absoluteString)><.jpg|.mp4>
串行队列里：命中 .deleted-images.plist → 返回；文件已存在且能解码 → 记入 done 返回；
在"失败退避期"内 → 返回；否则 NSURLSession downloadTaskWithURL:(原始 URL，不加后缀)
完成：HTTP 200 且文件有效 → 移动到 path；否则删除临时文件并记录退避时间，
日志 "[HeIsSnap] Save failed: HTTP=%ld network=%ld file=%ld valid=%d"
```

### 撤回：`fn_46750`（`p_handlePushPackage:` hook）+ 完成块 `fn_668b8`

```
noRecall = HeIsNoRecallEnabled（未设置则写入 YES）
if (pkg.messageType == 55 && 会话/发送者不在屏蔽名单) {
    service 用 gji_getAllMessagesWithToken:complete: 异步取整个会话的消息；
    if (noRecall) return nil;            // 不调 orig：Blued 永远不知道这次撤回，原消息原样保留
}
完成块：在消息数组里找 msgId == pkg.messageId 的原消息 found
  if (HeIsShowHistorySnapEnabled && found.type == 2 && 不是我发的)
        url = normalizeURL(found.content) ?: normalizeURL(found.destroyUrl);  saveMedia(url, ...)
  if (noRecall) {
     found 存在 → extra[BLUED_HOOK_IS_RECALLED] = YES; [service updateMessage:found];
     found 不存在 → new GJIMMessageModel{type=1, msgId, content="对方尝试撤回此消息，但本地未找到原内容。",
                                        msgExtra={BLUED_HOOK_IS_RECALLED:YES}}; [service addMessage:];
  }
自己发的 24/25/9：在推送阶段就改成 2/5/1 并打标记（"照片由闪照转换而成"等提示给自己看）
```

### 单聊页装载：`fn_486fc`（`setMessages:` hook）

```
for (msg in messages) saveIfWanted(msg);                    // 见 fn_575b8
if (闪照转普通 || 闪视频转普通 || 闪文转普通)
  for (msg in messages) {
     if (![msg isKindOfClass:NSClassFromString("GJIMMessageModel")]) continue;
     saveIfWanted(msg);
     type = msg.type; extra = msg.msgExtra;
     闪文(type 9)：需要闪文开关；其它：type∈{24,25} 或 (type==26 && isTimeLimited(extra))
     if (我发的 || 发送者在屏蔽名单) continue;
     url = normalizeURL(msg.content);
     if (url.length) { msg.content = url; msg.type = (type==24 ? 2 : 5); if (type==25) extra[BLUEDHOOK_VIDEO_URL]=url; }
     移除 time_limited_status / time_limited_msg_read_time; extra[对应标记] = YES; msg.msgExtra = extra;
     [GJIMDBService gji_updateMessage:msg];                 // 落库，下次进来直接是普通图片
  }
orig(messages)
```

### 单聊 cell：`fn_4a51c`（`BDChatBasicCell setupData` hook）

```
orig(); saveIfWanted(self.message);
移除旧的 tag==1069 视图（以及文案含"对方尝试撤回此消息…"的旧提示）；
extra = self.message.msgExtra; text = nil;
if (extra[BLUED_HOOK_IS_RECALLED])  text = content 含 "burn-chatfiles" ? "闪照已被对方撤回" : "已拦截对方撤回该条消息";
if (extra[BLUEDHOOK_IS_SNAPIMG])          text = "照片由闪照转换而成";
if (extra[BLUEDHOOK_IS_DESTROYED_VIDEO])  text = "视频由闪视频转换而成";
if (extra[BLUEDHOOK_IS_FLASHTXT])         text = "消息由闪文转换而成";
if (text) 新建 UILabel（tag 1069）加到 contentView；
```

## 6. 两条显示链路（本次问题的核心）

### 6.1 单聊页：图片仍由 Blued 原生按 `content` 里的 URL 加载，插件不参与取图

`-[BDChatImageCell setupData]`（Blued 7.50.8，`0x100caf874`）：

```
parts = [content componentsSeparatedByString:@"||"];
parts.count >= 2 → 先用 parts.firstObject 作 key 查缓存，没有再用 parts.lastObject；
否则              → key = content（必须以 "http" 开头，否则不取图）
img = [[SDImageCache sharedImageCache] imageFromCacheForKey:key];    // 先内存、后磁盘
命中 → imageContentView.image = img;
未命中 → sd_setImageWithURL:[NSURL URLWithString:key]
               placeholderImage:@"msg_chat_image_default" completed:^(… img …) {
             有图：按图片尺寸 p_setupImageViewSize: 后 setImage:；
             失败：什么都不做，cell 一直停在默认占位图 };
```

- 缓存键就是 `content`（或它用 `||` 分段后的首/尾段），**没有 `!o.png`、`!Head.jpg` 之类的后缀**。
- 插件在这条链路上只做了两件事：把闪照/闪视频改成普通图片类型（第 5 节）、加一条文字提示（`fn_4a51c`，不碰 `imageContentView`）。没有 hook 拦截 `sd_setImageWithURL…` / `SDImageCache`，也**没有"URL 取不到就回退到本地留存文件"的逻辑**（插件没有；本仓库 2026-12-16 起补了这个回退，见第 8 节）。
- 插件下载留存时用的也是 `content`（`fn_58100`：去空白 → `URLWithString:` → scheme 为 http/https 且有 host → `absoluteString`，不改写 URL），所以单图消息下 **留存文件名 = md5(单聊页的缓存键)**，两边是对得上的。

Blued 自带的 SDWebImage（5.x，全局单例 `default` 命名空间）的缓存策略——全是默认值，Blued 没有改过（`setMaxDiskAge:` / `setMaxDiskSize:` 的其它调用点都落在广告 SDK 自带的另一套 `CSJSD…` 里，与聊天无关）：

| 项 | 值（地址） | 含义 |
| --- | --- | --- |
| `maxDiskAge` | 604800 秒（`-[SDImageCacheConfig init]` `0x10261f3b4`） | 磁盘文件超过 7 天算过期 |
| `maxDiskSize` | 0（同上） | 不按容量淘汰 |
| 何时清过期文件 | 进入后台 / 即将退出（`-[SDImageCache initWithNamespace:diskCacheDirectory:config:]` 注册了 `UIApplicationDidEnterBackgroundNotification`、`UIApplicationWillTerminateNotification`） | 每次切后台都会删掉已过期的文件 |
| 过期按哪个时间算 | 文件修改时间（`-[SDDiskCache removeExpiredData]` `0x102618138`，`diskCacheExpireType` 默认 0） | 读缓存**不续期**（`-[SDDiskCache dataForKey:]` `0x102617ca8` 只读文件），7 天从最后一次下载落盘算起，不是从最后一次查看算起 |
| 设置页"清理缓存" | `-[BDGeneralSettingViewController clearCache]` `0x103b3df68`：`[[SDImageCache sharedImageCache] clearMemory]` + `clearDiskOnCompletion:nil` | 一键清空整个图片磁盘缓存 |

### 6.2 闪照厅：读 Documents 里的永久副本

浮动按钮 `bqn` 的面板（标题"闪照厅"），以及会话页"闪照展览厅" `klax`（按人分组 `jled`）：数据源是 `Documents/BluedHook/Sessions/*` 目录扫描（`fn_efa4` / `fn_6c680`），按**本地文件路径**读图、用 `QLPreviewController`（`ffo`）打开。

两条链路的数据源不同：闪照厅读的是 Documents 里的永久副本；单聊页只认 URL，本地留存文件对它来说不存在。只要 SDWebImage 缓存里还有、或者 URL 还能下载，单聊页就显示；两者都没有时 cell 停在默认占位图，而闪照厅不受影响。

## 7. 本仓库对该插件的依赖点（插件一改就会静默失效）

| 本仓库文件 | 依赖的插件内部实现 |
| --- | --- |
| `bluedXHookDylib/Logos/BearChatPhotoNoticeStyle.h` | UILabel `tag == 1069` 且文案精确等于三条提示之一，且调用方镜像为 `YuJianProCore.dylib` |
| `bluedXHookDylib/Logos/BearPhotoTransfer.h` | 留存路径 `Documents/BluedHook/Sessions/<uid>/<md5(url)>.jpg`、`.info.plist` 的 `uid`/`sessionId`、msgExtra 的 `BLUEDHOOK_IS_SNAPIMG`/`BLUED_HOOK_IS_RECALLED`、`burn_chatfiles/` 子串；另按 `url!o.png`、`url` 两个 key 去 SDImageCache 取（**`!o.png` 这个键与原生 cell 不符，见第 8 节**） |
| `bluedXHookDylib/Logos/BearChatPhotoDiagnostics.h` | 同上这些 key / 子串的日志追踪 |
| `bluedXHookDylib/Logos/BearChatPhotoLocalFallback.h` | Blued 原生方法 `-[BDChatImageCell setupData]`；原生缓存键规则（`content`，或 `||` 分段的首/尾段）；留存路径 `Documents/BluedHook/Sessions/<fromId>/<md5(url.absoluteString)>.jpg`；SDWebImage 运行时查找的四个选择器（`sharedImageCache`、`imageFromCacheForKey:`、`storeImage:imageData:forKey:toDisk:completion:`、`storeImage:forKey:toDisk:completion:`） |
| `bluedXHookDylib/Logos/BearMapUnlockFix.h` | 插件的 `HeIsMapAvatarClearEnabled`（`-[BDAvatarSurroundingModel is_unlock]`、`+[BDPrivilegeService needToBuyPrivilege:sender:]`）和 `HeIsLocalVIPEnabled`（`-[BDProfile vip_grade]`）；Blued 原生类与方法 `BDAvatarSurroundingModel`（`is_unlock`、`uid`）、`BDProfile`（`vip_grade`、`_vip_grade` ivar）、`BDNearbyMapSearchController`（`handleMapFriendSelection:`、`p_pushPrivateChatWithMapFriend:`、`p_shouldShowFreeUnlockBubble`、`p_forwardToBuyWithPid:`）、`BDNearbyMapCoverView`（`p_updateLeftCountLabel`） |

## 8. 调查记录：单聊页撤回图/闪照偶尔不显示（2026-12-16，静态分析）

**结论**：单聊页从来不读插件的留存文件，只靠 `content` 里的 URL（先查 Blued 自带的 SDWebImage 缓存，没有就联网下载）。留存副本只存在于 `Documents/BluedHook/Sessions/…`，只有闪照厅去读。所以"缓存里有 / URL 还活着"时单聊页正常，否则停在默认占位图，而闪照厅始终能显示。**不是留存失败，是单聊页的显示链路没有接上留存文件。**

"有时候"的触发条件（机制已由反汇编确认；服务端对已销毁/已撤回 URL 的行为是推断）：

| 触发 | 机制 | 表现 |
| --- | --- | --- |
| 设置页点过"清理缓存" | `clearDiskOnCompletion:` 清空整个图片磁盘缓存，之后只能靠 URL | 服务器已不再提供的图立刻全部不显示，闪照厅不受影响 |
| 图片落盘超过 7 天没再下载过 | 切后台 / 退出时被当作过期文件删掉 | "放久了再打开就没有了" |
| 单聊页首次取图时 URL 已失效 | 闪照到达时插件立刻自己下载留了一份（`fn_575b8`）；而 Blued 的图片 cell 是在消息被转成普通图片、页面装载之后才按 URL 取图，这时 `burn_chatfiles/…` 若已销毁/过期，缓存里没有、下载也失败 | 转换后第一次打开就不显示，闪照厅却有 |
| 当时离线 / 请求失败 | cell 的失败回调什么都不做，也没有重试，要等下次 cell 重新 setup 才会再试 | 偶发 |

**没有验证、需要真机日志确认的**：`burn_chatfiles` / `chatfiles` 的 URL 在闪照销毁、消息撤回之后服务端返回什么（403 / 404 / 200）。复现时看本仓库 `BearPhotoDiagnostics.h` 打的 `[PhotoTrace]` Network 日志里对应请求的 HTTP 状态：失败的那张图若单聊页请求返回非 200、而 `Sessions/<uid>/<md5(url)>.jpg` 存在，即坐实。

**顺带发现**：`BearPhotoTransfer.h` 里按 `url!o.png` 去 SDImageCache 取图的假设与原生 cell 不符（原生键就是 `content`），那一项查找实际取不到东西；不影响上面的结论，未改动。

**修复（2026-12-16 已实现；当天 18:02 随蒲公英内测包发布 https://www.pgyer.com/wuzhongren-ios ，版本 7.50.8 build 3，更新说明「更新推送配置」；尚未真机验证）**：新增 `bluedXHookDylib/Logos/BearChatPhotoLocalFallback.h`，并在 `bluedXHookDylib.xm` 里用 `%group BXChatPhotoLocalFallback` hook 原生 `-[BDChatImageCell setupData]`（四个子类 `BDChatImageCellSelf` / `…PrivateOther` / `…GroupNormal` / `…GroupManager` 都不重写它，一并覆盖）。调用原生实现**之前**：按原生同样的规则算出缓存键，缓存里没有、且 `Sessions/<fromId>/<md5(url.absoluteString)>.jpg` 存在时，用 `storeImage:imageData:forKey:toDisk:completion:` 把留存文件**原样字节**写进 SDImageCache（内存 + 磁盘），原生 cell 随后照常命中，尺寸计算和点开大图都走原生逻辑。对 `Documents/BluedHook` 只读。上表四种触发都能覆盖；在闪照厅里删掉的照片（文件已不存在）不会被恢复；写进 SDImageCache 的副本仍受 7 天过期和「清理缓存」影响，过期后下次显示会重新喂。日志：`[PhotoTrace][LocalFallback] seeded | noLocalCopy | decodeFailed | unsupported`（`noLocalCopy` 只对闪照/撤回图记录）。构建：`xcodebuild -project bluedXHook.xcodeproj -scheme bluedXHookDylib -configuration Release -sdk iphoneos build CODE_SIGNING_ALLOWED=NO` 通过；比改动前多两条 `-Wundeclared-selector` 警告（`setupData`），和文件里其它 hook 的同类警告一致。真机验证方法：打开一个图片停在占位图、而闪照厅里还有这张图的会话，应当直接显示，日志里有一条 `seeded`。

## 9. 闪照厅文件会不会被删（2026-12-16，静态分析）

留存目录在 App 数据容器的 `Documents/BluedHook/Sessions/`，三方面都查过：

| 谁 | 会不会删 | 依据 |
| --- | --- | --- |
| 插件自己 | 只有一个入口：闪照厅里长按/菜单「删除这张照片」 | 菜单 `fn_8a00` / `fn_c07c` → 删除流程 `fn_8e1c` → `fn_50e9c`（校验路径在 Sessions 内 → `removeItemAtPath:` → 写入 `.deleted-images.plist`）。插件里没有按时间或数量自动清理的逻辑；「清除历史记录」（`-jdko clearHistory`）清的是虚拟定位历史，与照片无关 |
| 本仓库 | 不删，只读 | 只有 `BearPhotoTransfer.h`、`BearChatPhotoDiagnostics.h` 读这个目录；`Diagnostics/` 删的是自己的报告文件（`BluedHookX/…` 和 tmp） |
| Blued | 不认识这个目录 | 二进制里没有 `BluedHook` 字样；设置页「清理缓存」（第 6.1 节）清的是 SDImageCache（在 `Library/Caches`）、视频、直播贴纸、动态/圈子缓存。没有逐个审计 Blued 的每一处 `removeItem`，退出登录/注销账号这类流程未单独核对 |

覆盖安装：只要 bundle ID 不变（现为 `bear.bluedxhook.com`），iOS 保留原数据容器，`Documents` 原样保留。卸载才会连数据容器一起删。如果哪天换了 bundle ID 或换了签名工具导致被当成另一个 App，看到的就是空的，旧文件还在旧 App 的容器里。

## 10. 设置页离开时会把导航栏重新藏起来（2026-12-18，静态分析 + 真机现象）

**现象**：底包换成 Blued 7.52.2 (5) 之后，从插件设置页右上角进入「诊断与日志」，页面没有导航栏：没有标题、没有返回按钮，预览页右上角的「上传诊断日志」也看不见。真机截屏确认过；7.50.8 上没有这个问题。

**机制**：`-[tjq viewWillDisappear:]`（`raw/classes.txt` 里 imp `0x282c8`；反汇编 `0x282c8`–`0x283c8`）先调 super，再取 `self.navigationController`：

| 步骤 | 地址 | 做什么 |
| --- | --- | --- |
| 1 | `0x28344` | 保存过原来的 `standardAppearance` 就设回去 |
| 2 | `0x2837c` | 保存过原来的 `scrollEdgeAppearance` 就设回去 |
| 3 | `0x28394`–`0x283ac` | 读一个 `BOOL` ivar（记的是「进入设置页前导航栏是否隐藏」）；等于 1 就 `[nav setNavigationBarHidden:YES animated:NO]` |

保存和显示是打开设置页的那个函数做的（`raw/funcindex.txt` 里同时引用 `isNavigationBarHidden`、`setNavigationBarHidden:animated:`、`standardAppearance`、`scrollEdgeAppearance` 的几段）。关键在第 3 步**不区分是返回还是被别的页面盖住**：只要设置页底下那一页的导航栏是藏着的，从设置页 `pushViewController:` 进去的任何页面都会没有导航栏。

**为什么 7.50.8 没事、7.52.2 有事（推断）**：插件二进制没变（UUID 仍是 `B3E9EBE2-…`），变的只能是宿主。7.52.2 里设置页底下那一页的导航栏进入前就是藏着的，于是第 3 步那个 ivar 为 1；7.50.8 里不是。没有逐页核对是哪一页藏的。

**排除掉的嫌疑**：7.52.2 给 `BluedNavigationController` 加了一套折叠屏（iPhone Duo）用的「双按钮」逻辑，会保存和恢复右上角按钮与导航栏显隐（`bd_updateDuoMainNavigation` `0x100bd8bb8`、`bd_restoreDuoMainNavigation` `0x100bd9c1c`、`navigationController:willShowViewController:animated:` `0x100bda0fc`，地址对应 7.52.2 主程序）。它们都以 `+[BDDeviceEnvironment isDuoWindow:]` 为前提，普通机型不触发。它自己的 `pushViewController:animated:`（`0x10000c8a4`）只是关掉侧滑返回手势、并给被推入的页面设 `hidesBottomBarWhenPushed`。与本问题无关。

**本仓库的对策（2026-12-18 已实现，当天真机验证通过）**：

- `Diagnostics/BXDiagnosticsPage.h` 定义协议 `BXDiagnosticsPageNavigation`（`bxNeedsNavigationBar`），`BXDiagnosticsPage` 和 `BXReportPreview` 遵从；两个页面在 `viewWillAppear:`、`viewDidAppear:` 里各调一次 `setNavigationBarHidden:NO` 兜底。
- `bluedXHookDylib.xm` 的 `%hook UIViewController` `viewWillDisappear:` 里，设置页（`tjq`）调完 `%orig` 之后调 `BXKeepNavigationBarForDiagnostics`：此时导航栈顶若是遵从该协议的页面，且设置页不是正在被 pop（`isMovingFromParentViewController` 为假），就把导航栏重新显示出来。必须放在 `%orig` 之后，因为插件就是在它自己的 `viewWillDisappear:` 里藏的。
- 以后再从设置页往里推新页面，让那个页面遵从 `BXDiagnosticsPageNavigation` 即可，不用再改 `.xm`。
- 真机验证（2026-12-18，iPhone 12 Pro、iOS 18.5、宿主 7.52.2）：进「诊断与日志」和「确认报告内容」时导航栏都正常显示，上传成功，日志在 Cloudflare R2 里取回无误。顺带发现的两处界面问题已改：返回按钮默认带上一页标题，两个页面的 `navigationItem.backButtonDisplayMode` 设为 `Minimal` 只留箭头（不用自定义 `leftBarButtonItem`，侧滑返回不受影响）；确认页右上角原本还有一个上传按钮，和页面底部的重复，去掉了右上角那个。11:56 真机截屏：「诊断与日志」页返回按钮只剩箭头，「确认报告内容」页的返回箭头和单个上传按钮未截到（用户当次上传流程走通）。

## 11. 打开别人主页时弹「请下载"Blued 极速版"并升级到最新版本体验地图」（2026-12-18，静态分析 + 用户截图与确认，未抓包）

**现象**：内测用户截图，打开一个别人的主页时弹出上面这句提示；主页资料是空的（默认头像、没有昵称、0 关注 0 粉丝、「该用户暂未发布内容」）。同一天用户在测试机（宿主 7.52.2）打开「开启地图找人」后复现：从地图点头像进入主页，看不到详情。

**已核实**：

- 这句话不在 Blued 主程序里（7.52.2 整个 `.app` 3490 个文件按 UTF-8 和 UTF-16 都搜过），不在插件里，也不在本仓库代码里。它是服务器返回的文字，由 App 弹出来。
- 插件里唯一一处「极速版」在 `fn_425f4`（别人主页头部那一行信息），用来标对方用的是「普通版 / 极速版 v几」，和这句提示无关。
- 插件在地图上挂的钩子：`BDAvatarSurroundingModel` 的 `outOfDistance`、`is_unlock`（绕过地图头像锁定），`BDMapBlurBaseView` 的 `applyBlurAlpha:`、`applyBlurRadius:`（去掉打码），`BDNearbyMapSearchController` 的 `p_fetchUserInfo`（`fn_3a630` 记下被点头像的 uid，日志 `[HeIs] map clicked uid captured from model: %@`），以及 `NSURLRequest` 的 `requestWithURL:`、`requestWithURL:cachePolicy:timeoutInterval:`、`initWithURL:`、`initWithURL:cachePolicy:timeoutInterval:`（都经过 `fn_6257c`）。
- 这几个钩子都先看插件设置里的开关 `HeIsMapAvatarClearEnabled`（设置页里叫「开启地图找人」）。开着时：`outOfDistance` 直接返回 NO，`is_unlock` 直接返回 YES，`applyBlurAlpha:`、`applyBlurRadius:` 直接跳过不打码；关着时一律调原实现，地图就是 Blued 原样（头像打码、底部卡片显示「免费解锁 (3)」）。
- `fn_6257c`：URL 同时含 `/users/0?` 和 `map_avatart_location` 时，把 `/users/0?` 换成 `/users/<uid>?`，`/ticktocks/users/0/timeline` 换成 `/ticktocks/users/<uid>/timeline`，日志 `[HeIs] map uid fix: %@ -> %@`。`fn_627b0`：把 `blued://` 或 `native.blued.cn` 链接里的 `uid=0&`、结尾的 `uid=0` 换成记下的 uid，日志 `[HeIs] map blued url fix: %@ -> %@`。
- `map_avatart_location`（多一个 t）在 Blued 7.50.8 和 7.52.2 的主程序里都不存在，Blued 里只有埋点名 `map_avatar_location_tip_bubble`。所以 `fn_6257c` 的改写在现在的宿主上不会触发。
- 插件的「折叠定位 / 位置追踪」用的是 `https://maps.apple.com/?q=%f,%f&z=15` 和 nominatim 反查地址，不调 Blued 的地图接口。本仓库的钩子不碰地图，也不碰弹窗。
- Blued 7.52.2 这一侧（`classes_7522.txt`）：`-[BDNearbyMapSearchController mapView:didSelectAnnotationView:]` → `handleMapFriendSelection:` → `showAvatarGuideViewControllerForUid:`；未解锁走 `unlockAvatar:`、`p_oneCountAvatarUnlockAlert`（「免费解锁」次数）。类里还有 `BDMapNewVersionGuideView` 和 `p_showGuideView`，Blued 自己也在把地图往新版本上引。地图头像的模型是 `BDAvatarSurroundingModel`（`uid`、`encrypt_uid`、`is_unlock`、`needBlur`、`avatar_is_fuzzy` 等）。
- 「开启地图找人」默认是关的（设置里没存过时 `boolForKey:` 返回 NO），要用户自己打开才会遇到。
- Blued 7.52.2 点头像的流程（主程序反汇编）：`-[BDNearbyMapSearchController mapView:didSelectAnnotationView:]`（`0x100e1e284`）按 annotation.title 分支：`影子`、`影子头像`、`本体`（自己的 uid，直接 `BDMediator_showHomeController:`）、`他人头像`、`活动`、`行程`。`他人头像` 的 annotation.subtitle 是一段 JSON，用 `[BDAvatarSurroundingModel mj_objectWithKeyValues:]` 还原成模型，`source` 设为 `avatar`，再调 `handleMapFriendSelection:`（`0x100e1e698`）。后者看 `model.is_unlock`：为真 → `p_pushPrivateChatWithMapFriend:`（`0x100e1eb90`，**打开聊天页**，`[PrivateChatViewController initWithChatUserNickName:chatUserUid:chatUserHeadImageUrl:vbadge:isFromMessageView:isPeep:searchMsgModel:]`，`chatUserUid` 是模型的数字 `uid` 转成的字符串）；为假 → 按「免费解锁」次数、付费地图次数走 `unlockAvatar:`、`p_showUsePayMapFriendsTipView`、`showAvatarGuideViewControllerForUid:`（弹 `BDMapAvatarGuideViewController`，就是地图底部那张大卡片）、`mapFriendsSingleExperiment:`、`showLocationVipAlert:`。插件把 `is_unlock` 强行改成真，所以没解锁的头像一点就走去打开聊天页。

**现场记录（2026-12-18 16:59，测试机、宿主 7.52.2，带临时记录的调试包；记录代码在 `bluedXHookDylib/Logos/BearMapProfileTrace.h` 和 `.xm` 的 `%group BXMapProfileTrace`，落在 App 容器 `Library/Caches/BluedHookX/map-profile-trace.log`）**：

1. 地图上没解锁的人，模型里 `uid=999999999`（服务器给的占位值），`encrypt_uid` 才是真的（当次是 `JBkVvY`），另有 `name`、`distance`、经纬度；`is_unlock=1` 是插件钩子强行返回的。annotation 是 `BMKPointAnnotation`，模型在它的 subtitle（JSON）里。
2. 点头像 → `p_pushPrivateChatWithMapFriend:` → 用 `999999999` 打开 `PrivateChatViewController` → `GET /users/999999999/basic?from=is_from_map` 返回 200 → 约 1.5 秒后 `+[BDHomeViewController homeViewControllerWithUserId:]` 收到 `999999999` → `GET /users/999999999?…` → **HTTP 403，`code` 4031010，`message`「请下载"Blued极速版"并升级到最新版本体验地图」** → 资料为空、弹出这句；`/ticktocks/users/999999999/timeline` 返回空列表。
3. 所以那句提示就是 `GET /users/999999999` 的响应。服务器明确拒绝占位编号，真实编号只有走 Blued 自己的解锁流程（「免费解锁」次数或付费）之后才会给。主页头部「0.30km」和「30天前」两个标签叠在一起，就是内测截图里那个「030天前」。

**顺带查清的第二个插件交互问题（2026-12-18，静态分析）**：插件的「解锁本地VIP」（`HeIsLocalVIPEnabled`，`fn_597fc` 默认自动开启）hook 了 `-[BDProfile vip_grade]`（`0x4bd18`），对子类 `LoginData` 强行返回 `2`。而 Blued 7.52.2 在 `-[BDNearbyMapSearchController handleMapFriendSelection:]`（`0x100e1e770`、`0x100e1eaac`）处理未解锁用户时，仅在 `vipGrade == 0 && avatar_unlock_count >= 1` 时走免费解锁（`unlockAvatar:` / `showAvatarGuideViewControllerForUid:`）；否则即使有免费解锁次数也会直接跳过并弹 VIP 购买提示（`showLocationVipAlert:`）。同类的 `p_shouldShowFreeUnlockBubble`（`0x100e22ca8`）和 `-[BDNearbyMapCoverView p_updateLeftCountLabel]`（`0x1006bf1f4`）也会受假 `vip_grade` 影响隐藏免费解锁提示；另外 `p_forwardToBuyWithPid:`（`0x100e1aae4`）调用的 `+[BDPrivilegeService needToBuyPrivilege:sender:]` 在 `HeIsMapAvatarClearEnabled` 开启时会被插件 `0x4c628` 吞掉。

**本仓库的修复（2026-12-18 已实现，用户真机验证通过，随提交 `8da438f` 发布到蒲公英）**：保留地图看清头像功能，不绕过 Blued 服务端解锁限制，按真实锁定状态走 Blued 原生解锁流程并删掉临时现场记录代码（`BearMapProfileTrace.h` 与 `%group BXMapProfileTrace`）：

- `bluedXHookDylib/Logos/BearInternalTestAccess.h`：新增线程局部标记 `BearMapReadsRealUnlockState`，并在 `NSUserDefaults boolForKey:` 钩子中（不依赖 `BEAR_INTERNAL_TESTING` 宏）于该标记开启时对 `HeIsMapAvatarClearEnabled` 返回 `NO`，使插件对应钩子让位。
- `bluedXHookDylib/Logos/BearMapUnlockFix.h` 与 `bluedXHookDylib.xm` 的 `%group BXMapUnlockFix`：
  1. `-[BDAvatarSurroundingModel is_unlock]`：开启 `BearMapReadsRealUnlockState` 读 Blued 原生真实解锁状态，并在 `uid <= 0 || uid == 999999999` 时兜底返回 `NO`。底部卡片随之正确显示「免费解锁(N)」/「解锁」，不再误判为已解锁。
  2. `-[BDNearbyMapSearchController p_pushPrivateChatWithMapFriend:]`：防御性拦截占位 `uid`（`<= 0` 或 `999999999`），避免打开无效会话及空主页 403 报错。
  3. `-[BDProfile vip_grade]` 配合 `handleMapFriendSelection:`（仅未解锁对象）、`p_shouldShowFreeUnlockBubble`、`-[BDNearbyMapCoverView p_updateLeftCountLabel]`：在地图免费解锁判定与计数展示期间直接读取 `_vip_grade` 真实 ivar，避免默认的本地 VIP 假值吞掉非 VIP 用户的合法免费解锁次数。
  4. `-[BDNearbyMapSearchController p_forwardToBuyWithPid:]`：开启 `BearMapReadsRealUnlockState`，避免无免费次数时点击购买被插件吞掉。
- 已解锁用户（或通过原生解锁流程拿到真实 `uid` 后）照常打开聊天与个人资料，不再触发 `GET /users/999999999` 的 403 报错。
- 这个修法依赖本仓库的钩子装在插件钩子之后（`%orig` 调到的是插件的处理器，再由它调 Blued 原实现）。换插件版本或加载顺序变化后要重新验证；安装结果看日志 `[bluedXHook][MapUnlock] installed …`。
