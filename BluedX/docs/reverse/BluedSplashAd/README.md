# Blued 开屏广告系统（BDADX Splash）静态分析 + 真机启动实测备忘

> 用途：调查「冷启动后首页已经出来，但要等几秒才能操作」时查过的对象。
> **当前结论（2026-12-17 实测）**：主线程不卡，是触摸被别的视图接走。真正接走触摸的是 Blued 的「等待 logo」层 `LaunchView`，见 [BluedLaunchView 备忘](../BluedLaunchView/README.md)；它撤得慢是因为在等开屏广告流程结束（`splashUseFinish`）。本备忘记录的是开屏广告系统本身，以及那个被实测排除的嫌疑 `BDSplashContainerView`。
> **2026-12-17 追加**：开屏广告流程本身也从源头掐掉了（`BEAR_DISABLE_STARTUP_AD_FLOW`）——流程只有两个入口，各自改走 Blued 自己的「不放广告」分支。入口、收尾约定、修法和真机证据见第 9 节。
> 先读这份备忘再决定要不要重解；只有 Blued 换版本才需要用第 6 节的命令重跑。
> 第 1～5 节只跑了 class-dump 和 strings，没有反汇编；第 9 节是反汇编 + 真机日志。

## 0. 分析的是哪个版本

| 项 | 值 |
| --- | --- |
| 文件 | `bluedXHook/TargetApp/Blued X_7.50.8.ipa` 内的 `Payload/Blued.app/Blued`（7.50.8 build 3） |
| Mach-O UUID | 见 [YuJianProCore 备忘](../YuJianProCore/README.md) 第 0 节（`CFA9D0D1-3004-3CB5-AA5E-022C6817F940`） |
| 分析日期 | 2026-12-17 |
| 实测设备 | 测试机「测试ip12pro」（iPhone 12 Pro），雾中人 7.50.8 (3)，插件 1.2.0 |

## 1. 类结构（全文见 `raw/classes-splash.txt`，103 个类）

```
BDADXBaseSplashAdManager : BDADX_Base_Manager        ← 所有开屏管理器的基类
├── BDCustomBaseSplashAdManager                      ← 第三方 SDK 的封装
│   ├── BDGDTSplashAdManager <GDTSplashAdDelegate>
│   ├── BDPangleSplashAdManager <BUSplashAdDelegate>
│   └── BDKSSplashAdManager <KSSplashAdViewDelegate>
└── BDADX_*_Splash_Client_Bidding_Manager（Swift，7 个：GDT / Baidu / KS / Pangle / GroMore / Blued_Video / Blued_Image）
    BDADX_GDT_Splash_Server_Bidding_Manager
```

`BDADXBaseSplashAdManager` 的关键成员：

```
+ (id)splashWindow;                         ← 开屏有自己的 Window
+ (id)adx_theTopviewControler; / adx_theTopNoPresentedViewControler
- (id)assembleSplashContainerView:(id)arg1 needRemoveHandler:(CDUnknownBlockType)arg2;
- (id)getAssembledSplashContainerView;
- (void)removeSplashContainerView;
- (void)addBottomLogoView; / removeBottomLogoView
- (void)skipButton:(CDUnknownBlockType)arg1; - (void)doSkipButton:(id)arg1
ivar: _splashContainerView (BDSplashContainerView), _skipButton, _bottomView, _skipButtonHandler
```

`BDSplashContainerView : UIView`：ivar `_splashSuccessShow`（是否成功展示过广告）、`_needRemoveHandler`；方法 `startMonitor`。

`BDCustomBaseSplashAdManager` 多出五个回调：`successToPresentCurrentAdHandler`、`failToLoadCurrentAdHandler`、`clickedCurrentAdHandler`、`skipClosedCurrentAdHandler`、`countdownToZeroForCurrentAdHandler`。

广告页控制器（都带 `_countdownButton`、`_timer`、`_totalCountdownTime`、`_skipCloseHandler`）：

- `BDADX_Blued_Splash_Image_ViewController` ← **插件现在唯一拦的就是这个类**
- `BDADX_Blued_Splash_Video_ViewController`（`AVPlayerLayer`、`_placeholderImageView`）
- `BDSplashImageAdViewController`、`BDSplashVideoAdViewController`

