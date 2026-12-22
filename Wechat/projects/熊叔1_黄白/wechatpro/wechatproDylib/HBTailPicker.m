#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <objc/message.h>
#import "HBTailSheet.h"

// 黄白变体专用（用户 2026-12-08 提的）：把插件两处「填小尾巴 AppID」的弹窗换成底部弹起的列表选择器，面板在 HBTailSheet.m。
// 这两个弹窗是插件用微信的弹窗类 WCUIAlertView 建的。插件文件不改，这里做的是：
// 1. 挂在微信这个类的两个方法上：initWithTitle:message: 把标题和说明文字记在弹窗对象上；show 的时候认这两样，
//    是这两个弹窗之一就不弹它，改成弹出选择器。别的弹窗照旧。
// 2. 点了「确定」：照插件自己「确定」的做法，把值交给插件的配置类存起来（HBConfigUtil 的 set…:），
//    再让插件的设置页刷新一下（reloadTableData）。取消就什么都不做。
// 朋友圈那个「应用尾巴」的弹窗不在这里：它的「确定」要先查这个应用的名字，那段逻辑留给插件自己。

// 只声明用到的两个方法（微信的类，不在任何头文件里；按名字取类）。
@interface WCUIAlertView : NSObject
- (id)initWithTitle:(NSString *)title message:(NSString *)message;
- (void)show;
@end

static char kHBTailTitleKey;
static char kHBTailMessageKey;

void HBTailPickerInstall(void);

static IMP gHBTailOriginalInit;
static IMP gHBTailOriginalShow;

// 换上新的实现，原来的实现存下来（和 HBAlias.m 里的做法相同）。
static BOOL HBTailHook(Class cls, SEL selector, IMP imp, IMP *original) {
    Method method = class_getInstanceMethod(cls, selector);
    if (!method) return NO;
    if (class_addMethod(cls, selector, imp, method_getTypeEncoding(method))) return YES;
    *original = method_setImplementation(method, imp);
    return YES;
}

static id HBTailInit(id alert, SEL selector, NSString *title, NSString *message) {
    objc_setAssociatedObject(alert, &kHBTailTitleKey, title, OBJC_ASSOCIATION_COPY_NONATOMIC);
    objc_setAssociatedObject(alert, &kHBTailMessageKey, message, OBJC_ASSOCIATION_COPY_NONATOMIC);
    if (!gHBTailOriginalInit) return nil;
    return ((id (*)(id, SEL, NSString *, NSString *))gHBTailOriginalInit)(alert, selector, title, message);
}

// 是不是要换掉的那个弹窗；是的话顺带给出：插件里读和写这一项设置的访问器、选择器的标题。
static BOOL HBTailPopupToReplace(NSString *title, NSString *message, NSString **getter, NSString **setter, NSString **sheetTitle) {
    if ([title isEqualToString:@"请输入音乐小尾巴"]) {
        *getter = @"musicNewEditWeiBaID";
        *setter = @"setMusicNewEditWeiBaID:";
        *sheetTitle = @"点歌音乐尾巴来源";
        return YES;
    }
    if ([title isEqualToString:@"黄白助手"] && [message hasPrefix:@"此功能需要输入appid"]) {
        *getter = @"msgTailWithIco";
        *setter = @"setMsgTailWithIco:";
        *sheetTitle = @"消息应用尾巴";
        return YES;
    }
    return NO;
}

// 在这个页面、它上面叠着的和里面嵌着的页面里找插件的设置页（只找看得见的那个）。
static UIViewController *HBTailFindSettingsPage(UIViewController *controller) {
    if (!controller) return nil;
    NSArray<UIViewController *> *children = [controller.childViewControllers copy];
    NSMutableArray<UIViewController *> *candidates = [NSMutableArray arrayWithCapacity:children.count + 2];
    if (controller.presentedViewController) [candidates addObject:controller.presentedViewController];
    if ([controller isKindOfClass:UINavigationController.class]) [candidates addObject:((UINavigationController *)controller).topViewController];
    if ([controller isKindOfClass:UITabBarController.class]) [candidates addObject:((UITabBarController *)controller).selectedViewController];
    [candidates addObjectsFromArray:children];
    for (UIViewController *candidate in candidates) {
        if (!candidate || candidate == controller) continue;
        UIViewController *found = HBTailFindSettingsPage(candidate);
        if (found) return found;
    }
    BOOL visible = controller.isViewLoaded && controller.view.window != nil;
    return visible && [NSStringFromClass(controller.class) isEqualToString:@"TheMessageController"] ? controller : nil;
}

// 插件自己的「确定」存完会刷新设置页，这里照做。只认插件那个设置页的类，别处不碰。
static void HBTailReloadSettingsPage(void) {
    SEL reload = NSSelectorFromString(@"reloadTableData");
    for (UIWindow *window in HBTailAppWindows()) {
        UIViewController *page = HBTailFindSettingsPage(window.rootViewController);
        if (page && [page respondsToSelector:reload]) {
            ((void (*)(id, SEL))objc_msgSend)(page, reload);
            return;
        }
    }
}

static void HBTailReplaceAlert(NSString *getter, NSString *setter, NSString *sheetTitle) {
    Class config = NSClassFromString(@"HBConfigUtil");
    SEL get = NSSelectorFromString(getter);
    SEL set = NSSelectorFromString(setter);
    if (![config respondsToSelector:get] || ![config respondsToSelector:set]) {
        NSLog(@"[MonkeyDev] HB tail picker: plugin config does not answer %s / %s", getter.UTF8String, setter.UTF8String);
        return;
    }
    NSString *current = ((id (*)(id, SEL))objc_msgSend)(config, get);
    if (![current isKindOfClass:NSString.class]) current = @"";
    HBTailSheetPresent(sheetTitle, current, ^(NSString *appid) {
        ((void (*)(id, SEL, id))objc_msgSend)(config, set, appid);
        HBTailReloadSettingsPage();
    });
}

static void HBTailShow(id alert, SEL selector) {
    NSString *title = objc_getAssociatedObject(alert, &kHBTailTitleKey);
    NSString *message = objc_getAssociatedObject(alert, &kHBTailMessageKey);
    NSString *getter = nil, *setter = nil, *sheetTitle = nil;
    if (HBTailPopupToReplace(title, message, &getter, &setter, &sheetTitle)) {
        HBTailReplaceAlert(getter, setter, sheetTitle);
        return;
    }
    if (gHBTailOriginalShow) ((void (*)(id, SEL))gHBTailOriginalShow)(alert, selector);
}

void HBTailPickerInstall(void) {
    Class cls = NSClassFromString(@"WCUIAlertView");
    BOOL hooked = cls && HBTailHook(cls, @selector(initWithTitle:message:), (IMP)HBTailInit, &gHBTailOriginalInit)
                  && HBTailHook(cls, @selector(show), (IMP)HBTailShow, &gHBTailOriginalShow);
    NSLog(@"[MonkeyDev] HB tail picker: %d", hooked);
}
