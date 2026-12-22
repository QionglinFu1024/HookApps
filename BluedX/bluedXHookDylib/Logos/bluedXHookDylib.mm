#line 1 "/Users/bear/Desktop/HookApps/BluedX/bluedXHookDylib/Logos/bluedXHookDylib.xm"
;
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


#define BEAR_PROMO_TRACE_ENABLED 1





#define BEAR_TRACE_TOUCH_DESTINATION 0

#if BEAR_TRACE_TOUCH_DESTINATION
static double BearTouchTraceOrigin;  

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








#define BEAR_DISABLE_WAITING_LOGO 1


#include <objc/message.h>
#if defined(__clang__)
#if __has_feature(objc_arc)
#define _LOGOS_SELF_TYPE_NORMAL __unsafe_unretained
#define _LOGOS_SELF_TYPE_INIT __attribute__((ns_consumed))
#define _LOGOS_SELF_CONST const
#define _LOGOS_RETURN_RETAINED __attribute__((ns_returns_retained))
#else
#define _LOGOS_SELF_TYPE_NORMAL
#define _LOGOS_SELF_TYPE_INIT
#define _LOGOS_SELF_CONST
#define _LOGOS_RETURN_RETAINED
#endif
#else
#define _LOGOS_SELF_TYPE_NORMAL
#define _LOGOS_SELF_TYPE_INIT
#define _LOGOS_SELF_CONST
#define _LOGOS_RETURN_RETAINED
#endif

__attribute__((unused)) static void _logos_register_hook(Class _class, SEL _cmd, IMP _new, IMP *_old) {
unsigned int _count, _i;
Class _searchedClass = _class;
Method *_methods;
while (_searchedClass) {
_methods = class_copyMethodList(_searchedClass, &_count);
for (_i = 0; _i < _count; _i++) {
if (method_getName(_methods[_i]) == _cmd) {
if (_class == _searchedClass) {
*_old = method_setImplementation(_methods[_i], _new);
} else {
*_old = method_getImplementation(_methods[_i]);
class_addMethod(_class, _cmd, _new, method_getTypeEncoding(_methods[_i]));
}
free(_methods);
return;
}
}
free(_methods);
_searchedClass = class_getSuperclass(_searchedClass);
}
}
@class UIImage; @class BDMineTransNavView; @class UIAlertController; @class SDWebImageDownloaderOperation; @class AFURLSessionManager; @class UIWindow; @class BDNearbyMapSearchController; @class BDSettingViewController; @class GJIMMessageService; @class NSURLSession; @class SceneDelegate; @class SDImageCache; @class BDProfile; @class GJIMSessionService; @class tjq; @class BluedTabBar; @class AppDelegateModel; @class BDMessageViewController; @class BDADXBaseSplashAdManager; @class GJIMMessageModel; @class BDNearbyMapCoverView; @class BDSplashContainerView; @class BDADX_Blued_Splash_Image_ViewController; @class UIApplication; @class BDgRPCConnector; @class UIViewController; @class LaunchView; @class BDAvatarSurroundingModel; @class UINavigationController; @class GJIMEngine; @class BDChatImageCell; @class jdko; 
static Class _logos_superclass$_ungrouped$AFURLSessionManager; static void (*_logos_orig$_ungrouped$AFURLSessionManager$URLSession$dataTask$didReceiveData$)(_LOGOS_SELF_TYPE_NORMAL AFURLSessionManager* _LOGOS_SELF_CONST, SEL, NSURLSession *, NSURLSessionDataTask *, NSData *);static void (*_logos_orig$_ungrouped$AFURLSessionManager$URLSession$task$didCompleteWithError$)(_LOGOS_SELF_TYPE_NORMAL AFURLSessionManager* _LOGOS_SELF_CONST, SEL, NSURLSession *, NSURLSessionTask *, NSError *);static Class _logos_superclass$_ungrouped$SDWebImageDownloaderOperation; static void (*_logos_orig$_ungrouped$SDWebImageDownloaderOperation$URLSession$task$didCompleteWithError$)(_LOGOS_SELF_TYPE_NORMAL SDWebImageDownloaderOperation* _LOGOS_SELF_CONST, SEL, NSURLSession *, NSURLSessionTask *, NSError *);static Class _logos_superclass$_ungrouped$GJIMMessageModel; static GJIMMessageModel*  _LOGOS_RETURN_RETAINED(*_logos_orig$_ungrouped$GJIMMessageModel$initWithPushPackage$)(_LOGOS_SELF_TYPE_INIT GJIMMessageModel*, SEL, id);static void (*_logos_orig$_ungrouped$GJIMMessageModel$setRecallType$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST, SEL, int);static void (*_logos_orig$_ungrouped$GJIMMessageModel$setDeleteStatus$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST, SEL, unsigned char);static void (*_logos_orig$_ungrouped$GJIMMessageModel$setMsgExtra$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST, SEL, NSDictionary *);static Class _logos_superclass$_ungrouped$GJIMMessageService; static void (*_logos_orig$_ungrouped$GJIMMessageService$addMessage$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$_ungrouped$GJIMMessageService$addMessages$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$_ungrouped$GJIMMessageService$updateMessage$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$_ungrouped$GJIMMessageService$deleteMessage$)(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST, SEL, id);static Class _logos_superclass$_ungrouped$BDMessageViewController; static void (*_logos_orig$_ungrouped$BDMessageViewController$updateMessages$updateType$)(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST, SEL, id, unsigned long long);static void (*_logos_orig$_ungrouped$BDMessageViewController$receiveNewMessage$)(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$_ungrouped$BDMessageViewController$showBigImageCell$clickMsg$)(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST, SEL, id, id);static Class _logos_superclass$_ungrouped$SDImageCache; static void (*_logos_orig$_ungrouped$SDImageCache$_storeImageDataToDisk$forKey$)(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST, SEL, NSData *, NSString *);static void (*_logos_orig$_ungrouped$SDImageCache$_removeImageFromDiskForKey$)(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST, SEL, NSString *);static void (*_logos_orig$_ungrouped$SDImageCache$storeImageToMemory$forKey$)(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST, SEL, UIImage *, NSString *);static Class _logos_superclass$_ungrouped$NSURLSession; static NSURLSessionDataTask * (*_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *);static NSURLSessionDataTask * (*_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, void (^)(NSData *, NSURLResponse *, NSError *));static NSURLSessionDataTask * (*_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURL *, void (^)(NSData *, NSURLResponse *, NSError *));static NSURLSessionUploadTask * (*_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, NSData *, void (^)(NSData *, NSURLResponse *, NSError *));static NSURLSessionDataTask * (*_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURL *);static NSURLSessionUploadTask * (*_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, NSData *);static NSURLSessionUploadTask * (*_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, NSURL *);static NSURLSessionUploadTask * (*_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, NSURL *, void (^)(NSData *, NSURLResponse *, NSError *));static NSURLSessionUploadTask * (*_logos_orig$_ungrouped$NSURLSession$uploadTaskWithStreamedRequest$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *);static NSURLSessionDownloadTask * (*_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *);static NSURLSessionDownloadTask * (*_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURLRequest *, void (^)(NSURL *, NSURLResponse *, NSError *));static NSURLSessionDownloadTask * (*_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURL *);static NSURLSessionDownloadTask * (*_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$completionHandler$)(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST, SEL, NSURL *, void (^)(NSURL *, NSURLResponse *, NSError *));

#line 197 "/Users/bear/Desktop/HookApps/BluedX/bluedXHookDylib/Logos/bluedXHookDylib.xm"
#if BEAR_DISABLE_WAITING_LOGO
static Class _logos_supermetaclass$BXWaitingLogo$LaunchView; static void (*_logos_meta_orig$BXWaitingLogo$LaunchView$showWaitingLogoView)(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST, SEL);static void (*_logos_meta_orig$BXWaitingLogo$LaunchView$handleWaitingLogoViewForHaveShow$)(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST, SEL, BOOL);


static void _logos_meta_method$BXWaitingLogo$LaunchView$showWaitingLogoView(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    NSLog(@"[bluedXHook][LaunchView] showWaitingLogoView suppressed: invisible launch layer");
}

static void _logos_meta_method$BXWaitingLogo$LaunchView$handleWaitingLogoViewForHaveShow$(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, BOOL haveShown) {
    NSLog(@"[bluedXHook][LaunchView] handleWaitingLogoViewForHaveShow:%d suppressed", haveShown);
}



#endif












#define BEAR_DISABLE_STARTUP_AD_FLOW 1

#if BEAR_DISABLE_STARTUP_AD_FLOW

@interface AppDelegateModel : NSObject
- (void)setIsCanShowSplashForColdLaunch:(BOOL)canShow;
- (void)setIsLoadSplashSuccessForColdLaunch:(BOOL)success;
- (void)setIsCanShowSplashForHotLaunch:(BOOL)canShow;
- (void)setIsLoadSplashSuccessForHotLaunch:(BOOL)success;
@end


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

static Class _logos_superclass$BXStartupAdFlow$AppDelegateModel; static void (*_logos_orig$BXStartupAdFlow$AppDelegateModel$getSplashAdForColdLaunch)(_LOGOS_SELF_TYPE_NORMAL AppDelegateModel* _LOGOS_SELF_CONST, SEL);static void (*_logos_orig$BXStartupAdFlow$AppDelegateModel$getSplashAdForHotLaunch$)(_LOGOS_SELF_TYPE_NORMAL AppDelegateModel* _LOGOS_SELF_CONST, SEL, BOOL);


static void _logos_method$BXStartupAdFlow$AppDelegateModel$getSplashAdForColdLaunch(_LOGOS_SELF_TYPE_NORMAL AppDelegateModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    NSLog(@"[bluedXHook][StartupAdFlow] cold launch: splash ads skipped, splash flow finished");
    [self setIsCanShowSplashForColdLaunch:NO];
    [self setIsLoadSplashSuccessForColdLaunch:NO];
    BearFinishSplashFlow();
}

static void _logos_method$BXStartupAdFlow$AppDelegateModel$getSplashAdForHotLaunch$(_LOGOS_SELF_TYPE_NORMAL AppDelegateModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, BOOL hotLaunch) {
    NSLog(@"[bluedXHook][StartupAdFlow] hot launch (%d): splash ads skipped, splash flow finished", hotLaunch);
    [self setIsCanShowSplashForHotLaunch:NO];
    [self setIsLoadSplashSuccessForHotLaunch:NO];
    BearFinishSplashFlow();
}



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




#define BEAR_BLOCK_STARTUP_SPLASH 1
static NSString *const kBearStartupSplashClass = @"BDADX_Blued_Splash_Image_ViewController";

static BOOL BearIsStartupSplash(UIViewController *controller) {
    if (!controller) return NO;
    if ([NSStringFromClass(controller.class) isEqualToString:kBearStartupSplashClass]) return YES;
    
    if ([controller isKindOfClass:[UINavigationController class]]) {
        NSArray<UIViewController *> *stack = ((UINavigationController *)controller).viewControllers;
        return stack.count == 1 &&
               [NSStringFromClass(stack.firstObject.class) isEqualToString:kBearStartupSplashClass];
    }
    return NO;
}