耗时埋点类 `BDAnyStepTimeCostFromLaunchForSplash`：`load_nearby_start` → `load_nearby_viewDidLoad` → `load_nearby_viewDidAppear` → `load_ad_request` → `wait_server_response` → `adxEnd_success/fail` → `callShow` → `startShow` → `exposure_success/fail` → `ad_end`。说明开屏是绑在「附近」页的出现时机上的。

### 1.1 反汇编结论（`BDADXBaseSplashAdManager` 的四个方法）

地址是 Blued 主程序（未滑动基址 `0x100000000`）里的 IMP，原始反汇编见 `raw/splash-manager-disasm.txt`；`bl` 目标都是 `__objc_stubs` 里的选择器桩，按「`adrp x1` / `ldr x1` → selref → 字符串」解出来：

```
+[BDADXBaseSplashAdManager splashWindow]                          imp 0x100bfbb1c
    return [[[UIApplication sharedApplication] delegate] window];      // 就是 AppDelegate 的主 Window

-[BDADXBaseSplashAdManager assembleSplashContainerView:needRemoveHandler:]   imp 0x100bfbb8c
    // arg1 = 宿主视图（日志里「设置rootVC … 坐标」的 rootVC.view），arg2 = block
    [self.splashContainerView setFrame:arg1.bounds];
    [self.splashContainerView setNeedRemoveHandler:arg2];
    [arg1 addSubview:self.splashContainerView];
    return self.splashContainerView;

-[BDADXBaseSplashAdManager getAssembledSplashContainerView]        imp 0x100bfbc80
    return self->_splashContainerView;                                   // ivar 偏移 0x8f0

-[BDADXBaseSplashAdManager removeSplashContainerView]               imp 0x100bfbc90
    [self->_splashContainerView removeFromSuperview];
    self->_splashContainerView = nil;

（懒加载 getter，imp 0x100bfbcc4）
    if (!self->_splashContainerView) {
        self->_splashContainerView = [[BDSplashContainerView alloc] init];
        [self->_splashContainerView setBackgroundColor:[UIColor clearColor]];   // ← 透明
    }
    return self->_splashContainerView;
```

要点：

- 容器 `BDSplashContainerView` 和宿主视图一样大、**背景透明**、作为子视图加在宿主视图最上面。
- 它是普通的 `UIView`，`userInteractionEnabled` 默认为 YES：里面没有广告时也照样吃掉所有触摸，而首页在它下面看得见。
- 只有管理器调用 `removeSplashContainerView` 它才被摘掉；ivar 同时置空，下次 `assemble` 会新建一个。
- **但真机上这条路径没有被走到**：见第 5 节。

## 2. 插件现有拦截为什么没生效

`bluedXHookDylib/Logos/bluedXHookDylib.xm`：

- `BEAR_BLOCK_STARTUP_SPLASH=1`（`.xm:291`），只匹配 `BDADX_Blued_Splash_Image_ViewController`（`BearIsStartupSplash`，`.xm:294` 起）。
- 钩了它的 `presentBluedSplashImageViewController`，改成直接调 `dealForSkipCloseSplashAd`（`.xm:1359` 起）；另外在 `presentViewController:`（`.xm:1178`）、`viewDidAppear:`（`.xm:1118`）、`pushViewController:`（`.xm:1381`）三处兜底。行号是 2026-12-17 的，只用来定位，以函数名为准。
- 两次真机冷启动里，`[bluedXHook][StartupAd]` 日志 **0 条**：这条路径没有被走到。

实际在跑的是第 1 节里那些 `*_Splash_Client_Bidding_Manager`。第 9 节的修法是在流程入口掐断，比拦截某个广告页控制器更靠前；这一组旧拦截没动。

## 3. 相关的另一个插件改动

`BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE=1`（`.xm:316` 起）把 `launch_screen_new`、`launch_light`、`launch_dark` 换成 1×1 透明图，目的是不让 Blued 自带启动图出现第二遍。实测日志里在进程开始后 0.2 秒有两条 `suppressed` 记录。

