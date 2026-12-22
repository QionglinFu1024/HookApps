%config(generator=internal);
#import <UIKit/UIKit.h>
#import <dlfcn.h>
#import <objc/runtime.h>
#import <string.h>
#import "../Diagnostics/BXDiagnostics.h"
#import "../Diagnostics/BXDiagnosticsPage.h"
#import "BearPhotoDiagnostics.h"
#import "BearRequestTimeline.h"
#import "BearChatPhotoDiagnostics.h"
#import "BearPhotoTransfer.h"
#import "BearMineEntryButton.h"
#import "BearRainbowNavigationBackground.h"
#import "BearInternalTestAccess.h"
#import "BearChatPhotoNoticeStyle.h"
#import "BearLocationPanelBranding.h"
#import "BearVirtualLocationDefault.h"
#import "BearTabBarLongPress.h"
#import "BearLocationPanelMapFix.h"
#import "BearLocationPanelSearch.h"
#import "BearKeepAlive.h"
#import "BearMessageNotify.h"
#import "BearChatPhotoLocalFallback.h"
#import "BearMapUnlockFix.h"

// PromoTrace is diagnostic-only: no presentation is blocked or dismissed.
#define BEAR_PROMO_TRACE_ENABLED 1

// Logging only (user request 2026-12-17): find out which view takes touches
// during the first seconds after the home page appears, and what covers the
// windows at that time. Lines go to a file inside the app container so they can
// be read after the fact; nothing here changes behaviour.
#define BEAR_TRACE_TOUCH_DESTINATION 0

#if BEAR_TRACE_TOUCH_DESTINATION
static double BearTouchTraceOrigin;  // BXClock() at %ctor entry

static NSURL *BearTouchTraceFile(void) {
    static NSURL *url;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSURL *base = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                            inDomains:NSUserDomainMask].firstObject;
        url = [base URLByAppendingPathComponent:@"BluedHookX/TouchTrace-v1.log" isDirectory:NO];
        NSFileManager *fm = NSFileManager.defaultManager;
        NSDictionary *attributes = @{NSFileProtectionKey: NSFileProtectionCompleteUntilFirstUserAuthentication,
                                     NSFilePosixPermissions: @0600};
        [fm createDirectoryAtURL:url.URLByDeletingLastPathComponent withIntermediateDirectories:YES
                      attributes:@{NSFileProtectionKey: NSFileProtectionCompleteUntilFirstUserAuthentication} error:nil];
        NSNumber *size = nil;
        [url getResourceValue:&size forKey:NSURLFileSizeKey error:nil];
        // One growing file; start over once it is large enough.
        if (size.unsignedLongLongValue > 256 * 1024) [fm removeItemAtURL:url error:nil];
        if (![fm fileExistsAtPath:url.path]) [fm createFileAtPath:url.path contents:nil attributes:attributes];
    });
    return url;
}

static void BearTouchTrace(NSString *event, NSString *detail) {
    static NSISO8601DateFormatter *formatter;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        formatter = [NSISO8601DateFormatter new];
        formatter.formatOptions = NSISO8601DateFormatWithInternetDateTime | NSISO8601DateFormatWithFractionalSeconds;
    });
    NSString *line = [NSString stringWithFormat:@"%@ t=%.0fms %@ %@\n",
                      [formatter stringFromDate:NSDate.date], BXElapsed(BearTouchTraceOrigin), event, detail ?: @""];
    NSLog(@"[bluedXHook][TouchTrace] %@ %@", event, detail ?: @"");
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingToURL:BearTouchTraceFile() error:nil];
    if (!handle) return;
    @try {
        [handle seekToEndOfFile];
        [handle writeData:[line dataUsingEncoding:NSUTF8StringEncoding]];
    } @catch (__unused NSException *exception) {
    } @finally {
        [handle closeFile];
    }
}

static NSString *BearTouchTraceChain(UIView *view) {
    NSMutableArray<NSString *> *names = [NSMutableArray array];
    for (UIView *node = view; node && names.count < 12; node = node.superview) {
        [names addObject:NSStringFromClass(node.class)];
        if ([node isKindOfClass:UIWindow.class]) break;
    }
    return [names componentsJoinedByString:@" > "];
}

static NSArray<UIWindow *> *BearTouchTraceWindows(void) {
    NSMutableArray<UIWindow *> *windows = [NSMutableArray array];
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
        if (![scene isKindOfClass:UIWindowScene.class]) continue;
        [windows addObjectsFromArray:((UIWindowScene *)scene).windows];
    }
    if (!windows.count) [windows addObjectsFromArray:UIApplication.sharedApplication.windows];
    return windows;
}

// Called from -[UIApplication sendEvent:] when a finger goes down: report, per
// visible window, the view that would receive this touch.
static void BearTraceTouchDestination(UIEvent *event) {
    if (event.type != UIEventTypeTouches || BXElapsed(BearTouchTraceOrigin) > 30000) return;
    UITouch *began = nil;
    for (UITouch *touch in event.allTouches) {
        if (touch.phase == UITouchPhaseBegan) { began = touch; break; }
    }
    if (!began) return;
    static double lastReport;
    double now = BXClock();
    if (now - lastReport < 0.2) return;
    lastReport = now;
    for (UIWindow *window in BearTouchTraceWindows()) {
        if (window.hidden || window.alpha < 0.01) continue;
        CGPoint point = [began locationInView:window];
        UIView *hit = [window hitTest:point withEvent:event];
        UIView *tabBar = sBearTabBar;
        BearTouchTrace(@"touch", [NSString stringWithFormat:
            @"point={%.0f,%.0f} window=<%@ level=%.1f alpha=%.2f root=%@> hit=%@ tab=(%@ win=%@ interactive=%d hidden=%d)",
            point.x, point.y, NSStringFromClass(window.class), window.windowLevel, window.alpha,
            NSStringFromClass(window.rootViewController.class),
            hit ? BearTouchTraceChain(hit) : @"(nil)",
            tabBar ? NSStringFromClass(tabBar.class) : @"(nil)",
            tabBar.window ? NSStringFromClass(tabBar.window.class) : @"(nil)",
            tabBar.userInteractionEnabled, tabBar.hidden]);
    }
}

// Views that cover at least 80% of the window, at any depth up to 6: these are
// the candidates that could be swallowing touches.
static void BearTraceCoveringViews(UIView *view, UIWindow *window, NSUInteger depth, NSMutableArray<NSString *> *lines) {
    if (depth > 6 || view.hidden) return;
    CGRect frame = CGRectStandardize([view convertRect:view.bounds toView:window]);
    CGRect bounds = window.bounds;
    CGRect covered = CGRectIntersection(frame, bounds);
    CGFloat ratio = 0;
    if (!CGRectIsNull(covered) && bounds.size.width > 0 && bounds.size.height > 0) {
        ratio = (covered.size.width * covered.size.height) / (bounds.size.width * bounds.size.height);
    }
    if (ratio >= 0.8) {
        [lines addObject:[NSString stringWithFormat:
            @"depth=%lu covers=%.0f%% alpha=%.2f interactive=%d bg=%@ chain=%@",
            (unsigned long)depth, ratio * 100, view.alpha, view.userInteractionEnabled,
            view.backgroundColor ? view.backgroundColor.description : @"(nil)", BearTouchTraceChain(view)]];
    }
    for (UIView *child in view.subviews) BearTraceCoveringViews(child, window, depth + 1, lines);
}

static void BearTraceWindowSnapshot(NSString *phase) {
    NSInteger index = 0;
    for (UIWindow *window in BearTouchTraceWindows()) {
        NSMutableArray<NSString *> *covering = [NSMutableArray array];
        if (!window.hidden) {
            for (UIView *child in window.subviews) BearTraceCoveringViews(child, window, 1, covering);
        }
        BearTouchTrace(@"snapshot", [NSString stringWithFormat:
            @"phase=%@ window#%ld=<%@ level=%.1f alpha=%.2f hidden=%d root=%@> topSubviews=%lu covering=%lu",
            phase, (long)index, NSStringFromClass(window.class), window.windowLevel, window.alpha, window.hidden,
            NSStringFromClass(window.rootViewController.class), (unsigned long)window.subviews.count,
            (unsigned long)covering.count]);
        for (NSString *line in covering) {
            BearTouchTrace(@"snapshot.covering", [NSString stringWithFormat:@"phase=%@ window#%ld %@", phase, (long)index, line]);
        }
        index++;
    }
    UIView *tabBar = sBearTabBar;
    BearTouchTrace(@"snapshot.tabbar", [NSString stringWithFormat:
        @"phase=%@ tab=%@ win=%@ interactive=%d hidden=%d alpha=%.2f",
        phase, tabBar ? NSStringFromClass(tabBar.class) : @"(nil)",
        tabBar.window ? NSStringFromClass(tabBar.window.class) : @"(nil)",
        tabBar.userInteractionEnabled, tabBar.hidden, tabBar.alpha]);
}

// Snapshots are taken relative to the first appearance of the home tab controller.
static void BearTraceHomeAppeared(UIViewController *controller) {
    static BOOL scheduled;
    if (scheduled || strcmp(object_getClassName(controller), "BluedBaseTabbarController") != 0) return;
    scheduled = YES;
    BearTouchTrace(@"home", @"appeared=<BluedBaseTabbarController>");
    for (NSNumber *delay in @[@1, @3, @5, @8]) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay.doubleValue * NSEC_PER_SEC)),
                       dispatch_get_main_queue(), ^{
            BearTraceWindowSnapshot([NSString stringWithFormat:@"home+%@s", delay]);
        });
    }
}
#endif

// Blued's "waiting logo" layer (LaunchView, tag 0x3aca) is a full-window view kept above
// everything until the splash flow finishes. Its only content is the launch image that
// BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE already makes transparent, so in this build it can
// never be seen; it only shields touches (measured 7.5 s after the home page appeared on
// a test device). Never show it: +showWaitingLogoView adds it on a cold launch,
// +handleWaitingLogoViewForHaveShow: brings it back to the front on a warm launch.
// +removeWaitingLogoView tolerates its absence. Analysis: docs/reverse/BluedLaunchView/README.md
#define BEAR_DISABLE_WAITING_LOGO 1

#if BEAR_DISABLE_WAITING_LOGO
%group BXWaitingLogo
%hook LaunchView

+ (void)showWaitingLogoView {
    NSLog(@"[bluedXHook][LaunchView] showWaitingLogoView suppressed: invisible launch layer");
}

+ (void)handleWaitingLogoViewForHaveShow:(BOOL)haveShown {
    NSLog(@"[bluedXHook][LaunchView] handleWaitingLogoViewForHaveShow:%d suppressed", haveShown);
}

%end
%end
#endif

// Blued's splash-ad flow has exactly two entries, both on AppDelegateModel
// (docs/reverse/BluedSplashAd/README.md): -getSplashAdForColdLaunch, called from
// -[AppDelegate p_application:didFinishLaunchingWithOptions:sceneDelegateBlock:] once a
// user is logged in, and -getSplashAdForHotLaunch:, which -showAppMainView: also uses
// on a cold launch and -applicationWillEnterForeground: uses after an hour away.
// Everything beneath them (three rounds of ad bidding, the canOpenURL probes of
// installed apps, the shake-to-open ad) is reachable only through these two. Blued
// already has a "no ad" branch in each (logged out, kids mode, back within an hour):
// reset the two flags, +[LaunchView splashUseFinish], then
// -[BDAdvertisementLoadingServer dealSplashAdsFinish], which queues what has to wait
// for the main tab bar. Take that branch unconditionally; do not call %orig.
#define BEAR_DISABLE_STARTUP_AD_FLOW 1

