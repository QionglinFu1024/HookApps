#pragma once
#import <UIKit/UIKit.h>
#import <objc/runtime.h>

// Defined further down in bluedXHookDylib.xm, after the import block.
static UIViewController *BearOwningController(UIResponder *responder);

// Long-pressing the "Mine" tab in Blued's bottom bar opens the old enhancer's
// own virtual location panel (class jdko); the panel only works while the
// enhancer's HeIsVirtualLocationEnabled switch is on.

// UIKit holds gesture recognizers back for touches near the bottom edge while
// it decides whether a system (home) gesture is taking place, so a long-press
// recognizer on the tab bar never begins for a still finger; track raw touches
// from -[UIApplication sendEvent:] instead.
static const NSTimeInterval kBearTabPressDuration=0.5;
static const CGFloat kBearTabPressSlop=15.0;
static __weak UIView *sBearTabBar;
static UITouch *sBearTabTouch;
static UIView *sBearTabItem;
static CGPoint sBearTabStart;
static BOOL sBearTabFired;

// Only marks each tab bar instance so its titles are logged once.
static char kBearTabBarSeenKey;

// Tab titles are configured at runtime and the item class is private, so read
// the text via KVC instead of @selector(normalText) to avoid
// -Wundeclared-selector warnings against Blued's private properties.
static NSString *BearTabItemTitle(UIView *item) {
    if (!item) return nil;
    @try {
        NSString *title=[item valueForKey:@"normalText"];
        if ([title isKindOfClass:NSString.class] && title.length) return title;
        title=[item valueForKey:@"selectedText"];
        if ([title isKindOfClass:NSString.class] && title.length) return title;
    } @catch (__unused NSException *exception) { }
    return nil;
}

// The old enhancer owns the virtual location panel (class jdko). Its own
// trigger only alloc-inits the panel and presents it full screen from the
// topmost presented controller.
static void BearPresentEnhancerLocationPanel(UIView *tabBar) {
    Class panelClass=objc_getClass("jdko");
    if (!panelClass || ![panelClass isSubclassOfClass:[UIViewController class]]) {
        NSLog(@"[bluedXHook][TabBar] location panel unavailable jdko=%@",panelClass);
        return;
    }
    UIViewController *presenter=BearOwningController(tabBar);
    for (NSInteger i=0; presenter.presentedViewController && !presenter.isBeingDismissed && i<16; i++) {
        presenter=presenter.presentedViewController;
    }
    UIViewController *panel=[[panelClass alloc] init];
    panel.modalPresentationStyle=UIModalPresentationFullScreen;
    [presenter presentViewController:panel animated:YES completion:nil];
    NSLog(@"[bluedXHook][TabBar] opened location panel from %@",presenter.class);
}

static BOOL BearIsHandledTabTitle(NSString *title) {
    return [title isEqualToString:@"我的"];
}

@protocol BearMappedTabBar <NSObject>
@property(nonatomic, readonly) NSArray<UIView *> *items;
- (void)tabItemDidSingleTapped:(id)item;
@end

// YuJianProCore resizes the visible items but leaves the hidden items in
// their original slots. Use actual bounds, including for four-item layouts.
static UIView *BearVisibleTabAtPoint(UIView *bar,CGPoint point) {
    if (!bar.window || bar.hidden || bar.alpha<=0.01 || !bar.userInteractionEnabled ||
        !CGRectContainsPoint(bar.bounds,point) || ![bar respondsToSelector:@selector(items)]) return nil;
    for (UIView *item in [(id<BearMappedTabBar>)bar items]) {
        if (![item isKindOfClass:UIView.class] || item.hidden || item.alpha<=0.01 ||
            !item.userInteractionEnabled || ![item isDescendantOfView:bar]) continue;
        if (CGRectContainsPoint(item.bounds,[item convertPoint:point fromView:bar])) return item;
    }
    return nil;
}

static UIView *BearTabBarItemForTouch(UIView *bar,UITouch *touch) {
    return BearVisibleTabAtPoint(bar,[touch locationInView:bar]);
}

static BOOL BearCompactTabs(NSArray<UIView *> *items) {
    for (UIView *item in items) {
        if (![item isKindOfClass:UIView.class] || !item.hidden) continue;
        NSString *title=BearTabItemTitle(item);
        if ([title isEqualToString:@"直播"] || [title isEqualToString:@"发现"]) return YES;
    }
    return NO;
}

static UIView *BearMappedTabHit(UIView *bar,CGPoint point,UIEvent *event,UIView *hit) {
    UIView *target=BearVisibleTabAtPoint(bar,point);
    if (!target || [hit isDescendantOfView:target]) return hit;
    NSArray *items=[(id<BearMappedTabBar>)bar items];
    if (!BearCompactTabs(items)) return hit;
    // Preserve floating controls and prompts that are outside the item hierarchy.
    if (hit && hit!=bar) {
        UIView *ancestor=hit;
        while (ancestor && ancestor!=bar && ![items containsObject:ancestor]) ancestor=ancestor.superview;
        if (!ancestor || ancestor==bar) return hit;
    }
    return [target hitTest:[target convertPoint:point fromView:bar] withEvent:event] ?: hit;
}