@interface BDADX_Blued_Splash_Image_ViewController : UIViewController
- (void)presentBluedSplashImageViewController;
- (void)dealForSkipCloseSplashAd;
@end




#define BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE 1
static BOOL BearIsLegacyLaunchAsset(NSString *name) {
#if BEAR_REPLACE_INTERNAL_LAUNCH_IMAGE
    if (name.length == 0) return NO;
    
    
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

static Class _logos_supermetaclass$BXLaunchAppearance$UIImage; static UIImage * (*_logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$)(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST, SEL, NSString *);static UIImage * (*_logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$inBundle$compatibleWithTraitCollection$)(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST, SEL, NSString *, NSBundle *, UITraitCollection *);

static UIImage * _logos_meta_method$BXLaunchAppearance$UIImage$imageNamed$(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSString * name) {
    UIImage *branded = BearStartupBrandImageForName(name, NSBundle.mainBundle);
    return branded ?: _logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$(self, _cmd, name);
}

static UIImage * _logos_meta_method$BXLaunchAppearance$UIImage$imageNamed$inBundle$compatibleWithTraitCollection$(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSString * name, NSBundle * bundle, UITraitCollection * traitCollection) {
    UIImage *branded = BearStartupBrandImageForName(name, bundle);
    return branded ?: _logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$inBundle$compatibleWithTraitCollection$(self, _cmd, name, bundle, traitCollection);
}



#define BEAR_SETTINGS_TECH_UI 1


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

    
    
    UILabel *telegram = BearFindTextLabel(table, @"多啦B梦");
    UILabel *version = BearFindTextLabel(table, @"2.8.9 Final");
    if (version == nil) {
        version = BearFindTextLabel(table, @"Final终版");
    }

    
    UIView *anchor = version != nil ? version : telegram;
    if (anchor == nil || anchor.window == nil) {
        return;
    }

    CGRect anchorRect = [anchor convertRect:anchor.bounds toView:table];
    CGRect telegramRect = telegram != nil ?
        [telegram convertRect:telegram.bounds toView:table] : CGRectZero;

    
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
        
        credit.frame = creditFrame;
    }

    
    
    UIEdgeInsets inset = table.contentInset;
    if (inset.bottom < 32.0) {
        inset.bottom = 32.0;
        table.contentInset = inset;
    }
}



static const NSInteger kTechFooterTag = 20261031;
static const NSInteger kTechDividerTag = 20261032;
static const NSInteger kTechHeaderTag = 20261033;
static char kTechOriginalBarKey, kTechOriginalTintKey, kTechOriginalBarStyleKey;
static char kTechOriginalScrollKey, kTechOriginalCompactKey, kTechOriginalCompactScrollKey, kTechTableInitializedKey;
static UIColor *TechRGB(CGFloat r,CGFloat g,CGFloat b) {
    return [UIColor colorWithRed:r/255.0 green:g/255.0 blue:b/255.0 alpha:1];
}


static UIColor *TechBackground(void) { return TechRGB(242,241,246); }
static UIColor *TechCard(void) { return TechRGB(250,250,252); }
static UIColor *TechAccent(void) { return TechRGB(51,51,51); }
static UIColor *TechText(void) { return TechRGB(51,51,51); }
static UIColor *TechMuted(void) { return TechRGB(101,101,101); }
static UIColor *TechLine(void) { return TechRGB(226,226,226); }
static UIColor *TechSelected(void) { return TechRGB(227,228,253); }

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
        
        
        
        toggle.onTintColor=TechRGB(40,115,255);
        toggle.thumbTintColor=UIColor.whiteColor;
        toggle.tintColor=TechLine();
        
        return; 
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
    
    UIView *spacer=[[UIView alloc] initWithFrame:CGRectMake(0,0,CGRectGetWidth(table.bounds),0.01)];
    spacer.tag=kTechHeaderTag;
    spacer.backgroundColor=TechBackground();
    spacer.userInteractionEnabled=NO;
    table.tableHeaderView=spacer;
}
static void TechFooter(UITableView *table) {
    UIView *existing=table.tableFooterView;
    if (existing && existing.tag==kTechFooterTag) return;
    if (existing && existing.subviews.count) return; 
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
    
    
    if (!oldTG) {
        [entry removeFromSuperview];
        return;
    }
    CGRect oldFrame=[oldTG convertRect:oldTG.bounds toView:nav];
    if (CGRectIsEmpty(oldFrame) || !isfinite(oldFrame.origin.x) ||
        !isfinite(oldFrame.origin.y)) return;
    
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
    if (!objc_getClass("tjq")) return; 
    UITableView *table = nil;
    @try { table = [(id)controller valueForKey:@"contentTable"]; }
    @catch (__unused NSException *e) {}
    if (![table isKindOfClass:[UITableView class]]) return;

    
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

static Class _logos_superclass$BXSettingsAppearance$BDMineTransNavView; static void (*_logos_orig$BXSettingsAppearance$BDMineTransNavView$layoutSubviews)(_LOGOS_SELF_TYPE_NORMAL BDMineTransNavView* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXSettingsAppearance$BDSettingViewController; static CGFloat (*_logos_orig$BXSettingsAppearance$BDSettingViewController$tableView$heightForRowAtIndexPath$)(_LOGOS_SELF_TYPE_NORMAL BDSettingViewController* _LOGOS_SELF_CONST, SEL, UITableView *, NSIndexPath *);static Class _logos_superclass$BXSettingsAppearance$UIViewController; static void (*_logos_orig$BXSettingsAppearance$UIViewController$viewWillAppear$)(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST, SEL, BOOL);static void (*_logos_orig$BXSettingsAppearance$UIViewController$viewDidAppear$)(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST, SEL, BOOL);static void (*_logos_orig$BXSettingsAppearance$UIViewController$viewWillDisappear$)(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST, SEL, BOOL);static void (*_logos_orig$BXSettingsAppearance$UIViewController$presentViewController$animated$completion$)(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST, SEL, UIViewController *, BOOL, void (^)(void));static void (*_logos_orig$BXSettingsAppearance$UIViewController$viewDidLayoutSubviews)(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXSettingsAppearance$BluedTabBar; static UIView * (*_logos_orig$BXSettingsAppearance$BluedTabBar$hitTest$withEvent$)(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST, SEL, CGPoint, UIEvent *);static BOOL (*_logos_orig$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$)(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST, SEL, UITabBarController *, UIViewController *);static void (*_logos_orig$BXSettingsAppearance$BluedTabBar$tabItemDidSingleTapped$)(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$BXSettingsAppearance$BluedTabBar$didMoveToWindow)(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXSettingsAppearance$UIApplication; static void (*_logos_orig$BXSettingsAppearance$UIApplication$sendEvent$)(_LOGOS_SELF_TYPE_NORMAL UIApplication* _LOGOS_SELF_CONST, SEL, UIEvent *);

static void _logos_method$BXSettingsAppearance$BDMineTransNavView$layoutSubviews(_LOGOS_SELF_TYPE_NORMAL BDMineTransNavView* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    _logos_orig$BXSettingsAppearance$BDMineTransNavView$layoutSubviews(self, _cmd);
    BearApplyMineEntry((UIView *)self);
}



static CGFloat _logos_method$BXSettingsAppearance$BDSettingViewController$tableView$heightForRowAtIndexPath$(_LOGOS_SELF_TYPE_NORMAL BDSettingViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UITableView * tableView, NSIndexPath * indexPath) {
    NSIndexPath *hidden = objc_getAssociatedObject(tableView,&kBearHiddenSettingsRowKey);
    if (hidden && [hidden isEqual:indexPath]) return 0.01;
    return _logos_orig$BXSettingsAppearance$BDSettingViewController$tableView$heightForRowAtIndexPath$(self, _cmd, tableView,indexPath);
}






static void _logos_method$BXSettingsAppearance$UIViewController$viewWillAppear$(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, BOOL animated) {
    BearRequestPageWillAppear((UIViewController *)self);
    _logos_orig$BXSettingsAppearance$UIViewController$viewWillAppear$(self, _cmd, animated);
}

static void _logos_method$BXSettingsAppearance$UIViewController$viewDidAppear$(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, BOOL animated) {
    _logos_orig$BXSettingsAppearance$UIViewController$viewDidAppear$(self, _cmd, animated);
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


static void _logos_method$BXSettingsAppearance$UIViewController$viewWillDisappear$(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, BOOL animated) {
    BearPhotoLog(@"Page", [NSString stringWithFormat:@"disappearing=<%@:%p> title=%@",
                          NSStringFromClass(self.class), self, self.title]);
    BOOL leavingSettings = TechIsSettings((UIViewController *)self);
    if (leavingSettings) {
        BXSetSettingsVisible(NO);
        TechRestoreNavigation((UIViewController *)self);
    }
    _logos_orig$BXSettingsAppearance$UIViewController$viewWillDisappear$(self, _cmd, animated);
    
    
    if (leavingSettings) BXKeepNavigationBarForDiagnostics((UIViewController *)self, animated);
}

static void _logos_method$BXSettingsAppearance$UIViewController$presentViewController$animated$completion$(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UIViewController * controller, BOOL animated, void (^completion)(void)) {
#if BEAR_BLOCK_STARTUP_SPLASH
    if (BearIsStartupSplash(controller)) {
        NSLog(@"[bluedXHook][StartupAd] blocked present host=%@ target=%@",
              NSStringFromClass(self.class), NSStringFromClass(controller.class));
        if (completion) completion();
        return;
    }
#endif
#if BEAR_PROMO_TRACE_ENABLED
    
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
    _logos_orig$BXSettingsAppearance$UIViewController$presentViewController$animated$completion$(self, _cmd, controller, animated, completion);
}
static void _logos_method$BXSettingsAppearance$UIViewController$viewDidLayoutSubviews(_LOGOS_SELF_TYPE_NORMAL UIViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    _logos_orig$BXSettingsAppearance$UIViewController$viewDidLayoutSubviews(self, _cmd);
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




static UIView * _logos_method$BXSettingsAppearance$BluedTabBar$hitTest$withEvent$(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, CGPoint point, UIEvent * event) {
    UIView *hit=_logos_orig$BXSettingsAppearance$BluedTabBar$hitTest$withEvent$(self, _cmd, point, event);
    return BearMappedTabHit((UIView *)self,point,event,hit);
}

static BOOL _logos_method$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UITabBarController * controller, UIViewController * proposed) {
    UIView *target=BearMappedSelection((UIView *)self);
    if (!target) return _logos_orig$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$(self, _cmd, controller, proposed);
    id<BearMappedTabBar> bar=(id)self;
    NSArray *items=bar.items;
    NSArray *pages=controller.viewControllers;
    NSUInteger index=[items indexOfObjectIdenticalTo:target];
    NSUInteger requested=[pages indexOfObjectIdenticalTo:proposed];
    if (items.count!=pages.count || index==NSNotFound || requested==NSNotFound ||
        requested==index || ![bar respondsToSelector:@selector(tabItemDidSingleTapped:)]) return _logos_orig$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$(self, _cmd, controller, proposed);
    NSLog(@"[bluedXHook][TabBar] 系统点击映射 %lu -> %lu %@",(unsigned long)requested,
          (unsigned long)index,BearTabItemTitle(target));
    
    
    UIViewController *page=pages[index];
    if (_logos_orig$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$(self, _cmd, controller,page)) [bar tabItemDidSingleTapped:target];
    return NO;
}

static void _logos_method$BXSettingsAppearance$BluedTabBar$tabItemDidSingleTapped$(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id item) {
    UIView *target=BearMappedSelection((UIView *)self);
    if (target && target!=item && [item isKindOfClass:UIView.class] && [(UIView *)item isHidden]) {
        NSLog(@"[bluedXHook][TabBar] 按钮映射 %@ -> %@",BearTabItemTitle(item),BearTabItemTitle(target));
        item=target;
    }
    _logos_orig$BXSettingsAppearance$BluedTabBar$tabItemDidSingleTapped$(self, _cmd, item);
}

static void _logos_method$BXSettingsAppearance$BluedTabBar$didMoveToWindow(_LOGOS_SELF_TYPE_NORMAL BluedTabBar* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    _logos_orig$BXSettingsAppearance$BluedTabBar$didMoveToWindow(self, _cmd);
    BearRememberTabBar((UIView *)self);
}


static void _logos_method$BXSettingsAppearance$UIApplication$sendEvent$(_LOGOS_SELF_TYPE_NORMAL UIApplication* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UIEvent * event) {
    BearTrackTabBarTouches(event);
#if BEAR_TRACE_TOUCH_DESTINATION
    BearTraceTouchDestination(event);
#endif
    _logos_orig$BXSettingsAppearance$UIApplication$sendEvent$(self, _cmd, event);
}





static Class _logos_superclass$BXLocationPanelFix$jdko; static void (*_logos_orig$BXLocationPanelFix$jdko$showPinAtCoordinate$animated$)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL, CLLocationCoordinate2D, BOOL);static void (*_logos_orig$BXLocationPanelFix$jdko$tableView$didSelectRowAtIndexPath$)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL, UITableView *, NSIndexPath *);static void (*_logos_orig$BXLocationPanelFix$jdko$refreshLocationLabel)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL);static UITableViewCell * (*_logos_orig$BXLocationPanelFix$jdko$tableView$cellForRowAtIndexPath$)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL, UITableView *, NSIndexPath *);static void (*_logos_orig$BXLocationPanelFix$jdko$setAddressSuggestions$)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL, NSArray *);static void (*_logos_orig$BXLocationPanelFix$jdko$geocodeAddress$)(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST, SEL, NSString *);