#if BEAR_DISABLE_STARTUP_AD_FLOW
// Present in Blued's own ObjC class table.
@interface AppDelegateModel : NSObject
- (void)setIsCanShowSplashForColdLaunch:(BOOL)canShow;
- (void)setIsLoadSplashSuccessForColdLaunch:(BOOL)success;
- (void)setIsCanShowSplashForHotLaunch:(BOOL)canShow;
- (void)setIsLoadSplashSuccessForHotLaunch:(BOOL)success;
@end

// Blued's classes have no link-time symbol in this dylib: look them up at run time.
static void BearFinishSplashFlow(void) {
    Class launchView = objc_getClass("LaunchView");
    Class serverClass = objc_getClass("BDAdvertisementLoadingServer");
    if (!launchView || !serverClass) {
        NSLog(@"[bluedXHook][StartupAdFlow] Blued class missing (LaunchView=%d, BDAdvertisementLoadingServer=%d)",
              launchView != Nil, serverClass != Nil);
        return;
    }
    ((void (*)(Class, SEL))objc_msgSend)(launchView, @selector(splashUseFinish));
    id server = ((id (*)(Class, SEL))objc_msgSend)(serverClass, @selector(sharedInstance));
    if (server) ((void (*)(id, SEL))objc_msgSend)(server, @selector(dealSplashAdsFinish));
}

%group BXStartupAdFlow
%hook AppDelegateModel

- (void)getSplashAdForColdLaunch {
    NSLog(@"[bluedXHook][StartupAdFlow] cold launch: splash ads skipped, splash flow finished");
    [self setIsCanShowSplashForColdLaunch:NO];
    [self setIsLoadSplashSuccessForColdLaunch:NO];
    BearFinishSplashFlow();
}

- (void)getSplashAdForHotLaunch:(BOOL)hotLaunch {
    NSLog(@"[bluedXHook][StartupAdFlow] hot launch (%d): splash ads skipped, splash flow finished", hotLaunch);
    [self setIsCanShowSplashForHotLaunch:NO];
    [self setIsLoadSplashSuccessForHotLaunch:NO];
    BearFinishSplashFlow();
}

%end
%end
#endif

static BOOL BearComesFromEnhancer(const void *caller) {
#if BEAR_PROMO_TRACE_ENABLED
    Dl_info symbol = {0};
    return caller != NULL && dladdr(caller, &symbol) != 0 &&
           symbol.dli_fname != NULL && strstr(symbol.dli_fname, "YuJianProCore.dylib") != NULL;
#else
    return NO;
#endif
}

static BOOL BearClassBelongsToEnhancer(Class cls) {
#if BEAR_PROMO_TRACE_ENABLED
    const char *image = cls != Nil ? class_getImageName(cls) : NULL;
    return image != NULL && strstr(image, "YuJianProCore.dylib") != NULL;
#else
    return NO;
#endif
}

// The startup splash image ad is owned by Blued itself (verified in the
// 2026-10-30 launch log), not by BluedEnhancer. Match only this exact
// controller; other Blued ads and every enhancer feature are untouched.
#define BEAR_BLOCK_STARTUP_SPLASH 1
static NSString *const kBearStartupSplashClass = @"BDADX_Blued_Splash_Image_ViewController";

static BOOL BearIsStartupSplash(UIViewController *controller) {
    if (!controller) return NO;
    if ([NSStringFromClass(controller.class) isEqualToString:kBearStartupSplashClass]) return YES;
    // Only unwrap a navigation controller whose sole root is the splash.
    if ([controller isKindOfClass:[UINavigationController class]]) {
        NSArray<UIViewController *> *stack = ((UINavigationController *)controller).viewControllers;
        return stack.count == 1 &&
               [NSStringFromClass(stack.firstObject.class) isEqualToString:kBearStartupSplashClass];
    }
    return NO;
}

// This class is present in Blued's own ObjC class table. Its native
// dealForSkipCloseSplashAd calls the supplied skip handler and dismisses the ad.
@interface BDADX_Blued_Splash_Image_ViewController : UIViewController
- (void)presentBluedSplashImageViewController;
- (void)dealForSkipCloseSplashAd;
@end

// The app creates a second launch image overlay after iOS has already shown
// our branded LaunchScreen. Keep only the system LaunchScreen visually:
// suppress the in-process legacy images instead of showing MeetPro twice.
#define BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE 1
static BOOL BearIsLegacyLaunchAsset(NSString *name) {
#if BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE
    if (name.length == 0) return NO;
    // Match only known launch assets throughout the process lifetime: warm
    // starts can request these again long after the initial launch finishes.
    return [name isEqualToString:@"launch_screen_new"] ||
           [name isEqualToString:@"launch_light"] ||
           [name isEqualToString:@"launch_dark"];
#else
    return NO;
#endif
}

static UIImage *BearStartupBrandImageForName(NSString *name, NSBundle *bundle) {
    if (bundle != nil && bundle != NSBundle.mainBundle) return nil;
    if (!BearIsLegacyLaunchAsset(name)) return nil;

    // Return a valid transparent UIImage rather than nil: nil would let some
    // app code fall back to the original Assets.car and display Blued again.
    // This also avoids adding any new window/view or changing startup timing.
    static UIImage *clearLaunchImage = nil;
    static dispatch_once_t clearOnce;
    dispatch_once(&clearOnce, ^{
        UIGraphicsBeginImageContextWithOptions(CGSizeMake(1, 1), NO, 1.0);
        clearLaunchImage = UIGraphicsGetImageFromCurrentImageContext();
        UIGraphicsEndImageContext();
    });
    if ([name isEqualToString:@"launch_screen_new"]) {
        NSLog(@"[bluedXHook][LaunchBrand] suppressed duplicate in-app launch_screen_new");
    } else {
        NSLog(@"[bluedXHook][LaunchBrand] suppressed old launch logo: %@", name);
    }
    return clearLaunchImage;
}

%group BXLaunchAppearance
%hook UIImage
+ (UIImage *)imageNamed:(NSString *)name {
    UIImage *branded = BearStartupBrandImageForName(name, NSBundle.mainBundle);
    return branded ?: %orig;
}

+ (UIImage *)imageNamed:(NSString *)name inBundle:(NSBundle *)bundle compatibleWithTraitCollection:(UITraitCollection *)traitCollection {
    UIImage *branded = BearStartupBrandImageForName(name, bundle);
    return branded ?: %orig;
}
%end
%end

#define BEAR_SETTINGS_TECH_UI 1
// The credit belongs beside the existing BluedEnhancer Telegram/version area,
// not at the end of UITableView.tableFooterView.
static NSString *const kBearPluginLabelText = @"Bear 来过 🐻";
static const NSInteger kBearPluginLabelTag = 20261030;

static UILabel *BearFindTextLabel(UIView *root, NSString *needle) {
    if ([root isKindOfClass:[UILabel class]]) {
        UILabel *label = (UILabel *)root;
        NSString *text = label.text ?: label.attributedText.string;
        if ([text containsString:needle]) {
            return label;
        }
    }
    for (UIView *child in root.subviews) {
        UILabel *result = BearFindTextLabel(child, needle);
        if (result != nil) {
            return result;
        }
    }
    return nil;
}

static void BearPlaceCreditNearTelegram(UIViewController *controller) {
    if (BEAR_SETTINGS_TECH_UI ||
        ![NSStringFromClass(controller.class) isEqualToString:@"tjq"] ||
        ![controller isKindOfClass:[UITableViewController class]]) {
        return;
    }
    UITableView *table = ((UITableViewController *)controller).tableView;
    if (table == nil || !controller.isViewLoaded) {
        return;
    }

    // These are the exact strings identified in the original dylib.
    // UIKit may render them inside a cell, header, or the custom settings view.
    UILabel *telegram = BearFindTextLabel(table, @"多啦B梦");
    UILabel *version = BearFindTextLabel(table, @"2.8.9 Final");
    if (version == nil) {
        version = BearFindTextLabel(table, @"Final终版");
    }

    // Without an actual visible anchor, do not guess a fixed bottom position.
    UIView *anchor = version != nil ? version : telegram;
    if (anchor == nil || anchor.window == nil) {
        return;
    }

    CGRect anchorRect = [anchor convertRect:anchor.bounds toView:table];
    CGRect telegramRect = telegram != nil ?
        [telegram convertRect:telegram.bounds toView:table] : CGRectZero;

    // Prefer immediately under the TG text when the gap to version allows it.
    CGFloat y = CGRectGetMaxY(anchorRect) + 3.0;
    if (telegram != nil && version != nil &&
        CGRectGetMinY(anchorRect) - CGRectGetMaxY(telegramRect) >= 24.0) {
        y = CGRectGetMaxY(telegramRect) + 3.0;
    }

    CGFloat width = MAX(0.0, CGRectGetWidth(table.bounds) - 24.0);
    CGRect creditFrame = CGRectMake(12.0, y, width, 19.0);
    UILabel *credit = (UILabel *)[table viewWithTag:kBearPluginLabelTag];
    if (credit == nil) {
        credit = [[UILabel alloc] initWithFrame:creditFrame];
        credit.tag = kBearPluginLabelTag;
        credit.text = kBearPluginLabelText;
        credit.font = [UIFont systemFontOfSize:12 weight:UIFontWeightMedium];
        credit.textColor = UIColor.labelColor;
        credit.textAlignment = NSTextAlignmentCenter;
        credit.backgroundColor = UIColor.clearColor;
        credit.userInteractionEnabled = NO;
        [table addSubview:credit];
        NSLog(@"[bluedXHook] TG/version anchor found. TG=%d version=%d; added credit at y=%.1f",
              telegram != nil, version != nil, y);
    } else {
        // Table/cell layout may change; follow the existing version text.
        credit.frame = creditFrame;
    }

    // Allow scrolling to the credit even if the plugin's version is its last row.
    // This does not move or replace the Telegram action or original labels.
    UIEdgeInsets inset = table.contentInset;
    if (inset.bottom < 32.0) {
        inset.bottom = 32.0;
        table.contentInset = inset;
    }
}


