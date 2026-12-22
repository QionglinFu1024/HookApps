#import <UIKit/UIKit.h>
#import <QuartzCore/CADisplayLink.h>
#import <Foundation/NSMapTable.h>
#import <objc/runtime.h>
#import <dispatch/dispatch.h>
#import <stdarg.h>
#import <string.h>

// 黄白助手主页精简（WechatPro3 专用）。
// 默认隐藏：右上角两个按钮、「功能发现」整行、「关于黄白助手」入口、底部三行署名。
// 每次进入这个页面都恢复隐藏，连点导航栏 3 次切换显示与隐藏。把 MDHBTapsNeeded 改成 0 就是只藏不放。
// 只调整界面的显示和位置，不改插件的二进制，也不碰它的功能、授权和更新检查。
//
// 2026-12-04 在 iOS 18.5 + 微信 8.0.81 + 黄白助手 2.2-1 上实测到的几件事，决定了下面的写法：
// 1. 直接钩插件自己的页面类没有用：加载时挂上去的钩子，到进页面时已经不在了（插件加载完之后会重新设置
//    自己类的方法实现）。所以入口放在所有控制器共用的 viewWillAppear: / viewDidAppear: 上，再按类名筛出主页。
// 2. 主页中间那块内容是在页面开始显示之后才建出来的（viewWillAppear 时还没有，约 40 毫秒后已经有了）。
//    所以从 viewWillAppear 起逐帧检查，内容建出来后的头一两帧就处理掉，那时页面刚开始从右边滑进来。
//    等转场动画结束的 viewDidAppear 再处理，内容就已经露了大约 350 毫秒。
// 3. 那条导航栏不在页面根视图下面，而是导航控制器自己的 navigationBar。右上角只藏「感叹号」和「扳手」
//    两个按钮（按无障碍标签认），navigationItem 上其余的都留着：从微信首页「＋」进来时那里是「关闭」，
//    是离开页面唯一的办法。恢复显示时把藏起来的放回去；连点手势也挂在这条栏上。
// 4. 整页是 WCTableView 的页头，元素按坐标摆放。隐藏一行之后，下面的内容要整体上移，页头和外层容器要
//    跟着收短。页头里有两层和它等宽等高的背景，算高度时必须排除，否则页头会被自己撑得越来越高。

// 日志同时进控制台和应用沙盒里的 Documents/md-hb-home.log，手动打开页面时也能事后拉出来看。
// 只在界面状态发生变化时写，稳定之后不写。
static void MDHBLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void MDHBLog(NSString *format, ...) {
    va_list args;
    va_start(args, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:args];
    va_end(args);
    NSLog(@"[MonkeyDev] %@", message);
    static NSString *path;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        path = [NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject
                stringByAppendingPathComponent:@"md-hb-home.log"];
    });
    NSDateFormatter *formatter = [[NSDateFormatter alloc] init];
    formatter.dateFormat = @"HH:mm:ss.SSS";
    NSString *row = [NSString stringWithFormat:@"%@ %@\n", [formatter stringFromDate:[NSDate date]], message];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:path];
    if (!handle) {
        [row writeToFile:path atomically:YES encoding:NSUTF8StringEncoding error:nil];
        return;
    }
    [handle seekToEndOfFile];
    [handle writeData:[row dataUsingEncoding:NSUTF8StringEncoding]];
    [handle closeFile];
}

// 都由 wechatproDylib.m 调用：它在所有控制器共用的 viewWillAppear: / viewDidAppear: 里按类名筛出主页。
void MDHBHomeMinimalInstall(void);
BOOL MDHBPageIsHome(UIViewController *controller);
void MDHBPageWillAppear(UIViewController *controller);
void MDHBPageDidAppear(UIViewController *controller);

static const NSInteger MDHBTapsNeeded = 3;            // 连点几次切换；0 表示只藏不放
static const NSTimeInterval MDHBTapGap = 1.5;         // 相邻两次点击的最大间隔（秒）
static const CGFloat MDHBContentBottomPadding = 12;   // 页头内容区在最后一行下面留的空白
static const NSUInteger MDHBFrameLimit = 150;         // 进入页面后逐帧检查多少帧（60Hz 下约 2.5 秒）