// UIKit can independently propose a five-slot index for the same touch.
// Keep the mapping only for this gesture, including deferred single taps.
static __weak UIView *sBearMappedTab;
static NSTimeInterval sBearMappedUntil;
static void BearTrackMappedTab(UIView *bar,UITouch *touch) {
    if (touch.phase==UITouchPhaseBegan) {
        sBearMappedTab=nil;
        if (touch.window!=bar.window || ![touch.view isDescendantOfView:bar.superview]) return;
        UIView *item=BearTabBarItemForTouch(bar,touch);
        if (!item || !BearCompactTabs([(id<BearMappedTabBar>)bar items])) return;
        sBearMappedTab=item;
        sBearMappedUntil=touch.timestamp+kBearTabPressDuration;
        NSLog(@"[bluedXHook][TabBar] 映射 title=%@ hit=%@",BearTabItemTitle(item),touch.view);
    } else if (sBearMappedTab) {
        if (touch.phase==UITouchPhaseCancelled || BearTabBarItemForTouch(bar,touch)!=sBearMappedTab)
            sBearMappedTab=nil;
        else if (touch.phase==UITouchPhaseEnded)
            sBearMappedUntil=touch.timestamp+0.35;
    }
}

static UIView *BearMappedSelection(UIView *bar) {
    UIView *target=sBearMappedTab;
    if (!target || bar!=sBearTabBar || target.hidden || ![target isDescendantOfView:bar] ||
        NSProcessInfo.processInfo.systemUptime>sBearMappedUntil) return nil;
    return target;
}

static void BearResetTabTouch(void) {
    sBearTabTouch=nil;
    sBearTabItem=nil;
    sBearTabFired=NO;
}

static void BearPerformTabAction(UIView *tabBar,UIView *item) {
    NSString *title=BearTabItemTitle(item);
    BOOL locationOn=[NSUserDefaults.standardUserDefaults boolForKey:@"HeIsVirtualLocationEnabled"];
    NSLog(@"[bluedXHook][TabBar] firing title=%@ locationOn=%d",title,locationOn);
    if ([title isEqualToString:@"我的"]) {
        if (locationOn) BearPresentEnhancerLocationPanel(tabBar);
    }
}

// Runs kBearTabPressDuration seconds after a tracked touch began; the press
// trigger itself, since the recognizer path never fires down here.
static void BearTabTouchTimedOut(UITouch *touch) {
    if (touch!=sBearTabTouch || sBearTabFired) return;
    sBearTabFired=YES;
    BearPerformTabAction(sBearTabBar,sBearTabItem);
}

static void BearTrackTabBarTouches(UIEvent *event) {
    if (event.type!=UIEventTypeTouches) return;
    UIView *tabBar=sBearTabBar;
    if (!tabBar) return;
    NSSet *touches=[event allTouches];
    if (!touches.count) return;
    for (UITouch *touch in touches) {
        if (touches.count==1) BearTrackMappedTab(tabBar,touch);
        else sBearMappedTab=nil;
        BOOL tracked=(touch==sBearTabTouch);
        switch (touch.phase) {
            case UITouchPhaseBegan: {
                if (tracked) continue;
                if (sBearTabTouch) BearResetTabTouch(); // a second finger cancels tracking
                UIView *item=BearTabBarItemForTouch(tabBar,touch);
                NSString *title=BearTabItemTitle(item);
                if (!BearIsHandledTabTitle(title)) continue;
                sBearTabTouch=touch;
                sBearTabItem=item;
                sBearTabStart=[touch locationInView:tabBar];
                sBearTabFired=NO;
                NSLog(@"[bluedXHook][TabBar] touch began title=%@",title);
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)(kBearTabPressDuration*NSEC_PER_SEC)),
                               dispatch_get_main_queue(),^{ BearTabTouchTimedOut(touch); });
                break;
            }
            case UITouchPhaseMoved: {
                if (!tracked || sBearTabFired) break;
                CGPoint p=[touch locationInView:tabBar];
                if (hypot(p.x-sBearTabStart.x,p.y-sBearTabStart.y)>kBearTabPressSlop) {
                    NSLog(@"[bluedXHook][TabBar] touch cancelled: moved");
                    BearResetTabTouch();
                }
                break;
            }
            case UITouchPhaseEnded:
            case UITouchPhaseCancelled: {
                if (!tracked) break;
                NSLog(@"[bluedXHook][TabBar] touch ended fired=%d",sBearTabFired);
                BearResetTabTouch();
                break;
            }
            default:
                break;
        }
    }
}

static void BearRememberTabBar(UIView *tabBar) {
    sBearTabBar=tabBar.window ? tabBar : nil;
    if (!tabBar.window || objc_getAssociatedObject(tabBar,&kBearTabBarSeenKey)) return;
    NSMutableArray *titles=[NSMutableArray array];
    @try {
        for (UIView *item in [tabBar valueForKey:@"items"]) {
            NSString *title=BearTabItemTitle(item);
            if (title) [titles addObject:title];
        }
    } @catch (__unused NSException *exception) { }
    NSLog(@"[bluedXHook][TabBar] tracking raw touches titles=%@",titles);
    objc_setAssociatedObject(tabBar,&kBearTabBarSeenKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}