// Isolated "遇见pro" visual skin. Never replace the original switches/data source.
static const NSInteger kTechFooterTag = 20261031;
static const NSInteger kTechDividerTag = 20261032;
static const NSInteger kTechHeaderTag = 20261033;
static char kTechOriginalBarKey, kTechOriginalTintKey, kTechOriginalBarStyleKey;
static char kTechOriginalScrollKey, kTechOriginalCompactKey, kTechOriginalCompactScrollKey, kTechTableInitializedKey;
static UIColor *TechRGB(CGFloat r,CGFloat g,CGFloat b) {
    return [UIColor colorWithRed:r/255.0 green:g/255.0 blue:b/255.0 alpha:1];
}
// Palette from alinye's design sources: light lavender-gray, near-white,
// charcoal text and a static pale rainbow navigation background.
static UIColor *TechBackground(void) { return TechRGB(242,241,246); }
static UIColor *TechCard(void) { return TechRGB(250,250,252); }
static UIColor *TechAccent(void) { return TechRGB(51,51,51); }
static UIColor *TechText(void) { return TechRGB(51,51,51); }
static UIColor *TechMuted(void) { return TechRGB(101,101,101); }
static UIColor *TechLine(void) { return TechRGB(226,226,226); }
static UIColor *TechSelected(void) { return TechRGB(227,228,253); }
// "选择TA合页" uses a cyan-to-pink pill with charcoal lettering.
static UIImage *TechActionImage(CGSize size, CGFloat opacity) {
    size=CGSizeMake(MAX(1,ceil(size.width)),MAX(1,ceil(size.height)));
    static NSCache<NSString *,UIImage *> *cache;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ cache=[NSCache new]; cache.countLimit=48; });
    NSString *key=[NSString stringWithFormat:@"%.0fx%.0f-%.2f",size.width,size.height,opacity];
    UIImage *cached=[cache objectForKey:key];
    if (cached) return cached;
    UIGraphicsImageRenderer *renderer=[[UIGraphicsImageRenderer alloc] initWithSize:size];
    UIImage *image=[renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
        CGRect rect=(CGRect){CGPointZero,size};
        [[UIBezierPath bezierPathWithRoundedRect:rect cornerRadius:size.height/2.0] addClip];
        NSArray *colors=@[(id)[TechRGB(144,240,255) colorWithAlphaComponent:opacity].CGColor,
                          (id)[TechRGB(255,144,244) colorWithAlphaComponent:opacity].CGColor];
        CGColorSpaceRef space=CGColorSpaceCreateDeviceRGB();
        CGGradientRef gradient=CGGradientCreateWithColors(space,(__bridge CFArrayRef)colors,NULL);
        CGContextDrawLinearGradient(context.CGContext,gradient,
                                    CGPointMake(0,size.height/2.0),
                                    CGPointMake(size.width,size.height/2.0),0);
        CGGradientRelease(gradient);
        CGColorSpaceRelease(space);
    }];
    [cache setObject:image forKey:key];
    return image;
}
static BOOL TechIsSettings(id vc) {
    return [NSStringFromClass([vc class]) isEqualToString:@"tjq"] &&
           [vc isKindOfClass:[UITableViewController class]];
}
static BOOL TechContainsSearch(UIView *v) {
    if ([v isKindOfClass:[UISearchBar class]]) return YES;
    for (UIView *child in v.subviews) if (TechContainsSearch(child)) return YES;
    return NO;
}
static NSString *TechBuildTime(void) {
    static NSString *stamp;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSDateFormatter *parser=[NSDateFormatter new], *output=[NSDateFormatter new];
        parser.locale=[NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
        parser.dateFormat=@"MMM d yyyy HH:mm:ss";
        output.locale=[NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
        output.dateFormat=@"yyyy-MM-dd HH:mm:ss";
        NSDate *date=[parser dateFromString:[NSString stringWithFormat:@"%s %s",__DATE__,__TIME__]];
        stamp=date ? [output stringFromDate:date] : [NSString stringWithFormat:@"%s %s",__DATE__,__TIME__];
    });
    return stamp;
}
static void TechStyleControls(UIView *view) {
    if (!view) return;
    if ([view isKindOfClass:[UISwitch class]]) {
        UISwitch *toggle=(UISwitch *)view;
        // Native UISwitch still owns its state, thumb, hit target and animation.
        // UISwitch derives solid color components internally. A pattern color
        // cannot supply them and crashes UIKit while it builds the track colors.
        toggle.onTintColor=TechRGB(40,115,255);
        toggle.thumbTintColor=UIColor.whiteColor;
        toggle.tintColor=TechLine();
        // Preserve the native state, targets and accessibility behavior.
        return; // Do not recolor UIKit's internal switch labels.
    } else if ([view isKindOfClass:[UILabel class]]) {
        UILabel *label=(UILabel *)view;
        label.textColor=TechText();
    } else if ([view isKindOfClass:[UIButton class]]) {
        UIButton *button=(UIButton *)view;
        button.tintColor=TechAccent();
        [button setTitleColor:TechText() forState:UIControlStateNormal];
        [button setTitleColor:TechText() forState:UIControlStateHighlighted];
        [button setTitleColor:TechText() forState:UIControlStateSelected];
        [button setTitleColor:TechMuted() forState:UIControlStateDisabled];
        // Keep icon-only actions clear; apply the reference pill to text actions.
        NSString *title=[button titleForState:UIControlStateNormal] ?: button.currentAttributedTitle.string;
        if (title.length>0 && CGRectGetWidth(button.bounds)>0 && CGRectGetHeight(button.bounds)>0) {
            CGSize size=button.bounds.size;
            [button setBackgroundImage:TechActionImage(size,1.0) forState:UIControlStateNormal];
            [button setBackgroundImage:TechActionImage(size,0.75) forState:UIControlStateHighlighted];
            [button setBackgroundImage:TechActionImage(size,1.0) forState:UIControlStateSelected];
            [button setBackgroundImage:TechActionImage(size,0.35) forState:UIControlStateDisabled];
        }
        return;
    }
    for (UIView *subview in view.subviews) TechStyleControls(subview);
}
static void TechStyleCell(UITableViewCell *cell, UITableView *table, NSIndexPath *path) {
    if (!cell) return;
    // Style the full cell background so accessories share the same surface.
    NSInteger count=(path && table) ? [table numberOfRowsInSection:path.section] : 0;
    BOOL first=(path && path.row==0), last=(path && path.row==count-1);
    CACornerMask corners=0;
    if (first) corners|=kCALayerMinXMinYCorner|kCALayerMaxXMinYCorner;
    if (last) corners|=kCALayerMinXMaxYCorner|kCALayerMaxXMaxYCorner;
    cell.backgroundColor=TechBackground();
    cell.tintColor=TechAccent();
    cell.contentView.backgroundColor=UIColor.clearColor;
    cell.contentView.layer.cornerRadius=0;
    cell.contentView.layer.borderWidth=0;
    cell.contentView.layer.masksToBounds=NO;
    if (!cell.backgroundView) cell.backgroundView=[UIView new];
    if (!cell.selectedBackgroundView) cell.selectedBackgroundView=[UIView new];
    for (UIView *surface in @[cell.backgroundView,cell.selectedBackgroundView]) {
        surface.backgroundColor=surface==cell.backgroundView ? TechCard() : TechSelected();
        surface.layer.cornerRadius=(first || last) ? 16 : 0;
        surface.layer.maskedCorners=corners;
        surface.layer.masksToBounds=YES;
        surface.userInteractionEnabled=NO;
    }
    TechStyleControls(cell.contentView);
    TechStyleControls(cell.accessoryView);
    if (cell.textLabel) {
        cell.textLabel.textColor=TechText();
        cell.textLabel.font=[UIFont systemFontOfSize:15 weight:UIFontWeightMedium];
        cell.textLabel.adjustsFontSizeToFitWidth=YES;
        cell.textLabel.minimumScaleFactor=0.85;
    }
    // Apply secondary color after traversing labels, otherwise it is overwritten.
    if (cell.detailTextLabel) {
        cell.detailTextLabel.textColor=TechMuted();
        cell.detailTextLabel.font=[UIFont systemFontOfSize:13 weight:UIFontWeightRegular];
    }
    UIView *divider=[cell.contentView viewWithTag:kTechDividerTag];
    if (!divider) {
        divider=[UIView new]; divider.tag=kTechDividerTag;
        divider.backgroundColor=TechLine();
        divider.userInteractionEnabled=NO;
        divider.autoresizingMask=UIViewAutoresizingFlexibleWidth|UIViewAutoresizingFlexibleTopMargin;
        [cell.contentView addSubview:divider];
    }
    divider.hidden=last || count<=1;
    CGFloat scale=UIScreen.mainScreen.scale;
    CGFloat hairline=scale>0?1.0/scale:0.5;
    divider.frame=CGRectMake(18,MAX(0,CGRectGetHeight(cell.contentView.bounds)-hairline),
                             MAX(0,CGRectGetWidth(cell.contentView.bounds)-36),hairline);
}
static UITableViewCell *(*TechOriginalCell)(id,SEL,UITableView *,NSIndexPath *)=NULL;
static NSString *(*TechOriginalTitle)(id,SEL,UITableView *,NSInteger)=NULL;
static void (*TechOriginalWillDisplayHeader)(id,SEL,UITableView *,UIView *,NSInteger)=NULL;
static UITableViewCell *TechCell(id vc,SEL cmd,UITableView *table,NSIndexPath *path) {
    UITableViewCell *cell=TechOriginalCell?TechOriginalCell(vc,cmd,table,path):nil;
    TechStyleCell(cell,table,path);
    return cell;
}
static NSString *TechTitle(id vc,SEL cmd,UITableView *table,NSInteger section) {
    return section==0 ? nil : (TechOriginalTitle?TechOriginalTitle(vc,cmd,table,section):nil);
}
static CGFloat TechSectionHeight(id vc,SEL cmd,UITableView *table,NSInteger section) {
    return section==0 ? 0.01 : 36;
}
static void TechWillDisplayHeader(id vc,SEL cmd,UITableView *table,UIView *view,NSInteger section) {
    if (TechOriginalWillDisplayHeader) TechOriginalWillDisplayHeader(vc,cmd,table,view,section);
    if (![view isKindOfClass:UITableViewHeaderFooterView.class]) return;
    view.hidden=section==0;
    if (section>0) BearStyleRainbowSectionHeader((UITableViewHeaderFooterView *)view,TechBackground(),TechText());
}
static void TechInstallCellHooks(Class cls) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        Method method=class_getInstanceMethod(cls,@selector(tableView:cellForRowAtIndexPath:));
        Method title=class_getInstanceMethod(cls,@selector(tableView:titleForHeaderInSection:));
        if (method) TechOriginalCell=(UITableViewCell *(*)(id,SEL,UITableView *,NSIndexPath *))
            method_setImplementation(method,(IMP)TechCell);
        if (title) TechOriginalTitle=(NSString *(*)(id,SEL,UITableView *,NSInteger))
            method_setImplementation(title,(IMP)TechTitle);
        class_addMethod(cls,@selector(tableView:heightForHeaderInSection:),
                        (IMP)TechSectionHeight,"d32@0:8@16q24");
        SEL displaySelector=@selector(tableView:willDisplayHeaderView:forSection:);
        Method displayMethod=class_getInstanceMethod(cls,displaySelector);
        if (displayMethod) TechOriginalWillDisplayHeader=(void (*)(id,SEL,UITableView *,UIView *,NSInteger))
            method_getImplementation(displayMethod);
        if (!class_addMethod(cls,displaySelector,(IMP)TechWillDisplayHeader,"v40@0:8@16@24q32")) {
            method_setImplementation(displayMethod,(IMP)TechWillDisplayHeader);
        }
        BXRecord(method && TechOriginalCell ? BXSettingsHooks : BXMissingSettingsMethod, 0);
        NSLog(@"[bluedXHook][TechUI] tjq presentation hooks installed");
    });
}
static void TechHeader(UITableView *table) {
    UIView *existing=table.tableHeaderView;
    if (existing.tag==kTechHeaderTag && CGRectGetHeight(existing.frame)<=0.01) return;
    BOOL legacy=existing && (existing.tag==kTechHeaderTag || existing.tag==kTechFooterTag ||
        TechContainsSearch(existing) || BearFindTextLabel(existing,@"Blued增强插件") ||
        BearFindTextLabel(existing,@"2.8.9 Final"));
    if (existing && !legacy) return;
    // A minimal spacer suppresses UIKit's automatic header gap.
    UIView *spacer=[[UIView alloc] initWithFrame:CGRectMake(0,0,CGRectGetWidth(table.bounds),0.01)];
    spacer.tag=kTechHeaderTag;
    spacer.backgroundColor=TechBackground();
    spacer.userInteractionEnabled=NO;
    table.tableHeaderView=spacer;
}
static void TechFooter(UITableView *table) {
    UIView *existing=table.tableFooterView;
    if (existing && existing.tag==kTechFooterTag) return;
    if (existing && existing.subviews.count) return; // preserve unknown original actions
    CGFloat width=CGRectGetWidth(table.bounds);
    UIView *footer=[[UIView alloc] initWithFrame:CGRectMake(0,0,width,96)];
    footer.tag=kTechFooterTag;
    footer.backgroundColor=TechBackground();
    footer.userInteractionEnabled=NO;
    UIView *line=[[UIView alloc] initWithFrame:CGRectMake(22,12,MAX(0,width-44),0.5)];
    line.autoresizingMask=UIViewAutoresizingFlexibleWidth;
    line.backgroundColor=TechLine();
    [footer addSubview:line];
    UILabel *version=[[UILabel alloc] initWithFrame:CGRectMake(12,23,width-24,20)];
    version.autoresizingMask=UIViewAutoresizingFlexibleWidth;
    version.font=[UIFont monospacedSystemFontOfSize:12 weight:UIFontWeightSemibold];
    version.text=[@"v" stringByAppendingString:BX_PLUGIN_VERSION];
    version.textAlignment=NSTextAlignmentCenter;
    version.textColor=TechMuted();
    [footer addSubview:version];
    UILabel *time=[[UILabel alloc] initWithFrame:CGRectMake(12,45,width-24,19)];
    time.autoresizingMask=UIViewAutoresizingFlexibleWidth;
    time.font=[UIFont monospacedDigitSystemFontOfSize:11 weight:UIFontWeightRegular];
    time.text=TechBuildTime();
    time.textAlignment=NSTextAlignmentCenter;
    time.textColor=TechMuted();
    [footer addSubview:time];
    table.tableFooterView=footer;
}
static void TechNavigation(UIViewController *vc) {
    UINavigationBar *bar=vc.navigationController.navigationBar;
    if (!bar) return;
    if (vc.navigationItem.titleView.tag==kTechFooterTag &&
        objc_getAssociatedObject(bar,&kTechOriginalBarKey)) return;
    if (!objc_getAssociatedObject(bar,&kTechOriginalBarKey)) {
        objc_setAssociatedObject(bar,&kTechOriginalBarKey,bar.standardAppearance,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalScrollKey,bar.scrollEdgeAppearance ?: (id)NSNull.null,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalCompactKey,bar.compactAppearance ?: (id)NSNull.null,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalCompactScrollKey,bar.compactScrollEdgeAppearance ?: (id)NSNull.null,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalTintKey,bar.tintColor,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalBarStyleKey,@(bar.barStyle),OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    UINavigationBarAppearance *a=[UINavigationBarAppearance new];
    [a configureWithOpaqueBackground];
    a.backgroundColor=TechRGB(247,245,250);
    a.backgroundImage=BearRainbowNavigationBackground();
    a.backgroundImageContentMode=UIViewContentModeScaleToFill;
    a.shadowColor=UIColor.clearColor;
    a.titleTextAttributes=@{NSForegroundColorAttributeName:TechText()};
    bar.standardAppearance=a;
    bar.scrollEdgeAppearance=a;
    bar.compactAppearance=a;
    bar.compactScrollEdgeAppearance=a;
    bar.tintColor=TechAccent();
    bar.barStyle=UIBarStyleDefault;
    if (vc.navigationItem.titleView.tag!=kTechFooterTag) {
        UILabel *name=[UILabel new];
        name.tag=kTechFooterTag;
        name.accessibilityLabel=@"雾中人vip";
        NSMutableAttributedString *text=[[NSMutableAttributedString alloc] initWithString:@"雾中人vip"];
        [text addAttributes:@{NSFontAttributeName:[UIFont systemFontOfSize:18 weight:UIFontWeightBold],
            NSForegroundColorAttributeName:TechText()} range:NSMakeRange(0,text.length)];
        name.attributedText=text;
        [name sizeToFit];
        vc.navigationItem.title=@"雾中人vip";
        vc.navigationItem.titleView=name;
    }
}
static void TechRestoreNavigation(UIViewController *vc) {
    UINavigationBar *bar=vc.navigationController.navigationBar;
    if (!bar) return;
    UINavigationBarAppearance *old=objc_getAssociatedObject(bar,&kTechOriginalBarKey);
    if (old) {
        bar.standardAppearance=old;
        id scroll=objc_getAssociatedObject(bar,&kTechOriginalScrollKey);
        id compact=objc_getAssociatedObject(bar,&kTechOriginalCompactKey);
        id compactScroll=objc_getAssociatedObject(bar,&kTechOriginalCompactScrollKey);
        bar.scrollEdgeAppearance=(scroll==NSNull.null ? nil : scroll);
        bar.compactAppearance=(compact==NSNull.null ? nil : compact);
        bar.compactScrollEdgeAppearance=(compactScroll==NSNull.null ? nil : compactScroll);
        objc_setAssociatedObject(bar,&kTechOriginalBarKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalScrollKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalCompactKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(bar,&kTechOriginalCompactScrollKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    UIColor *tint=objc_getAssociatedObject(bar,&kTechOriginalTintKey);
    if (tint) bar.tintColor=tint;
    NSNumber *style=objc_getAssociatedObject(bar,&kTechOriginalBarStyleKey);
    if (style) bar.barStyle=(UIBarStyle)style.integerValue;
    objc_setAssociatedObject(bar,&kTechOriginalTintKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    objc_setAssociatedObject(bar,&kTechOriginalBarStyleKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}
static void TechApplySettingsContent(UIViewController *vc) {
    if (!TechIsSettings(vc) || !vc.isViewLoaded) return;
    UITableView *table=((UITableViewController *)vc).tableView;
    if (!table) return;
    TechInstallCellHooks(vc.class);
    TechNavigation(vc);
    if (!objc_getAssociatedObject(table,&kTechTableInitializedKey)) {
        table.overrideUserInterfaceStyle=UIUserInterfaceStyleLight;
        vc.view.backgroundColor=TechBackground();
        table.backgroundColor=TechBackground();
        table.separatorStyle=UITableViewCellSeparatorStyleNone;
        table.indicatorStyle=UIScrollViewIndicatorStyleBlack;
        table.rowHeight=56; table.estimatedRowHeight=56;
        table.sectionHeaderHeight=36; table.estimatedSectionHeaderHeight=0;
        objc_setAssociatedObject(table,&kTechTableInitializedKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    TechHeader(table);
    [[table viewWithTag:kBearPluginLabelTag] removeFromSuperview];
    for (UITableViewCell *cell in table.visibleCells) {
        TechStyleCell(cell,table,[table indexPathForCell:cell]);
    }
    for (NSInteger i=0;i<table.numberOfSections;i++) {
        UITableViewHeaderFooterView *section=[table headerViewForSection:i];
        if (!section) continue;
        if (i==0) { section.hidden=YES; continue; }
        section.hidden=NO;
        BearStyleRainbowSectionHeader(section,TechBackground(),TechText());
    }
    TechFooter(table);
    BXInstallDiagnosticsEntry(vc);
}

static void TechApplySettings(UIViewController *vc) {
    double start = BXRecording() ? BXClock() : 0;
    @try {
        TechApplySettingsContent(vc);
    } @catch (__unused NSException *e) {
        BXRecord(BXSettingsException, 0);
    }
    if (start) {
        double elapsed = BXElapsed(start);
        if (elapsed >= 16) BXRecord(BXStyleSettings, elapsed);
    }
}


// MARK: - MeetPro entry migration (UI only; original Enhancer dylib stays loaded)
static const NSInteger kBearMeetProButtonTag = 2026110101;
static char kBearHiddenSettingsRowKey, kBearSettingsRowUpdateKey, kBearOriginalTGButtonKey;

static UIViewController *BearOwningController(UIResponder *responder) {
    UIResponder *next = responder;
    for (NSInteger i=0; next && i<32; i++, next=next.nextResponder) {
        if ([next isKindOfClass:[UIViewController class]]) return (UIViewController *)next;
    }
    return nil;
}

static UIImage *BearMeetProEntryIcon(void) {
    static UIImage *image;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        double start = BXClock();
        NSString *path = [NSBundle.mainBundle pathForResource:@"MeetProIcon60x60@3x" ofType:@"png"];
        if (path) image = [UIImage imageWithContentsOfFile:path];
        BXRecord(image ? BXLoadIcon : BXMissingIcon, BXElapsed(start));
    });
    return image;
}

static void BearOpenEnhancerSettings(UIView *source) {
    Class settingsClass = objc_getClass("tjq");
    UIViewController *owner = BearOwningController(source);
    if (!owner || !settingsClass || ![settingsClass isSubclassOfClass:[UIViewController class]]) {
        BXRecord(BXMissingEntry, 0);
        NSLog(@"[bluedXHook][Entry] Cannot open enhancer settings, owner=%@ tjq=%@",
              owner, settingsClass);
        if (owner && !settingsClass) {
            UIAlertController *alert = [UIAlertController alertControllerWithTitle:@"雾中人vip"
                message:@"插件设置尚未就绪，请稍后重试。" preferredStyle:UIAlertControllerStyleAlert];
            [alert addAction:[UIAlertAction actionWithTitle:@"确定"
                style:UIAlertActionStyleDefault handler:nil]];
            [owner presentViewController:alert animated:YES completion:nil];
        }
        return;
    }
    UINavigationController *navigation = owner.navigationController;
    if (navigation && [navigation.topViewController isKindOfClass:settingsClass]) return;
    UIViewController *vc = [[settingsClass alloc] init];
    if (!vc) return;
    vc.hidesBottomBarWhenPushed = YES;
    if (navigation) {
        [navigation pushViewController:vc animated:YES];
    } else {
        UINavigationController *wrap = [[UINavigationController alloc] initWithRootViewController:vc];
        [owner presentViewController:wrap animated:YES completion:nil];
    }
    NSLog(@"[bluedXHook][Entry] opened existing %@ from %@", settingsClass, owner.class);
}

static BOOL BearLooksLikeTelegramControl(UIButton *button) {
    NSMutableString *tokens = [NSMutableString string];
    for (NSString *s in @[
        button.currentTitle ?: @"",
        button.accessibilityLabel ?: @"",
        button.accessibilityIdentifier ?: @""
    ]) {
        if (s.length) [tokens appendFormat:@" %@ ", s.lowercaseString];
    }
    for (id target in button.allTargets) {
        NSArray *actions = [button actionsForTarget:target forControlEvent:UIControlEventTouchUpInside];
        for (NSString *action in actions) [tokens appendFormat:@" %@ ", action.lowercaseString];
    }
    NSString *txt = tokens.lowercaseString;
    return [txt containsString:@"telegram"] ||
           [txt containsString:@"opentg"] ||
           [txt containsString:@"tgbutton"] ||
           [txt containsString:@"open_tg"] ||
           [txt containsString:@"taptg"] ||
           [txt containsString:@"clicktg"] ||
           [txt containsString:@" tg "];
}

// Detect the actual TG control rather than guessing a coordinate beside Settings.
// Native Mine navigation controls are known from BDMineTransNavView's class:
// settingBtn, qualificationBtn and myAvatarBtn. An extra small interactive view
// in the same top-right row can be the injected TG control.
static BOOL BearViewInsideView(UIView *view, UIView *container) {
    return container && (view==container || [view isDescendantOfView:container]);
}

static void BearCollectMineTapViews(UIView *root, NSMutableArray<UIView *> *views) {
    if ([root isKindOfClass:[UIControl class]] || root.gestureRecognizers.count) {
        [views addObject:root];
    }
    for (UIView *child in root.subviews) BearCollectMineTapViews(child, views);
}

static BOOL BearButtonTargetIsEnhancer(UIButton *button) {
    for (id target in button.allTargets) {
        if (BearClassBelongsToEnhancer([target class])) return YES;
        for (NSString *selector in [button actionsForTarget:target
                                               forControlEvent:UIControlEventTouchUpInside]) {
            Method method=class_getInstanceMethod([target class],NSSelectorFromString(selector));
            if (!method) continue;
            Dl_info info={0};
            if (dladdr((void *)method_getImplementation(method),&info) &&
                info.dli_fname && strstr(info.dli_fname,"YuJianProCore.dylib")) return YES;
        }
    }
    return NO;
}

static UIView *BearFindOriginalMineTG(UIView *nav, UIButton *entry) {
    UIButton *setting=nil, *qualification=nil, *avatar=nil;
    @try {
        setting=[nav valueForKey:@"settingBtn"];
        qualification=[nav valueForKey:@"qualificationBtn"];
        avatar=[nav valueForKey:@"myAvatarBtn"];
    } @catch (__unused NSException *e) {}
    if (![setting isKindOfClass:[UIButton class]] || !setting.superview) return nil;
    if (![qualification isKindOfClass:[UIButton class]]) qualification=nil;
    if (![avatar isKindOfClass:[UIButton class]]) avatar=nil;
    CGRect gear=[setting convertRect:setting.bounds toView:nav];

    NSMutableArray<UIView *> *tapViews=[NSMutableArray array];
    BearCollectMineTapViews(nav,tapViews);
    NSMutableArray<UIView *> *unknown=[NSMutableArray array];
    for (UIView *view in tapViews) {
        if (view==nav || view==entry || view.hidden || view.alpha < 0.05 ||
            !view.superview || BearViewInsideView(view,setting) ||
            BearViewInsideView(view,qualification) ||
            BearViewInsideView(view,avatar)) continue;
        CGRect rect=[view convertRect:view.bounds toView:nav];
        // Exclude the Mine content, invisible elements and large overlays.
        if (rect.size.width < 18 || rect.size.height < 18 ||
            rect.size.width > 62 || rect.size.height > 62 ||
            CGRectGetMidX(rect) < CGRectGetWidth(nav.bounds)*0.48 ||
            fabs(CGRectGetMidY(rect)-CGRectGetMidY(gear)) > 32) continue;
        if (CGRectIntersectsRect(CGRectInset(rect,3,3),gear)) continue;
        if ([view isKindOfClass:[UIButton class]]) {
            UIButton *button=(UIButton *)view;
            if (BearLooksLikeTelegramControl(button) || BearButtonTargetIsEnhancer(button)) {
                NSLog(@"[bluedXHook][Entry] TG matched via original button target=%@",
                      button.accessibilityIdentifier ?: @"(none)");
                return button;
            }
        }
        // A UIView/UIImageView with a tap recognizer is also a possible TG
        // injection, not just a named UIButton.
        if ([view isKindOfClass:[UIControl class]] || view.gestureRecognizers.count) {
            [unknown addObject:view];
        }
    }
    if (unknown.count==1) {
        NSLog(@"[bluedXHook][Entry] TG matched as sole extra Mine nav control class=%@",
              NSStringFromClass([unknown.firstObject class]));
        return unknown.firstObject;
    }
    static char kBearMissingTGLoggedKey;
    if (!objc_getAssociatedObject(nav,&kBearMissingTGLoggedKey)) {
        objc_setAssociatedObject(nav,&kBearMissingTGLoggedKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        NSLog(@"[bluedXHook][Entry] TG not identified: %lu candidates; no extra Pro entry added",
              (unsigned long)unknown.count);
        for (UIView *view in unknown) {
            CGRect rect=[view convertRect:view.bounds toView:nav];
            NSLog(@"[bluedXHook][Entry] candidate class=%@ frame=%@",
                  NSStringFromClass(view.class),NSStringFromCGRect(rect));
        }
    }
    return nil;
}

static void BearApplyMineEntry(UIView *nav) {
    if (!nav || !nav.window || !objc_getClass("tjq")) return;
    UIButton *entry=(UIButton *)[nav viewWithTag:kBearMeetProButtonTag];
    if (entry && ![entry isKindOfClass:[UIButton class]]) return;

    UIView *oldTG=objc_getAssociatedObject(nav,&kBearOriginalTGButtonKey);
    if (oldTG && !oldTG.superview) {
        objc_setAssociatedObject(nav,&kBearOriginalTGButtonKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        oldTG=nil;
    }
    if (!oldTG) {
        oldTG=BearFindOriginalMineTG(nav,entry);
        if (oldTG) objc_setAssociatedObject(nav,&kBearOriginalTGButtonKey,oldTG,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    // Never add another button in a guessed empty slot. Leave the original TG
    // and fallback settings intact until its actual UIKit control is identified.
    if (!oldTG) {
        [entry removeFromSuperview];
        return;
    }
    CGRect oldFrame=[oldTG convertRect:oldTG.bounds toView:nav];
    if (CGRectIsEmpty(oldFrame) || !isfinite(oldFrame.origin.x) ||
        !isfinite(oldFrame.origin.y)) return;
    // Preserve original Auto Layout spacing (UIStackView removes hidden items).
    oldTG.alpha=0;
    oldTG.userInteractionEnabled=NO;

    if (!entry) {
        entry=[[BearMineEntryButton alloc] initWithIcon:BearMeetProEntryIcon()];
        entry.tag=kBearMeetProButtonTag;
        entry.accessibilityIdentifier=@"bear.meetpro.entry";
        __weak UIView *weakNav=nav;
        [entry addAction:[UIAction actionWithHandler:^(__kindof UIAction *action) {
            UIView *strongNav=weakNav;
            if (strongNav) BearOpenEnhancerSettings(strongNav);
        }] forControlEvents:UIControlEventTouchUpInside];
        [nav addSubview:entry];
        BearNotifyAttachToggle(entry);
        NSLog(@"[bluedXHook][Entry] replaced original TG control at %@",
              NSStringFromCGRect(oldFrame));
    }
    // Anchor the plugin entry on the left, aligned with the Settings row.
    CGRect entryFrame=oldFrame;
    entryFrame.origin.x=CGRectGetMinX(nav.bounds)+nav.safeAreaInsets.left+16.0;
    ((BearMineEntryButton *)entry).bearIconSize=oldFrame.size;
    entryFrame.size=[entry sizeThatFits:nav.bounds.size];
    entryFrame.origin.y=CGRectGetMidY(oldFrame)-CGRectGetHeight(entryFrame)*0.5;
    CGFloat rightEdge=CGRectGetMaxX(nav.bounds)-nav.safeAreaInsets.right-16.0;
    @try {
        UIView *setting=[nav valueForKey:@"settingBtn"];
        if ([setting isKindOfClass:[UIView class]] && setting.superview) {
            CGRect gear=[setting convertRect:setting.bounds toView:nav];
            entryFrame.origin.y=CGRectGetMidY(gear)-CGRectGetHeight(entryFrame)*0.5;
        }
        for (NSString *key in @[@"settingBtn",@"qualificationBtn",@"myAvatarBtn"]) {
            UIView *control=[nav valueForKey:key];
            if (![control isKindOfClass:[UIView class]] || !control.superview ||
                control.hidden || control.alpha<0.05) continue;
            CGRect rect=[control convertRect:control.bounds toView:nav];
            if (CGRectGetMinX(rect)>CGRectGetMinX(entryFrame) &&
                CGRectGetMaxY(rect)>CGRectGetMinY(entryFrame) &&
                CGRectGetMinY(rect)<CGRectGetMaxY(entryFrame)) {
                rightEdge=MIN(rightEdge,CGRectGetMinX(rect)-8.0);
            }
        }
    } @catch (__unused NSException *e) {}
    entryFrame.size.width=MAX(0,MIN(CGRectGetWidth(entryFrame),rightEdge-CGRectGetMinX(entryFrame)));
    entry.frame=entryFrame;
    [nav bringSubviewToFront:entry];
}

static BOOL BearContainsEnhancerEntry(UIView *root) {
    if (!root) return NO;
    if ([root isKindOfClass:[UILabel class]]) {
        UILabel *label=(UILabel *)root;
        NSString *text=label.text ?: label.attributedText.string;
        if ([text containsString:@"Blued增强设置"]) return YES;
    }
    for (UIView *child in root.subviews) if (BearContainsEnhancerEntry(child)) return YES;
    return NO;
}

static void BearHideLegacySettingsEntry(UIViewController *controller) {
    if (!controller || ![NSStringFromClass(controller.class) isEqualToString:@"BDSettingViewController"]) return;
    if (!objc_getClass("tjq")) return; // Do not hide the fallback before plugin loads.
    UITableView *table = nil;
    @try { table = [(id)controller valueForKey:@"contentTable"]; }
    @catch (__unused NSException *e) {}
    if (![table isKindOfClass:[UITableView class]]) return;

    // Handle a custom header insertion without discarding unrelated sections.
    UIView *header = table.tableHeaderView;
    if (BearContainsEnhancerEntry(header) && CGRectGetHeight(header.frame)>0.5) {
        CGRect frame=header.frame;
        frame.size.height=0.01;
        header.frame=frame;
        table.tableHeaderView=header;
        header.hidden=YES;
        NSLog(@"[bluedXHook][Entry] collapsed enhancer settings tableHeaderView");
    }

    for (UITableViewCell *cell in table.visibleCells) {
        if (!BearContainsEnhancerEntry(cell)) continue;
        NSIndexPath *index=[table indexPathForCell:cell];
        if (!index) continue;
        NSIndexPath *previous=objc_getAssociatedObject(table,&kBearHiddenSettingsRowKey);
        cell.hidden=YES;
        cell.userInteractionEnabled=NO;
        if ([previous isEqual:index]) return;
        objc_setAssociatedObject(table,&kBearHiddenSettingsRowKey,index,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        if (objc_getAssociatedObject(table,&kBearSettingsRowUpdateKey)) return;
        objc_setAssociatedObject(table,&kBearSettingsRowUpdateKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        dispatch_async(dispatch_get_main_queue(), ^{
            if (table.window && [table.dataSource numberOfSectionsInTableView:table] > index.section &&
                [table.dataSource tableView:table numberOfRowsInSection:index.section] > index.row) {
                [table beginUpdates];
                [table endUpdates];
                NSLog(@"[bluedXHook][Entry] collapsed legacy settings row %@",index);
            }
            objc_setAssociatedObject(table,&kBearSettingsRowUpdateKey,nil,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        });
        return;
    }
}

%group BXSettingsAppearance
%hook BDMineTransNavView
- (void)layoutSubviews {
    %orig;
    BearApplyMineEntry((UIView *)self);
}
%end

%hook BDSettingViewController
- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    NSIndexPath *hidden = objc_getAssociatedObject(tableView,&kBearHiddenSettingsRowKey);
    if (hidden && [hidden isEqual:indexPath]) return 0.01;
    return %orig(tableView,indexPath);
}
%end

// We know the settings class (tjq) because its heOpenTelegram method appears
// in BluedEnhancer, but hook the UIKit superclass so late class loading is OK.
%hook UIViewController

- (void)viewWillAppear:(BOOL)animated {
    BearRequestPageWillAppear((UIViewController *)self);
    %orig(animated);
}

- (void)viewDidAppear:(BOOL)animated {
    %orig(animated);
    if (strcmp(object_getClassName(self),"sddn")==0) {
        BearApplyFoldedLocationPanelBranding((UIViewController *)self,BearMeetProEntryIcon());
    }
    BearPhotoPageAppeared((UIViewController *)self);
#if BEAR_TRACE_TOUCH_DESTINATION
    BearTraceHomeAppeared((UIViewController *)self);
#endif
    BearChatPhotoPageAppeared((UIViewController *)self);
    BearTransferInstall((UIViewController *)self);
#if BEAR_BLOCK_STARTUP_SPLASH
    // This covers any alternate code path adding the splash view directly to
    // the existing root window, bypassing the class's own present method.
    if (BearIsStartupSplash((UIViewController *)self)) {
        UIView *adView = self.view;
        NSLog(@"[bluedXHook][StartupAd] fallback: appeared by direct view insertion, superview=%@ root=%@",
              NSStringFromClass(adView.superview.class),
              NSStringFromClass(adView.window.rootViewController.class));
        adView.hidden = YES;
        adView.userInteractionEnabled = NO;
        dispatch_async(dispatch_get_main_queue(), ^{
            BDADX_Blued_Splash_Image_ViewController *splash =
                (BDADX_Blued_Splash_Image_ViewController *)self;
            [splash dealForSkipCloseSplashAd];
            [adView removeFromSuperview];
            NSLog(@"[bluedXHook][StartupAd] fallback: native skip/close completed, view detached");
        });
    }
#endif
#if BEAR_PROMO_TRACE_ENABLED
    if (BearClassBelongsToEnhancer(self.class)) {
        NSLog(@"[bluedXHook][PromoTrace] plugin controller appeared=%@ presentedBy=%@",
              NSStringFromClass(self.class), NSStringFromClass(self.presentingViewController.class));
    }
#endif
    if (TechIsSettings((UIViewController *)self)) {
        BXSetSettingsVisible(YES);
        dispatch_async(dispatch_get_main_queue(), ^{
            TechApplySettings((UIViewController *)self);
        });
    }
    if ([NSStringFromClass(self.class) isEqualToString:@"BDSettingViewController"]) {
        dispatch_async(dispatch_get_main_queue(), ^{
            BearHideLegacySettingsEntry((UIViewController *)self);
        });
    }
}


- (void)viewWillDisappear:(BOOL)animated {
    BearPhotoLog(@"Page", [NSString stringWithFormat:@"disappearing=<%@:%p> title=%@",
                          NSStringFromClass(self.class), self, self.title]);
    BOOL leavingSettings = TechIsSettings((UIViewController *)self);
    if (leavingSettings) {
        BXSetSettingsVisible(NO);
        TechRestoreNavigation((UIViewController *)self);
    }
    %orig(animated);
    // The enhancer plugin re-hides the navigation bar in its viewWillDisappear: when the bar
    // was hidden before its settings page opened. Keep it for the pages we push on top.
    if (leavingSettings) BXKeepNavigationBarForDiagnostics((UIViewController *)self, animated);
}

- (void)presentViewController:(UIViewController *)controller animated:(BOOL)animated completion:(void (^)(void))completion {
#if BEAR_BLOCK_STARTUP_SPLASH
    if (BearIsStartupSplash(controller)) {
        NSLog(@"[bluedXHook][StartupAd] blocked present host=%@ target=%@",
              NSStringFromClass(self.class), NSStringFromClass(controller.class));
        if (completion) completion();
        return;
    }
#endif
#if BEAR_PROMO_TRACE_ENABLED
    // Only observe presentations initiated by the enhancer itself, not all Blued UI.
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0))) ||
        BearClassBelongsToEnhancer(controller.class)) {
        NSString *alertTitle = @"";
        NSString *alertMessage = @"";
        if ([controller isKindOfClass:[UIAlertController class]]) {
            UIAlertController *alert = (UIAlertController *)controller;
            alertTitle = alert.title ?: @"";
            alertMessage = alert.message ?: @"";
        }
        NSLog(@"[bluedXHook][PromoTrace] present host=%@ target=%@ owner=%d title=%@ message=%@",
              NSStringFromClass(self.class), NSStringFromClass(controller.class),
              BearClassBelongsToEnhancer(controller.class), alertTitle, alertMessage);
    }
#endif
    %orig(controller, animated, completion);
}
- (void)viewDidLayoutSubviews {
    %orig;
    if (strcmp(object_getClassName(self),"sddn")==0) {
        BearApplyFoldedLocationPanelBranding((UIViewController *)self,BearMeetProEntryIcon());
    }
    BearTransferInstall((UIViewController *)self);
    if (TechIsSettings((UIViewController *)self)) {
        TechApplySettings((UIViewController *)self);
    } else if ([NSStringFromClass(self.class) isEqualToString:@"BDSettingViewController"]) {
        BearHideLegacySettingsEntry((UIViewController *)self);
    }
}

%end

%hook BluedTabBar
- (UIView *)hitTest:(CGPoint)point withEvent:(UIEvent *)event {
    UIView *hit=%orig;
    return BearMappedTabHit((UIView *)self,point,event,hit);
}

- (BOOL)tabBarController:(UITabBarController *)controller shouldSelectViewController:(UIViewController *)proposed {
    UIView *target=BearMappedSelection((UIView *)self);
    if (!target) return %orig;
    id<BearMappedTabBar> bar=(id)self;
    NSArray *items=bar.items;
    NSArray *pages=controller.viewControllers;
    NSUInteger index=[items indexOfObjectIdenticalTo:target];
    NSUInteger requested=[pages indexOfObjectIdenticalTo:proposed];
    if (items.count!=pages.count || index==NSNotFound || requested==NSNotFound ||
        requested==index || ![bar respondsToSelector:@selector(tabItemDidSingleTapped:)]) return %orig;
    NSLog(@"[bluedXHook][TabBar] 系统点击映射 %lu -> %lu %@",(unsigned long)requested,
          (unsigned long)index,BearTabItemTitle(target));
    // Ask the native delegate about the mapped page. It also cancels the
    // button's pending single tap. Reject UIKit's original, incorrect slot.
    UIViewController *page=pages[index];
    if (%orig(controller,page)) [bar tabItemDidSingleTapped:target];
    return NO;
}

- (void)tabItemDidSingleTapped:(id)item {
    UIView *target=BearMappedSelection((UIView *)self);
    if (target && target!=item && [item isKindOfClass:UIView.class] && [(UIView *)item isHidden]) {
        NSLog(@"[bluedXHook][TabBar] 按钮映射 %@ -> %@",BearTabItemTitle(item),BearTabItemTitle(target));
        item=target;
    }
    %orig(item);
}

- (void)didMoveToWindow {
    %orig;
    BearRememberTabBar((UIView *)self);
}
%end
%hook UIApplication
- (void)sendEvent:(UIEvent *)event {
    BearTrackTabBarTouches(event);
#if BEAR_TRACE_TOUCH_DESTINATION
    BearTraceTouchDestination(event);
#endif
    %orig;
}
%end
%end


// Map display fix for the enhancer's virtual-location panel (its class is obfuscated to jdko).
%group BXLocationPanelFix
%hook jdko
- (void)showPinAtCoordinate:(CLLocationCoordinate2D)coordinate animated:(BOOL)animated {
    %orig;
    BearRefitLocationPanelMap(self,coordinate);
}
// The plugin reads a tapped placemark through its own -[CLLocation coordinate] hook; make that hook step
// aside for the duration of the plugin's selection code.
- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    BearLocationPanelReadsRealCoordinates=YES;
    %orig;
    BearLocationPanelReadsRealCoordinates=NO;
}
// The plugin refreshes its status label from inside didSelectRowAtIndexPath:, and that refresh reads
// the switch through boolForKey: too. Lift the bypass while the label is rebuilt so it shows the real state.
- (void)refreshLocationLabel {
    BOOL previous=BearLocationPanelReadsRealCoordinates;
    BearLocationPanelReadsRealCoordinates=NO;
    %orig;
    BearLocationPanelReadsRealCoordinates=previous;
}
// The plugin formats each row's "lat, lon" from [placemark location].coordinate, so without
// this every row would repeat the simulated position. Save/restore because the cell build
// can run nested inside the setAddressSuggestions: window (reloadData).
- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    BOOL previous=BearLocationPanelReadsRealCoordinates;
    BearLocationPanelReadsRealCoordinates=YES;
    UITableViewCell *cell=%orig;
    BearLocationPanelReadsRealCoordinates=previous;
    return cell;
}
// Only reached if our own search fell back to the plugin's: its geocode completion keeps running after this
// setter and auto-selects the first result, so keep real coordinates on until the run loop turns.
- (void)setAddressSuggestions:(NSArray *)addressSuggestions {
    BearLocationPanelReadsRealCoordinates=YES;
    %orig;
    dispatch_async(dispatch_get_main_queue(),^{ BearLocationPanelReadsRealCoordinates=NO; });
}
- (void)geocodeAddress:(NSString *)address {
    if (!BearSearchLocationPanel(self,address)) %orig;
}
%end
%end


// Background message notifications. With keep-alive on, Blued must not drop its long connections on background:
// the IM engine's background handler disconnects the socket, and its foreground handler tears the socket down and
// reconnects even when it is still up (Blued's own hold-connection mode skips both). Real-time private-chat pushes
// then arrive in the background and are posted as local notifications; Blued's push router is kept away from them.
%group BXMessageNotify

// The plugin's settings page (class tjq) is table-driven; after it has built its rows, append ours.
%hook tjq
- (void)viewDidLoad {
    %orig;
    BearNotifyAddSettingsSwitch((UIViewController *)self);
}
%end

%hook GJIMEngine
- (void)p_didEnterBackground:(id)notification {
    if (BearKeepAliveEnabled()) return;
    %orig;
}
- (void)p_willEnterForeground:(id)notification {
    // Still connected from the background: nothing to bring back, so leave the socket alone.
    if (BearKeepAliveEnabled()) {
        id socket=nil;
        @try { socket=[self valueForKey:@"asyncSocket"]; } @catch (__unused NSException *exception) { }
        if ([socket respondsToSelector:@selector(isConnected)] && [[socket valueForKey:@"isConnected"] boolValue]) return;
    }
    %orig;
}
%end
%hook BDgRPCConnector
- (BOOL)needDisconnectWhenEnterBackground {
    return BearKeepAliveEnabled() ? NO : %orig;
}
%end
%hook GJIMSessionService
- (void)addMessage:(id)message {
    %orig;
    BearNotifyMessages(message);
}
- (void)addMessages:(id)messages {
    %orig;
    BearNotifyMessages(messages);
}
%end
%hook SceneDelegate
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))completionHandler {
    // Ours only bring the app forward; Blued's handler would route the payload through its push model.
    if (BearNotifyIsOurs(response.notification)) {
        completionHandler();
        return;
    }
    %orig;
}
%end
%end


// The native image cell only loads msg.content by URL; seed the cache with the
// retained copy first so dead flash-photo URLs still render in the chat.
%group BXChatPhotoLocalFallback
%hook BDChatImageCell
- (void)setupData {
    BearChatPhotoSeedRetainedImage(BearPhotoReadField(self, @"message"));
    %orig;
}
%end
%end


// Blued presents this splash by attaching its view to AppDelegate's window,
// not by using UIKit presentViewController / UINavigationController push.
// Hook the method found in the original Blued executable instead of guessing.
#if BEAR_BLOCK_STARTUP_SPLASH
%group BXSplashPresentation
%hook BDADX_Blued_Splash_Image_ViewController
- (void)presentBluedSplashImageViewController {
    NSLog(@"[bluedXHook][StartupAd] blocked native splash presentation; running native skip/close");
    [self dealForSkipCloseSplashAd];
    // Do not call %orig: that is the method that installs the ad into the window.
}
%end
#endif

#if BEAR_PROMO_TRACE_ENABLED
%hook UIWindow
- (void)makeKeyAndVisible {
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0)))) {
        NSLog(@"[bluedXHook][PromoTrace] window makeKeyAndVisible root=%@ level=%.1f",
              NSStringFromClass(self.rootViewController.class), self.windowLevel);
    }
    %orig;
}
%end
#endif

#if BEAR_PROMO_TRACE_ENABLED
%hook UINavigationController
- (void)pushViewController:(UIViewController *)controller animated:(BOOL)animated {
#if BEAR_BLOCK_STARTUP_SPLASH
    if (BearIsStartupSplash(controller)) {
        NSLog(@"[bluedXHook][StartupAd] blocked navigation push target=%@",
              NSStringFromClass(controller.class));
        return;
    }
#endif
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0))) ||
        BearClassBelongsToEnhancer(controller.class)) {
        NSLog(@"[bluedXHook][PromoTrace] navigation push target=%@ parent=%@",
              NSStringFromClass(controller.class), NSStringFromClass(self.class));
    }
    %orig(controller, animated);
}
%end