static Class gMDHBPageClass;
static const char kMDHBStateKey;
static const char kMDHBWeakBoxKey;

// 一个视图被上移了多少，以及上移之后它应该在的 y。
@interface MDHBShiftRecord : NSObject
@property (nonatomic) CGFloat y;
@property (nonatomic) CGFloat amount;
@end
@implementation MDHBShiftRecord
@end

@interface MDHBPageState : NSObject
@property (nonatomic, weak) UIViewController *controller;
@property (nonatomic) BOOL revealed;
@property (nonatomic) BOOL noted;             // 这个页面实例的入口信息已经打印过
@property (nonatomic) CGFloat wrapperExtra;   // 页头外层容器比内容区多出的高度
@property (nonatomic, strong) NSHashTable<UIView *> *wrappers;   // 页头外层那几层容器
@property (nonatomic, strong) NSString *lastSnapshot;   // 上一次处理完时的界面快照
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *savedRightItems;
@property (nonatomic, strong) NSMapTable<UIView *, MDHBShiftRecord *> *shifted;   // 已上移的视图 -> 它上移的情况
@property (nonatomic, strong) NSMapTable<UIView *, NSNumber *> *pending;   // 位置和期望不符的视图 -> 上次看到的 y
@property (nonatomic, strong) NSTimer *timer;
@property (nonatomic, strong) CADisplayLink *displayLink;
@property (nonatomic) NSUInteger frames;
@property (nonatomic, strong) UITapGestureRecognizer *gesture;
@property (nonatomic) NSUInteger tapCount;
@property (nonatomic) NSTimeInterval lastTapAt;
- (void)frameTick:(CADisplayLink *)link;
- (void)stopFrames;
@end

static void MDHBApply(UIViewController *controller, BOOL immediate, const char *phase);
static NSString *MDHBSnapshot(UIViewController *controller, UIView *discovery, NSArray<UIView *> *about);

@implementation MDHBPageState
- (instancetype)init {
    if ((self = [super init])) {
        _shifted = [NSMapTable weakToStrongObjectsMapTable];
        _pending = [NSMapTable weakToStrongObjectsMapTable];
    }
    return self;
}

- (void)dealloc {
    [_timer invalidate];
    [_displayLink invalidate];
}

// 进入页面的头几帧：每一帧都把当前状态落实一遍，插件把内容建出来的那一帧就会被处理掉。
- (void)frameTick:(CADisplayLink *)link {
    UIViewController *controller = self.controller;
    if (!controller || (self.frames > 3 && !controller.view.window)) {   // 页面已经离开屏幕
        [self stopFrames];
        return;
    }
    MDHBApply(controller, YES, "frame");
    if (++self.frames >= MDHBFrameLimit) [self stopFrames];
}

- (void)stopFrames {
    [_displayLink invalidate];
    _displayLink = nil;
}
@end