static void _logos_method$BXLocationPanelFix$jdko$showPinAtCoordinate$animated$(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, CLLocationCoordinate2D coordinate, BOOL animated) {
    _logos_orig$BXLocationPanelFix$jdko$showPinAtCoordinate$animated$(self, _cmd, coordinate, animated);
    BearRefitLocationPanelMap(self,coordinate);
}


static void _logos_method$BXLocationPanelFix$jdko$tableView$didSelectRowAtIndexPath$(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UITableView * tableView, NSIndexPath * indexPath) {
    BearLocationPanelReadsRealCoordinates=YES;
    _logos_orig$BXLocationPanelFix$jdko$tableView$didSelectRowAtIndexPath$(self, _cmd, tableView, indexPath);
    BearLocationPanelReadsRealCoordinates=NO;
}


static void _logos_method$BXLocationPanelFix$jdko$refreshLocationLabel(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    BOOL previous=BearLocationPanelReadsRealCoordinates;
    BearLocationPanelReadsRealCoordinates=NO;
    _logos_orig$BXLocationPanelFix$jdko$refreshLocationLabel(self, _cmd);
    BearLocationPanelReadsRealCoordinates=previous;
}



static UITableViewCell * _logos_method$BXLocationPanelFix$jdko$tableView$cellForRowAtIndexPath$(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UITableView * tableView, NSIndexPath * indexPath) {
    BOOL previous=BearLocationPanelReadsRealCoordinates;
    BearLocationPanelReadsRealCoordinates=YES;
    UITableViewCell *cell=_logos_orig$BXLocationPanelFix$jdko$tableView$cellForRowAtIndexPath$(self, _cmd, tableView, indexPath);
    BearLocationPanelReadsRealCoordinates=previous;
    return cell;
}


static void _logos_method$BXLocationPanelFix$jdko$setAddressSuggestions$(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSArray * addressSuggestions) {
    BearLocationPanelReadsRealCoordinates=YES;
    _logos_orig$BXLocationPanelFix$jdko$setAddressSuggestions$(self, _cmd, addressSuggestions);
    dispatch_async(dispatch_get_main_queue(),^{ BearLocationPanelReadsRealCoordinates=NO; });
}
static void _logos_method$BXLocationPanelFix$jdko$geocodeAddress$(_LOGOS_SELF_TYPE_NORMAL jdko* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSString * address) {
    if (!BearSearchLocationPanel(self,address)) _logos_orig$BXLocationPanelFix$jdko$geocodeAddress$(self, _cmd, address);
}








static Class _logos_superclass$BXMessageNotify$tjq; static void (*_logos_orig$BXMessageNotify$tjq$viewDidLoad)(_LOGOS_SELF_TYPE_NORMAL tjq* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXMessageNotify$GJIMEngine; static void (*_logos_orig$BXMessageNotify$GJIMEngine$p_didEnterBackground$)(_LOGOS_SELF_TYPE_NORMAL GJIMEngine* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$BXMessageNotify$GJIMEngine$p_willEnterForeground$)(_LOGOS_SELF_TYPE_NORMAL GJIMEngine* _LOGOS_SELF_CONST, SEL, id);static Class _logos_superclass$BXMessageNotify$BDgRPCConnector; static BOOL (*_logos_orig$BXMessageNotify$BDgRPCConnector$needDisconnectWhenEnterBackground)(_LOGOS_SELF_TYPE_NORMAL BDgRPCConnector* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXMessageNotify$GJIMSessionService; static void (*_logos_orig$BXMessageNotify$GJIMSessionService$addMessage$)(_LOGOS_SELF_TYPE_NORMAL GJIMSessionService* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$BXMessageNotify$GJIMSessionService$addMessages$)(_LOGOS_SELF_TYPE_NORMAL GJIMSessionService* _LOGOS_SELF_CONST, SEL, id);static Class _logos_superclass$BXMessageNotify$SceneDelegate; static void (*_logos_orig$BXMessageNotify$SceneDelegate$userNotificationCenter$didReceiveNotificationResponse$withCompletionHandler$)(_LOGOS_SELF_TYPE_NORMAL SceneDelegate* _LOGOS_SELF_CONST, SEL, UNUserNotificationCenter *, UNNotificationResponse *, void (^)(void));



static void _logos_method$BXMessageNotify$tjq$viewDidLoad(_LOGOS_SELF_TYPE_NORMAL tjq* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    _logos_orig$BXMessageNotify$tjq$viewDidLoad(self, _cmd);
    BearNotifyAddSettingsSwitch((UIViewController *)self);
}



static void _logos_method$BXMessageNotify$GJIMEngine$p_didEnterBackground$(_LOGOS_SELF_TYPE_NORMAL GJIMEngine* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id notification) {
    if (BearKeepAliveEnabled()) return;
    _logos_orig$BXMessageNotify$GJIMEngine$p_didEnterBackground$(self, _cmd, notification);
}
static void _logos_method$BXMessageNotify$GJIMEngine$p_willEnterForeground$(_LOGOS_SELF_TYPE_NORMAL GJIMEngine* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id notification) {
    
    if (BearKeepAliveEnabled()) {
        id socket=nil;
        @try { socket=[self valueForKey:@"asyncSocket"]; } @catch (__unused NSException *exception) { }
        if ([socket respondsToSelector:@selector(isConnected)] && [[socket valueForKey:@"isConnected"] boolValue]) return;
    }
    _logos_orig$BXMessageNotify$GJIMEngine$p_willEnterForeground$(self, _cmd, notification);
}


static BOOL _logos_method$BXMessageNotify$BDgRPCConnector$needDisconnectWhenEnterBackground(_LOGOS_SELF_TYPE_NORMAL BDgRPCConnector* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    return BearKeepAliveEnabled() ? NO : _logos_orig$BXMessageNotify$BDgRPCConnector$needDisconnectWhenEnterBackground(self, _cmd);
}


static void _logos_method$BXMessageNotify$GJIMSessionService$addMessage$(_LOGOS_SELF_TYPE_NORMAL GJIMSessionService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id message) {
    _logos_orig$BXMessageNotify$GJIMSessionService$addMessage$(self, _cmd, message);
    BearNotifyMessages(message);
}
static void _logos_method$BXMessageNotify$GJIMSessionService$addMessages$(_LOGOS_SELF_TYPE_NORMAL GJIMSessionService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id messages) {
    _logos_orig$BXMessageNotify$GJIMSessionService$addMessages$(self, _cmd, messages);
    BearNotifyMessages(messages);
}


static void _logos_method$BXMessageNotify$SceneDelegate$userNotificationCenter$didReceiveNotificationResponse$withCompletionHandler$(_LOGOS_SELF_TYPE_NORMAL SceneDelegate* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UNUserNotificationCenter * center, UNNotificationResponse * response, void (^completionHandler)(void)) {
    
    if (BearNotifyIsOurs(response.notification)) {
        completionHandler();
        return;
    }
    _logos_orig$BXMessageNotify$SceneDelegate$userNotificationCenter$didReceiveNotificationResponse$withCompletionHandler$(self, _cmd, center, response, completionHandler);
}






static Class _logos_superclass$BXChatPhotoLocalFallback$BDChatImageCell; static void (*_logos_orig$BXChatPhotoLocalFallback$BDChatImageCell$setupData)(_LOGOS_SELF_TYPE_NORMAL BDChatImageCell* _LOGOS_SELF_CONST, SEL);

static void _logos_method$BXChatPhotoLocalFallback$BDChatImageCell$setupData(_LOGOS_SELF_TYPE_NORMAL BDChatImageCell* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    BearChatPhotoSeedRetainedImage(BearPhotoReadField(self, @"message"));
    _logos_orig$BXChatPhotoLocalFallback$BDChatImageCell$setupData(self, _cmd);
}







#if BEAR_BLOCK_STARTUP_SPLASH
static Class _logos_superclass$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController; static void (*_logos_orig$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController$presentBluedSplashImageViewController)(_LOGOS_SELF_TYPE_NORMAL BDADX_Blued_Splash_Image_ViewController* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXSplashPresentation$UIWindow; static void (*_logos_orig$BXSplashPresentation$UIWindow$makeKeyAndVisible)(_LOGOS_SELF_TYPE_NORMAL UIWindow* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXSplashPresentation$UINavigationController; static void (*_logos_orig$BXSplashPresentation$UINavigationController$pushViewController$animated$)(_LOGOS_SELF_TYPE_NORMAL UINavigationController* _LOGOS_SELF_CONST, SEL, UIViewController *, BOOL);static Class _logos_supermetaclass$BXSplashPresentation$UIAlertController; static UIAlertController* (*_logos_meta_orig$BXSplashPresentation$UIAlertController$alertControllerWithTitle$message$preferredStyle$)(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST, SEL, NSString *, NSString *, UIAlertControllerStyle);

static void _logos_method$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController$presentBluedSplashImageViewController(_LOGOS_SELF_TYPE_NORMAL BDADX_Blued_Splash_Image_ViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    NSLog(@"[bluedXHook][StartupAd] blocked native splash presentation; running native skip/close");
    [self dealForSkipCloseSplashAd];
    
}

#endif

#if BEAR_PROMO_TRACE_ENABLED

static void _logos_method$BXSplashPresentation$UIWindow$makeKeyAndVisible(_LOGOS_SELF_TYPE_NORMAL UIWindow* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0)))) {
        NSLog(@"[bluedXHook][PromoTrace] window makeKeyAndVisible root=%@ level=%.1f",
              NSStringFromClass(self.rootViewController.class), self.windowLevel);
    }
    _logos_orig$BXSplashPresentation$UIWindow$makeKeyAndVisible(self, _cmd);
}

