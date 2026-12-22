# LaunchView（Blued 的「等待 logo」层）—— 冷启动后首页点不动的原因

> 用途：调查「冷启动后首页已经出来，但要等几秒才能点、能滑」时找到的**根因**。
> 结论：Blued 会在主 Window 上盖一层 `LaunchView`，要等「首页可以显示」和「开屏用完」两个条件都满足才淡出移除。插件把这层用的启动图换成了透明图（`BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE`），它就成了一层看不见的挡板：首页看得见，触摸全被它接走，直到开屏流程结束。测试机上实测是首页出现后 **7.5 秒**。
> 修法（2026-12-17 用户定）：`BEAR_DISABLE_WAITING_LOGO`，把显示这层的两个方法置空，见第 5 节。
> 之前怀疑的 `BDSplashContainerView` 已被实测排除，过程见 [BluedSplashAd 备忘](../BluedSplashAd/README.md)。

## 0. 分析的是哪个版本

| 项 | 值 |
| --- | --- |
| 文件 | `bluedXHook/TargetApp/Blued X_7.50.8.ipa` 内的 `Payload/Blued.app/Blued`（7.50.8 build 3） |
| Mach-O UUID | 见 [YuJianProCore 备忘](../YuJianProCore/README.md) 第 0 节 |
| 分析日期 | 2026-12-17 |
| 实测设备 | 测试机「测试ip12pro」（iPhone 12 Pro），带 `BEAR_TRACE_TOUCH_DESTINATION` 日志的构建 |

## 1. 类与反汇编结论

`class-dump` 里的声明：

```
@interface LaunchView : UIView
+ (void)setTest:(long long)arg1;
+ (void)handleWaitingLogoViewForHaveShow:(_Bool)arg1;
+ (void)removeWaitingLogoView;
+ (void)showWaitingLogoView;
+ (void)nearbyPageCanShow;
+ (void)splashUseFinish;
- (id)initWithFrame:(struct CGRect)arg1;
@end
```

IMP（未滑动基址 `0x100000000`）与还原出的逻辑，原始反汇编见 `raw/launchview-disasm.txt`（已把消息桩注释成选择器）：

```
+[LaunchView showWaitingLogoView]        0x100a721f8
    flagSplashDone = NO;  flagNearbyReady = NO;            // 两个静态布尔：0x109237fa0 / 0x109237fa1
    window = [AppDelegate sharedInstance].appDelegateModel.window;
    if ([window viewWithTag:0x3aca]) return;               // 15050，已经在显示就不再加
    if (window) {
        view = [[LaunchView alloc] initWithFrame:window.frame];
        view.tag = 0x3aca;
        view.frame = window.frame;                          // 和窗口一样大
        view.alpha = 1.0;
        [window addSubview:view];                           // 直接加在主 Window 上
    }

+[LaunchView splashUseFinish]            0x100a721a0
    flagSplashDone = YES;
    if (flagNearbyReady) [LaunchView removeWaitingLogoView];

+[LaunchView nearbyPageCanShow]          0x100a721cc
    flagNearbyReady = YES;
    if (flagSplashDone) [LaunchView removeWaitingLogoView];

+[LaunchView removeWaitingLogoView]      0x100a7233c
    flagSplashDone = NO;  flagNearbyReady = NO;
    window = ...window;
    [[window subviews] enumerateObjectsUsingBlock:^(UIView *v, ...) {
        if ([v isKindOfClass:[LaunchView class]] && v.tag == 0x3aca) { found = v; stop = YES; }
    }];
    if (found) [UIView animateWithDuration:d animations:^{ found.alpha = 0; }
                                 completion:^{ [found removeFromSuperview]; }];

+[LaunchView handleWaitingLogoViewForHaveShow:]   0x100a725a8
    window = ...window;
    在 window.subviews 里找到 LaunchView（类 + tag 0x3aca）；
    找到就 setAlpha: → [window bringSubviewToFront:] → setAlpha:
    // 热启动时把这层再提到最前面。具体透明度数值没解

-[LaunchView initWithFrame:]            0x100a72794
    [super initWithFrame:…];
    两个 UIImageView，各用 [UIImage imageNamed:<常量串>] 取图，用 Masonry 贴满父视图
    // 这层的全部内容就是这两张图（启动图 + logo）；两张都走 +imageNamed:
```

要点：