## 4. 真机实测（2026-12-17，两次冷启动，`devicectl ... launch --console` 抓的控制台）

| 时间（进程开始后） | 发生了什么 |
| --- | --- |
| 0.0 s | 插件构造函数；`startup.end` = 7～13 ms |
| 0.2 s | LaunchBrand：压制 `launch_screen_new`、`launch_light` |
| 0.3 s | `FlutterViewController` 出现又立刻消失 |
| 1.4 s | `TXVodPlayer stop / removeVideoWidget`（第一次） |
| 2.6～2.8 s | `BluedBaseTabbarController`、`BDNearbyBViewController`、`BDNearbyMakeFriendsController` 的 `viewDidAppear` —— **首页在屏幕上**。这台机的首页是「附近」页，不是 `BDHomeViewController` |
| 2.7 s | `开始上报策略 广告id = 45427 … splash`，打印十几条竞价策略；`【百度】开屏load广告、并设置rootVC`、`【快手】开屏load广告…`，`是否运行摇一摇 = 开启` |
| 3.1 s | `【百度】移除开屏，原因=2，开屏曝光来自非缓存`、`【快手】移除开屏…`；`BDADX_*_Splash_Client_Bidding_Manager释放啦` |
| 3.4 s（第二次启动是 3.1 s） | `TXVodPlayer stop / removeVideoWidget`（第二次）—— 距首页出现 0.5～0.6 秒 |
| 6.3 s、9.1 s | 同一套「load → 移除开屏，原因=2」又各跑了一遍 |

同一批启动里，App 自带诊断日志（`Application Support/BluedHookX/Diagnostics-v1/`）：

- 15 次冷启动（12-15、12-16 的 13 次 + 这次 2 次），**启动后头 13 秒内没有任何 `main.stall_unknown_stack`**（阈值 500ms）。记到的卡顿全在 13 秒之后，且紧跟着设置页打开事件。
- 两次抓取里 `[PhotoTrace][PageData]`（`BearPhotoPageSnapshot`）**0 条**：这台机首页不在它的候选列表里（`BearPhotoDiagnostics.h:136-141`），那段主线程反射快照在启动阶段没有运行。

## 5. 结论与未验证的点

已证实：

- 插件初始化 7～13 ms，不是启动慢的原因；成品是 Release（`-Os`）+ Ad Hoc、`get-task-allow=false`，也不是 Debug 包或调试器开销。
- 在测试机上，启动后主线程没有 ≥500ms 的连续卡顿。用户在测试机上也看到了同样的现象：页面显示正常、下拉刷新正常完成，但点聊天 tab 不切换、列表不能滑动。
- 现有开屏拦截对实际路径无效。
- 触摸确实晚了几秒才生效：一次实测里首页在 11:25:50.91 出现，聊天 tab 到 11:25:58.26 才开始切换（7.35 秒），紧接着点「我的」0.2 秒就响应。这 7 秒里主线程只有一条定位日志，没有卡顿记录。

已被实测推翻：

- **透明容器挡触摸**。2026-12-17 加了只读日志（`BEAR_TRACE_SPLASH_CONTAINER`，`bluedXHookDylib.xm` 里的 `[bluedXHook][SplashTrace]`）后，两次冷启动里 `removeSplashContainerView` 各被调用 3 次、容器每次都是空的（`remove container=(nil)`），`assembleSplashContainerView:needRemoveHandler:` 一次都没被调用，没有任何挂载记录，也没有触摸落到它身上。也就是说「曝光来自非缓存 → 移除」这条路径根本不装配容器。静态分析里它是嫌疑，运行时它不在场。
- **「冷启动会把两个入口都走一遍」**。写第 9 节之前我从反汇编推断 `showAppMainView:` 在冷启动时一定会调回前台入口，所以一次冷启动能同时验证两条替换。实测两次冷启动都只出现「cold launch」一行：`showAppMainView:` 的那一段受它自己的参数控制，在测试机上被跳过了。见第 9.5 节。