%hook UIAlertController
+ (instancetype)alertControllerWithTitle:(NSString *)title message:(NSString *)message preferredStyle:(UIAlertControllerStyle)style {
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0)))) {
        NSLog(@"[bluedXHook][PromoTrace] plugin alert created title=%@ message=%@", title ?: @"", message ?: @"");
    }
    return %orig(title, message, style);
}
%end
%end
#endif

// Logging only (decided with the user on 2026-12-17): measure how long Blued's
// splash container (BDSplashContainerView: full-size, clear background) sits on
// top of the home page and swallows touches, and when it finally detaches.
// Nothing here changes behaviour: every hook calls %orig and returns its result.
// Analysis notes: docs/reverse/BluedSplashAd/README.md
#define BEAR_TRACE_SPLASH_CONTAINER 0

#if BEAR_TRACE_SPLASH_CONTAINER
@class BDSplashContainerView;

@interface BDADXBaseSplashAdManager : NSObject
- (id)getAssembledSplashContainerView;
- (id)assembleSplashContainerView:(id)view needRemoveHandler:(id)handler;
- (void)removeSplashContainerView;
@end

static double BearSplashTraceOrigin;  // BXClock() at %ctor entry

static NSString *BearSplashTraceState(UIView *view) {
    id shown = nil;
    @try { shown = [view valueForKey:@"splashSuccessShow"]; } @catch (__unused NSException *exception) {}
    CGRect frame = view.frame;
    return [NSString stringWithFormat:
            @"container=<%p> t=%.0fms window=%@ superview=%@ frame={{%.0f,%.0f},{%.0f,%.0f}} subviews=%lu successShow=%@ interactive=%d hidden=%d",
            view, BXElapsed(BearSplashTraceOrigin),
            view.window ? NSStringFromClass(view.window.class) : @"(null)",
            view.superview ? NSStringFromClass(view.superview.class) : @"(null)",
            frame.origin.x, frame.origin.y, frame.size.width, frame.size.height,
            (unsigned long)view.subviews.count, shown ? [shown description] : @"?",
            view.userInteractionEnabled, view.hidden];
}