- 这层是 `UIView`，`userInteractionEnabled` 默认 YES，里面只有不接收触摸的 `UIImageView`。它自己接收触摸，盖在最上面时下面的一切都点不到。
- **撤除要同时满足两个条件**。首页早就准备好了，实际在等的是 `splashUseFinish`，它由开屏广告流程调用。
- 它有三种出场：冷启动 `showWaitingLogoView` 新建并加到窗口；热启动 `handleWaitingLogoViewForHaveShow:` 把已有的再提到最前。在插件包里两种情况下它都是看不见的挡板。
- 广告不是画在这层里的：开屏广告是后面单独加到窗口 / 根页面上的，本来就盖在它上面。撤不撤这层，广告显示不变。

## 2. 真机证据（`raw/touchtrace-20261217.log`）

日志来自 `bluedXHookDylib.xm` 里的 `BEAR_TRACE_TOUCH_DESTINATION`：手指按下时对每个可见 Window 做 `hitTest:withEvent:` 记录命中的视图链；首页 TabBar 控制器出现后第 1、3、5、8 秒各记一份盖住窗口 ≥80% 面积的视图。只有类名、坐标和毫秒数，没有用户内容。

| 启动 | 首页出现 | 触摸被 `LaunchView` 接走 | 第一次打到真正的控件 |
| --- | --- | --- | --- |
| 第一次（点聊天 tab） | t=2883ms | t=3534 ～ 9958ms，共 20 次，全是 `hit=LaunchView > UIWindow` | t=10410ms，`UIButton > BDTabBarItem > BluedTabBar`（晚 7.5 秒） |
| 第二次（滑首页） | t=2538ms | t=2775 ～ 9550ms，共 9 次 | t=10020ms，`BDNearbyListPublicUserInfoView > … > BDNearbyScrollView`（晚 7.5 秒） |

窗口快照（两次一致）：

```
snapshot phase=home+1s window#0=<UIWindow level=0.0 alpha=1.00 hidden=0 root=BluedBaseTabbarController> topSubviews=2 covering=8
snapshot.covering phase=home+1s window#0 depth=1 covers=100% alpha=1.00 interactive=1 bg=(nil) chain=LaunchView > UIWindow
snapshot.covering phase=home+1s window#0 depth=2 covers=100% alpha=1.00 interactive=0 bg=(nil) chain=UIImageView > LaunchView > UIWindow
snapshot phase=home+8s window#0=<UIWindow …> topSubviews=1 covering=7        ← LaunchView 已经没了
snapshot.tabbar phase=home+1s tab=BluedTabBar win=UIWindow interactive=1 hidden=0 alpha=1.00
```

- `LaunchView` 在 home+1s、+3s、+5s 都在，home+8s 已移除。
- 整个过程里 TabBar 自己一直是可见、可交互的；`BDReleasingProgressWindow`、`BDLivePlayWindow` 两个窗口一直是隐藏的。
- 同期 App 自带诊断日志没有任何 `main.stall`：主线程没卡，页面动画和刷新照常。

### 2.1 修复后的对照（`raw/touchtrace-after-fix-20261217.log`）

同一个测试机、同一套日志，装上 `BEAR_DISABLE_WAITING_LOGO` 的构建后冷启动一次：

| | 首页出现 | 第一次触摸 | 命中 | LaunchView 出现次数 |
| --- | --- | --- | --- | --- |
| 修复前 | t=2538～2883ms | 首页后 0.2～0.7 秒 | `LaunchView > UIWindow`，持续 7.5 秒 | 快照 home+1s/+3s/+5s 都在 |
| 修复后 | t=2736ms | t=3148ms（首页后 0.4 秒） | `UIButton > BDTabBarItem > BluedTabBar`，之后每一记都落在真正的控件上 | 0；快照 home+1s 起 `topSubviews=1` |

用户在测试机上也确认「没问题了」。

## 3. 和插件的关系

`bluedXHookDylib/Logos/bluedXHookDylib.xm`：

- `BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE`（`.xm:234`）：`+[UIImage imageNamed:]` 对 `launch_screen_new`、`launch_light`、`launch_dark` 返回一张 1×1 透明图，目的是不让 Blued 自带启动图在品牌启动图之后再出现一遍。
- 控制台里进程开始 0.2 秒就有 `[bluedXHook][LaunchBrand] suppressed duplicate in-app launch_screen_new`，时间点和 `LaunchView` 被加到窗口吻合。
- 所以是**插件让这层变透明的**。官方包里这几秒用户看到的是 Blued 的启动图，看起来像「还在启动」；装了插件后变成「首页已经出来但点不动」。

## 4. 为什么要等 7.5 秒，为什么「有时候」

已证实：