static MDHBPageState *MDHBState(UIViewController *controller) {
    MDHBPageState *state = objc_getAssociatedObject(controller, &kMDHBStateKey);
    if (!state) {
        state = [[MDHBPageState alloc] init];
        state.controller = controller;
        objc_setAssociatedObject(controller, &kMDHBStateKey, state, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    return state;
}

static BOOL MDHBNear(CGFloat a, CGFloat b) {
    return fabs(a - b) < 0.5;
}

static UIView *MDHBFindView(UIView *view, BOOL (^matches)(UIView *view)) {
    if (matches(view)) return view;
    for (UIView *child in view.subviews) {
        UIView *hit = MDHBFindView(child, matches);
        if (hit) return hit;
    }
    return nil;
}

static void MDHBFindAll(UIView *view, BOOL (^matches)(UIView *view), NSMutableArray<UIView *> *found) {
    if (matches(view)) {
        [found addObject:view];
        return;
    }
    for (UIView *child in view.subviews) MDHBFindAll(child, matches, found);
}

static BOOL MDHBContainsLabel(UIView *view, NSString *text) {
    if ([view isKindOfClass:UILabel.class]) return [((UILabel *)view).text isEqualToString:text];
    for (UIView *child in view.subviews) {
        if (MDHBContainsLabel(child, text)) return YES;
    }
    return NO;
}

static BOOL MDHBIsDiscovery(UIView *view) {
    if (![view isKindOfClass:UIButton.class]) return NO;
    NSString *label = [(UIButton *)view accessibilityLabel];
    return [label hasPrefix:@"功能发现"] || MDHBContainsLabel(view, @"功能发现");
}

// 改名之后这一行显示的是「关于熊叔助手」，读名字属性时新旧两个都要认。
static BOOL MDHBIsAbout(UIView *view) {
    if (![view isKindOfClass:UIButton.class]) return NO;
    NSString *label = [(UIButton *)view accessibilityLabel];
    return [label isEqualToString:@"关于黄白助手"] || [label isEqualToString:@"关于熊叔助手"];
}

// 容器里可见的直接子视图的最底边。
static CGFloat MDHBVisibleBottom(UIView *container) {
    CGFloat bottom = 0;
    for (UIView *child in container.subviews) {
        if (!child.hidden) bottom = MAX(bottom, CGRectGetMaxY(child.frame));
    }
    return bottom;
}

// 和容器等宽、几乎等高、贴着左上角的那一层是背景（毛玻璃和底板），它跟着容器的高度走，不算内容。
static BOOL MDHBIsBackground(UIView *child, UIView *container) {
    return child.frame.origin.x == 0 && child.frame.origin.y == 0
        && MDHBNear(child.frame.size.width, container.frame.size.width)
        && child.frame.size.height >= container.frame.size.height * 0.8;
}

// 页头内容区的实际内容到哪儿为止：不算背景层。
static CGFloat MDHBContentBottom(UIView *content) {
    CGFloat bottom = 0;
    for (UIView *child in content.subviews) {
        if (child.hidden || MDHBIsBackground(child, content)) continue;
        bottom = MAX(bottom, CGRectGetMaxY(child.frame));
    }
    return bottom;
}

// 「功能发现」下面紧挨着的那一行离它多远，下面的内容就要整体上移多少。
// 紧挨着的行还没排好（或者插件自己已经把这一行收起了）时返回 0，这一轮先不移。
static CGFloat MDHBLiftFor(UIView *content, UIView *discovery) {
    CGFloat bottom = CGRectGetMaxY(discovery.frame);
    CGFloat top = CGFLOAT_MAX;
    for (UIView *child in content.subviews) {
        if (child == discovery || child.hidden || MDHBIsBackground(child, content)) continue;
        CGFloat y = child.frame.origin.y;
        if (y >= bottom - 0.5 && y <= bottom + 40) top = MIN(top, y);
    }
    return top < CGFLOAT_MAX ? top - CGRectGetMinY(discovery.frame) : 0;
}

static UITableView *MDHBTableViewAround(UIView *view) {
    for (UIView *cursor = view.superview; cursor; cursor = cursor.superview) {
        if ([cursor isKindOfClass:UITableView.class]) return (UITableView *)cursor;
    }
    return nil;
}

// 右上角要藏的只有「感叹号」和「扳手」这两个。别的一律留着：从首页右上角的「＋」进来时，
// 这个位置是一个「关闭」按钮，模态页面没有返回箭头，藏了它就回不去。
static BOOL MDHBIsHiddenBarItem(UIBarButtonItem *item) {
    UIView *view = item.customView;
    if (!view) return NO;
    return MDHBFindView(view, ^BOOL(UIView *child) {
        NSString *label = child.accessibilityLabel;
        return [label isEqualToString:@"info"] || [label isEqualToString:@"反馈与建议"];
    }) != nil;
}

// 右上角的按钮和底部三行署名。它们在 viewWillAppear 时就已经在了，不用等中间那块内容。
static void MDHBApplyBarAndFooter(UIViewController *controller, BOOL revealed) {
    MDHBPageState *state = MDHBState(controller);
    [UIView performWithoutAnimation:^{
        UINavigationItem *item = controller.navigationItem;
        if (revealed) {
            if (state.savedRightItems.count) {
                item.rightBarButtonItems = state.savedRightItems;
                state.savedRightItems = nil;
            }
        } else {
            NSArray<UIBarButtonItem *> *current = item.rightBarButtonItems;
            NSMutableArray<UIBarButtonItem *> *kept = [NSMutableArray array];
            BOOL hasHidden = NO;
            for (UIBarButtonItem *barItem in current) {
                if (MDHBIsHiddenBarItem(barItem)) hasHidden = YES;
                else [kept addObject:barItem];
            }
            // 里面还有要藏的，说明这是完整的一组，记下来，恢复显示时原样放回去。
            if (hasHidden) {
                state.savedRightItems = current;
                item.rightBarButtonItems = kept;
            }
        }
        for (UIView *child in controller.view.subviews) {
            if ([child isKindOfClass:UILabel.class]) child.hidden = !revealed;
        }
    }];
}

// 把当前状态（隐藏或显示）落实到页面上。immediate 为真时不等位置稳定，马上重新上移。
// phase 说明是哪一步触发的，只用于日志。
static void MDHBApply(UIViewController *controller, BOOL immediate, const char *phase) {
    MDHBPageState *state = MDHBState(controller);
    UIView *discovery = MDHBFindView(controller.view, ^BOOL(UIView *view) { return MDHBIsDiscovery(view); });
    if (!discovery) {
        MDHBApplyBarAndFooter(controller, state.revealed);
        if (strcmp(phase, "frame") != 0 && strcmp(phase, "timer") != 0) {
            MDHBLog(@"HB home: %s | 功能发现 not found yet", phase);
        }
        state.lastSnapshot = nil;
        return;
    }
    UIView *content = discovery.superview;
    BOOL revealed = state.revealed;
    if (state.wrapperExtra <= 0 && content.superview) {
        state.wrapperExtra = content.superview.frame.size.height - content.frame.size.height;
    }
    NSMutableArray<UIView *> *about = [NSMutableArray array];
    MDHBFindAll(content, ^BOOL(UIView *view) { return MDHBIsAbout(view); }, about);
    NSString *before = MDHBSnapshot(controller, discovery, about);

    [UIView performWithoutAnimation:^{
        MDHBApplyBarAndFooter(controller, revealed);

        // 「功能发现」整行，下面的内容整体上移。
        if (revealed) {
            // 只在「从隐藏切到显示」的那一轮有东西要移回去，也只有那一轮决定「功能发现」放不放出来。
            // 之后定时器再来时不碰它，否则它会刚放出来又被藏掉。
            if (state.shifted.count) {
                BOOL room = NO;
                for (UIView *child in state.shifted) {
                    MDHBShiftRecord *record = [state.shifted objectForKey:child];
                    if (MDHBNear(child.frame.origin.y, record.y)) {
                        child.frame = CGRectOffset(child.frame, 0, record.amount);
                        room = YES;
                    }
                }
                [state.shifted removeAllObjects];
                [state.pending removeAllObjects];
                // 插件自己可能已经收起过这一行，下面的内容本来就在上面，这时不放出来，免得重叠。
                discovery.hidden = !room;
            }
        } else {
            discovery.hidden = YES;
            CGFloat lift = MDHBLiftFor(content, discovery);
            for (UIView *child in content.subviews) {
                if (child == discovery || MDHBIsBackground(child, content) || child.frame.origin.y < CGRectGetMinY(discovery.frame) - 0.5) continue;
                MDHBShiftRecord *record = [state.shifted objectForKey:child];
                if (!record) {
                    if (lift <= 0) continue;
                    child.frame = CGRectOffset(child.frame, 0, -lift);
                    record = [[MDHBShiftRecord alloc] init];
                    record.y = child.frame.origin.y;
                    record.amount = lift;
                    [state.shifted setObject:record forKey:child];
                    [state.pending removeObjectForKey:child];
                } else if (!MDHBNear(child.frame.origin.y, record.y)) {
                    // 位置和期望不符，多半是插件重新排版了。连续两次看到同一个新位置才认，避开动画中途的值。
                    NSNumber *pending = [state.pending objectForKey:child];
                    if (immediate || (pending && MDHBNear(child.frame.origin.y, pending.doubleValue))) {
                        // 把现在的位置当成插件排好的新位置，按重新量出来的距离上移。
                        CGFloat amount = lift > 0 ? lift : record.amount;
                        child.frame = CGRectOffset(child.frame, 0, -amount);
                        record.y = child.frame.origin.y;
                        record.amount = amount;
                        [state.pending removeObjectForKey:child];
                    } else {
                        [state.pending setObject:@(child.frame.origin.y) forKey:child];
                    }
                }
            }
        }

        // 「关于黄白助手」入口，列表和抽屉两种布局里各有一个。容器高度跟到最后一格可见的内容。
        for (UIView *button in about) {
            button.hidden = !revealed;
            UIView *container = button.superview;
            CGFloat bottom = MDHBVisibleBottom(container);
            if (bottom > 0) {
                container.frame = CGRectMake(container.frame.origin.x, container.frame.origin.y, container.frame.size.width, bottom);
            }
        }

        // 页头内容区和外层容器的高度：跟到最后一行可见的内容为止，不含背景层。
        // 比较的是内容区现在实际的高度，不是上一次写入的值：每次回到这个页面，插件都会自己重新排一遍版，把它改回去。
        CGFloat height = MDHBContentBottom(content) + MDHBContentBottomPadding;
        if (!MDHBNear(content.frame.size.height, height)) {
            CGFloat previous = content.frame.size.height;
            // 先改内容区。背景层带自动伸缩，会跟着一起变；反过来先手动改背景层的话，这里会再缩一次。
            content.frame = CGRectMake(content.frame.origin.x, content.frame.origin.y, content.frame.size.width, height);
            for (UIView *child in content.subviews) {
                if (!MDHBIsBackground(child, content)) continue;
                child.frame = CGRectMake(0, 0, child.frame.size.width, height);
                // 背景层里的渐变是单独的图层，不会自动伸缩，按新的边界补一遍。
                for (CALayer *layer in child.layer.sublayers) {
                    if ([layer.delegate isKindOfClass:UIView.class]) continue;
                    if (MDHBNear(layer.frame.size.width, child.bounds.size.width) && layer.frame.size.height >= height * 0.8) {
                        layer.frame = child.bounds;
                    }
                }
            }
            // 外层容器只有页头这几层，高度和内容区联动；第一次按高度关系认出来，之后直接记住它们。
            NSMutableArray<UIView *> *wrappers = [NSMutableArray array];
            for (UIView *wrapper in state.wrappers) {
                if (wrapper) [wrappers addObject:wrapper];
            }
            if (!wrappers.count) {
                for (UIView *wrapper = content.superview;
                     wrapper && (MDHBNear(wrapper.frame.size.height, previous + state.wrapperExtra) || MDHBNear(wrapper.frame.size.height, height + state.wrapperExtra));
                     wrapper = wrapper.superview) {
                    [wrappers addObject:wrapper];
                }
            }
            UITableView *tableView = nil;
            for (UIView *wrapper in wrappers) {
                if (!wrapper.superview) continue;
                wrapper.frame = CGRectMake(wrapper.frame.origin.x, wrapper.frame.origin.y, wrapper.frame.size.width, height + state.wrapperExtra);
                UITableView *around = MDHBTableViewAround(wrapper);
                if (around) tableView = around;
            }
            if (!state.wrappers) state.wrappers = [NSHashTable weakObjectsHashTable];
            [state.wrappers removeAllObjects];
            for (UIView *wrapper in wrappers) [state.wrappers addObject:wrapper];
            // 重新赋一次页头，列表才会按新高度重算可滚动范围。
            if (tableView.tableHeaderView) tableView.tableHeaderView = tableView.tableHeaderView;
        }
    }];

    NSString *after = MDHBSnapshot(controller, discovery, about);
    // 两种情况才记一笔：处理前和上一次处理完时不一样（有别人改了界面），或者这一轮处理确实改了东西。
    if (![before isEqualToString:after] || (state.lastSnapshot && ![state.lastSnapshot isEqualToString:before])) {
        MDHBLog(@"HB home: %s | before: %@ | after: %@", phase, before, after);
    }
    state.lastSnapshot = after;
}

// 界面快照：每一项目标现在藏没藏。用来看出是谁、在什么时候把它们又放出来的。
static NSString *MDHBSnapshot(UIViewController *controller, UIView *discovery, NSArray<UIView *> *about) {
    NSUInteger aboutHidden = 0;
    for (UIView *button in about) {
        if (button.hidden) aboutHidden++;
    }
    NSUInteger footerTotal = 0, footerHidden = 0;
    for (UIView *child in controller.view.subviews) {
        if (![child isKindOfClass:UILabel.class]) continue;
        footerTotal++;
        if (child.hidden) footerHidden++;
    }
    return [NSString stringWithFormat:@"disc=%d rightItems=%lu about=%lu/%lu footer=%lu/%lu h=%.0f",
            discovery.hidden, (unsigned long)controller.navigationItem.rightBarButtonItems.count,
            aboutHidden, (unsigned long)about.count, footerHidden, footerTotal, discovery.superview.frame.size.height];
}

@interface MDHBWeakBox : NSObject
@property (nonatomic, weak) UIViewController *controller;
@end
@implementation MDHBWeakBox
@end

// 手势的目标和代理。点击时从手势上取回它所属的页面，不形成循环引用。
@interface MDHBTapHandler : NSObject <UIGestureRecognizerDelegate>
+ (instancetype)shared;
- (void)handleTap:(UITapGestureRecognizer *)recognizer;
@end
@implementation MDHBTapHandler
+ (instancetype)shared {
    static MDHBTapHandler *handler;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        handler = [[MDHBTapHandler alloc] init];
    });
    return handler;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRecognizeSimultaneouslyWithGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    return YES;
}