后来查清的（见 [BluedLaunchView 备忘](../BluedLaunchView/README.md)）：

- 头几秒接走触摸的是 Blued 的「等待 logo」层 `LaunchView`，直接挂在主 Window 上。它要等 `+[LaunchView splashUseFinish]` 和 `+[LaunchView nearbyPageCanShow]` 都被调用才淡出移除，而 `splashUseFinish` 是在开屏广告流程三轮「移除开屏」跑完之后才来的，所以首页出现后它还要挂 7.5 秒左右。
- 插件的 `BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE` 把它用的启动图换成了透明图，所以它看不见。

流程掐掉之后不再相关的疑问（留作记录）：三轮广告流程的间隔和轮数是否固定、网络慢时是否更久；重签包（Bundle ID 变了）里广告请求是否比官方包更容易拿不到结果。用户手机上最初描述的 4～5 秒没有在那台手机上量过。

`BEAR_TRACE_TOUCH_DESTINATION`（`[bluedXHook][TouchTrace]`，写进 `Library/Application Support/BluedHookX/TouchTrace-v1.log`）就是定位出 `LaunchView` 的日志，说明见第 8 节。

## 6. 重跑命令

在仓库根目录执行：

```sh
D=$(mktemp -d)
unzip -q -j "bluedXHook/TargetApp/Blued X_7.50.8.ipa" "Payload/Blued.app/Blued" -d "$D"
/opt/MonkeyDev/bin/class-dump "$D/Blued" 2>/dev/null > "$D/classes.txt"
LC_ALL=C awk '/^@interface [A-Za-z0-9_]*Splash[A-Za-z0-9_]* /{p=1} /^@interface /{if($0 !~ /Splash/) p=0} p{print} /^@end/{if(p) print ""}' \
  "$D/classes.txt" > docs/reverse/BluedSplashAd/raw/classes-splash.txt
LC_ALL=C strings -a "$D/Blued" | LC_ALL=C grep -a -n -iE "splashAdTimeout|splash_render_timeout_backup|splashTimeoutStage"
rm -rf "$D"
```

解 `bl` 目标的选择器桩：`__TEXT,__objc_stubs` 里每个桩固定 32 字节——`adrp x1, page` / `ldr x1, [x1, off]` 装 selref 的地址，接着 `adrp x16` / `ldr x16` / `br x16` 跳到 `_objc_msgSend`，再补 3 条 `brk #1`。selref 里是 8 字节指针（这个二进制里是普通绝对指针，没有 chained fixups 的标志位），指向选择器的 C 字符串。（2026-12-17 更正：之前这里写成「三条指令、第三条是 `b`」，不对；按 12 字节步进去扫桩会漏掉三分之二。）`llvm-objdump` 对这个 160MB 的二进制不认 `--start-address`，每次还要跑几十秒，不要用它。

做这件事的脚本：

- 解单个桩：`docs/reverse/BluedLaunchView/tools/stubsel.py`。
- 查「谁调用了某个方法」、地址属于哪个方法、按地址取带选择器注释的反汇编：`docs/reverse/BluedSplashAd/tools/` 下的 `callers.py` / `owner.py` / `dis.py`，用法和中间产物的生成见同目录 README。第 9 节的全部结论都是用这三个脚本查出来的。

真机冷启动抓控制台：

```sh
U=<设备 UDID>
perl -e 'alarm shift; exec @ARGV' 45 xcrun devicectl device process launch --console --terminate-existing \
  --device $U bear.bluedxhook.com > launch.log 2>&1
xcrun devicectl device copy from --device $U --domain-type appDataContainer --domain-identifier bear.bluedxhook.com \
  --source "Library/Application Support/BluedHookX/Diagnostics-v1" --destination ./diag
```

alarm 到点后日志最后一行是 `App terminated due to signal 14`，那是抓日志的会话被结束，不是崩溃。

## 7. 目录

