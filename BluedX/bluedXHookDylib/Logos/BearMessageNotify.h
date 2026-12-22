#pragma once
#import <UIKit/UIKit.h>
#import <UserNotifications/UserNotifications.h>
#import <objc/runtime.h>

// Include after BearKeepAlive.h (BearKeepAliveEnabled, kBearKeepAliveEnabledKey) and BearTabBarLongPress.h
// (BearOwningController); bluedXHookDylib.xm imports them in that order.
//
// Local notifications for private-chat pushes while Blued is in the background. Blued itself has no local
// notification code (the official app relies on APNs, which a re-signed package cannot use). Only models
// built from a real-time push package are considered, so history syncs never notify. Every identifier we
// post starts with kBearNotifyPrefix, which lets Blued's own push router leave our notifications alone.

static NSString * const kBearNotifySourceKey=@"bearSource";
static NSString * const kBearNotifyPrefix=@"bear.";
static const NSUInteger kBearNotifyRemembered=200;
static char kBearNotifyFromPushKey;
static NSMutableOrderedSet<NSNumber *> *sBearNotifySeen=[NSMutableOrderedSet new];

// Private classes hooked in bluedXHookDylib.xm; declared so Logos' generated @selector(...) stays warning-free.
@interface GJIMSessionService : NSObject
- (void)addMessage:(id)message;
- (void)addMessages:(id)messages;
@end
@interface BDgRPCConnector : NSObject
@property(nonatomic) BOOL needDisconnectWhenEnterBackground;
@end
@interface SceneDelegate : UIResponder
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))completionHandler;
@end