- (void)handleTap:(UITapGestureRecognizer *)recognizer {
    UIViewController *controller = ((MDHBWeakBox *)objc_getAssociatedObject(recognizer, &kMDHBWeakBoxKey)).controller;
    if (!controller) {
        [recognizer.view removeGestureRecognizer:recognizer];
        return;
    }
    if (!controller.view.window) return;   // 这个页面不在屏幕上
    MDHBPageState *state = MDHBState(controller);
    NSTimeInterval now = [NSDate timeIntervalSinceReferenceDate];
    state.tapCount = now - state.lastTapAt <= MDHBTapGap ? state.tapCount + 1 : 1;
    state.lastTapAt = now;
    if (state.tapCount < (NSUInteger)MDHBTapsNeeded) return;
    state.tapCount = 0;
    state.revealed = !state.revealed;
    MDHBLog(@"HB home: %ld taps -> %@", (long)MDHBTapsNeeded, state.revealed ? @"revealed" : @"hidden");
    MDHBApply(controller, YES, "tap");
}
@end

// 进入页面的头几帧逐帧检查：插件把内容建出来的那一帧就处理掉，页面稳定后停掉。
static void MDHBStartFrames(UIViewController *controller) {
    MDHBPageState *state = MDHBState(controller);
    [state stopFrames];
    state.frames = 0;
    state.displayLink = [CADisplayLink displayLinkWithTarget:state selector:@selector(frameTick:)];
    [state.displayLink addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}

// 页面显示期间：导航栏上挂一个点一下的手势，另有一个慢速定时器反复检查，插件之后重新排版时能及时补上。
static void MDHBStartWatching(UIViewController *controller) {
    MDHBPageState *state = MDHBState(controller);
    UIView *bar = controller.navigationController.navigationBar;
    if (bar && MDHBTapsNeeded > 0) {
        if (!state.gesture) {
            state.gesture = [[UITapGestureRecognizer alloc] initWithTarget:MDHBTapHandler.shared action:@selector(handleTap:)];
            state.gesture.cancelsTouchesInView = NO;
            state.gesture.delegate = MDHBTapHandler.shared;
            MDHBWeakBox *box = [[MDHBWeakBox alloc] init];
            box.controller = controller;
            objc_setAssociatedObject(state.gesture, &kMDHBWeakBoxKey, box, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        }
        if (state.gesture.view != bar) {
            [state.gesture.view removeGestureRecognizer:state.gesture];
            [bar addGestureRecognizer:state.gesture];
        }
    }
    if (!state.timer) {
        UIViewController *strong = controller;
        __weak UIViewController *weakController = strong;
        state.timer = [NSTimer timerWithTimeInterval:0.3 repeats:YES block:^(NSTimer *timer) {
            UIViewController *target = weakController;
            if (!target) {
                [timer invalidate];
            } else if (!target.view.window) {   // 页面已经离开屏幕
                [timer invalidate];
                MDHBState(target).timer = nil;
            } else {
                MDHBApply(target, NO, "timer");
            }
        }];
        [[NSRunLoop mainRunLoop] addTimer:state.timer forMode:NSRunLoopCommonModes];
    }
}

BOOL MDHBPageIsHome(UIViewController *controller) {
    return gMDHBPageClass && [controller isKindOfClass:gMDHBPageClass];
}

void MDHBPageWillAppear(UIViewController *controller) {
    MDHBPageState *state = MDHBState(controller);
    BOOL first = !state.noted;
    state.noted = YES;
    state.revealed = NO;   // 每次进入这个页面都恢复隐藏
    if (first) MDHBLog(@"HB home: page class %@", NSStringFromClass(controller.class));
    MDHBApply(controller, YES, "will");
    MDHBStartFrames(controller);
}

void MDHBPageDidAppear(UIViewController *controller) {
    MDHBApply(controller, YES, "did");
    MDHBStartWatching(controller);
}

// 临时排查（查完就删）：把插件页面上实际显示出来的文字记下来，用来看除了「黄白助手」还有哪些名字。
// 每个页面实例只记一次；页面内容可能是显示之后才建出来的，所以晚 0.6 秒再读。
static NSMutableDictionary<NSString *, NSNumber *> *gMDHBNames;

static NSString *MDHBNameText(UIView *view) {
    if ([view isKindOfClass:UILabel.class]) {
        UILabel *label = (UILabel *)view;
        return label.attributedText ? label.attributedText.string : label.text;
    }
    if ([view isKindOfClass:UITextView.class]) {
        UITextView *text = (UITextView *)view;
        return text.attributedText ? text.attributedText.string : text.text;
    }
    if ([view isKindOfClass:UIButton.class]) return [(UIButton *)view currentTitle];
    return nil;
}

static void MDHBNameWalk(UIView *view, NSMutableDictionary<NSString *, NSNumber *> *names) {
    NSString *text = MDHBNameText(view);
    if (text.length >= 2 && text.length <= 80) {
        text = [text stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
        if (text.length >= 2) names[text] = @([names[text] unsignedIntegerValue] + 1);
    }
    for (UIView *child in view.subviews) MDHBNameWalk(child, names);
}

void MDHBNameSurvey(UIViewController *controller) {
    static NSMutableSet *seen;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        seen = [[NSMutableSet alloc] init];
        gMDHBNames = [[NSMutableDictionary alloc] init];
    });
    if (!gMDHBNames) return;
    if ([seen containsObject:controller]) return;
    [seen addObject:controller];
    __weak UIViewController *weakController = controller;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.6 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        UIViewController *target = weakController;
        if (!target || !target.view.window) return;
        NSMutableDictionary<NSString *, NSNumber *> *fresh = [NSMutableDictionary dictionary];
        MDHBNameWalk(target.view, fresh);
        MDHBNameWalk(target.navigationController.navigationBar, fresh);
        for (NSString *text in fresh) gMDHBNames[text] = @([gMDHBNames[text] unsignedIntegerValue] + 1);
        // 每个页面显示后把累计结果整份写一遍，省得还要在手机上额外操作。
        MDHBLog(@"HB survey: %@ title=%@ strings=%lu", NSStringFromClass(target.class), target.title ?: @"", (unsigned long)fresh.count);
        for (NSString *text in [[gMDHBNames allKeys] sortedArrayUsingSelector:@selector(compare:)]) {
            MDHBLog(@"HB survey   [%lu] %@", (unsigned long)[gMDHBNames[text] unsignedIntegerValue], text);
        }
    });
}

void MDHBHomeMinimalInstall(void) {
    gMDHBPageClass = NSClassFromString(@"NewHBALLSettingController");
    // 日志文件太大了就清一次，免得一直长。
    NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *log = [documents stringByAppendingPathComponent:@"md-hb-home.log"];
    unsigned long long size = [[[NSFileManager defaultManager] attributesOfItemAtPath:log error:nil][NSFileSize] unsignedLongLongValue];
    if (size > 256 * 1024) [[NSFileManager defaultManager] removeItemAtPath:log error:nil];
    MDHBLog(@"HB home: loaded, page class %@", gMDHBPageClass ? NSStringFromClass(gMDHBPageClass) : @"(not found)");
    if (!gMDHBPageClass) return;
}