#endif

#if BEAR_PROMO_TRACE_ENABLED

static void _logos_method$BXSplashPresentation$UINavigationController$pushViewController$animated$(_LOGOS_SELF_TYPE_NORMAL UINavigationController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UIViewController * controller, BOOL animated) {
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
    _logos_orig$BXSplashPresentation$UINavigationController$pushViewController$animated$(self, _cmd, controller, animated);
}



static UIAlertController* _logos_meta_method$BXSplashPresentation$UIAlertController$alertControllerWithTitle$message$preferredStyle$(_LOGOS_SELF_TYPE_NORMAL Class _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSString * title, NSString * message, UIAlertControllerStyle style) {
    if (BearComesFromEnhancer(__builtin_extract_return_addr(__builtin_return_address(0)))) {
        NSLog(@"[bluedXHook][PromoTrace] plugin alert created title=%@ message=%@", title ?: @"", message ?: @"");
    }
    return _logos_meta_orig$BXSplashPresentation$UIAlertController$alertControllerWithTitle$message$preferredStyle$(self, _cmd, title, message, style);
}


#endif






#define BEAR_TRACE_SPLASH_CONTAINER 0

#if BEAR_TRACE_SPLASH_CONTAINER
@class BDSplashContainerView;

@interface BDADXBaseSplashAdManager : NSObject
- (id)getAssembledSplashContainerView;
- (id)assembleSplashContainerView:(id)view needRemoveHandler:(id)handler;
- (void)removeSplashContainerView;
@end

static double BearSplashTraceOrigin;  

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

static Class _logos_superclass$BXSplashContainerTrace$BDSplashContainerView; static void (*_logos_orig$BXSplashContainerTrace$BDSplashContainerView$didMoveToWindow)(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST, SEL);static void (*_logos_orig$BXSplashContainerTrace$BDSplashContainerView$didAddSubview$)(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST, SEL, UIView *);static UIView * (*_logos_orig$BXSplashContainerTrace$BDSplashContainerView$hitTest$withEvent$)(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST, SEL, CGPoint, UIEvent *);static Class _logos_superclass$BXSplashContainerTrace$BDADXBaseSplashAdManager; static id (*_logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$assembleSplashContainerView$needRemoveHandler$)(_LOGOS_SELF_TYPE_NORMAL BDADXBaseSplashAdManager* _LOGOS_SELF_CONST, SEL, id, id);static void (*_logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$removeSplashContainerView)(_LOGOS_SELF_TYPE_NORMAL BDADXBaseSplashAdManager* _LOGOS_SELF_CONST, SEL);


static void _logos_method$BXSplashContainerTrace$BDSplashContainerView$didMoveToWindow(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    _logos_orig$BXSplashContainerTrace$BDSplashContainerView$didMoveToWindow(self, _cmd);
    NSLog(@"[bluedXHook][SplashTrace] %@ %@", ((UIView *)self).window ? @"attached" : @"detached",
          BearSplashTraceState((UIView *)self));
}

static void _logos_method$BXSplashContainerTrace$BDSplashContainerView$didAddSubview$(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UIView * subview) {
    _logos_orig$BXSplashContainerTrace$BDSplashContainerView$didAddSubview$(self, _cmd, subview);
    NSLog(@"[bluedXHook][SplashTrace] addSubview=<%@> %@", NSStringFromClass(subview.class),
          BearSplashTraceState((UIView *)self));
}

static UIView * _logos_method$BXSplashContainerTrace$BDSplashContainerView$hitTest$withEvent$(_LOGOS_SELF_TYPE_NORMAL BDSplashContainerView* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, CGPoint point, UIEvent * event) {
    UIView *hit = _logos_orig$BXSplashContainerTrace$BDSplashContainerView$hitTest$withEvent$(self, _cmd, point, event);
    
    static double lastHit;
    double now = BXClock();
    if (((UIView *)self).window && now - lastHit >= 1.0) {
        lastHit = now;
        NSLog(@"[bluedXHook][SplashTrace] hitTest hit=%@ %@", hit ? NSStringFromClass(hit.class) : @"(nil)",
              BearSplashTraceState((UIView *)self));
    }
    return hit;
}




static id _logos_method$BXSplashContainerTrace$BDADXBaseSplashAdManager$assembleSplashContainerView$needRemoveHandler$(_LOGOS_SELF_TYPE_NORMAL BDADXBaseSplashAdManager* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id view, id handler) {
    UIView *container = [self getAssembledSplashContainerView];
    NSLog(@"[bluedXHook][SplashTrace] assemble t=%.0fms host=<%@> containerInWindow=%d",
          BXElapsed(BearSplashTraceOrigin), NSStringFromClass([view class]), container.window != nil);
    return _logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$assembleSplashContainerView$needRemoveHandler$(self, _cmd, view, handler);
}

static void _logos_method$BXSplashContainerTrace$BDADXBaseSplashAdManager$removeSplashContainerView(_LOGOS_SELF_TYPE_NORMAL BDADXBaseSplashAdManager* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    UIView *container = [self getAssembledSplashContainerView];
    NSLog(@"[bluedXHook][SplashTrace] remove %@",
          container ? BearSplashTraceState(container) : @"container=(nil)");
    _logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$removeSplashContainerView(self, _cmd);
}



#endif



static void _logos_method$_ungrouped$AFURLSessionManager$URLSession$dataTask$didReceiveData$(_LOGOS_SELF_TYPE_NORMAL AFURLSessionManager* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLSession * session, NSURLSessionDataTask * task, NSData * data) {
    BearPhotoReceiveData(task, data);
    _logos_orig$_ungrouped$AFURLSessionManager$URLSession$dataTask$didReceiveData$(self, _cmd, session, task, data);
}
static void _logos_method$_ungrouped$AFURLSessionManager$URLSession$task$didCompleteWithError$(_LOGOS_SELF_TYPE_NORMAL AFURLSessionManager* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLSession * session, NSURLSessionTask * task, NSError * error) {
    BearPhotoTaskCompleted(task, error);
    _logos_orig$_ungrouped$AFURLSessionManager$URLSession$task$didCompleteWithError$(self, _cmd, session, task, error);
}




static void _logos_method$_ungrouped$SDWebImageDownloaderOperation$URLSession$task$didCompleteWithError$(_LOGOS_SELF_TYPE_NORMAL SDWebImageDownloaderOperation* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLSession * session, NSURLSessionTask * task, NSError * error) {
    BearPhotoWatchURL(task.currentRequest.URL ?: task.originalRequest.URL);
    BearPhotoNetwork(@"SDWebImageDownloaderOperation", task.currentRequest ?: task.originalRequest,
                     task.response, nil, error);
    BearPhotoLog(@"Task", [NSString stringWithFormat:@"url=%@ receivedBytes=%lld expectedBytes=%lld",
                          task.currentRequest.URL.absoluteString, task.countOfBytesReceived,
                          task.countOfBytesExpectedToReceive]);
    _logos_orig$_ungrouped$SDWebImageDownloaderOperation$URLSession$task$didCompleteWithError$(self, _cmd, session, task, error);
}



static GJIMMessageModel* _logos_method$_ungrouped$GJIMMessageModel$initWithPushPackage$(_LOGOS_SELF_TYPE_INIT GJIMMessageModel* __unused self, SEL __unused _cmd, id package) _LOGOS_RETURN_RETAINED {
    @try {
        BearPhotoLog(@"PushPackage", [NSString stringWithFormat:@"class=%@ object=%p value=%@",
                                     NSStringFromClass([package class]), package, package]);
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"push description %@ %@",
                                         exception.name, exception.reason]);
    }
    id result = _logos_orig$_ungrouped$GJIMMessageModel$initWithPushPackage$(self, _cmd, package);
    BearNotifyMarkFromPush(result);
    BearChatTraceMessages(result, @"push.decoded", nil);
    return result;
}
static void _logos_method$_ungrouped$GJIMMessageModel$setRecallType$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, int value) {
    BearChatTraceMessages(self, [NSString stringWithFormat:@"recallType.before new=%d", value], nil);
    _logos_orig$_ungrouped$GJIMMessageModel$setRecallType$(self, _cmd, value);
    BearChatTraceMessages(self, @"recallType.after", nil);
}
static void _logos_method$_ungrouped$GJIMMessageModel$setDeleteStatus$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, unsigned char value) {
    BearChatTraceMessages(self, [NSString stringWithFormat:@"deleteStatus.before new=%u", (unsigned)value], nil);
    _logos_orig$_ungrouped$GJIMMessageModel$setDeleteStatus$(self, _cmd, value);
    BearChatTraceMessages(self, @"deleteStatus.after", nil);
}
static void _logos_method$_ungrouped$GJIMMessageModel$setMsgExtra$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSDictionary * value) {
    BearChatTraceMessages(self, @"msgExtra.before", nil);
    _logos_orig$_ungrouped$GJIMMessageModel$setMsgExtra$(self, _cmd, value);
    BearChatTraceMessages(self, @"msgExtra.after", nil);
}