```
docs/reverse/BluedSplashAd/
├── README.md                          本文
├── raw/
│   ├── classes-splash.txt             class-dump 里所有名字带 Splash 的类（含第三方 SDK 的）
│   ├── splash-manager-disasm.txt      BDADXBaseSplashAdManager splashWindow / assemble / getAssembled / remove / 懒加载 getter 的 otool -tV 输出
│   ├── splash-flow-disasm.txt         开屏广告流程的入口、开关、收尾相关 21 段反汇编（消息桩已注释成选择器），第 9 节的依据
│   └── launch-after-adflow-20261217.log  掐掉流程后的两次冷启动控制台节选
└── tools/
    ├── README.md                      用法和中间产物怎么生成
    ├── callers.py                     谁调用了某个选择器 / 某个地址
    ├── owner.py                       某个地址属于哪个方法
    └── dis.py                         按地址范围取带选择器注释的反汇编
```

## 8. 诊断日志开关（`bluedXHookDylib/Logos/bluedXHookDylib.xm`）

| 开关 | 日志前缀 | 落点 | 内容 |
| --- | --- | --- | --- |
| `BEAR_TRACE_SPLASH_CONTAINER` | `[bluedXHook][SplashTrace]` | 控制台 | `BDSplashContainerView` 的挂载 / 移除 / 被加子视图 / 被触摸，以及 `BDADXBaseSplashAdManager` 的 assemble / remove。实测证明这条路径没被走到，价值已经不大 |
| `BEAR_TRACE_TOUCH_DESTINATION` | `[bluedXHook][TouchTrace]` | 控制台 + `Library/Application Support/BluedHookX/TouchTrace-v1.log` | 启动后 30 秒内手指按下时每个可见 Window 的命中视图链；首页 TabBar 控制器出现后第 1、3、5、8 秒的窗口快照（盖住 ≥80% 面积的视图） |

两个都是排查时加的临时开关，**2026-12-17 发布前都已置为 0**，代码留在源文件里没编进发布包。定位出真凶 `LaunchView` 的是第二个开关，见 [BluedLaunchView 备忘](../BluedLaunchView/README.md)。

## 9. 开屏广告流程：入口、收尾约定、修法（2026-12-17 追加）

`LaunchView` 的挡板修掉以后，广告流程本身还在每次启动时照跑（第 4 节的三轮）。用户要求在源头掐掉，并定了范围：**冷启动和回前台都掐**。反汇编原文在 `raw/splash-flow-disasm.txt`，下面的地址都是未滑动基址 `0x100000000` 上的 IMP。

### 9.1 流程只有两个入口

| 入口 | IMP / 类型 | 谁调它 |
| --- | --- | --- |
| `-[AppDelegateModel getSplashAdForColdLaunch]` | `0x100756024`，`v16@0:8` | 只有 `-[AppDelegate p_application:didFinishLaunchingWithOptions:sceneDelegateBlock:]`，且要已登录（`uid >= 1`） |
| `-[AppDelegateModel getSplashAdForHotLaunch:]` | `0x10048054c`，`v20@0:8B16`（一个 BOOL 参数） | `-[AppDelegate applicationWillEnterForeground:]`（`isNeedShowSplashAd` 为真才调：已登录、非青少年模式、离开超过 1 小时）；`-[AppDelegateModel p_handleWhichViewToEnterWindow:]`；`-[AppDelegateModel showAppMainView:]` |

入口下面的链（真正发广告请求的地方在最底下）：

```
冷启动  getSplashAdForColdLaunch
          └─ p_getSplashAdvertisementForColdLaunch        0x10075613c  起 N 秒超时定时器
               └─ p_p_getSplashAdvertisementForColdLaunch  0x100756238
                    └─ -[BDAdvertisementLoadingServer delayWithFailure:success:securityTimeoutBlock:]

回前台  getSplashAdForHotLaunch:
          └─ getSplashAdvertisementForHotLaunch            0x100480648  起 N 秒延时
               └─ p_getSplashAdvertisementForHotLaunch     0x1004807c0
                    └─ -[BDAdvertisementLoadingServer delayWithFailure:success:securityTimeoutBlock:]
```

