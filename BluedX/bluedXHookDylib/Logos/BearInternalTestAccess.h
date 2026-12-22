#pragma once
#import <Foundation/Foundation.h>
#import <objc/runtime.h>

// The current company-internal build does not require a plugin activation code.
// Set to 0 (or override the build definition) to restore the original code check.
#ifndef BEAR_INTERNAL_TESTING
#define BEAR_INTERNAL_TESTING 1
#endif

// Set only while the enhancer's own location panel reads search-result coordinates. Its -[CLLocation coordinate]
// hook decides via boolForKey:LocationSpoofingEnabled, so answering NO for that key makes the hook step aside and
// the placemarks' real coordinates come through; otherwise every search result reads as the spoofed position.
static BOOL BearLocationPanelReadsRealCoordinates;

// Set while reading BDAvatarSurroundingModel.is_unlock or forwarding a map VIP purchase so YuJianProCore's
// HeIsMapAvatarClearEnabled hooks step aside without disabling clear-avatar display on the map.
static __thread BOOL BearMapReadsRealUnlockState;

static BOOL (*BearOriginalActivationBoolForKey)(id,SEL,NSString *);

static BOOL BearInternalActivationBoolForKey(id defaults,SEL command,NSString *key) {
    // Both the settings switches and the profile action read this same flag.
    // Leave stored activation data untouched so disabling internal mode restores
    // the original behavior without leaving a permanently activated installation.
    if (BearLocationPanelReadsRealCoordinates && [key isEqualToString:@"LocationSpoofingEnabled"]) return NO;
    if (BearMapReadsRealUnlockState && [key isEqualToString:@"HeIsMapAvatarClearEnabled"]) return NO;
#if BEAR_INTERNAL_TESTING
    if ([key isEqualToString:@"HeIsTrackActivated"]) return YES;
#endif
    return BearOriginalActivationBoolForKey(defaults,command,key);
}

static void BearInstallInternalTestAccess(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        Method method=class_getInstanceMethod(NSUserDefaults.class,@selector(boolForKey:));
        if (!method) {
            NSLog(@"[bluedXHook][InternalTest] cannot install NSUserDefaults boolForKey: override");
            return;
        }
        BearOriginalActivationBoolForKey=(BOOL (*)(id,SEL,NSString *))method_getImplementation(method);
        method_setImplementation(method,(IMP)BearInternalActivationBoolForKey);
#if BEAR_INTERNAL_TESTING
        NSLog(@"[bluedXHook][InternalTest] enabled=YES; HeIsTrackActivated=YES for this process; 用户位置追踪、用户位置折叠定位 require no activation code; stored activation data unchanged");
#else
        NSLog(@"[bluedXHook][InternalTest] enabled=NO; boolForKey: scoped bypasses installed; using original plugin activation check");
#endif
    });
}