static void _logos_method$_ungrouped$GJIMMessageService$addMessage$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id message) {
    BearChatTraceMessages(message, @"service.add.before", self);
    _logos_orig$_ungrouped$GJIMMessageService$addMessage$(self, _cmd, message);
    BearChatTraceMessages(message, @"service.add.after", self);
}
static void _logos_method$_ungrouped$GJIMMessageService$addMessages$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id messages) {
    BearChatTraceMessages(messages, @"service.addBatch.before", self);
    _logos_orig$_ungrouped$GJIMMessageService$addMessages$(self, _cmd, messages);
    BearChatTraceMessages(messages, @"service.addBatch.after", self);
}
static void _logos_method$_ungrouped$GJIMMessageService$updateMessage$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id message) {
    BearChatTraceMessages(message, @"service.update.before", self);
    _logos_orig$_ungrouped$GJIMMessageService$updateMessage$(self, _cmd, message);
    BearChatTraceMessages(message, @"service.update.after", self);
}
static void _logos_method$_ungrouped$GJIMMessageService$deleteMessage$(_LOGOS_SELF_TYPE_NORMAL GJIMMessageService* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id message) {
    BearChatTraceMessages(message, @"service.delete.before", self);
    _logos_orig$_ungrouped$GJIMMessageService$deleteMessage$(self, _cmd, message);
    BearChatTraceMessages(message, @"service.delete.after", self);
}



static void _logos_method$_ungrouped$BDMessageViewController$updateMessages$updateType$(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id messages, unsigned long long type) {
    NSString *event = [NSString stringWithFormat:@"controller.update type=%llu", type];
    id service = BearPhotoReadField(self, @"messageService");
    BearChatTraceMessages(messages, [event stringByAppendingString:@" before"], service);
    _logos_orig$_ungrouped$BDMessageViewController$updateMessages$updateType$(self, _cmd, messages, type);
    BearChatTraceMessages(BearPhotoReadField(self, @"messages"), [event stringByAppendingString:@" after"], service);
}
static void _logos_method$_ungrouped$BDMessageViewController$receiveNewMessage$(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id message) {
    BearChatTraceMessages(message, @"controller.receive.before", BearPhotoReadField(self, @"messageService"));
    _logos_orig$_ungrouped$BDMessageViewController$receiveNewMessage$(self, _cmd, message);
    BearChatTraceMessages(message, @"controller.receive.after", BearPhotoReadField(self, @"messageService"));
}
static void _logos_method$_ungrouped$BDMessageViewController$showBigImageCell$clickMsg$(_LOGOS_SELF_TYPE_NORMAL BDMessageViewController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id cell, id message) {
    BearChatTraceMessages(message, @"controller.openPhoto", BearPhotoReadField(self, @"messageService"));
    _logos_orig$_ungrouped$BDMessageViewController$showBigImageCell$clickMsg$(self, _cmd, cell, message);
}



static void _logos_method$_ungrouped$SDImageCache$_storeImageDataToDisk$forKey$(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSData * data, NSString * key) {
    _logos_orig$_ungrouped$SDImageCache$_storeImageDataToDisk$forKey$(self, _cmd, data, key);
    BearPhotoCacheEvent(self, key, data, @"disk.store.returned");
}
static void _logos_method$_ungrouped$SDImageCache$_removeImageFromDiskForKey$(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSString * key) {
    BearPhotoCacheEvent(self, key, nil, @"disk.remove.requested");
    _logos_orig$_ungrouped$SDImageCache$_removeImageFromDiskForKey$(self, _cmd, key);
    BearPhotoCacheEvent(self, key, nil, @"disk.remove.returned");
}
static void _logos_method$_ungrouped$SDImageCache$storeImageToMemory$forKey$(_LOGOS_SELF_TYPE_NORMAL SDImageCache* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, UIImage * image, NSString * key) {
    _logos_orig$_ungrouped$SDImageCache$storeImageToMemory$forKey$(self, _cmd, image, key);
    BearPhotoCacheEvent(self, key, nil, @"memory.store.returned");
}



static Class _logos_superclass$BXMapUnlockFix$BDAvatarSurroundingModel; static BOOL (*_logos_orig$BXMapUnlockFix$BDAvatarSurroundingModel$is_unlock)(_LOGOS_SELF_TYPE_NORMAL BDAvatarSurroundingModel* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXMapUnlockFix$BDProfile; static int (*_logos_orig$BXMapUnlockFix$BDProfile$vip_grade)(_LOGOS_SELF_TYPE_NORMAL BDProfile* _LOGOS_SELF_CONST, SEL);static Class _logos_superclass$BXMapUnlockFix$BDNearbyMapSearchController; static void (*_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$handleMapFriendSelection$)(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST, SEL, id);static void (*_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_pushPrivateChatWithMapFriend$)(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST, SEL, id);static BOOL (*_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_shouldShowFreeUnlockBubble)(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST, SEL);static void (*_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_forwardToBuyWithPid$)(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST, SEL, NSInteger);static Class _logos_superclass$BXMapUnlockFix$BDNearbyMapCoverView; static void (*_logos_orig$BXMapUnlockFix$BDNearbyMapCoverView$p_updateLeftCountLabel)(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapCoverView* _LOGOS_SELF_CONST, SEL);

static BOOL _logos_method$BXMapUnlockFix$BDAvatarSurroundingModel$is_unlock(_LOGOS_SELF_TYPE_NORMAL BDAvatarSurroundingModel* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    BOOL previous = BearMapReadsRealUnlockState;
    BearMapReadsRealUnlockState = YES;
    BOOL unlocked = NO;
    @try {
        unlocked = _logos_orig$BXMapUnlockFix$BDAvatarSurroundingModel$is_unlock(self, _cmd);
    } @finally {
        BearMapReadsRealUnlockState = previous;
    }
    if (unlocked && !BearMapModelHasUsableUid(self)) return NO;
    return unlocked;
}



static int _logos_method$BXMapUnlockFix$BDProfile$vip_grade(_LOGOS_SELF_TYPE_NORMAL BDProfile* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    if (BearMapReadsRealVipGrade) {
        int realGrade = 0;
        if (BearReadRealProfileVipGrade(self, &realGrade)) return realGrade;
    }
    return _logos_orig$BXMapUnlockFix$BDProfile$vip_grade(self, _cmd);
}



static void _logos_method$BXMapUnlockFix$BDNearbyMapSearchController$handleMapFriendSelection$(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id model) {
    BOOL needsRealVip = model && [model respondsToSelector:@selector(is_unlock)] &&
        ![(BDAvatarSurroundingModel *)model is_unlock];
    BOOL previous = BearMapReadsRealVipGrade;
    if (needsRealVip) BearMapReadsRealVipGrade = YES;
    @try {
        _logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$handleMapFriendSelection$(self, _cmd, model);
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
}
static void _logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_pushPrivateChatWithMapFriend$(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, id mapFriend) {
    if (!BearMapModelHasUsableUid(mapFriend)) {
        NSLog(@"[bluedXHook][MapUnlock] blocked private chat push for placeholder uid model=%@", mapFriend);
        return;
    }
    _logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_pushPrivateChatWithMapFriend$(self, _cmd, mapFriend);
}
static BOOL _logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_shouldShowFreeUnlockBubble(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    BOOL previous = BearMapReadsRealVipGrade;
    BearMapReadsRealVipGrade = YES;
    BOOL shouldShow = NO;
    @try {
        shouldShow = _logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_shouldShowFreeUnlockBubble(self, _cmd);
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
    return shouldShow;
}
static void _logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_forwardToBuyWithPid$(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapSearchController* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSInteger pid) {
    BOOL previous = BearMapReadsRealUnlockState;
    BearMapReadsRealUnlockState = YES;
    @try {
        _logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_forwardToBuyWithPid$(self, _cmd, pid);
    } @finally {
        BearMapReadsRealUnlockState = previous;
    }
}



static void _logos_method$BXMapUnlockFix$BDNearbyMapCoverView$p_updateLeftCountLabel(_LOGOS_SELF_TYPE_NORMAL BDNearbyMapCoverView* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd) {
    BOOL previous = BearMapReadsRealVipGrade;
    BearMapReadsRealVipGrade = YES;
    @try {
        _logos_orig$BXMapUnlockFix$BDNearbyMapCoverView$p_updateLeftCountLabel(self, _cmd);
    } @finally {
        BearMapReadsRealVipGrade = previous;
    }
}




static NSURLSessionDataTask * _logos_method$_ungrouped$NSURLSession$dataTaskWithRequest$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request) {
    BearRemarkRequestStarted(@"NSURLSession.delegate",request,nil);
    NSURLRequest *snapshot=BearRemarkRequest(request)?[request copy]:nil;
    NSURLSessionDataTask *task=_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$(self, _cmd, request);
    BearRemarkRememberRequest(task,snapshot);
    return BearTraceCreatedTask(task);
}
static NSURLSessionDataTask * _logos_method$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, void (^completionHandler)(NSData *, NSURLResponse *, NSError *)) {
    BearRemarkRequestStarted(@"NSURLSession.completion",request,nil);
    if (!completionHandler || !BearPhotoRequest(request)) return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$(self, _cmd, request, completionHandler));
    NSURLRequest *capturedRequest = [request copy];
    void (^wrapped)(NSData *, NSURLResponse *, NSError *) = ^(NSData *data, NSURLResponse *response, NSError *error) {
        BearPhotoNetwork(@"NSURLSession.request", capturedRequest, response, data, error);
        completionHandler(data, response, error);
    };
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$(self, _cmd, request, wrapped));
}
static NSURLSessionDataTask * _logos_method$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURL * url, void (^completionHandler)(NSData *, NSURLResponse *, NSError *)) {
    NSURLRequest *request = url ? [NSURLRequest requestWithURL:url] : nil;
    if (!completionHandler || !BearPhotoRequest(request)) return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$(self, _cmd, url, completionHandler));
    void (^wrapped)(NSData *, NSURLResponse *, NSError *) = ^(NSData *data, NSURLResponse *response, NSError *error) {
        BearPhotoNetwork(@"NSURLSession.URL", request, response, data, error);
        completionHandler(data, response, error);
    };
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$(self, _cmd, url, wrapped));
}
static NSURLSessionUploadTask * _logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, NSData * bodyData, void (^completionHandler)(NSData *, NSURLResponse *, NSError *)) {
    if (!BearRemarkRequest(request)) return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$(self, _cmd, request,bodyData,completionHandler));
    BearRemarkRequestStarted(@"NSURLSession.upload",request,bodyData);
    if (!completionHandler) return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$(self, _cmd, request,bodyData,completionHandler));
    NSMutableURLRequest *captured=[request mutableCopy];
    if(bodyData) captured.HTTPBody=bodyData;
    void (^wrapped)(NSData *,NSURLResponse *,NSError *)=^(NSData *data,NSURLResponse *response,NSError *error) {
        BearPhotoNetwork(@"NSURLSession.remarkUpload",captured,response,data,error);
        completionHandler(data,response,error);
    };
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$(self, _cmd, request,bodyData,wrapped));
}
static NSURLSessionDataTask * _logos_method$_ungrouped$NSURLSession$dataTaskWithURL$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURL * url) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$(self, _cmd, url));
}
static NSURLSessionUploadTask * _logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, NSData * data) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$(self, _cmd, request, data));
}
static NSURLSessionUploadTask * _logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, NSURL * file) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$(self, _cmd, request, file));
}
static NSURLSessionUploadTask * _logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, NSURL * file, void (^completionHandler)(NSData *, NSURLResponse *, NSError *)) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$completionHandler$(self, _cmd, request, file, completionHandler));
}
static NSURLSessionUploadTask * _logos_method$_ungrouped$NSURLSession$uploadTaskWithStreamedRequest$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$uploadTaskWithStreamedRequest$(self, _cmd, request));
}
static NSURLSessionDownloadTask * _logos_method$_ungrouped$NSURLSession$downloadTaskWithRequest$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$(self, _cmd, request));
}
static NSURLSessionDownloadTask * _logos_method$_ungrouped$NSURLSession$downloadTaskWithRequest$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURLRequest * request, void (^completionHandler)(NSURL *, NSURLResponse *, NSError *)) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$completionHandler$(self, _cmd, request, completionHandler));
}
static NSURLSessionDownloadTask * _logos_method$_ungrouped$NSURLSession$downloadTaskWithURL$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURL * url) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$(self, _cmd, url));
}
static NSURLSessionDownloadTask * _logos_method$_ungrouped$NSURLSession$downloadTaskWithURL$completionHandler$(_LOGOS_SELF_TYPE_NORMAL NSURLSession* _LOGOS_SELF_CONST __unused self, SEL __unused _cmd, NSURL * url, void (^completionHandler)(NSURL *, NSURLResponse *, NSError *)) {
    return BearTraceCreatedTask(_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$completionHandler$(self, _cmd, url, completionHandler));
}