用 `callers.py` 核对过：这两个入口下面每一层都只有表里这些调用方，没有第三条路能到 `delayWithFailure:success:securityTimeoutBlock:`；`+[LaunchView splashUseFinish]` 的 20 处调用点也全在这两条链的收尾 block、`showSplashAd:`、两个广告页控制器和五个 linker 跳板里。三轮竞价、`canOpenURL` 批量探测、「摇一摇」都在这两条链底下。

广告真正上屏只有一道闸门：`-[AppDelegateModel showSplashAd:]`（`0x10080f0d8`）只被 `checkIsCanShowSplashForColdLaunch` / `checkIsCanShowSplashForHotLaunch` 调用，而这两个检查函数只在 `setIsCanShowSplash…:` 或 `setIsLoadSplashSuccess…:` 被置 YES 时触发，**两个开关都为 YES 才调 `showSplashAd:`**。`isLoadSplashSuccess…` 只在加载结果的 block 里置 YES——加载不跑，它就一直是 NO。

### 9.2 Blued 自己的「不放广告」分支

两个入口的原版都是「先置否两个开关 → 一串条件判断 → 条件不满足就直接收尾」。收尾恒定是同样两步：

```
[LaunchView splashUseFinish];
[[BDAdvertisementLoadingServer sharedInstance] dealSplashAdsFinish];
```

冷启动原版（`raw/splash-flow-disasm.txt` 第 13 段）：

```
[self setIsCanShowSplashForColdLaunch:NO];
[self setIsLoadSplashSuccessForColdLaunch:NO];
if ([self isRegister])                      → 收尾      // isRegister 的具体含义没查，不影响结论
if (is_kids || accessToken.length == 0)     → 收尾      // 青少年模式、未登录
[self p_getSplashAdvertisementForColdLaunch];            // 才开始加载
```

回前台原版（第 6 段）：

```
[self setIsCanShowSplashForHotLaunch:NO];                // 两个置否和参数无关
[self setIsLoadSplashSuccessForHotLaunch:NO];
if (is_kids)                                → 收尾
if (accessToken.length == 0)                → 收尾
if (arg && ![self p_is1HourPassed])         → 收尾      // 参数为 0 时不查 1 小时
[self getSplashAdvertisementForHotLaunch];
```

两个入口的分支条件各不相同，但收尾的两步完全一样；9.4 的修法就是无条件走这两步。

### 9.3 为什么不能把入口直接置空

1. **`dealSplashAdsFinish` 不能丢。** 它调 `-[AppDelegateModel dealActionDependencyMainTabBarConfigSuccess:]`（`0x10043df68`）：首页配置已成功、或正在显示登录页，就立刻执行传进去的 block；否则把 block 塞进 `actionDependencyMainTabBarConfigSuccessArray`，等首页配好再跑。那个 block 做两件事：上报一条统计（事件 `AD_NOTIFICATION`，描述 `dealSplashAdsFinish`），发 `kSplashAdsDealFinishNotification`。所以**提前调用是安全的**（没配好会排队），但**不调用就丢了**。
2. **两个开关要在入口处置否。** 同一次进程里热启动的两个开关可能留着上次的 YES；之后别处再把 `isCanShow…` 置 YES，`checkIsCanShow…` 发现两个都为真就会调 `showSplashAd:`。
3. **首页封面加载不受影响。** 原版加载广告时会顺带调一次 `-[BDIndexPageCoversManager startLoadingWithType:0]`；附近页自己的 `p_headerRefreshAction`、`p_fetchAdvertisement`、`p_checkVersion` 也会调它，所以掐掉广告流程后它照样有人启动。

### 9.4 修法

`bluedXHookDylib/Logos/bluedXHookDylib.xm`，紧跟 `BEAR_DISABLE_WAITING_LOGO` 那一段：`BEAR_DISABLE_STARTUP_AD_FLOW` → `%group BXStartupAdFlow` → `%hook AppDelegateModel`，两个入口各按 9.2 的「不放广告」分支重写（一行日志 → 置否两个开关 → 收尾），不调 `%orig`；`%ctor` 里 `%init(BXStartupAdFlow)`。

两步收尾写在 `BearFinishSplashFlow()` 里，用 `objc_getClass` 按名字取类、`objc_msgSend` 发消息：