- 等的是 `splashUseFinish`。开屏广告流程在首页出现后分三轮加载、移除（`移除开屏，原因=2，开屏曝光来自非缓存`），三轮跑完才结束；三次抓取里最后一轮在首页出现后 6.9～7.5 秒结束，和 `LaunchView` 消失的时刻一致。

未验证：

- 三轮的间隔和轮数是否固定，网络慢时是否更久。用户在自己手机上最初描述的是 4～5 秒，和「时长随广告流程变化」一致，但没在那台手机上量过。
- 重签包（Bundle ID 变了）里广告请求是否比官方包更容易拿不到结果，从而等得更久。

## 5. 修法与决定

| 做法 | 改动 | 结论 |
| --- | --- | --- |
| A. 看不见的层不接触摸 | 钩 `-[LaunchView hitTest:withEvent:]` 返回 `nil` | 时序不变，但层还在 |
| B. 首页一出来就提前撤 | `BluedBaseTabbarController` 出现时调 `+[LaunchView removeWaitingLogoView]` | 只管得住冷启动，管不住热启动的「再提到最前」 |
| C. 不再换成透明图 | 关掉 `BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE` | 这几秒会显示 Blued 的启动图，和品牌启动图的目标冲突。不推荐 |
| **D. 让显示它的方法失效（已采用）** | `BEAR_DISABLE_WAITING_LOGO`：`+showWaitingLogoView` 和 `+handleWaitingLogoViewForHaveShow:` 置空，各打一行日志 | 冷启动、热启动都不会出现；`+removeWaitingLogoView` 找不到它时什么都不做。2026-12-17 用户定 |

D 之前先按 B 实现过一版（`BEAR_REMOVE_WAITING_LOGO_ON_HOME`），没打包就被 D 替换了。

发布记录：2026-12-17 13:42 随蒲公英内测包发布（雾中人 7.50.8 (3)，build 10，更新说明「修复冷启动后首页已显示、但几秒内无法点击和滑动的问题」）。发布前把两个临时诊断开关置 0，发布包里不含诊断日志代码。

关于广告本身：抓到的八次冷启动里没有一条开屏广告显示过，流程每次都以「移除开屏，原因=2，开屏曝光来自非缓存」收场。第三方广告 SDK 按包名校验、重签后拿不到广告是合理推测，但日志里没有「包名不匹配」这类直接证据。广告流程本身（三轮加载、检查手机上装了哪些 App 的 `canOpenURL` 批量探测、「摇一摇」）在 2026-12-17 稍后也从源头掐掉了（`BEAR_DISABLE_STARTUP_AD_FLOW`，用户定「冷启动和回前台都掐」，14:34 随蒲公英 build 11 发布）：流程只有两个入口，各改走 Blued 自己的「不放广告」分支，入口、收尾约定和真机证据见 [BluedSplashAd 备忘](../BluedSplashAd/README.md) 第 9 节。

## 6. 重跑命令

```sh
# 类定义
D=$(mktemp -d)
unzip -q -j "bluedXHook/TargetApp/Blued X_7.50.8.ipa" "Payload/Blued.app/Blued" -d "$D"
/opt/MonkeyDev/bin/class-dump "$D/Blued" 2>/dev/null | grep -A12 "^@interface LaunchView :"
# IMP 地址与反汇编（otool -tV 要扫整个 __text，约一分钟）
xcrun otool -arch arm64 -ov "$D/Blued" | grep -A20 "^ *name +0x[0-9a-f]* LaunchView$"
xcrun otool -arch arm64 -tV "$D/Blued" | awk '/^0000000100a721a0/{p=1} /^0000000100a73000/{exit} p'
rm -rf "$D"
```

消息桩到选择器的解析用 `tools/stubsel.py`，说明见 `tools/README.md`。取触摸日志（需要构建里 `BEAR_TRACE_TOUCH_DESTINATION` 为 1）：

```sh
xcrun devicectl device copy from --device <UDID> --domain-type appDataContainer --domain-identifier bear.bluedxhook.com \
  --source "Library/Application Support/BluedHookX/TouchTrace-v1.log" --destination ./TouchTrace-v1.log
```

## 7. 目录

```
docs/reverse/BluedLaunchView/
├── README.md                              本文
├── raw/
│   ├── launchview-disasm.txt              LaunchView 全部方法的 otool -tV 输出，消息桩已注释成选择器
│   ├── touchtrace-20261217.log            修复前两次冷启动的触摸去向与窗口快照原始日志
│   └── touchtrace-after-fix-20261217.log  修复后那次冷启动的同一份日志
└── tools/
    ├── stubsel.py                         把 objc_msgSend 消息桩解析成选择器名
    └── README.md                          用法和期望输出
```