static __attribute__((constructor)) void _logosLocalCtor_90e78bdd(int __unused argc, char __unused **argv, char __unused **envp) {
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
    {Class _logos_class$BXLaunchAppearance$UIImage = objc_getClass("UIImage"); Class _logos_metaclass$BXLaunchAppearance$UIImage = object_getClass(_logos_class$BXLaunchAppearance$UIImage); _logos_supermetaclass$BXLaunchAppearance$UIImage = class_getSuperclass(_logos_metaclass$BXLaunchAppearance$UIImage); { _logos_register_hook(_logos_metaclass$BXLaunchAppearance$UIImage, @selector(imageNamed:), (IMP)&_logos_meta_method$BXLaunchAppearance$UIImage$imageNamed$, (IMP *)&_logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$);}{ _logos_register_hook(_logos_metaclass$BXLaunchAppearance$UIImage, @selector(imageNamed:inBundle:compatibleWithTraitCollection:), (IMP)&_logos_meta_method$BXLaunchAppearance$UIImage$imageNamed$inBundle$compatibleWithTraitCollection$, (IMP *)&_logos_meta_orig$BXLaunchAppearance$UIImage$imageNamed$inBundle$compatibleWithTraitCollection$);}}
    BXRecord(BXInstallLaunch, BXElapsed(stage));
    stage = BXClock();
    {Class _logos_class$BXSettingsAppearance$BDMineTransNavView = objc_getClass("BDMineTransNavView"); _logos_superclass$BXSettingsAppearance$BDMineTransNavView = class_getSuperclass(_logos_class$BXSettingsAppearance$BDMineTransNavView); { _logos_register_hook(_logos_class$BXSettingsAppearance$BDMineTransNavView, @selector(layoutSubviews), (IMP)&_logos_method$BXSettingsAppearance$BDMineTransNavView$layoutSubviews, (IMP *)&_logos_orig$BXSettingsAppearance$BDMineTransNavView$layoutSubviews);}Class _logos_class$BXSettingsAppearance$BDSettingViewController = objc_getClass("BDSettingViewController"); _logos_superclass$BXSettingsAppearance$BDSettingViewController = class_getSuperclass(_logos_class$BXSettingsAppearance$BDSettingViewController); { _logos_register_hook(_logos_class$BXSettingsAppearance$BDSettingViewController, @selector(tableView:heightForRowAtIndexPath:), (IMP)&_logos_method$BXSettingsAppearance$BDSettingViewController$tableView$heightForRowAtIndexPath$, (IMP *)&_logos_orig$BXSettingsAppearance$BDSettingViewController$tableView$heightForRowAtIndexPath$);}Class _logos_class$BXSettingsAppearance$UIViewController = objc_getClass("UIViewController"); _logos_superclass$BXSettingsAppearance$UIViewController = class_getSuperclass(_logos_class$BXSettingsAppearance$UIViewController); { _logos_register_hook(_logos_class$BXSettingsAppearance$UIViewController, @selector(viewWillAppear:), (IMP)&_logos_method$BXSettingsAppearance$UIViewController$viewWillAppear$, (IMP *)&_logos_orig$BXSettingsAppearance$UIViewController$viewWillAppear$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$UIViewController, @selector(viewDidAppear:), (IMP)&_logos_method$BXSettingsAppearance$UIViewController$viewDidAppear$, (IMP *)&_logos_orig$BXSettingsAppearance$UIViewController$viewDidAppear$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$UIViewController, @selector(viewWillDisappear:), (IMP)&_logos_method$BXSettingsAppearance$UIViewController$viewWillDisappear$, (IMP *)&_logos_orig$BXSettingsAppearance$UIViewController$viewWillDisappear$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$UIViewController, @selector(presentViewController:animated:completion:), (IMP)&_logos_method$BXSettingsAppearance$UIViewController$presentViewController$animated$completion$, (IMP *)&_logos_orig$BXSettingsAppearance$UIViewController$presentViewController$animated$completion$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$UIViewController, @selector(viewDidLayoutSubviews), (IMP)&_logos_method$BXSettingsAppearance$UIViewController$viewDidLayoutSubviews, (IMP *)&_logos_orig$BXSettingsAppearance$UIViewController$viewDidLayoutSubviews);}Class _logos_class$BXSettingsAppearance$BluedTabBar = objc_getClass("BluedTabBar"); _logos_superclass$BXSettingsAppearance$BluedTabBar = class_getSuperclass(_logos_class$BXSettingsAppearance$BluedTabBar); { _logos_register_hook(_logos_class$BXSettingsAppearance$BluedTabBar, @selector(hitTest:withEvent:), (IMP)&_logos_method$BXSettingsAppearance$BluedTabBar$hitTest$withEvent$, (IMP *)&_logos_orig$BXSettingsAppearance$BluedTabBar$hitTest$withEvent$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$BluedTabBar, @selector(tabBarController:shouldSelectViewController:), (IMP)&_logos_method$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$, (IMP *)&_logos_orig$BXSettingsAppearance$BluedTabBar$tabBarController$shouldSelectViewController$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$BluedTabBar, @selector(tabItemDidSingleTapped:), (IMP)&_logos_method$BXSettingsAppearance$BluedTabBar$tabItemDidSingleTapped$, (IMP *)&_logos_orig$BXSettingsAppearance$BluedTabBar$tabItemDidSingleTapped$);}{ _logos_register_hook(_logos_class$BXSettingsAppearance$BluedTabBar, @selector(didMoveToWindow), (IMP)&_logos_method$BXSettingsAppearance$BluedTabBar$didMoveToWindow, (IMP *)&_logos_orig$BXSettingsAppearance$BluedTabBar$didMoveToWindow);}Class _logos_class$BXSettingsAppearance$UIApplication = objc_getClass("UIApplication"); _logos_superclass$BXSettingsAppearance$UIApplication = class_getSuperclass(_logos_class$BXSettingsAppearance$UIApplication); { _logos_register_hook(_logos_class$BXSettingsAppearance$UIApplication, @selector(sendEvent:), (IMP)&_logos_method$BXSettingsAppearance$UIApplication$sendEvent$, (IMP *)&_logos_orig$BXSettingsAppearance$UIApplication$sendEvent$);}}
    BXRecord(BXInstallSettings, BXElapsed(stage));
    stage = BXClock();
    {Class _logos_class$BXLocationPanelFix$jdko = objc_getClass("jdko"); _logos_superclass$BXLocationPanelFix$jdko = class_getSuperclass(_logos_class$BXLocationPanelFix$jdko); { _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(showPinAtCoordinate:animated:), (IMP)&_logos_method$BXLocationPanelFix$jdko$showPinAtCoordinate$animated$, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$showPinAtCoordinate$animated$);}{ _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(tableView:didSelectRowAtIndexPath:), (IMP)&_logos_method$BXLocationPanelFix$jdko$tableView$didSelectRowAtIndexPath$, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$tableView$didSelectRowAtIndexPath$);}{ _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(refreshLocationLabel), (IMP)&_logos_method$BXLocationPanelFix$jdko$refreshLocationLabel, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$refreshLocationLabel);}{ _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(tableView:cellForRowAtIndexPath:), (IMP)&_logos_method$BXLocationPanelFix$jdko$tableView$cellForRowAtIndexPath$, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$tableView$cellForRowAtIndexPath$);}{ _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(setAddressSuggestions:), (IMP)&_logos_method$BXLocationPanelFix$jdko$setAddressSuggestions$, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$setAddressSuggestions$);}{ _logos_register_hook(_logos_class$BXLocationPanelFix$jdko, @selector(geocodeAddress:), (IMP)&_logos_method$BXLocationPanelFix$jdko$geocodeAddress$, (IMP *)&_logos_orig$BXLocationPanelFix$jdko$geocodeAddress$);}}
    BearLogLocationPanelFixStatus();
    {Class _logos_class$BXMessageNotify$tjq = objc_getClass("tjq"); _logos_superclass$BXMessageNotify$tjq = class_getSuperclass(_logos_class$BXMessageNotify$tjq); { _logos_register_hook(_logos_class$BXMessageNotify$tjq, @selector(viewDidLoad), (IMP)&_logos_method$BXMessageNotify$tjq$viewDidLoad, (IMP *)&_logos_orig$BXMessageNotify$tjq$viewDidLoad);}Class _logos_class$BXMessageNotify$GJIMEngine = objc_getClass("GJIMEngine"); _logos_superclass$BXMessageNotify$GJIMEngine = class_getSuperclass(_logos_class$BXMessageNotify$GJIMEngine); { _logos_register_hook(_logos_class$BXMessageNotify$GJIMEngine, @selector(p_didEnterBackground:), (IMP)&_logos_method$BXMessageNotify$GJIMEngine$p_didEnterBackground$, (IMP *)&_logos_orig$BXMessageNotify$GJIMEngine$p_didEnterBackground$);}{ _logos_register_hook(_logos_class$BXMessageNotify$GJIMEngine, @selector(p_willEnterForeground:), (IMP)&_logos_method$BXMessageNotify$GJIMEngine$p_willEnterForeground$, (IMP *)&_logos_orig$BXMessageNotify$GJIMEngine$p_willEnterForeground$);}Class _logos_class$BXMessageNotify$BDgRPCConnector = objc_getClass("BDgRPCConnector"); _logos_superclass$BXMessageNotify$BDgRPCConnector = class_getSuperclass(_logos_class$BXMessageNotify$BDgRPCConnector); { _logos_register_hook(_logos_class$BXMessageNotify$BDgRPCConnector, @selector(needDisconnectWhenEnterBackground), (IMP)&_logos_method$BXMessageNotify$BDgRPCConnector$needDisconnectWhenEnterBackground, (IMP *)&_logos_orig$BXMessageNotify$BDgRPCConnector$needDisconnectWhenEnterBackground);}Class _logos_class$BXMessageNotify$GJIMSessionService = objc_getClass("GJIMSessionService"); _logos_superclass$BXMessageNotify$GJIMSessionService = class_getSuperclass(_logos_class$BXMessageNotify$GJIMSessionService); { _logos_register_hook(_logos_class$BXMessageNotify$GJIMSessionService, @selector(addMessage:), (IMP)&_logos_method$BXMessageNotify$GJIMSessionService$addMessage$, (IMP *)&_logos_orig$BXMessageNotify$GJIMSessionService$addMessage$);}{ _logos_register_hook(_logos_class$BXMessageNotify$GJIMSessionService, @selector(addMessages:), (IMP)&_logos_method$BXMessageNotify$GJIMSessionService$addMessages$, (IMP *)&_logos_orig$BXMessageNotify$GJIMSessionService$addMessages$);}Class _logos_class$BXMessageNotify$SceneDelegate = objc_getClass("SceneDelegate"); _logos_superclass$BXMessageNotify$SceneDelegate = class_getSuperclass(_logos_class$BXMessageNotify$SceneDelegate); { _logos_register_hook(_logos_class$BXMessageNotify$SceneDelegate, @selector(userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:), (IMP)&_logos_method$BXMessageNotify$SceneDelegate$userNotificationCenter$didReceiveNotificationResponse$withCompletionHandler$, (IMP *)&_logos_orig$BXMessageNotify$SceneDelegate$userNotificationCenter$didReceiveNotificationResponse$withCompletionHandler$);}}
    {Class _logos_class$BXMapUnlockFix$BDAvatarSurroundingModel = objc_getClass("BDAvatarSurroundingModel"); _logos_superclass$BXMapUnlockFix$BDAvatarSurroundingModel = class_getSuperclass(_logos_class$BXMapUnlockFix$BDAvatarSurroundingModel); { _logos_register_hook(_logos_class$BXMapUnlockFix$BDAvatarSurroundingModel, @selector(is_unlock), (IMP)&_logos_method$BXMapUnlockFix$BDAvatarSurroundingModel$is_unlock, (IMP *)&_logos_orig$BXMapUnlockFix$BDAvatarSurroundingModel$is_unlock);}Class _logos_class$BXMapUnlockFix$BDProfile = objc_getClass("BDProfile"); _logos_superclass$BXMapUnlockFix$BDProfile = class_getSuperclass(_logos_class$BXMapUnlockFix$BDProfile); { _logos_register_hook(_logos_class$BXMapUnlockFix$BDProfile, @selector(vip_grade), (IMP)&_logos_method$BXMapUnlockFix$BDProfile$vip_grade, (IMP *)&_logos_orig$BXMapUnlockFix$BDProfile$vip_grade);}Class _logos_class$BXMapUnlockFix$BDNearbyMapSearchController = objc_getClass("BDNearbyMapSearchController"); _logos_superclass$BXMapUnlockFix$BDNearbyMapSearchController = class_getSuperclass(_logos_class$BXMapUnlockFix$BDNearbyMapSearchController); { _logos_register_hook(_logos_class$BXMapUnlockFix$BDNearbyMapSearchController, @selector(handleMapFriendSelection:), (IMP)&_logos_method$BXMapUnlockFix$BDNearbyMapSearchController$handleMapFriendSelection$, (IMP *)&_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$handleMapFriendSelection$);}{ _logos_register_hook(_logos_class$BXMapUnlockFix$BDNearbyMapSearchController, @selector(p_pushPrivateChatWithMapFriend:), (IMP)&_logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_pushPrivateChatWithMapFriend$, (IMP *)&_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_pushPrivateChatWithMapFriend$);}{ _logos_register_hook(_logos_class$BXMapUnlockFix$BDNearbyMapSearchController, @selector(p_shouldShowFreeUnlockBubble), (IMP)&_logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_shouldShowFreeUnlockBubble, (IMP *)&_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_shouldShowFreeUnlockBubble);}{ _logos_register_hook(_logos_class$BXMapUnlockFix$BDNearbyMapSearchController, @selector(p_forwardToBuyWithPid:), (IMP)&_logos_method$BXMapUnlockFix$BDNearbyMapSearchController$p_forwardToBuyWithPid$, (IMP *)&_logos_orig$BXMapUnlockFix$BDNearbyMapSearchController$p_forwardToBuyWithPid$);}Class _logos_class$BXMapUnlockFix$BDNearbyMapCoverView = objc_getClass("BDNearbyMapCoverView"); _logos_superclass$BXMapUnlockFix$BDNearbyMapCoverView = class_getSuperclass(_logos_class$BXMapUnlockFix$BDNearbyMapCoverView); { _logos_register_hook(_logos_class$BXMapUnlockFix$BDNearbyMapCoverView, @selector(p_updateLeftCountLabel), (IMP)&_logos_method$BXMapUnlockFix$BDNearbyMapCoverView$p_updateLeftCountLabel, (IMP *)&_logos_orig$BXMapUnlockFix$BDNearbyMapCoverView$p_updateLeftCountLabel);}}
    BearLogMapUnlockFixStatus();
    if (!class_getInstanceMethod(NSClassFromString(@"BDChatImageCell"), @selector(setupData)))
        NSLog(@"[bluedXHook][LocalFallback] not installed: BDChatImageCell setupData missing");
    else {Class _logos_class$BXChatPhotoLocalFallback$BDChatImageCell = objc_getClass("BDChatImageCell"); _logos_superclass$BXChatPhotoLocalFallback$BDChatImageCell = class_getSuperclass(_logos_class$BXChatPhotoLocalFallback$BDChatImageCell); { _logos_register_hook(_logos_class$BXChatPhotoLocalFallback$BDChatImageCell, @selector(setupData), (IMP)&_logos_method$BXChatPhotoLocalFallback$BDChatImageCell$setupData, (IMP *)&_logos_orig$BXChatPhotoLocalFallback$BDChatImageCell$setupData);}}
    BearKeepAliveInstall();
    BearNotifyRequestPermissionIfNeeded();
    stage = BXClock();
    {Class _logos_class$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController = objc_getClass("BDADX_Blued_Splash_Image_ViewController"); _logos_superclass$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController = class_getSuperclass(_logos_class$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController); { _logos_register_hook(_logos_class$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController, @selector(presentBluedSplashImageViewController), (IMP)&_logos_method$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController$presentBluedSplashImageViewController, (IMP *)&_logos_orig$BXSplashPresentation$BDADX_Blued_Splash_Image_ViewController$presentBluedSplashImageViewController);}Class _logos_class$BXSplashPresentation$UIWindow = objc_getClass("UIWindow"); _logos_superclass$BXSplashPresentation$UIWindow = class_getSuperclass(_logos_class$BXSplashPresentation$UIWindow); { _logos_register_hook(_logos_class$BXSplashPresentation$UIWindow, @selector(makeKeyAndVisible), (IMP)&_logos_method$BXSplashPresentation$UIWindow$makeKeyAndVisible, (IMP *)&_logos_orig$BXSplashPresentation$UIWindow$makeKeyAndVisible);}Class _logos_class$BXSplashPresentation$UINavigationController = objc_getClass("UINavigationController"); _logos_superclass$BXSplashPresentation$UINavigationController = class_getSuperclass(_logos_class$BXSplashPresentation$UINavigationController); { _logos_register_hook(_logos_class$BXSplashPresentation$UINavigationController, @selector(pushViewController:animated:), (IMP)&_logos_method$BXSplashPresentation$UINavigationController$pushViewController$animated$, (IMP *)&_logos_orig$BXSplashPresentation$UINavigationController$pushViewController$animated$);}Class _logos_class$BXSplashPresentation$UIAlertController = objc_getClass("UIAlertController"); Class _logos_metaclass$BXSplashPresentation$UIAlertController = object_getClass(_logos_class$BXSplashPresentation$UIAlertController); _logos_supermetaclass$BXSplashPresentation$UIAlertController = class_getSuperclass(_logos_metaclass$BXSplashPresentation$UIAlertController); { _logos_register_hook(_logos_metaclass$BXSplashPresentation$UIAlertController, @selector(alertControllerWithTitle:message:preferredStyle:), (IMP)&_logos_meta_method$BXSplashPresentation$UIAlertController$alertControllerWithTitle$message$preferredStyle$, (IMP *)&_logos_meta_orig$BXSplashPresentation$UIAlertController$alertControllerWithTitle$message$preferredStyle$);}}