%group BXSplashContainerTrace
%hook BDSplashContainerView

- (void)didMoveToWindow {
    %orig;
    NSLog(@"[bluedXHook][SplashTrace] %@ %@", ((UIView *)self).window ? @"attached" : @"detached",
          BearSplashTraceState((UIView *)self));
}

- (void)didAddSubview:(UIView *)subview {
    %orig;
    NSLog(@"[bluedXHook][SplashTrace] addSubview=<%@> %@", NSStringFromClass(subview.class),
          BearSplashTraceState((UIView *)self));
}

- (UIView *)hitTest:(CGPoint)point withEvent:(UIEvent *)event {
    UIView *hit = %orig(point, event);
    // hitTest runs several times per touch; keep at most one line per second.
    static double lastHit;
    double now = BXClock();
    if (((UIView *)self).window && now - lastHit >= 1.0) {
        lastHit = now;
        NSLog(@"[bluedXHook][SplashTrace] hitTest hit=%@ %@", hit ? NSStringFromClass(hit.class) : @"(nil)",
              BearSplashTraceState((UIView *)self));
    }
    return hit;
}

%end
%hook BDADXBaseSplashAdManager

- (id)assembleSplashContainerView:(id)view needRemoveHandler:(id)handler {
    UIView *container = [self getAssembledSplashContainerView];
    NSLog(@"[bluedXHook][SplashTrace] assemble t=%.0fms host=<%@> containerInWindow=%d",
          BXElapsed(BearSplashTraceOrigin), NSStringFromClass([view class]), container.window != nil);
    return %orig(view, handler);
}

