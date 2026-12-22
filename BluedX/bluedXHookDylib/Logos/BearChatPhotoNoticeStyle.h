#pragma once
#import "../Diagnostics/BXDiagnostics.h"
#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <dlfcn.h>
#import <string.h>

static BOOL BearIsChatPhotoNoticeText(NSString *text) {
    return [text isEqualToString:@"闪照已被对方撤回"] ||
           [text isEqualToString:@"已拦截对方撤回该条消息"] ||
           [text isEqualToString:@"照片由闪照转换而成"];
}

static UIColor *BearChatPhotoNoticeBackground(void) {
    static UIColor *color;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        color=[UIColor colorWithRed:1 green:228.0/255.0 blue:230.0/255.0 alpha:1];
    });
    return color;
}

static void (*BearOriginalPhotoNoticeSetTag)(id,SEL,NSInteger);

static void BearPhotoNoticeSetTag(id object,SEL command,NSInteger tag) {
    BearOriginalPhotoNoticeSetTag(object,command,tag);
    // The original plugin assigns tag 1069 after sizing and styling its notice.
    // Check only at creation, rather than scanning cells or intercepting layout.
    if (tag!=1069) return;
    UILabel *label=(UILabel *)object;
    if (!BearIsChatPhotoNoticeText(label.text)) return;
    Dl_info caller={0};
    const void *address=__builtin_extract_return_addr(__builtin_return_address(0));
    if (!dladdr(address,&caller) || !caller.dli_fname ||
        !strstr(caller.dli_fname,"YuJianProCore.dylib")) return;
    label.backgroundColor=BearChatPhotoNoticeBackground();
    label.textColor=[UIColor colorWithWhite:0.20 alpha:1];
}

static void BearInstallChatPhotoNoticeStyle(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        Class cls=UILabel.class;
        SEL selector=@selector(setTag:);
        Method method=class_getInstanceMethod(cls,selector);
        if (!method) {
            BXRecord(BXMissingNoticeMethod, 0);
            NSLog(@"[bluedXHook][ChatNotice] cannot install pale red style: UILabel setTag: missing");
            return;
        }
        BearOriginalPhotoNoticeSetTag=(void (*)(id,SEL,NSInteger))method_getImplementation(method);
        // Add an override on UILabel when setTag: is inherited; never alter UIView.
        if (!class_addMethod(cls,selector,(IMP)BearPhotoNoticeSetTag,method_getTypeEncoding(method))) {
            method_setImplementation(method,(IMP)BearPhotoNoticeSetTag);
        }
        NSLog(@"[bluedXHook][ChatNotice] pale red background #FFE4E6 enabled for plugin tag=1069, texts=闪照已被对方撤回 | 已拦截对方撤回该条消息 | 照片由闪照转换而成; shared solid color, no bitmap rendering");
    });
}