- 不能写 `[LaunchView splashUseFinish]`。这个插件里 Blued 的类没有链接期符号，第一版这么写，链接报 `_OBJC_CLASS_$_LaunchView` / `_OBJC_CLASS_$_BDAdvertisementLoadingServer` 找不到。仓库里调用 Blued 的类一律在运行时按名字取。
- 两个类任一找不到时打一行 `Blued class missing` 日志并返回，不为不存在的类假装收尾（Blued 换版本删了类时能从日志里看出来）。

编译会多两条 `undeclared selector` 警告（`splashUseFinish`、`dealSplashAdsFinish`），和文件里原有的同类警告一样，是因为 Blued 的方法没法声明。

没用的替代方案：`+[BDClientCustomConfigManager isIosForbiddenSplashAd]`（类方法，转调单例的实例方法）是 Blued 自己的服务端「禁用开屏」开关，但只在 `showSplashAd:` 里、广告已经加载好之后拦展示，不拦加载，不能拿它当掐流程的开关。

2026-12-17 用户定：冷启动和回前台都掐。

发布记录：2026-12-17 14:34 随蒲公英内测包发布（雾中人 7.50.8 (3)，build 11，更新说明「去掉启动时的开屏广告加载」），飞书已通知。上传的就是测试机上验证过的那个包（`build/adhoc/20261217-142012-601331/export/雾中人.ipa`，先 `--no-upload` 构建、再 `--ipa` 上传，没有二次构建）。发布时回前台入口仍是 9.5 里说的「没有实测到」的状态，用户知情后要求发布。

### 9.5 真机证据（`raw/launch-after-adflow-20261217.log`）

同一个测试机，装上带 `BEAR_DISABLE_STARTUP_AD_FLOW` 的构建后冷启动两次，各抓 45～50 秒控制台：

| 启动 | 插件构造（进程开始） | 入口被接住 | 首页出现 | 8 个广告关键字的命中数 |
| --- | --- | --- | --- | --- |
| 第 1 次 | 14:23:09.145 | 09.287（+0.14 s），`cold launch: splash ads skipped, splash flow finished` | 11.807（+2.66 s） | 全 0 |
| 第 2 次 | 14:25:31.885 | 31.957（+0.07 s），同一行 | 34.401（+2.52 s） | 全 0 |

- 关键字：开屏、Splash、上报策略、摇一摇、canOpenURL、Bidding_Manager、广告id、BDADX。修改前同一台机每次冷启动在首页出现后 0.5 秒内就有其中前四类（第 4 节；LaunchView 备忘记的八次冷启动里 8/8 都有）。这是跨时间的对照，不是同一小时的 A/B——本地没有留旧包，没有重装旧版对比。
- `showWaitingLogoView suppressed` 两次都在启动后约 0.3 秒出现一次，LaunchView 的修法没受影响。
- 45～50 秒内没有 `Terminating app` / `unrecognized selector` / `SIGABRT`。

**没有实测到的**：

- **回前台入口**（离开超过 1 小时再回来）。两次冷启动里只出现了 `cold launch` 一行：`showAppMainView:` 和 `p_handleWhichViewToEnterWindow:` 里那两处调用受各自参数控制，在测试机上被跳过了（`showAppMainView:` 的参数非零就整段跳过）。所以 `getSplashAdForHotLaunch:` 的替换**在运行时一次都没跑到过**，目前只有反汇编层面的依据：同一个 hook、同一个收尾函数；并且原版 `applicationWillEnterForeground:` 里「离开不到 1 小时」那条分支，本来就是在同一个位置调同样两个方法。验证办法：把雾中人在后台放超过 1 小时再切回来，首页应正常、没有开屏广告。
- **原版已登录冷启动时 `dealSplashAdsFinish` 被调几次。** 从反汇编推断是两条链各一次；现在冷启动只走冷启动入口，所以是 1 次。次数少了有没有影响没测，观察点是 `kSplashAdsDealFinishNotification` 的观察者——谁在监听这条通知没查出来（`otool` 对这类常量只给 `bad cfstring ref`，要手工搜）。