- (void)removeSplashContainerView {
    UIView *container = [self getAssembledSplashContainerView];
    NSLog(@"[bluedXHook][SplashTrace] remove %@",
          container ? BearSplashTraceState(container) : @"container=(nil)");
    %orig;
}

%end
%end
#endif

// AFNetworking's delegate path includes requests without completion blocks.
%hook AFURLSessionManager
- (void)URLSession:(NSURLSession *)session dataTask:(NSURLSessionDataTask *)task didReceiveData:(NSData *)data {
    BearPhotoReceiveData(task, data);
    %orig(session, task, data);
}
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task didCompleteWithError:(NSError *)error {
    BearPhotoTaskCompleted(task, error);
    %orig(session, task, error);
}
%end

// SDWebImage uses its own URLSession delegate, including extensionless CDN URLs.
%hook SDWebImageDownloaderOperation
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task didCompleteWithError:(NSError *)error {
    BearPhotoWatchURL(task.currentRequest.URL ?: task.originalRequest.URL);
    BearPhotoNetwork(@"SDWebImageDownloaderOperation", task.currentRequest ?: task.originalRequest,
                     task.response, nil, error);
    BearPhotoLog(@"Task", [NSString stringWithFormat:@"url=%@ receivedBytes=%lld expectedBytes=%lld",
                          task.currentRequest.URL.absoluteString, task.countOfBytesReceived,
                          task.countOfBytesExpectedToReceive]);
    %orig(session, task, error);
}
%end

