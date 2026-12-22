#pragma once
#import <Foundation/Foundation.h>

// The enhancer's own "virtual location" switch (HeIsVirtualLocationEnabled) gates whether its location hooks
// take effect. Turn it on once so the feature works out of the box; a later manual switch-off in the
// plugin's settings wins and is never overridden.
static void BearApplyVirtualLocationDefault(void) {
    NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
    if ([defaults boolForKey:@"BearVirtualLocationDefaultApplied"]) return;
    BOOL wasOn=[defaults boolForKey:@"HeIsVirtualLocationEnabled"];
    if (!wasOn) [defaults setBool:YES forKey:@"HeIsVirtualLocationEnabled"];
    [defaults setBool:YES forKey:@"BearVirtualLocationDefaultApplied"];
    [defaults synchronize];
    NSLog(@"[bluedXHook][VirtualLocation] default applied: switchWasOn=%d nowOn=1",wasOn);
}
