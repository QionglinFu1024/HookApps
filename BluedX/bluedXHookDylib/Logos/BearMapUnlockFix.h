#pragma once
#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <objc/message.h>

// Include after BearInternalTestAccess.h (uses BearMapReadsRealUnlockState);
// bluedXHookDylib.xm imports them in that order.
//
// Fix for the plugin's nearby-map -> profile error on Blued 7.52.2 (see
// docs/reverse/YuJianProCore/README.md section 11):
// 1. With "开启地图找人" (HeIsMapAvatarClearEnabled) on, YuJianProCore hooks
//    -[BDAvatarSurroundingModel is_unlock] to always return YES. Locked map
//    users from the server carry a placeholder uid (999999999) until unlocked
//    via /vas/api/map/friend/unlock, so faking is_unlock=YES makes Blued push
//    PrivateChatViewController / BDHomeViewController with uid=999999999,
//    which the server rejects with HTTP 403 (code 4031010: "请下载\"Blued极速版\"
//    并升级到最新版本体验地图") and an empty profile page.
// 2. YuJianProCore also defaults "解锁本地VIP" (HeIsLocalVIPEnabled) to YES,
//    spoofing -[LoginData vip_grade] to 2. In -[BDNearbyMapSearchController
//    handleMapFriendSelection:], Blued only uses a non-VIP user's free unlock
//    quota when vipGrade == 0 && avatar_unlock_count >= 1; otherwise it jumps
//    straight to the VIP purchase dialog.
//
// Keep clear map avatars working, but restore the real is_unlock state (and
// reject placeholder uids) and read the genuine _vip_grade inside the map's
// unlock decision and free-unlock indicators so Blued's own unlock flow works.

static const long long kBearMapPlaceholderUid = 999999999;
static __thread BOOL BearMapReadsRealVipGrade;

@interface BDAvatarSurroundingModel : NSObject
@property(nonatomic) BOOL is_unlock;
@property(nonatomic) long long uid;
@end

@interface BDProfile : NSObject
@property(nonatomic) int vip_grade;
@end

@interface BDNearbyMapSearchController : UIViewController
- (void)handleMapFriendSelection:(id)model;
- (void)p_pushPrivateChatWithMapFriend:(id)mapFriend;
- (BOOL)p_shouldShowFreeUnlockBubble;
- (void)p_forwardToBuyWithPid:(NSInteger)pid;
@end

@interface BDNearbyMapCoverView : UIView
- (void)p_updateLeftCountLabel;
@end

static BOOL BearMapModelHasUsableUid(id model) {
    if (!model || ![model respondsToSelector:@selector(uid)]) return NO;
    long long uid = ((long long (*)(id, SEL))objc_msgSend)(model, @selector(uid));
    return uid > 0 && uid != kBearMapPlaceholderUid;
}

static BOOL BearReadRealProfileVipGrade(id profile, int *outGrade) {
    if (!profile || !outGrade) return NO;
    Ivar ivar = class_getInstanceVariable(object_getClass(profile), "_vip_grade");
    if (!ivar) return NO;
    const char *type = ivar_getTypeEncoding(ivar);
    if (!type || (type[0] != 'i' && type[0] != 'I')) return NO;
    *outGrade = *(const int *)((const uint8_t *)(__bridge const void *)profile + ivar_getOffset(ivar));
    return YES;
}

static void BearLogMapUnlockFixStatus(void) {
    Class modelClass = objc_getClass("BDAvatarSurroundingModel");
    Class mapClass = objc_getClass("BDNearbyMapSearchController");
    Class coverClass = objc_getClass("BDNearbyMapCoverView");
    Class profileClass = objc_getClass("BDProfile");
    BOOL hasUnlock = modelClass && class_getInstanceMethod(modelClass, @selector(is_unlock)) != NULL;
    BOOL hasSelect = mapClass && class_getInstanceMethod(mapClass, @selector(handleMapFriendSelection:)) != NULL;
    BOOL hasPush = mapClass && class_getInstanceMethod(mapClass, @selector(p_pushPrivateChatWithMapFriend:)) != NULL;
    BOOL hasCover = coverClass && class_getInstanceMethod(coverClass, @selector(p_updateLeftCountLabel)) != NULL;
    BOOL hasVip = profileClass && class_getInstanceMethod(profileClass, @selector(vip_grade)) != NULL;
    NSLog(@"[bluedXHook][MapUnlock] installed is_unlock=%d select=%d push=%d cover=%d vip=%d",
          hasUnlock, hasSelect, hasPush, hasCover, hasVip);
}