// Marks a model that the plugin built from a real-time push package.
static void BearNotifyMarkFromPush(id model) {
    if (model) objc_setAssociatedObject(model,&kBearNotifyFromPushKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}

static BOOL BearNotifyIsOurs(UNNotification *notification) {
    return [notification.request.identifier hasPrefix:kBearNotifyPrefix];
}

static id BearNotifyRead(id model,NSString *key) {
    @try { return [model valueForKey:key]; } @catch (__unused NSException *exception) { return nil; }
}

// Text messages show their text; everything else shows a placeholder.
static NSString *BearNotifyBody(unsigned long long type,id content) {
    if (type==2) return @"[图片]";
    if (type!=1) return @"[非文本消息]";
    NSMutableArray<NSString *> *words=[NSMutableArray array];
    for (NSString *word in [content isKindOfClass:NSString.class]
         ? [content componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] : @[]) {
        if ([word length]) [words addObject:word];
    }
    NSString *text=[words componentsJoinedByString:@" "];
    if (text.length>200) text=[[text substringToIndex:200] stringByAppendingString:@"…"];
    return text.length ? text : @"[文本消息]";
}

// Called after Blued's own -[GJIMSessionService addMessage:] / addMessages: have run; `messages` is one model or an array.
static void BearNotifyMessages(id messages) {
    if ([messages isKindOfClass:NSArray.class]) {
        for (id message in [messages copy]) BearNotifyMessages(message);
        return;
    }
    if (!messages || !BearKeepAliveEnabled()) return;
    if (objc_getAssociatedObject(messages,&kBearNotifyFromPushKey)==nil) return;
    if (UIApplication.sharedApplication.applicationState!=UIApplicationStateBackground) return;
    if (![messages isKindOfClass:objc_getClass("GJIMMessageModel")]) return;
    if ([BearNotifyRead(messages,@"sessionType") unsignedCharValue]!=2) return;   // private chats only
    if (![BearNotifyRead(messages,@"gji_isMyReceive") boolValue]) return;
    unsigned long long msgId=[BearNotifyRead(messages,@"msgId") unsignedLongLongValue];
    if (!msgId) return;
    // The same push can reach us through addMessage: and addMessages:; decide synchronously so it posts once.
    @synchronized (sBearNotifySeen) {
        if ([sBearNotifySeen containsObject:@(msgId)]) return;
        [sBearNotifySeen addObject:@(msgId)];
        while (sBearNotifySeen.count>kBearNotifyRemembered) [sBearNotifySeen removeObjectAtIndex:0];
    }
    unsigned int fromId=[BearNotifyRead(messages,@"fromId") unsignedIntValue];
    unsigned long long type=[BearNotifyRead(messages,@"type") unsignedLongLongValue];
    NSString *name=[BearNotifyRead(messages,@"fromName") isKindOfClass:NSString.class] ? BearNotifyRead(messages,@"fromName") : nil;
    if (![name length]) name=@"新消息";
    UNMutableNotificationContent *content=[[UNMutableNotificationContent alloc] init];
    content.title=name;
    content.body=BearNotifyBody(type,BearNotifyRead(messages,@"content"));
    content.sound=UNNotificationSound.defaultSound;
    content.threadIdentifier=[NSString stringWithFormat:@"bear.chat.%u",fromId];
    content.userInfo=@{kBearNotifySourceKey:@"message",@"fromId":@(fromId),@"msgId":@(msgId)};
    UNNotificationRequest *request=[UNNotificationRequest requestWithIdentifier:[kBearNotifyPrefix stringByAppendingFormat:@"msg.%llu",msgId]
                                                                        content:content trigger:nil];
    [UNUserNotificationCenter.currentNotificationCenter addNotificationRequest:request withCompletionHandler:^(NSError *error){
        if (error) NSLog(@"[bluedXHook][Notify] post failed msgId=%llu error=%@",msgId,error.localizedDescription);
    }];
    NSLog(@"[bluedXHook][Notify] posted from=%@ type=%llu msgId=%llu",name,type,msgId);
}

// Asks for permission once per launch while it is still undecided; a re-signed app starts with no decision.
static void BearNotifyRequestPermissionIfNeeded(void) {
    UNUserNotificationCenter *center=UNUserNotificationCenter.currentNotificationCenter;
    [center getNotificationSettingsWithCompletionHandler:^(UNNotificationSettings *settings){
        if (settings.authorizationStatus==UNAuthorizationStatusAuthorized) {
            NSLog(@"[bluedXHook][Notify] notification permission authorized");
            return;
        }
        if (settings.authorizationStatus!=UNAuthorizationStatusNotDetermined) {
            NSLog(@"[bluedXHook][Notify] notification permission denied; turn it on for 雾中人 in iOS Settings");
            return;
        }
        [center requestAuthorizationWithOptions:(UNAuthorizationOptionAlert|UNAuthorizationOptionSound|UNAuthorizationOptionBadge)
                               completionHandler:^(BOOL granted,NSError *error){
            NSLog(@"[bluedXHook][Notify] notification permission requested granted=%d error=%@",granted,error.localizedDescription);
        }];
    }];
}

// Action sheet behind the long-press on the 雾中人 entry in the "我的" page.
static void BearNotifyShowToggle(UIViewController *presenter,UIView *sourceView) {
    BOOL enabled=BearKeepAliveEnabled();
    UIAlertController *sheet=[UIAlertController alertControllerWithTitle:@"后台消息提醒"
        message:enabled ? @"当前：已开启。雾中人在后台保持接收私聊消息并弹出通知，会增加耗电。"
                        : @"当前：已关闭。退到后台后不再接收消息提醒。"
        preferredStyle:UIAlertControllerStyleActionSheet];
    [sheet addAction:[UIAlertAction actionWithTitle:enabled ? @"关闭后台消息提醒" : @"开启后台消息提醒"
                                              style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        [NSUserDefaults.standardUserDefaults setBool:!enabled forKey:kBearKeepAliveEnabledKey];
        [NSUserDefaults.standardUserDefaults synchronize];
        NSLog(@"[bluedXHook][Notify] keep-alive %@ by user",enabled?@"disabled":@"enabled");
    }]];
    [sheet addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
    sheet.popoverPresentationController.sourceView=sourceView;
    sheet.popoverPresentationController.sourceRect=sourceView.bounds;
    [presenter presentViewController:sheet animated:YES completion:nil];
}

// Target of the long-press gesture so the button class itself stays untouched.
@interface BearNotifyToggleHandler : NSObject
@end
@implementation BearNotifyToggleHandler
- (void)handleLongPress:(UILongPressGestureRecognizer *)recognizer {
    if (recognizer.state!=UIGestureRecognizerStateBegan) return;
    UIViewController *presenter=BearOwningController(recognizer.view);
    for (NSInteger i=0; presenter.presentedViewController && !presenter.isBeingDismissed && i<16; i++) {
        presenter=presenter.presentedViewController;
    }
    if (presenter) BearNotifyShowToggle(presenter,recognizer.view);
}
@end

// Called once, right after the entry button is created.
static void BearNotifyAttachToggle(UIView *entry) {
    UILongPressGestureRecognizer *press=[[UILongPressGestureRecognizer alloc]
        initWithTarget:[BearNotifyToggleHandler new] action:@selector(handleLongPress:)];
    press.minimumPressDuration=0.6;
    [entry addGestureRecognizer:press];
    NSLog(@"[bluedXHook][Notify] toggle attached to the 雾中人 entry (long-press)");
}

// The plugin's settings page (class tjq) is table-driven: every row is a dictionary {title, key}, and a row with a
// key gets a UISwitch whose state the plugin stores in NSUserDefaults.standardUserDefaults under that key. One
// dictionary is therefore all our switch needs: the plugin draws and saves it, and BearKeepAliveEnabled() reads
// the same key. Called from the viewDidLoad hook of tjq in bluedXHookDylib.xm.
static void BearNotifyAddSettingsSwitch(UIViewController *settingsPage) {
    NSDictionary *item=@{@"title":@"保持后台接收私聊通知（增加耗电）",@"key":kBearKeepAliveEnabledKey};
    NSDictionary *section=@{@"title":@"后台消息提醒",@"items":@[item]};
    @try {
        BOOL added=NO;
        for (NSString *name in @[@"sections",@"visibleSections"]) {
            NSArray *current=[settingsPage valueForKey:name];
            if (![current isKindOfClass:NSArray.class]) {
                NSLog(@"[bluedXHook][Notify] settings page: %@ is %@",name,current);
                continue;
            }
            BOOL present=NO;
            for (NSDictionary *existing in current) {
                if (![existing isKindOfClass:NSDictionary.class]) continue;
                id items=[existing objectForKey:@"items"];
                if ([items isKindOfClass:NSArray.class] && [items containsObject:item]) { present=YES; break; }
            }
            if (present) continue;
            [settingsPage setValue:[current arrayByAddingObject:section] forKey:name];
            added=YES;
        }
        if (added) NSLog(@"[bluedXHook][Notify] settings page switch added");
    } @catch (NSException *exception) {
        NSLog(@"[bluedXHook][Notify] settings page switch failed: %@",exception.reason);
    }
}