%hook GJIMMessageModel
- (id)initWithPushPackage:(id)package {
    @try {
        BearPhotoLog(@"PushPackage", [NSString stringWithFormat:@"class=%@ object=%p value=%@",
                                     NSStringFromClass([package class]), package, package]);
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"push description %@ %@",
                                         exception.name, exception.reason]);
    }
    id result = %orig(package);
    BearNotifyMarkFromPush(result);
    BearChatTraceMessages(result, @"push.decoded", nil);
    return result;
}
- (void)setRecallType:(int)value {
    BearChatTraceMessages(self, [NSString stringWithFormat:@"recallType.before new=%d", value], nil);
    %orig(value);
    BearChatTraceMessages(self, @"recallType.after", nil);
}
- (void)setDeleteStatus:(unsigned char)value {
    BearChatTraceMessages(self, [NSString stringWithFormat:@"deleteStatus.before new=%u", (unsigned)value], nil);
    %orig(value);
    BearChatTraceMessages(self, @"deleteStatus.after", nil);
}
- (void)setMsgExtra:(NSDictionary *)value {
    BearChatTraceMessages(self, @"msgExtra.before", nil);
    %orig(value);
    BearChatTraceMessages(self, @"msgExtra.after", nil);
}
%end

%hook GJIMMessageService
- (void)addMessage:(id)message {
    BearChatTraceMessages(message, @"service.add.before", self);
    %orig(message);
    BearChatTraceMessages(message, @"service.add.after", self);
}
- (void)addMessages:(id)messages {
    BearChatTraceMessages(messages, @"service.addBatch.before", self);
    %orig(messages);
    BearChatTraceMessages(messages, @"service.addBatch.after", self);
}
- (void)updateMessage:(id)message {
    BearChatTraceMessages(message, @"service.update.before", self);
    %orig(message);
    BearChatTraceMessages(message, @"service.update.after", self);
}
- (void)deleteMessage:(id)message {
    BearChatTraceMessages(message, @"service.delete.before", self);
    %orig(message);
    BearChatTraceMessages(message, @"service.delete.after", self);
}
%end

%hook BDMessageViewController
- (void)updateMessages:(id)messages updateType:(unsigned long long)type {
    NSString *event = [NSString stringWithFormat:@"controller.update type=%llu", type];
    id service = BearPhotoReadField(self, @"messageService");
    BearChatTraceMessages(messages, [event stringByAppendingString:@" before"], service);
    %orig(messages, type);
    BearChatTraceMessages(BearPhotoReadField(self, @"messages"), [event stringByAppendingString:@" after"], service);
}
- (void)receiveNewMessage:(id)message {
    BearChatTraceMessages(message, @"controller.receive.before", BearPhotoReadField(self, @"messageService"));
    %orig(message);
    BearChatTraceMessages(message, @"controller.receive.after", BearPhotoReadField(self, @"messageService"));
}
- (void)showBigImageCell:(id)cell clickMsg:(id)message {
    BearChatTraceMessages(message, @"controller.openPhoto", BearPhotoReadField(self, @"messageService"));
    %orig(cell, message);
}
%end