#if BEAR_TRACE_SPLASH_CONTAINER
    {Class _logos_class$BXSplashContainerTrace$BDSplashContainerView = objc_getClass("BDSplashContainerView"); _logos_superclass$BXSplashContainerTrace$BDSplashContainerView = class_getSuperclass(_logos_class$BXSplashContainerTrace$BDSplashContainerView); { _logos_register_hook(_logos_class$BXSplashContainerTrace$BDSplashContainerView, @selector(didMoveToWindow), (IMP)&_logos_method$BXSplashContainerTrace$BDSplashContainerView$didMoveToWindow, (IMP *)&_logos_orig$BXSplashContainerTrace$BDSplashContainerView$didMoveToWindow);}{ _logos_register_hook(_logos_class$BXSplashContainerTrace$BDSplashContainerView, @selector(didAddSubview:), (IMP)&_logos_method$BXSplashContainerTrace$BDSplashContainerView$didAddSubview$, (IMP *)&_logos_orig$BXSplashContainerTrace$BDSplashContainerView$didAddSubview$);}{ _logos_register_hook(_logos_class$BXSplashContainerTrace$BDSplashContainerView, @selector(hitTest:withEvent:), (IMP)&_logos_method$BXSplashContainerTrace$BDSplashContainerView$hitTest$withEvent$, (IMP *)&_logos_orig$BXSplashContainerTrace$BDSplashContainerView$hitTest$withEvent$);}Class _logos_class$BXSplashContainerTrace$BDADXBaseSplashAdManager = objc_getClass("BDADXBaseSplashAdManager"); _logos_superclass$BXSplashContainerTrace$BDADXBaseSplashAdManager = class_getSuperclass(_logos_class$BXSplashContainerTrace$BDADXBaseSplashAdManager); { _logos_register_hook(_logos_class$BXSplashContainerTrace$BDADXBaseSplashAdManager, @selector(assembleSplashContainerView:needRemoveHandler:), (IMP)&_logos_method$BXSplashContainerTrace$BDADXBaseSplashAdManager$assembleSplashContainerView$needRemoveHandler$, (IMP *)&_logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$assembleSplashContainerView$needRemoveHandler$);}{ _logos_register_hook(_logos_class$BXSplashContainerTrace$BDADXBaseSplashAdManager, @selector(removeSplashContainerView), (IMP)&_logos_method$BXSplashContainerTrace$BDADXBaseSplashAdManager$removeSplashContainerView, (IMP *)&_logos_orig$BXSplashContainerTrace$BDADXBaseSplashAdManager$removeSplashContainerView);}}
