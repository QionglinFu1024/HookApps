#import <UIKit/UIKit.h>
#import "HBTailSheet.h"

// 只用来在模拟器里看 HBTailSheet 的样子。整个测试工程打不了模拟器包（微信只有真机的二进制），
// 所以把面板那两个文件单独编成一个小程序：背景是一页假装的设置页，过几秒弹出面板，再按时间表做出几种状态，
// 由 sheet_preview.sh 在旁边定时截屏。键盘是假装的（一块灰底加一条伪造的键盘通知），样子不准，
// 面板挪到哪、压多矮是真的。模拟器是 iOS 27.2，和手机上的 iOS 18.5 控件长相不完全一样。

@interface PreviewSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (nonatomic, strong) UIWindow *window;
@property (nonatomic, strong) UIView *fakeKeyboard;
@end

static void PreviewAfter(NSTimeInterval delay, void (^block)(void)) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay * NSEC_PER_SEC)), dispatch_get_main_queue(), block);
}

// 在所有窗口里找第一个这种类型的视图，窗口层次高的先找（面板窗口在最上面）。
static UIView *PreviewFind(Class cls) {
    NSMutableArray<UIWindow *> *windows = [NSMutableArray array];
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
        if ([scene isKindOfClass:UIWindowScene.class]) [windows addObjectsFromArray:((UIWindowScene *)scene).windows];
    }
    [windows sortUsingComparator:^NSComparisonResult(UIWindow *a, UIWindow *b) {
        return a.windowLevel < b.windowLevel ? NSOrderedDescending : NSOrderedAscending;
    }];
    NSMutableArray<UIView *> *queue = [windows mutableCopy];
    while (queue.count) {
        UIView *view = queue[0];
        [queue removeObjectAtIndex:0];
        if ([view isKindOfClass:cls]) return view;
        [queue addObjectsFromArray:view.subviews];
    }
    return nil;
}

@implementation PreviewSceneDelegate

- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    UIWindow *window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    UIViewController *root = [[UIViewController alloc] init];
    root.view.backgroundColor = UIColor.systemGroupedBackgroundColor;
    UILabel *label = [[UILabel alloc] init];
    label.text = @"（假装的插件设置页）";
    label.frame = CGRectMake(16, 120, CGRectGetWidth(window.bounds) - 32, 44);
    [root.view addSubview:label];
    window.rootViewController = root;
    self.window = window;
    [window makeKeyAndVisible];

    _fakeKeyboard = [[UIView alloc] init];
    _fakeKeyboard.backgroundColor = UIColor.systemGray5Color;
    UILabel *keyboardLabel = [[UILabel alloc] init];
    keyboardLabel.text = @"假装的键盘";
    keyboardLabel.textAlignment = NSTextAlignmentCenter;
    keyboardLabel.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    keyboardLabel.frame = CGRectMake(0, 0, 100, 30);
    keyboardLabel.center = CGPointMake(CGRectGetMidX(window.bounds), CGRectGetHeight(window.bounds) - 100);
    [_fakeKeyboard addSubview:keyboardLabel];
    _fakeKeyboard.hidden = YES;
    [window addSubview:_fakeKeyboard];

    // 时间表（秒）：3 弹出面板；7 键盘；11 搜 qq；15 搜 yy（按拼音首字母）；19 切到「输入」；26 列表往下滚；
    // 30 深色；34 更高的键盘（面板要被压矮）。截屏时间在 sheet_preview.sh 里。
    // 模拟器连着电脑键盘：输入框成为第一响应者以后系统还会发一条自己的键盘通知（高度算出来是 0），
    // 会把伪造的那条盖掉，所以「输入」之后隔一会儿再发一次。
    PreviewAfter(3.0, ^{
        HBTailSheetPresent(@"点歌音乐尾巴来源", @"wx276cd3ba4592bb9f", ^(NSString *appid) {
            NSLog(@"[preview] picked: %@", appid);
        });
    });
    PreviewAfter(7.0, ^{ [self postKeyboardWithHeight:336]; });
    PreviewAfter(11.0, ^{ [self typeText:@"qq"]; });
    PreviewAfter(15.0, ^{ [self typeText:@"yy"]; });
    PreviewAfter(19.0, ^{
        [self postKeyboardWithHeight:0];
        UISegmentedControl *segment = (UISegmentedControl *)PreviewFind(UISegmentedControl.class);
        segment.selectedSegmentIndex = 1;
        [segment sendActionsForControlEvents:UIControlEventValueChanged];
    });
    PreviewAfter(21.0, ^{ [self postKeyboardWithHeight:336]; });
    PreviewAfter(22.5, ^{ [self postKeyboardWithHeight:336]; });
    PreviewAfter(26.0, ^{
        [self postKeyboardWithHeight:336];
        UITableView *table = (UITableView *)PreviewFind(UITableView.class);
        [table scrollToRowAtIndexPath:[NSIndexPath indexPathForRow:0 inSection:1] atScrollPosition:UITableViewScrollPositionTop animated:NO];
    });
    PreviewAfter(30.0, ^{
        for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
            if (![scene isKindOfClass:UIWindowScene.class]) continue;
            for (UIWindow *window in ((UIWindowScene *)scene).windows) window.overrideUserInterfaceStyle = UIUserInterfaceStyleDark;
        }
    });
    PreviewAfter(34.0, ^{ [self postKeyboardWithHeight:390]; });
}

// 往面板的输入框里放字，并发「内容变了」（和敲字走的是同一条路）。
- (void)typeText:(NSString *)text {
    UITextField *field = (UITextField *)PreviewFind(UITextField.class);
    field.text = text;
    [field sendActionsForControlEvents:UIControlEventEditingChanged];
}

- (void)postKeyboardWithHeight:(CGFloat)height {
    CGRect frame = CGRectMake(0, CGRectGetHeight(self.window.bounds) - height, CGRectGetWidth(self.window.bounds), height);
    self.fakeKeyboard.frame = frame;
    self.fakeKeyboard.hidden = height <= 0;
    [NSNotificationCenter.defaultCenter postNotificationName:UIKeyboardWillChangeFrameNotification object:nil
        userInfo:@{UIKeyboardAnimationDurationUserInfoKey: @0.25,
                   UIKeyboardAnimationCurveUserInfoKey: @7,
                   UIKeyboardFrameEndUserInfoKey: [NSValue valueWithCGRect:frame]}];
}

@end

int main(int argc, char *argv[]) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(PreviewSceneDelegate.class));
    }
}