%hook SDImageCache
- (void)_storeImageDataToDisk:(NSData *)data forKey:(NSString *)key {
    %orig(data, key);
    BearPhotoCacheEvent(self, key, data, @"disk.store.returned");
}
- (void)_removeImageFromDiskForKey:(NSString *)key {
    BearPhotoCacheEvent(self, key, nil, @"disk.remove.requested");
    %orig(key);
    BearPhotoCacheEvent(self, key, nil, @"disk.remove.returned");
}
- (void)storeImageToMemory:(UIImage *)image forKey:(NSString *)key {
    %orig(image, key);
    BearPhotoCacheEvent(self, key, nil, @"memory.store.returned");
}
%end

// Restore real unlock state and real VIP grade during nearby-map unlock flows (see BearMapUnlockFix.h).
%group BXMapUnlockFix
%hook BDAvatarSurroundingModel
- (BOOL)is_unlock {
    BOOL previous = BearMapReadsRealUnlockState;
    BearMapReadsRealUnlockState = YES;
    BOOL unlocked = NO;
    @try {
        unlocked = %orig;
    } @finally {
        BearMapReadsRealUnlockState = previous;
    }
    if (unlocked && !BearMapModelHasUsableUid(self)) return NO;
    return unlocked;
}
%end

%hook BDProfile
- (int)vip_grade {
    if (BearMapReadsRealVipGrade) {
        int realGrade = 0;
        if (BearReadRealProfileVipGrade(self, &realGrade)) return realGrade;
    }
    return %orig;
}
%end

%hook BDNearbyMapSearchController
- (void)handleMapFriendSelection:(id)model {
    BOOL needsRealVip = model && [model respondsToSelector:@selector(is_unlock)] &&
        ![(BDAvatarSurroundingModel *)model is_unlock];
    BOOL previous = BearMapReadsRealVipGrade;
    if (needsRealVip) BearMapReadsRealVipGrade = YES;
    @try {
        %orig;
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
}
- (void)p_pushPrivateChatWithMapFriend:(id)mapFriend {
    if (!BearMapModelHasUsableUid(mapFriend)) {
        NSLog(@"[bluedXHook][MapUnlock] blocked private chat push for placeholder uid model=%@", mapFriend);
        return;
    }
    %orig;
}
- (BOOL)p_shouldShowFreeUnlockBubble {
    BOOL previous = BearMapReadsRealVipGrade;
    BearMapReadsRealVipGrade = YES;
    BOOL shouldShow = NO;
    @try {
        shouldShow = %orig;
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
    return shouldShow;
}
- (void)p_forwardToBuyWithPid:(NSInteger)pid {
    BOOL previous = BearMapReadsRealUnlockState;
    BearMapReadsRealUnlockState = YES;
    @try {
        %orig;
    } @finally {
        BearMapReadsRealUnlockState = previous;
    }
}
%end

%hook BDNearbyMapCoverView
- (void)p_updateLeftCountLabel {
    BOOL previous = BearMapReadsRealVipGrade;
    BearMapReadsRealVipGrade = YES;
    @try {
        %orig;
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
}
%end
%end

%hook NSURLSession
- (NSURLSessionDataTask *)dataTaskWithRequest:(NSURLRequest *)request {
    BearRemarkRequestStarted(@"NSURLSession.delegate",request,nil);
    NSURLRequest *snapshot=BearRemarkRequest(request)?[request copy]:nil;
    NSURLSessionDataTask *task=%orig(request);
    BearRemarkRememberRequest(task,snapshot);
    return BearTraceCreatedTask(task);
}
- (NSURLSessionDataTask *)dataTaskWithRequest:(NSURLRequest *)request completionHandler:(void (^)(NSData *, NSURLResponse *, NSError *))completionHandler {
    BearRemarkRequestStarted(@"NSURLSession.completion",request,nil);
    if (!completionHandler || !BearPhotoRequest(request)) return BearTraceCreatedTask(%orig(request, completionHandler));
    NSURLRequest *capturedRequest = [request copy];
    void (^wrapped)(NSData *, NSURLResponse *, NSError *) = ^(NSData *data, NSURLResponse *response, NSError *error) {
        BearPhotoNetwork(@"NSURLSession.request", capturedRequest, response, data, error);
        completionHandler(data, response, error);
    };
    return BearTraceCreatedTask(%orig(request, wrapped));
}
- (NSURLSessionDataTask *)dataTaskWithURL:(NSURL *)url completionHandler:(void (^)(NSData *, NSURLResponse *, NSError *))completionHandler {
    NSURLRequest *request = url ? [NSURLRequest requestWithURL:url] : nil;
    if (!completionHandler || !BearPhotoRequest(request)) return BearTraceCreatedTask(%orig(url, completionHandler));
    void (^wrapped)(NSData *, NSURLResponse *, NSError *) = ^(NSData *data, NSURLResponse *response, NSError *error) {
        BearPhotoNetwork(@"NSURLSession.URL", request, response, data, error);
        completionHandler(data, response, error);
    };
    return BearTraceCreatedTask(%orig(url, wrapped));
}
- (NSURLSessionUploadTask *)uploadTaskWithRequest:(NSURLRequest *)request fromData:(NSData *)bodyData completionHandler:(void (^)(NSData *, NSURLResponse *, NSError *))completionHandler {
    if (!BearRemarkRequest(request)) return BearTraceCreatedTask(%orig(request,bodyData,completionHandler));
    BearRemarkRequestStarted(@"NSURLSession.upload",request,bodyData);
    if (!completionHandler) return BearTraceCreatedTask(%orig(request,bodyData,completionHandler));
    NSMutableURLRequest *captured=[request mutableCopy];
    if(bodyData) captured.HTTPBody=bodyData;
    void (^wrapped)(NSData *,NSURLResponse *,NSError *)=^(NSData *data,NSURLResponse *response,NSError *error) {
        BearPhotoNetwork(@"NSURLSession.remarkUpload",captured,response,data,error);
        completionHandler(data,response,error);
    };
    return BearTraceCreatedTask(%orig(request,bodyData,wrapped));
}
- (NSURLSessionDataTask *)dataTaskWithURL:(NSURL *)url {
    return BearTraceCreatedTask(%orig(url));
}
- (NSURLSessionUploadTask *)uploadTaskWithRequest:(NSURLRequest *)request fromData:(NSData *)data {
    return BearTraceCreatedTask(%orig(request, data));
}
- (NSURLSessionUploadTask *)uploadTaskWithRequest:(NSURLRequest *)request fromFile:(NSURL *)file {
    return BearTraceCreatedTask(%orig(request, file));
}
- (NSURLSessionUploadTask *)uploadTaskWithRequest:(NSURLRequest *)request fromFile:(NSURL *)file completionHandler:(void (^)(NSData *, NSURLResponse *, NSError *))completionHandler {
    return BearTraceCreatedTask(%orig(request, file, completionHandler));
}
- (NSURLSessionUploadTask *)uploadTaskWithStreamedRequest:(NSURLRequest *)request {
    return BearTraceCreatedTask(%orig(request));
}
- (NSURLSessionDownloadTask *)downloadTaskWithRequest:(NSURLRequest *)request {
    return BearTraceCreatedTask(%orig(request));
}
- (NSURLSessionDownloadTask *)downloadTaskWithRequest:(NSURLRequest *)request completionHandler:(void (^)(NSURL *, NSURLResponse *, NSError *))completionHandler {
    return BearTraceCreatedTask(%orig(request, completionHandler));
}
- (NSURLSessionDownloadTask *)downloadTaskWithURL:(NSURL *)url {
    return BearTraceCreatedTask(%orig(url));
}
- (NSURLSessionDownloadTask *)downloadTaskWithURL:(NSURL *)url completionHandler:(void (^)(NSURL *, NSURLResponse *, NSError *))completionHandler {
    return BearTraceCreatedTask(%orig(url, completionHandler));
}
%end

%ctor {
    double start = BXClock();
#if BEAR_TRACE_SPLASH_CONTAINER
    BearSplashTraceOrigin = start;
#endif
#if BEAR_TRACE_TOUCH_DESTINATION
    BearTouchTraceOrigin = start;
#endif
    BXStartDiagnostics();
    double stage = BXClock();
    BearInstallInternalTestAccess();
    BearApplyVirtualLocationDefault();
    BXRecord(BXSetupDefaults, BXElapsed(stage));
    stage = BXClock();
    BearInstallChatPhotoNoticeStyle();
    BXRecord(BXSetupNotices, BXElapsed(stage));
    stage = BXClock();
    BearTransferInitializeSettings();
    BXRecord(BXTransferPreferences, BXElapsed(stage));
    NSLog(@"[bluedXHook] TG area credit hook initialized");
    BearPhotoLogHookSupport();
    Class splash = objc_getClass("BDADX_Blued_Splash_Image_ViewController");
    if (!class_getInstanceMethod(splash, @selector(presentBluedSplashImageViewController)) ||
        !class_getInstanceMethod(splash, @selector(dealForSkipCloseSplashAd))) BXRecord(BXMissingSplash, 0);
    stage = BXClock();
    %init(BXLaunchAppearance);
    BXRecord(BXInstallLaunch, BXElapsed(stage));
    stage = BXClock();
    %init(BXSettingsAppearance);
    BXRecord(BXInstallSettings, BXElapsed(stage));
    stage = BXClock();
    %init(BXLocationPanelFix);
    BearLogLocationPanelFixStatus();
    %init(BXMessageNotify);
    %init(BXMapUnlockFix);
    BearLogMapUnlockFixStatus();
    if (!class_getInstanceMethod(NSClassFromString(@"BDChatImageCell"), @selector(setupData)))
        NSLog(@"[bluedXHook][LocalFallback] not installed: BDChatImageCell setupData missing");
    else %init(BXChatPhotoLocalFallback);
    BearKeepAliveInstall();
    BearNotifyRequestPermissionIfNeeded();
    stage = BXClock();
    %init(BXSplashPresentation);
#if BEAR_TRACE_SPLASH_CONTAINER
    %init(BXSplashContainerTrace);
#endif
#if BEAR_DISABLE_WAITING_LOGO
    %init(BXWaitingLogo);
#endif
#if BEAR_DISABLE_STARTUP_AD_FLOW
    %init(BXStartupAdFlow);
#endif
    BXRecord(BXInstallPresentation, BXElapsed(stage));
    stage = BXClock();
    %init;
    BXRecord(BXInstallHooks, BXElapsed(stage));
    BearPhotoLog(@"Startup", [NSString stringWithFormat:
        @"enabled=1 diagnosticsVersion=3 appVersion=%@ build=%@ bundle=%@ AFURLSessionManager=%@ SDWebImageDownloaderOperation=%@; payloads=plaintext; longText=JSON-string chunks; fileWatch=2s; remarkTrace=users/UID/notes",
        [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"],
        [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleVersion"],
        NSBundle.mainBundle.bundleIdentifier, NSClassFromString(@"AFURLSessionManager"),
        NSClassFromString(@"SDWebImageDownloaderOperation")]);
    BXRecord(BXStartupEnd, BXElapsed(start));
#if BEAR_TRACE_TOUCH_DESTINATION
    BearTouchTrace(@"launch", @"process start");
#endif
    if (BXRecording()) BXFlush();
}