#endif
#if BEAR_DISABLE_WAITING_LOGO
    {Class _logos_class$BXWaitingLogo$LaunchView = objc_getClass("LaunchView"); Class _logos_metaclass$BXWaitingLogo$LaunchView = object_getClass(_logos_class$BXWaitingLogo$LaunchView); _logos_supermetaclass$BXWaitingLogo$LaunchView = class_getSuperclass(_logos_metaclass$BXWaitingLogo$LaunchView); { _logos_register_hook(_logos_metaclass$BXWaitingLogo$LaunchView, @selector(showWaitingLogoView), (IMP)&_logos_meta_method$BXWaitingLogo$LaunchView$showWaitingLogoView, (IMP *)&_logos_meta_orig$BXWaitingLogo$LaunchView$showWaitingLogoView);}{ _logos_register_hook(_logos_metaclass$BXWaitingLogo$LaunchView, @selector(handleWaitingLogoViewForHaveShow:), (IMP)&_logos_meta_method$BXWaitingLogo$LaunchView$handleWaitingLogoViewForHaveShow$, (IMP *)&_logos_meta_orig$BXWaitingLogo$LaunchView$handleWaitingLogoViewForHaveShow$);}}
#endif
#if BEAR_DISABLE_STARTUP_AD_FLOW
    {Class _logos_class$BXStartupAdFlow$AppDelegateModel = objc_getClass("AppDelegateModel"); _logos_superclass$BXStartupAdFlow$AppDelegateModel = class_getSuperclass(_logos_class$BXStartupAdFlow$AppDelegateModel); { _logos_register_hook(_logos_class$BXStartupAdFlow$AppDelegateModel, @selector(getSplashAdForColdLaunch), (IMP)&_logos_method$BXStartupAdFlow$AppDelegateModel$getSplashAdForColdLaunch, (IMP *)&_logos_orig$BXStartupAdFlow$AppDelegateModel$getSplashAdForColdLaunch);}{ _logos_register_hook(_logos_class$BXStartupAdFlow$AppDelegateModel, @selector(getSplashAdForHotLaunch:), (IMP)&_logos_method$BXStartupAdFlow$AppDelegateModel$getSplashAdForHotLaunch$, (IMP *)&_logos_orig$BXStartupAdFlow$AppDelegateModel$getSplashAdForHotLaunch$);}}
#endif
    BXRecord(BXInstallPresentation, BXElapsed(stage));
    stage = BXClock();
    {Class _logos_class$_ungrouped$AFURLSessionManager = objc_getClass("AFURLSessionManager"); _logos_superclass$_ungrouped$AFURLSessionManager = class_getSuperclass(_logos_class$_ungrouped$AFURLSessionManager); { _logos_register_hook(_logos_class$_ungrouped$AFURLSessionManager, @selector(URLSession:dataTask:didReceiveData:), (IMP)&_logos_method$_ungrouped$AFURLSessionManager$URLSession$dataTask$didReceiveData$, (IMP *)&_logos_orig$_ungrouped$AFURLSessionManager$URLSession$dataTask$didReceiveData$);}{ _logos_register_hook(_logos_class$_ungrouped$AFURLSessionManager, @selector(URLSession:task:didCompleteWithError:), (IMP)&_logos_method$_ungrouped$AFURLSessionManager$URLSession$task$didCompleteWithError$, (IMP *)&_logos_orig$_ungrouped$AFURLSessionManager$URLSession$task$didCompleteWithError$);}Class _logos_class$_ungrouped$SDWebImageDownloaderOperation = objc_getClass("SDWebImageDownloaderOperation"); _logos_superclass$_ungrouped$SDWebImageDownloaderOperation = class_getSuperclass(_logos_class$_ungrouped$SDWebImageDownloaderOperation); { _logos_register_hook(_logos_class$_ungrouped$SDWebImageDownloaderOperation, @selector(URLSession:task:didCompleteWithError:), (IMP)&_logos_method$_ungrouped$SDWebImageDownloaderOperation$URLSession$task$didCompleteWithError$, (IMP *)&_logos_orig$_ungrouped$SDWebImageDownloaderOperation$URLSession$task$didCompleteWithError$);}Class _logos_class$_ungrouped$GJIMMessageModel = objc_getClass("GJIMMessageModel"); _logos_superclass$_ungrouped$GJIMMessageModel = class_getSuperclass(_logos_class$_ungrouped$GJIMMessageModel); { _logos_register_hook(_logos_class$_ungrouped$GJIMMessageModel, @selector(initWithPushPackage:), (IMP)&_logos_method$_ungrouped$GJIMMessageModel$initWithPushPackage$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageModel$initWithPushPackage$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageModel, @selector(setRecallType:), (IMP)&_logos_method$_ungrouped$GJIMMessageModel$setRecallType$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageModel$setRecallType$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageModel, @selector(setDeleteStatus:), (IMP)&_logos_method$_ungrouped$GJIMMessageModel$setDeleteStatus$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageModel$setDeleteStatus$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageModel, @selector(setMsgExtra:), (IMP)&_logos_method$_ungrouped$GJIMMessageModel$setMsgExtra$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageModel$setMsgExtra$);}Class _logos_class$_ungrouped$GJIMMessageService = objc_getClass("GJIMMessageService"); _logos_superclass$_ungrouped$GJIMMessageService = class_getSuperclass(_logos_class$_ungrouped$GJIMMessageService); { _logos_register_hook(_logos_class$_ungrouped$GJIMMessageService, @selector(addMessage:), (IMP)&_logos_method$_ungrouped$GJIMMessageService$addMessage$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageService$addMessage$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageService, @selector(addMessages:), (IMP)&_logos_method$_ungrouped$GJIMMessageService$addMessages$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageService$addMessages$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageService, @selector(updateMessage:), (IMP)&_logos_method$_ungrouped$GJIMMessageService$updateMessage$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageService$updateMessage$);}{ _logos_register_hook(_logos_class$_ungrouped$GJIMMessageService, @selector(deleteMessage:), (IMP)&_logos_method$_ungrouped$GJIMMessageService$deleteMessage$, (IMP *)&_logos_orig$_ungrouped$GJIMMessageService$deleteMessage$);}Class _logos_class$_ungrouped$BDMessageViewController = objc_getClass("BDMessageViewController"); _logos_superclass$_ungrouped$BDMessageViewController = class_getSuperclass(_logos_class$_ungrouped$BDMessageViewController); { _logos_register_hook(_logos_class$_ungrouped$BDMessageViewController, @selector(updateMessages:updateType:), (IMP)&_logos_method$_ungrouped$BDMessageViewController$updateMessages$updateType$, (IMP *)&_logos_orig$_ungrouped$BDMessageViewController$updateMessages$updateType$);}{ _logos_register_hook(_logos_class$_ungrouped$BDMessageViewController, @selector(receiveNewMessage:), (IMP)&_logos_method$_ungrouped$BDMessageViewController$receiveNewMessage$, (IMP *)&_logos_orig$_ungrouped$BDMessageViewController$receiveNewMessage$);}{ _logos_register_hook(_logos_class$_ungrouped$BDMessageViewController, @selector(showBigImageCell:clickMsg:), (IMP)&_logos_method$_ungrouped$BDMessageViewController$showBigImageCell$clickMsg$, (IMP *)&_logos_orig$_ungrouped$BDMessageViewController$showBigImageCell$clickMsg$);}Class _logos_class$_ungrouped$SDImageCache = objc_getClass("SDImageCache"); _logos_superclass$_ungrouped$SDImageCache = class_getSuperclass(_logos_class$_ungrouped$SDImageCache); { _logos_register_hook(_logos_class$_ungrouped$SDImageCache, @selector(_storeImageDataToDisk:forKey:), (IMP)&_logos_method$_ungrouped$SDImageCache$_storeImageDataToDisk$forKey$, (IMP *)&_logos_orig$_ungrouped$SDImageCache$_storeImageDataToDisk$forKey$);}{ _logos_register_hook(_logos_class$_ungrouped$SDImageCache, @selector(_removeImageFromDiskForKey:), (IMP)&_logos_method$_ungrouped$SDImageCache$_removeImageFromDiskForKey$, (IMP *)&_logos_orig$_ungrouped$SDImageCache$_removeImageFromDiskForKey$);}{ _logos_register_hook(_logos_class$_ungrouped$SDImageCache, @selector(storeImageToMemory:forKey:), (IMP)&_logos_method$_ungrouped$SDImageCache$storeImageToMemory$forKey$, (IMP *)&_logos_orig$_ungrouped$SDImageCache$storeImageToMemory$forKey$);}Class _logos_class$_ungrouped$NSURLSession = objc_getClass("NSURLSession"); _logos_superclass$_ungrouped$NSURLSession = class_getSuperclass(_logos_class$_ungrouped$NSURLSession); { _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(dataTaskWithRequest:), (IMP)&_logos_method$_ungrouped$NSURLSession$dataTaskWithRequest$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(dataTaskWithRequest:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$dataTaskWithRequest$completionHandler$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(dataTaskWithURL:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$completionHandler$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(uploadTaskWithRequest:fromData:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$completionHandler$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(dataTaskWithURL:), (IMP)&_logos_method$_ungrouped$NSURLSession$dataTaskWithURL$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$dataTaskWithURL$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(uploadTaskWithRequest:fromData:), (IMP)&_logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromData$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(uploadTaskWithRequest:fromFile:), (IMP)&_logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(uploadTaskWithRequest:fromFile:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$uploadTaskWithRequest$fromFile$completionHandler$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(uploadTaskWithStreamedRequest:), (IMP)&_logos_method$_ungrouped$NSURLSession$uploadTaskWithStreamedRequest$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$uploadTaskWithStreamedRequest$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(downloadTaskWithRequest:), (IMP)&_logos_method$_ungrouped$NSURLSession$downloadTaskWithRequest$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(downloadTaskWithRequest:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$downloadTaskWithRequest$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$downloadTaskWithRequest$completionHandler$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(downloadTaskWithURL:), (IMP)&_logos_method$_ungrouped$NSURLSession$downloadTaskWithURL$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$);}{ _logos_register_hook(_logos_class$_ungrouped$NSURLSession, @selector(downloadTaskWithURL:completionHandler:), (IMP)&_logos_method$_ungrouped$NSURLSession$downloadTaskWithURL$completionHandler$, (IMP *)&_logos_orig$_ungrouped$NSURLSession$downloadTaskWithURL$completionHandler$);}}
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
