//
//  QingFlashPhotoConvert.h
//
//  QingXHook red-team PoC module for Qing iOS 1.7.4: converts received flash
//  photos into inline images. When a received flash-photo cell lays out in the
//  chat list, this module resolves its message id, reads the flash photo's
//  mediaID from the newest archived photo descriptor (QingPhotoStore.h) and
//  requests the detail API DIRECTLY through the capture module's
//  QingFetchFlashPhotoDetail — no host UI is driven. The returned image_url is
//  archived through the capture module's generic fetch interface and the cell
//  is repainted: a "转换中…" loading placeholder while the image is being
//  fetched, then a plain image with the in-image badge hidden — the visible
//  text moved to the unified gray status line below the cell
//  (QingRecallGuardApplyBadge). Recalled flash photos
//  show the local preview instead and retry through the capture module's
//  recalled-preview overlay. Tapping the converted image shows the local copy
//  through the capture module's overlay.
//
//  Arrival fetch: the inbox monitor (QingIncomingPhotos.h, inside
//  QingRecallGuard.h) calls QingFlashConvertOnIncomingFlashPhoto on the main
//  thread as soon as it archives a NEW incoming flash-photo descriptor — the
//  module then runs local lookup -> direct detail request -> archive right
//  there, with no cell or chat controller involved, so the original image is
//  on disk before the conversation is opened and before the sender can recall
//  (2026-12-21 device log: "[QingPhotoStore] … saved=1" + "[RecallGuard] inbox
//  photo source=incoming" arrive before the chat page's "converting look
//  applied"). The cell layout path below stays as the first-sight fallback for
//  messages that never passed the inbox monitor (e.g. history) and refreshes
//  what the arrival path already produced.
//
//  Host facts this module is built on (verified in advance — do not re-research):
//  - Received flash photo cell: _TtC8Qing_ios33QMessageDetailOtherFlashImageCell
//    (QMessageDetailOtherFlashImageCell), inherits QMessageDetailBaseCell :
//    UITableViewCell. Its only own ObjC methods are initWithStyle:reuseIdentifier:
//    and .cxx_destruct; it does not override layoutSubviews (it uses the
//    UITableViewCell implementation).
//  - ObjC ivars of the cell (type encodings are empty; sizes read from memory):
//    itemModel is an INLINED 312-byte Swift struct QMessageItem (not a pointer).
//    QMessageItem field offsets come from the QIMKit property getters: localID:
//    Int64 at +0x00, msgID: String at +0x08 (getter reads ldp x19, x20, [x20,
//    #0x8]), convID: String at +0x18; so the message id sits at struct offset
//    0x08. contentImgView / stateIconImgView / stateLab are plain 8-byte object
//    pointers.
//  - Flash photo viewer: _TtC8Qing_ios28QMessageFlashPhotoController
//    (QMessageFlashPhotoController : QBaseViewController). ivars: messageModel
//    (same inlined 312-byte QMessageItem, message id at +0x08) and flashDetailModel
//    (8-byte pointer to QFlashPhotDetailModel whose offset 0 is the native Swift
//    String image_url).
//  - The chat controller QMessageDetailController implements the ObjC-visible
//    method - (void)cellHandleTap:(UITapGestureRecognizer *)gesture; it computes
//    indexPathForRowAtPoint:[gesture locationInView:tableView], looks up the row's
//    message and, after three state checks (isRecalled false, isInvisible true,
//    invisibleInkShowSecond <= 0 — not yet viewed), opens the flash photo flow by
//    pushing QMessageFlashPhotoController. This fact now only explains why the
//    push hook below still has to intercept: a manual tap on a tracked cell
//    pushes that viewer, and this module keeps it closed.
//  - QMessageDetailMyFlashImageCell (own outgoing flash photos) is out of scope.
//  - Device-verified behavior: the flash-photo detail request is a GET with the
//    parameters in the URL query and no request body, e.g.
//    https://api.qing2000.com/v2/api/chat/msg/flash-photo?media_id=<mediaID>&msg_id=<msgID>;
//    the image url only arrives in the response's data.image_url. After a viewer
//    push is intercepted the viewer object nevertheless fires its own async
//    detail request again and reports the photo as viewed after view_duration
//    (8 s) to the same path but WITHOUT query parameters (response code=0,
//    41 bytes) — the report meaning is inferred, not reversed, so the capture
//    module drops that request only behind QING_FLASH_PHOTO_BLOCK_REPORT_ENABLED
//    and inside the window opened by QingFlashPhotoNoteViewerIntercepted() on
//    every interception — after which the cell turns into "闪照已销毁".
//  - Device evidence 2026-12-21: the previous chain "synthetic tap -> intercept
//    the viewer push -> load the intercepted viewer's view off-screen so the
//    host fires the detail request -> network capture grabs image_url" broke at
//    the third step. The device log ran the interception-without-image_url line,
//    the offscreen-load line, the auto-trigger line, then the stage-1 "host
//    never requested" line: the 3 s timeout marked the entry Failed with no
//    retry and the next tap passed through to the native viewer. That native
//    viewer displayed the image fine, proving the host DID send the detail
//    request — the existing capture hooks just never saw it. Conclusion: stop
//    driving the host UI and request the detail API directly. New flow for a
//    Pending entry:
//    QingPhotoDescriptorForMessage(msgId, 9) yields the mediaID ->
//    QingFetchFlashPhotoDetail -> data.image_url -> QingFetchFlashPhotoImage
//    archives -> Ready. Recalled flash photos auto-try the direct fetch on
//    their first layout and retry manually through the failed overlay's tap
//    (QingPresentRecalledPreview posts the retry notification).
//  - Device evidence 2026-12-21, follow-up: the direct detail request first
//    came back 400 on every attempt because it lacked the host's request
//    signing; that is solved by the capture module's host-signature bridge
//    (see QingFlashPhotoCapture.h), not here. Same device session: while the
//    direct requests were still failing, the host's own native viewer sent a
//    perfectly capturable detail request — "image_url captured" fired and
//    kQingFlashPhotoURLCapturedNotification was posted — but Convert logged
//    "url captured unmatched" and dropped it, because the by=url branch only
//    accepted Pending entries and this one was already Failed (attempts
//    exhausted). Fixed by the state-free by=query match (msg_id query
//    parameter) in QingFlashConvertConsumeCapturedURL.
//  - The image url points at the private CDN directory, e.g.
//    https://cdn.qing2000.com/private-flash-photo/<name>.png!style=origin. The
//    ORIGINAL viewer displays it through the host's own networking stack, so if
//    our download is rejected the cause is most likely an authentication
//    difference (session/cookies/headers), not a dead url.
//
//  Single-include header: include it from the same single Objective-C++ (.mm)
//  translation unit as QingFlashPhotoCapture.h. Everything is `static` except
//  the ObjC classes (QingFlashConvertedView / QingFlashConvertEntry). Designed
//  for ARC. QingSwiftString.h decodes native Swift Strings.
//
//  No third-party libraries, no Logos / CydiaSubstrate / fishhook — pure
//  Objective-C runtime swizzling. Every hook body is wrapped in @try/@catch so
//  the host can never crash here and the original implementation is never
//  swallowed.
//

#pragma once

#import <UIKit/UIKit.h>
#import <string.h>
#import <objc/runtime.h>
#import <objc/message.h>
#import "QingFlashPhotoCapture.h"
#import "QingSwiftString.h"
#import "QingPhotoPreview.h"

// ---------------------------------------------------------------------------
// Switch and constants
// ---------------------------------------------------------------------------

// Module kill switch. Set to 0 to make the install entry point a no-op.
#define QING_FLASH_PHOTO_CONVERT_ENABLED 1

static NSString *const kQingFlashConvertLogTag = @"[qingXHook][FlashConvert]";
// Runtime names of the two Swift host classes this module works with.
static NSString *const kQingFlashCellClassName = @"_TtC8Qing_ios33QMessageDetailOtherFlashImageCell";
static NSString *const kQingFlashViewControllerClassName = @"_TtC8Qing_ios28QMessageFlashPhotoController";
// Offset of the native Swift String message id inside the inlined QMessageItem
// struct. Field offsets come from the QIMKit property getters: localID: Int64 at
// +0x00, msgID: String at +0x08 (getter reads ldp x19, x20, [x20, #0x8]),
// convID: String at +0x18. The same struct is inlined in both the cell's
// itemModel ivar and the viewer's messageModel ivar.
static const ptrdiff_t kQingMessageItemIdOffset = 0x08;
// Conversion timeout: a Pending entry whose direct fetch or download has been
// in flight longer than this becomes Failed (retry policy is decided by the
// layout pass afterwards).
static const NSTimeInterval kQingFlashConvertTimeout = 20.0;
// Readiness-wait for the direct detail fetch: while the archived photo
// descriptor (mediaID) or the captured API headers are not available yet, the
// entry stays Pending and re-polls every kQingFlashConvertStartRetryDelay
// seconds; kQingFlashConvertStartRetryTimeout (wall-clock from the first wait
// entry) after that it fails WITHOUT retry. The cap is time-based, not a retry
// count, so layout bursts from fast scrolling cannot burn it early. 20 s
// (raised from 10 s): the arrival trigger can fire before the host has sent
// any detail request at all, so the header-capture window has to cover that
// extra distance.
static const NSTimeInterval kQingFlashConvertStartRetryDelay = 0.5;
static const NSTimeInterval kQingFlashConvertStartRetryTimeout = 20.0;
// Timeout sweep cadence (main thread, NSRunLoopCommonModes).
static const NSTimeInterval kQingFlashConvertSweepInterval = 5.0;
// Total attempts per message before it stays Failed.
static const NSInteger kQingFlashConvertMaxAttempts = 2;
// Cell-class install retries, mirroring the Alamofire class retry in
// QingFlashPhotoCapture.h: kQingFlashConvertInstallAttempts retries,
// kQingFlashConvertInstallRetryDelay apart, on the main queue.
static const NSInteger kQingFlashConvertInstallAttempts = 5;
static const NSTimeInterval kQingFlashConvertInstallRetryDelay = 2.0;
// Stored on the hidden badge label only; the visible text lives in the gray
// status line below the cell (QingRecallGuardApplyBadge).
static NSString *const kQingFlashConvertedLabelText = @"闪照转化";
// Loading placeholder text shown while the image is being fetched.
static NSString *const kQingFlashConvertingLabelText = @"转换中…";

// Associated-object keys: the converted overlay pinned on a flash-photo cell,
// the marker on host tap gestures this module has disabled, and the marker for
// cells whose undecodable message id has already been logged once.
static char kQingFlashConvertOverlayKey;
static char kQingFlashConvertGestureKey;
static char kQingFlashConvertUndecodableKey;

// Original UITableViewCell layoutSubviews IMP, saved before the override is added.
static void (*QingOrigFlashCellLayoutSubviews)(id, SEL);
// Original -[UINavigationController pushViewController:animated:] IMP.
static void (*QingOrigPushViewController)(id, SEL, UIViewController *, BOOL);
// Install status of the immediate push hook, reported by the final summary log.
static BOOL QingPushHookInstalled = NO;
// Notification observer tokens; keep the observers alive for the process
// lifetime (url-captured fallback and manual retry requests). Observers are
// never removed, so both registrations can share one handle variable.
static id QingFlashConvertObserverToken = nil;

// ---------------------------------------------------------------------------
// Public entry point (see definition at the bottom of this file)
// ---------------------------------------------------------------------------

// Idempotent; called once from the dylib constructor, right after
// QingInstallFlashPhotoCaptureHooks().
static void QingInstallFlashPhotoConvertHooks(void);
static BOOL QingRecallGuardKeptContains(NSString *msgId);
static void QingRecallGuardApplyBadge(UITableViewCell *cell);
static NSString *QingRecallPreviewHash(UITableViewCell *cell);

// ---------------------------------------------------------------------------
// Logging
// ---------------------------------------------------------------------------

// Single logging funnel for this module: every line gets the fixed tag.
static void QingFlashConvertLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void QingFlashConvertLog(NSString *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:arguments];
    va_end(arguments);
    NSLog(@"%@ %@", kQingFlashConvertLogTag, message);
}

// ---------------------------------------------------------------------------
// Per-message conversion state (main thread only)
// ---------------------------------------------------------------------------

typedef NS_ENUM(NSInteger, QingFlashConvertState) {
    QingFlashConvertStateRestoring, // A local archive file exists; reading it from disk.
    QingFlashConvertStatePending,   // Direct detail fetch pending (descriptor / headers / response).
    QingFlashConvertStateReady,     // Image available; the cell shows the converted look.
    QingFlashConvertStateFailed,    // Timed out, detail fetch failed or download failed.
};

@interface QingFlashConvertEntry : NSObject
@property (nonatomic, assign) QingFlashConvertState state;
@property (nonatomic, copy) NSString *imageURL;
@property (nonatomic, strong) UIImage *image;
@property (nonatomic, strong) UIImage *preview;
@property (nonatomic, copy) NSString *filePath;
@property (nonatomic, assign) NSInteger attempts;
@property (nonatomic, assign) NSTimeInterval requestedAt;
@property (nonatomic, assign) BOOL downloading;
// YES while the direct detail request (QingFetchFlashPhotoDetail) is in flight.
@property (nonatomic, assign) BOOL fetching;
// Bumped every time a detail request is issued or invalidated; a completion
// whose attempt no longer matches belongs to an older request and is dropped.
@property (nonatomic, assign) NSInteger attempt;
// Readiness-wait bookkeeping: startWaitSince stamps when the current wait
// began (0 while not waiting; the give-up check is wall-clock against it) and
// startRetries only counts the re-polls for the waiting log line;
// startRetryScheduled tells whether a re-poll is already queued;
// startWaitReason is the reason whose waiting line was logged last (so it
// prints once per reason).
@property (nonatomic, assign) NSTimeInterval startWaitSince;
@property (nonatomic, assign) NSInteger startRetries;
@property (nonatomic, assign) BOOL startRetryScheduled;
@property (nonatomic, copy) NSString *startWaitReason;
// Headers of the detail request that carried this message's image url, replayed
// for the authenticated image download (private-flash-photo CDN path).
@property (nonatomic, copy) NSDictionary<NSString *, NSString *> *requestHeaders;
@end

@implementation QingFlashConvertEntry
@end

static NSMutableDictionary<NSString *, QingFlashConvertEntry *> *QingFlashConvertEntries(void) {
    static NSMutableDictionary<NSString *, QingFlashConvertEntry *> *entries = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        entries = [NSMutableDictionary dictionary];
    });
    return entries;
}

// ---------------------------------------------------------------------------
// Reading message ids / image url / host subviews from raw ivar memory
// ---------------------------------------------------------------------------

// Decodes the native Swift String message id carried by the inlined QMessageItem
// struct stored in ivar `itemModel` (base = object address + ivar offset; the
// String lives at base + kQingMessageItemIdOffset). Returns nil when the ivar is
// missing or decoding fails.
static NSString *QingFlashPhotoMessageIdOfCell(UITableViewCell *cell) {
    if (!cell) {
        return nil;
    }
    @try {
        Ivar itemModelIvar = class_getInstanceVariable(object_getClass(cell), "itemModel");
        if (!itemModelIvar) {
            return nil;
        }
        const uint8_t *itemBase = (const uint8_t *)(__bridge const void *)cell + (ptrdiff_t)ivar_getOffset(itemModelIvar);
        return QingDecodeSwiftString(itemBase + kQingMessageItemIdOffset);
    }
    @catch (NSException *exception) {
        QingFlashConvertLog(@"cell msg id read exception cell=%p: %@", cell, exception);
        return nil;
    }
}

// Same as above, for the viewer's `messageModel` ivar.
static NSString *QingFlashPhotoMessageIdOfViewController(UIViewController *viewController) {
    if (!viewController) {
        return nil;
    }
    @try {
        Ivar messageModelIvar = class_getInstanceVariable(object_getClass(viewController), "messageModel");
        if (!messageModelIvar) {
            return nil;
        }
        const uint8_t *itemBase = (const uint8_t *)(__bridge const void *)viewController + (ptrdiff_t)ivar_getOffset(messageModelIvar);
        return QingDecodeSwiftString(itemBase + kQingMessageItemIdOffset);
    }
    @catch (NSException *exception) {
        QingFlashConvertLog(@"viewer msg id read exception viewer=%p: %@", viewController, exception);
        return nil;
    }
}

// Diagnostic for cells whose message id failed to decode: logs the itemModel
// struct base address and the two 64-bit words at the message id offset, once
// per cell instance (associated-object marker). Main thread only.
static void QingFlashConvertLogUndecodableCellMsgId(UITableViewCell *cell) {
    if (!cell || objc_getAssociatedObject(cell, &kQingFlashConvertUndecodableKey)) {
        return;
    }
    objc_setAssociatedObject(cell, &kQingFlashConvertUndecodableKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    const uint8_t *itemBase = nil;
    Ivar itemModelIvar = class_getInstanceVariable(object_getClass(cell), "itemModel");
    if (itemModelIvar) {
        itemBase = (const uint8_t *)(__bridge const void *)cell + (ptrdiff_t)ivar_getOffset(itemModelIvar);
    }
    uint64_t word0 = 0;
    uint64_t word1 = 0;
    if (itemBase) {
        memcpy(&word0, itemBase + kQingMessageItemIdOffset, sizeof(word0));
        memcpy(&word1, itemBase + kQingMessageItemIdOffset + sizeof(word0), sizeof(word1));
    }
    QingFlashConvertLog(@"cell msg id undecodable cell=%p item=%p w0=%016llx w1=%016llx",
                        (__bridge void *)cell, (void *)itemBase,
                        (unsigned long long)word0, (unsigned long long)word1);
}

// Reads the host's bubble image view (`contentImgView` ivar, 8-byte pointer).
static UIImageView *QingFlashPhotoContentImageViewOfCell(UITableViewCell *cell) {
    if (!cell) {
        return nil;
    }
    Ivar contentImageViewIvar = class_getInstanceVariable(object_getClass(cell), "contentImgView");
    if (!contentImageViewIvar) {
        return nil;
    }
    const void *pointer = *(const void *const *)((const uint8_t *)(__bridge const void *)cell + (ptrdiff_t)ivar_getOffset(contentImageViewIvar));
    if (!pointer) {
        return nil;
    }
    return (__bridge UIImageView *)pointer;
}

// Keeps only [A-Za-z0-9_-] from msgId (everything else becomes '_'); returns nil
// when nothing survives.
static NSString *QingFlashPhotoSanitizedBaseName(NSString *msgId) {
    if (!msgId.length) {
        return nil;
    }
    NSCharacterSet *allowed = [NSCharacterSet characterSetWithCharactersInString:
                               @"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"];
    NSMutableString *sanitized = [NSMutableString stringWithCapacity:msgId.length];
    for (NSUInteger index = 0; index < msgId.length; index++) {
        unichar character = [msgId characterAtIndex:index];
        if ([allowed characterIsMember:character]) {
            [sanitized appendFormat:@"%C", character];
        } else {
            [sanitized appendString:@"_"];
        }
    }
    return sanitized.length ? sanitized : nil;
}

// ---------------------------------------------------------------------------
// Converted-cell overlay view
// ---------------------------------------------------------------------------

// Overlay mode: loading placeholder while the image is being fetched, image
// once the local copy is available.
typedef NS_ENUM(NSInteger, QingFlashConvertedViewMode) {
    QingFlashConvertedViewModeLoading,
    QingFlashConvertedViewModeImage,
};

// In-cell overlay with two modes:
//   - loading: translucent dark placeholder with a white spinner and "转换中…"
//     shown while the image is being fetched; no tap action;
//   - image: aspect-fill copy of the archived image (the "闪照转化" badge
//     stays hidden — it was replaced by the unified gray status line below
//     the cell); tapping shows the local copy through the capture
//     module's overlay. The same mode also carries recalled-photo previews:
//     showRecalledPreview:badge:tappable:msgID: swaps in the local preview and
//     a caller-supplied badge (stored on the hidden label); with tappable ==
//     YES the tap opens that preview (the manual retry path for recalled
//     flash photos).
// Interactive in both modes, so touches land on it instead of the disabled host
// gestures underneath. Exception: a recalled preview without an archived copy
// and tappable == NO switches its own userInteractionEnabled off; touch
// isolation there comes from the host gestures being disabled by
// QingFlashConvertSetCellGesturesEnabled instead.
@interface QingFlashConvertedView : UIView
@property (nonatomic, strong) UIImage *presentedImage;
@property (nonatomic, copy) NSString *presentedFilePath;
// Recalled-preview state: message id + tap policy of the preview currently
// shown; presentedMsgID is what convertedViewTapped: retries through
// QingPresentRecalledPreview.
@property (nonatomic, copy) NSString *presentedMsgID;
@property (nonatomic, assign) BOOL presentedCanRetry;
@property (nonatomic, assign, readonly) QingFlashConvertedViewMode mode;
// Enters the loading state (indicator spins, no tap action).
- (void)showLoadingWithCornerRadius:(CGFloat)cornerRadius;
// Enters the recalled-preview state (caller-supplied badge text and tap
// policy; the tap retries through QingPresentRecalledPreview when tappable).
- (void)showRecalledPreview:(UIImage *)image badge:(NSString *)badge tappable:(BOOL)tappable msgID:(NSString *)msgID;
// Enters the image state (indicator stops, tap shows the local copy).
- (void)showImage:(UIImage *)image filePath:(NSString *)filePath cornerRadius:(CGFloat)cornerRadius;
@end

@implementation QingFlashConvertedView {
    UIImageView *_imageView;
    UILabel *_badgeLabel;
    UIActivityIndicatorView *_loadingIndicator;
    UILabel *_loadingLabel;
    UITapGestureRecognizer *_tapGesture;
}

- (instancetype)initWithFrame:(CGRect)frame {
    self = [super initWithFrame:frame];
    if (self) {
        self.backgroundColor = [UIColor clearColor];
        self.userInteractionEnabled = YES;

        _imageView = [[UIImageView alloc] initWithFrame:self.bounds];
        _imageView.contentMode = UIViewContentModeScaleAspectFill;
        _imageView.clipsToBounds = YES;
        _imageView.autoresizingMask = (UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight);
        [self addSubview:_imageView];

        _badgeLabel = [[UILabel alloc] initWithFrame:CGRectZero];
        _badgeLabel.text = kQingFlashConvertedLabelText;
        _badgeLabel.font = [UIFont systemFontOfSize:11.0 weight:UIFontWeightMedium];
        _badgeLabel.textColor = [UIColor colorWithWhite:0.20 alpha:1];
        _badgeLabel.backgroundColor = [UIColor colorWithRed:1.0 green:228.0/255.0 blue:230.0/255.0 alpha:1];
        _badgeLabel.textAlignment = NSTextAlignmentCenter;
        _badgeLabel.layer.cornerRadius = 4.0;
        _badgeLabel.clipsToBounds = YES;
        [self addSubview:_badgeLabel];
        // The in-image badge was replaced by the unified gray status line below
        // the cell (QingRecallGuardApplyBadge); the label is kept only so the
        // existing layout/state code stays untouched.
        _badgeLabel.hidden = YES;

        _loadingIndicator = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleMedium];
        _loadingIndicator.color = [UIColor whiteColor];
        _loadingIndicator.hidesWhenStopped = YES;
        _loadingIndicator.hidden = YES;
        [self addSubview:_loadingIndicator];

        _loadingLabel = [[UILabel alloc] initWithFrame:CGRectZero];
        _loadingLabel.text = kQingFlashConvertingLabelText;
        _loadingLabel.font = [UIFont systemFontOfSize:13.0];
        _loadingLabel.textColor = [UIColor whiteColor];
        _loadingLabel.textAlignment = NSTextAlignmentCenter;
        _loadingLabel.hidden = YES;
        [self addSubview:_loadingLabel];

        _tapGesture = [[UITapGestureRecognizer alloc] initWithTarget:self action:@selector(convertedViewTapped:)];
        [self addGestureRecognizer:_tapGesture];
    }
    return self;
}

// Loading state: dark translucent backdrop with the same corner radius as the
// image state; only the spinner and the "转换中…" label are visible, and the tap
// gesture is off.
- (void)showLoadingWithCornerRadius:(CGFloat)cornerRadius {
    self.userInteractionEnabled = YES;
    _mode = QingFlashConvertedViewModeLoading;
    CGFloat radius = (cornerRadius > 0.0 ? cornerRadius : 8.0);
    self.layer.cornerRadius = radius;
    self.backgroundColor = [UIColor colorWithWhite:0.0 alpha:0.55];
    _imageView.hidden = YES;
    _badgeLabel.hidden = YES;
    _loadingLabel.hidden = NO;
    _loadingIndicator.hidden = NO;
    [_loadingIndicator startAnimating];
    _tapGesture.enabled = NO;
    [self setNeedsLayout];
}

// Image state: clear backdrop over the host cell, aspect-fill local copy, the
// "闪照转化" badge stays hidden (replaced by the unified gray status line
// below the cell), tap gesture on.
- (void)showImage:(UIImage *)image filePath:(NSString *)filePath cornerRadius:(CGFloat)cornerRadius {
    self.userInteractionEnabled = YES;
    _mode = QingFlashConvertedViewModeImage;
    CGFloat radius = (cornerRadius > 0.0 ? cornerRadius : 8.0);
    self.layer.cornerRadius = radius;
    self.backgroundColor = [UIColor clearColor];
    _imageView.layer.cornerRadius = radius;
    _imageView.image = image;
    _badgeLabel.text = kQingFlashConvertedLabelText;
    _imageView.hidden = NO;
    _loadingLabel.hidden = YES;
    [_loadingIndicator stopAnimating];
    _loadingIndicator.hidden = YES;
    self.presentedImage = image;
    self.presentedFilePath = filePath;
    _tapGesture.enabled = YES;
    [self setNeedsLayout];
}

// Image mode: the badge stays hidden (its frame is still computed so the
// existing state code keeps working) — horizontally centered, 6pt above the
// bottom edge, 18pt tall with 6pt horizontal padding around the text.
// Loading mode: spinner centered with the "转换中…" label right below it.
- (void)layoutSubviews {
    [super layoutSubviews];
    _imageView.frame = self.bounds;
    CGFloat badgeHeight = 18.0;
    CGFloat badgePadding = 6.0;
    CGFloat bottomInset = 6.0;
    CGSize textSize = [_badgeLabel.text sizeWithAttributes:@{NSFontAttributeName: _badgeLabel.font}];
    CGFloat badgeWidth = textSize.width + badgePadding * 2.0;
    CGFloat maxWidth = self.bounds.size.width;
    if (badgeWidth > maxWidth) {
        badgeWidth = maxWidth;
    }
    _badgeLabel.frame = CGRectMake((self.bounds.size.width - badgeWidth) / 2.0,
                                   self.bounds.size.height - badgeHeight - bottomInset,
                                   badgeWidth, badgeHeight);
    CGFloat indicatorSide = MAX(_loadingIndicator.bounds.size.width, 20.0);
    CGFloat labelHeight = [_loadingLabel sizeThatFits:CGSizeMake(self.bounds.size.width, CGFLOAT_MAX)].height;
    CGFloat clusterHeight = indicatorSide + 6.0 + labelHeight;
    CGFloat clusterTop = (self.bounds.size.height - clusterHeight) / 2.0;
    _loadingIndicator.frame = CGRectMake((self.bounds.size.width - indicatorSide) / 2.0,
                                         clusterTop, indicatorSide, indicatorSide);
    _loadingLabel.frame = CGRectMake(0.0, clusterTop + indicatorSide + 6.0,
                                     self.bounds.size.width, labelHeight);
}

// Recalled-preview state: caller-supplied preview image, badge text and tap
// policy. With no archived local copy (presentedImage nil) and tappable NO the
// overlay switches its own user interaction off, so nothing on it is tappable
// (the host gestures underneath are disabled by
// QingFlashConvertSetCellGesturesEnabled anyway); otherwise taps reach
// convertedViewTapped:.
- (void)showRecalledPreview:(UIImage *)image badge:(NSString *)badge tappable:(BOOL)tappable msgID:(NSString *)msgID {
    _imageView.image = image;
    _badgeLabel.text = badge;
    self.presentedMsgID = msgID;
    self.presentedCanRetry = tappable;
    self.userInteractionEnabled = (self.presentedImage != nil || tappable);
    [self setNeedsLayout];
}

- (void)convertedViewTapped:(id)sender {
    if (self.presentedImage) {
        QingFlashConvertLog(@"overlay tapped, presenting local copy path=%@", self.presentedFilePath);
        QingPresentCapturedImage(self.presentedImage, self.presentedFilePath);
        return;
    }
    if (self.presentedMsgID.length && self.presentedCanRetry) {
        QingFlashConvertLog(@"overlay tapped, presenting recalled preview msg=%@", self.presentedMsgID);
        QingPresentRecalledPreview(_imageView.image, self.presentedMsgID, YES);
    }
}

@end

// ---------------------------------------------------------------------------
// Host gesture handling and converted look removal
// ---------------------------------------------------------------------------

// Recursively walks the cell's subview tree (depth cap 12). enabled == NO
// disables every UITapGestureRecognizer that is not ours — ours covers the
// converted overlay's own views and the unified status line's label — and
// marks it with the associated-object key; enabled == YES re-enables only the
// gestures this module disabled before (marker present) and clears the marker.
static void QingFlashConvertSetCellGesturesEnabled(UIView *rootView, BOOL enabled, NSInteger depth) {
    if (!rootView || depth > 12) {
        return;
    }
    // The unified status line (QingRecallGuard.h, included later) owns its
    // tap; its label class is looked up by name because the class is
    // defined after this file.
    static Class lineClass;
    static dispatch_once_t lineOnceToken;
    dispatch_once(&lineOnceToken, ^{
        lineClass = NSClassFromString(@"QingRecallLineLabel");
    });
    BOOL ours = [rootView isKindOfClass:[QingFlashConvertedView class]] ||
                (lineClass && [rootView isKindOfClass:lineClass]);
    for (UIGestureRecognizer *gesture in rootView.gestureRecognizers) {
        if (![gesture isKindOfClass:[UITapGestureRecognizer class]]) {
            continue;
        }
        if (enabled) {
            if (!objc_getAssociatedObject(gesture, &kQingFlashConvertGestureKey)) {
                continue;
            }
            objc_setAssociatedObject(gesture, &kQingFlashConvertGestureKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            gesture.enabled = YES;
        } else {
            if (ours || objc_getAssociatedObject(gesture, &kQingFlashConvertGestureKey)) {
                continue;
            }
            objc_setAssociatedObject(gesture, &kQingFlashConvertGestureKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            gesture.enabled = NO;
        }
    }
    for (UIView *subview in rootView.subviews) {
        QingFlashConvertSetCellGesturesEnabled(subview, enabled, depth + 1);
    }
}

// Removes this module's overlay from the cell (if any) and re-enables the host
// gestures we disabled. Called whenever the cell leaves the Ready state (reuse,
// failure) or has no reason to show a converted look.
static void QingFlashConvertRemoveConvertedLook(UITableViewCell *cell) {
    QingFlashConvertedView *overlay = objc_getAssociatedObject(cell, &kQingFlashConvertOverlayKey);
    if (overlay) {
        [overlay removeFromSuperview];
        objc_setAssociatedObject(cell, &kQingFlashConvertOverlayKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    QingFlashConvertSetCellGesturesEnabled(cell, YES, 0);
}

// Attaches (or refreshes) the loading-mode overlay on the cell and disables the
// host tap gestures while the conversion is in flight, so taps on the cell
// cannot re-trigger the host flow. Logs "converting look applied" the first
// time a given cell gets the loading look. Main thread only.
static void QingFlashConvertApplyLoadingLook(UITableViewCell *cell, NSString *msgId) {
    UIImageView *contentImageView = QingFlashPhotoContentImageViewOfCell(cell);
    if (!contentImageView) {
        return;
    }
    QingFlashConvertedView *overlay = objc_getAssociatedObject(cell, &kQingFlashConvertOverlayKey);
    if (!overlay) {
        QingFlashConvertLog(@"converting look applied msg=%@", msgId);
        overlay = [[QingFlashConvertedView alloc] initWithFrame:contentImageView.frame];
        objc_setAssociatedObject(cell, &kQingFlashConvertOverlayKey, overlay, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        [contentImageView.superview addSubview:overlay];
    }
    [overlay showLoadingWithCornerRadius:contentImageView.layer.cornerRadius];
    overlay.frame = contentImageView.frame;
    [contentImageView.superview bringSubviewToFront:overlay];
    QingFlashConvertSetCellGesturesEnabled(cell, NO, 0);
}

// ---------------------------------------------------------------------------
// Refreshing visible cells
// ---------------------------------------------------------------------------

// Recursive worker: finds UITableViews under rootView (depth cap 12) and calls
// setNeedsLayout on flash-photo cells whose message id matches msgId.
static void QingFlashConvertRefreshTableViewUnderView(UIView *rootView, NSString *msgId, NSInteger depth) {
    if (!rootView || depth > 12) {
        return;
    }
    if ([rootView isKindOfClass:[UITableView class]]) {
        UITableView *tableView = (UITableView *)rootView;
        Class cellClass = NSClassFromString(kQingFlashCellClassName);
        for (UITableViewCell *cell in tableView.visibleCells) {
            if (![cell isKindOfClass:cellClass]) {
                continue;
            }
            NSString *cellMsgId = QingFlashPhotoMessageIdOfCell(cell);
            if ([cellMsgId isEqualToString:msgId]) {
                [cell setNeedsLayout];
            }
        }
    }
    for (UIView *subview in rootView.subviews) {
        QingFlashConvertRefreshTableViewUnderView(subview, msgId, depth + 1);
    }
}

// Relayouts every visible flash-photo cell showing msgId, across all foreground
// UIWindowScene windows. Main thread only.
static void QingFlashConvertRefreshVisibleCells(NSString *msgId) {
    if (!msgId.length) {
        return;
    }
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
        if (![scene isKindOfClass:[UIWindowScene class]]) {
            continue;
        }
        UIWindowScene *windowScene = (UIWindowScene *)scene;
        BOOL foreground = (windowScene.activationState == UISceneActivationStateForegroundActive ||
                           windowScene.activationState == UISceneActivationStateForegroundInactive);
        if (!foreground) {
            continue;
        }
        for (UIWindow *window in windowScene.windows) {
            QingFlashConvertRefreshTableViewUnderView(window, msgId, 0);
        }
    }
}

// ---------------------------------------------------------------------------
// Downloading
// ---------------------------------------------------------------------------

// Downloads url for msgId through the capture module's generic fetch interface
// and archives it under the sanitized base name. No-op when the entry is already
// Ready or a download is already in flight. requestedAt is re-stamped at
// download start so the timeout sweep's window covers the download itself, not
// just the detail request that preceded it. Success -> Ready + cell refresh;
// failure -> Failed + cell refresh. The completion is guarded the same way as
// the direct detail fetch: only the latest attempt of this exact entry may act
// (the timeout sweep / retry paths bump the attempt counter to invalidate it).
static void QingFlashConvertStartDownload(NSString *msgId, NSString *imageURL) {
    if (!msgId.length || !imageURL.length) {
        return;
    }
    NSMutableDictionary *entries = QingFlashConvertEntries();
    QingFlashConvertEntry *entry = entries[msgId];
    if (!entry) {
        entry = [[QingFlashConvertEntry alloc] init];
        entry.state = QingFlashConvertStatePending;
        entry.attempts = 1;
        entry.requestedAt = [NSDate date].timeIntervalSince1970;
        entries[msgId] = entry;
    }
    if (entry.state == QingFlashConvertStateReady || entry.downloading) {
        return;
    }
    entry.imageURL = imageURL;
    entry.downloading = YES;
    entry.requestedAt = [NSDate date].timeIntervalSince1970;
    NSInteger attempt = entry.attempt;
    NSString *baseName = QingFlashPhotoSanitizedBaseName(msgId);
    if (!baseName) {
        entry.downloading = NO;
        QingFlashConvertLog(@"download skipped msg=%@: empty base name", msgId);
        return;
    }
    QingFlashConvertLog(@"download start msg=%@ base=%@ url=%@ headers=%lu", msgId, baseName, imageURL, (unsigned long)entry.requestHeaders.count);
    QingFetchFlashPhotoImage(imageURL, baseName, entry.requestHeaders, ^(UIImage *image, NSString *filePath) {
        // Only the latest download attempt for this exact entry may act.
        if (QingFlashConvertEntries()[msgId] != entry || entry.attempt != attempt) {
            return;
        }
        entry.downloading = NO;
        if (image) {
            entry.state = QingFlashConvertStateReady;
            entry.image = image;
            entry.preview = nil;
            entry.filePath = filePath;
            NSDictionary *attributes = filePath ? [[NSFileManager defaultManager] attributesOfItemAtPath:filePath error:NULL] : nil;
            QingFlashConvertLog(@"download ok msg=%@ bytes=%llu path=%@",
                                msgId, attributes ? attributes.fileSize : 0ULL, filePath);
        } else {
            entry.state = QingFlashConvertStateFailed;
            entry.imageURL = nil;
            QingFlashConvertLog(@"download failed msg=%@ url=%@", msgId, imageURL);
        }
        QingFlashConvertRefreshVisibleCells(msgId);
    });
}

// ---------------------------------------------------------------------------
// Direct detail fetch
// ---------------------------------------------------------------------------

// Readiness wait for QingFlashConvertStartDetailFetch: the archived photo
// descriptor (mediaID) or the captured API headers are not available yet. Keeps
// the entry Pending and re-polls through a cell refresh every
// kQingFlashConvertStartRetryDelay seconds (the layout pass then calls
// QingFlashConvertStartDetailFetch again). startWaitSince stamps the FIRST
// entry into the wait; once kQingFlashConvertStartRetryTimeout (wall-clock)
// has passed since that stamp, the entry fails WITHOUT retry (only the manual
// paths keep going) and the stamp is cleared. startRetries keeps counting the
// re-polls purely for the log line, which prints once per reason.
static void QingFlashConvertWaitForDetailReadiness(NSString *msgId, QingFlashConvertEntry *entry, NSString *reason) {
    NSTimeInterval now = [NSDate date].timeIntervalSince1970;
    if (entry.startWaitSince <= 0.0) {
        entry.startWaitSince = now;
    }
    entry.startRetries += 1;
    if (![reason isEqualToString:entry.startWaitReason]) {
        entry.startWaitReason = reason;
        QingFlashConvertLog(@"detail fetch waiting msg=%@ reason=%@ retries=%ld",
                            msgId, reason, (long)entry.startRetries);
    }
    if (now - entry.startWaitSince > kQingFlashConvertStartRetryTimeout) {
        entry.state = QingFlashConvertStateFailed;
        entry.attempts = kQingFlashConvertMaxAttempts;
        entry.startWaitSince = 0;
        QingFlashConvertLog(@"detail fetch gave up msg=%@ reason=%@ retries=%ld",
                            msgId, reason, (long)entry.startRetries);
        QingFlashConvertRefreshVisibleCells(msgId);
        return;
    }
    if (entry.startRetryScheduled) {
        return;
    }
    entry.startRetryScheduled = YES;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(kQingFlashConvertStartRetryDelay * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        entry.startRetryScheduled = NO;
        QingFlashConvertRefreshVisibleCells(msgId);
    });
}

// Issues the flash-photo detail request for msgId DIRECTLY through the capture
// module's QingFetchFlashPhotoDetail — no host UI is driven (2026-12-21 device
// evidence: driving the host viewer never produced a visible detail request).
// The mediaID comes from the newest archived type-9 photo descriptor
// (QingPhotoDescriptorForMessage). Guards: Pending state, nothing in flight,
// and no readiness re-poll already queued (layout bursts must not re-query the
// descriptor store; only the 0.5 s timer's refresh re-checks readiness). The
// entry's attempt counter invalidates completions that arrive after a newer
// request was issued (retry, timeout sweep). Success hands image_url to
// QingFlashConvertStartDownload; a detail error other than "headers not
// captured yet" fails the entry (recalled messages without retry — their only
// retry is the manual overlay tap). Give-up on the readiness wait is
// wall-clock (kQingFlashConvertStartRetryTimeout).
static void QingFlashConvertStartDetailFetch(NSString *msgId, QingFlashConvertEntry *entry) {
    if (entry.state != QingFlashConvertStatePending || entry.fetching) {
        return;
    }
    if (entry.startRetryScheduled) {
        return;
    }
    NSDictionary *descriptor = QingPhotoDescriptorForMessage(msgId, 9);
    NSString *mediaID = descriptor[@"mediaID"] ?: descriptor[@"mediaId"];
    if (!mediaID.length) {
        QingFlashConvertWaitForDetailReadiness(msgId, entry, @"descriptor");
        return;
    }
    entry.fetching = YES;
    entry.attempt += 1;
    NSInteger attempt = entry.attempt;
    entry.requestedAt = [NSDate date].timeIntervalSince1970;
    QingFlashConvertLog(@"detail fetch start msg=%@ media=%@ descriptorKeys=%@",
                        msgId, mediaID, [descriptor.allKeys sortedArrayUsingSelector:@selector(compare:)]);
    QingFetchFlashPhotoDetail(mediaID, msgId, ^(NSString *imageURL, NSDictionary<NSString *, NSString *> *requestHeaders, NSError *error) {
        // Only the latest request for this exact entry may act on the callback.
        if (QingFlashConvertEntries()[msgId] != entry || entry.attempt != attempt) {
            return;
        }
        entry.fetching = NO;
        if (error.code == QingFlashPhotoDetailErrorNoHeaders) {
            QingFlashConvertWaitForDetailReadiness(msgId, entry, @"headers");
            return;
        }
        if (imageURL.length) {
            entry.requestHeaders = requestHeaders;
            QingFlashConvertLog(@"detail fetch ok msg=%@ image_url=%@", msgId, imageURL);
            QingFlashConvertStartDownload(msgId, imageURL);
            return;
        }
        QingFlashConvertLog(@"detail fetch failed msg=%@ code=%ld %@", msgId, (long)error.code, error);
        entry.state = QingFlashConvertStateFailed;
        if (QingRecallGuardKeptContains(msgId)) {
            // Recalled flash photos never auto-retry; only the manual overlay
            // tap (retry notification) may start them again.
            entry.attempts = kQingFlashConvertMaxAttempts;
        }
        QingFlashConvertRefreshVisibleCells(msgId);
    });
}

// ---------------------------------------------------------------------------
// Arrival trigger (inbox monitor -> immediate fetch, cell-independent)
// ---------------------------------------------------------------------------

// First-sight local-archive lookup shared by the cell layout path (ApplyLook's
// no-entry branch) and the arrival path (QingFlashConvertOnIncomingFlashPhoto,
// which passes cell == nil). Files a Restoring entry (attempts = 1), reads the
// QingPhotoStore archive on a global queue, falls back to the capture module's
// flash-photo archive file (writing the hit back into QingPhotoStore), then on
// the main thread flips the entry to Ready — or to Pending and starts the
// direct detail fetch right away, so the arrival path never waits for a cell
// layout. The background block only touches files/SQLite; the entry table is
// read and mutated on the main thread only. The main-thread callback guards on
// entry identity + Restoring state + no download in flight (a timeout-sweep or
// retry mutation in between invalidates this lookup), logs "local lookup" once,
// re-layouts only a cell that still shows this message, and lets
// QingFlashConvertStartDetailFetch's fetching / startRetryScheduled guards
// dedupe against ApplyLook's Pending branch — no extra dedupe here.
static void QingFlashConvertStartLocalLookup(NSString *msgId, UITableViewCell *cell) {
    QingFlashConvertEntry *restoring = [[QingFlashConvertEntry alloc] init];
    restoring.state = QingFlashConvertStateRestoring;
    restoring.attempts = 1;
    QingFlashConvertEntries()[msgId] = restoring;
    NSString *baseName = QingFlashPhotoSanitizedBaseName(msgId);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSData *bytes = QingPhotoRead(baseName, YES);
        UIImage *image = bytes.length ? [UIImage imageWithData:bytes] : nil;
        NSString *path = nil;
        if (!image) {
            path = QingFlashPhotoArchivedPath(baseName);
            bytes = path ? [NSData dataWithContentsOfFile:path] : nil;
            image = bytes.length ? [UIImage imageWithData:bytes] : nil;
            if (image) QingPhotoWrite(baseName, bytes, YES, nil);
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            if (QingFlashConvertEntries()[msgId] != restoring ||
                restoring.state != QingFlashConvertStateRestoring || restoring.downloading) return;
            restoring.state = image ? QingFlashConvertStateReady : QingFlashConvertStatePending;
            restoring.image = image;
            restoring.filePath = path;
            QingFlashConvertLog(@"local lookup msg=%@ found=%d path=%@", msgId, image != nil, path);
            if (cell && [QingFlashPhotoMessageIdOfCell(cell) isEqualToString:msgId]) [cell setNeedsLayout];
            QingFlashConvertRefreshVisibleCells(msgId);
            if (restoring.state == QingFlashConvertStatePending) {
                QingFlashConvertStartDetailFetch(msgId, restoring);
            }
        });
    });
}

// Called on the main thread when the inbox monitor archives a NEW incoming
// flash-photo descriptor: starts the direct detail fetch immediately, before
// the conversation is ever opened and before the sender can recall.
static void QingFlashConvertOnIncomingFlashPhoto(NSString *msgId) {
    if (!msgId.length) {
        return;
    }
    QingFlashConvertEntry *entry = QingFlashConvertEntries()[msgId];
    if (entry) {
        // Already tracked: only an idle Pending entry gets a nudge (a waiting
        // re-poll may not be scheduled yet); Restoring (lookup in flight),
        // fetching/downloading, Ready and Failed keep their own flow.
        if (entry.state == QingFlashConvertStatePending && !entry.fetching) {
            QingFlashConvertStartDetailFetch(msgId, entry);
        }
        return;
    }
    QingFlashConvertLog(@"arrival fetch msg=%@", msgId);
    // Same first-sight flow as the cell layout path, minus the cell: the
    // lookup callback lands Ready on a local archive, otherwise Pending plus
    // an immediate direct detail fetch. An already-recalled message is handled
    // like any other — whether the server still serves its detail is decided
    // by the server, not pre-judged here.
    QingFlashConvertStartLocalLookup(msgId, nil);
}

// ---------------------------------------------------------------------------
// Network-layer fallback (kQingFlashPhotoURLCapturedNotification)
// ---------------------------------------------------------------------------

// Attributes a captured image url to an entry, in order:
//   1. by=query – the request URL's msg_id query parameter (device-verified:
//                  the detail request is a GET with msg_id in the query); no
//                  entry required and no state restriction — the download
//                  start files a missing entry and Ready short-circuits;
//   2. by=url    – otherwise the request URL string contains a tracked msgId
//                  whose entry is not Ready yet;
//   3. by=manual – otherwise a query msg_id naming a tracked recalled entry;
//   4. by=body   – otherwise, the request body contains a Pending msgId;
//   5. by=single – neither url nor body available and exactly one Pending
//                  entry with its direct detail fetch in flight.
// Unmatched urls are logged and dropped. This stays wired as a free fallback:
// whenever the host itself sends a detail request for a tracked message (e.g.
// the user manually opens the native viewer after the conversion finally
// failed), the network capture still hands the image_url over here. 2026-12-21
// device log: one such handover was wasted — the host viewer's request
// arrived while the entry was already Failed and by=url only accepted
// Pending, hence the entry-free by=query match above.
static void QingFlashConvertConsumeCapturedURL(NSDictionary *userInfo) {
    NSString *imageURL = userInfo[kQingFlashPhotoImageURLKey];
    if (!imageURL.length) {
        QingFlashConvertLog(@"url captured unmatched: no image url in userInfo");
        return;
    }
    NSString *requestURL = userInfo[kQingFlashPhotoRequestURLKey];
    NSString *requestBody = userInfo[kQingFlashPhotoRequestBodyKey];
    NSMutableDictionary *entries = QingFlashConvertEntries();
    NSString *matchedMsgId = nil;
    NSString *matchedBy = nil;
    if (!matchedMsgId && requestURL.length) {
        for (NSURLQueryItem *part in [NSURLComponents componentsWithString:requestURL].queryItems) {
            if ([part.name isEqualToString:@"msg_id"] && part.value.length) {
                matchedMsgId = part.value;
                matchedBy = @"query";
                break;
            }
        }
    }
    if (!matchedMsgId && requestURL.length) {
        for (NSString *msgId in entries) {
            QingFlashConvertEntry *entry = entries[msgId];
            if (entry.state != QingFlashConvertStateReady && [requestURL containsString:msgId]) {
                matchedMsgId = msgId;
                matchedBy = @"url";
                break;
            }
        }
    }
    // The host may answer a later manual tap after a previous attempt failed.
    if (!matchedMsgId && requestURL.length) {
        for (NSURLQueryItem *part in [NSURLComponents componentsWithString:requestURL].queryItems) {
            NSString *key = part.value;
            if ([part.name isEqualToString:@"msg_id"] && key.length && entries[key] && QingRecallGuardKeptContains(key)) {
                matchedMsgId = key;
                matchedBy = @"manual";
                break;
            }
        }
    }
    if (!matchedMsgId && !requestURL.length && requestBody.length) {
        for (NSString *msgId in entries) {
            QingFlashConvertEntry *entry = entries[msgId];
            if (entry.state == QingFlashConvertStatePending && [requestBody containsString:msgId]) {
                matchedMsgId = msgId;
                matchedBy = @"body";
                break;
            }
        }
    }
    if (!matchedMsgId && !requestURL.length && !requestBody.length) {
        NSMutableArray<NSString *> *pendingMsgIds = [NSMutableArray array];
        for (NSString *msgId in entries) {
            QingFlashConvertEntry *entry = entries[msgId];
            if (entry.state == QingFlashConvertStatePending && entry.fetching) {
                [pendingMsgIds addObject:msgId];
            }
        }
        if (pendingMsgIds.count == 1) {
            matchedMsgId = pendingMsgIds.firstObject;
            matchedBy = @"single";
        }
    }
    if (!matchedMsgId) {
        QingFlashConvertLog(@"url captured unmatched url=%@", imageURL);
        return;
    }
    // Remember the detail request's headers: the image download replays them
    // against the authenticated private CDN path.
    QingFlashConvertEntry *matchedEntry = entries[matchedMsgId];
    matchedEntry.requestHeaders = userInfo[kQingFlashPhotoRequestHeadersKey];
    QingFlashConvertLog(@"url captured matched msg=%@ by=%@ url=%@", matchedMsgId, matchedBy, imageURL);
    QingFlashConvertStartDownload(matchedMsgId, imageURL);
}

// ---------------------------------------------------------------------------
// Timeout sweep
// ---------------------------------------------------------------------------

// Timeout sweep for Pending entries with work in flight (every
// kQingFlashConvertSweepInterval seconds, main thread): when a direct fetch or
// a download has been running longer than kQingFlashConvertTimeout since
// requestedAt (the stamp of the last issued request), the entry fails — the
// attempt bump invalidates the queued completion. Retries are decided by the
// layout pass afterwards (auto for regular messages, manual tap only for
// recalled ones).
static void QingFlashConvertSweepTimedOut(void) {
    @try {
        NSTimeInterval now = [NSDate date].timeIntervalSince1970;
        NSMutableDictionary *entries = QingFlashConvertEntries();
        NSMutableArray<NSString *> *timedOutMsgIds = [NSMutableArray array];
        for (NSString *msgId in entries) {
            QingFlashConvertEntry *entry = entries[msgId];
            if (entry.state != QingFlashConvertStatePending || entry.requestedAt <= 0.0 ||
                (!entry.fetching && !entry.downloading)) {
                continue;
            }
            if (now - entry.requestedAt > kQingFlashConvertTimeout) {
                [timedOutMsgIds addObject:msgId];
            }
        }
        for (NSString *msgId in timedOutMsgIds) {
            QingFlashConvertEntry *entry = entries[msgId];
            entry.attempt += 1;
            entry.fetching = NO;
            entry.downloading = NO;
            entry.state = QingFlashConvertStateFailed;
            QingFlashConvertLog(@"conversion timed out msg=%@", msgId);
            QingFlashConvertRefreshVisibleCells(msgId);
        }
    }
    @catch (NSException *exception) {
        QingFlashConvertLog(@"timeout sweep exception: %@", exception);
    }
}

// ---------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------

// Hook for -[UINavigationController pushViewController:animated:]. The module no
// longer drives any host UI, so the host flash-photo viewer is never pushed for
// messages this module tracks — the direct detail fetch owns the conversion and
// the viewer carries no image url at push time anyway. Three cases:
//   - recalled flash photo: the push is ALWAYS blocked (the host viewer's own
//     detail request fails for a recalled photo and it would show "网络连接
//     断开"); the archived image / local preview is shown through the capture
//     module's overlay instead, and QingFlashPhotoNoteViewerIntercepted keeps
//     the report-block window open (the viewer object would otherwise post the
//     inferred "as viewed" report behind our back);
//   - entry in final failure (Failed with attempts exhausted): passes through —
//     a manual tap opens the original viewer per host behavior; this branch
//     does not extend the report-block window either;
//   - any other tracked entry: blocked; the report-block window is extended.
// No entry at all (e.g. own outgoing flash photos) passes through untouched.
static void QingHookPushViewController(id self, SEL _cmd, UIViewController *viewController, BOOL animated) {
    BOOL handled = NO;
    @try {
        if (viewController && [viewController isKindOfClass:NSClassFromString(kQingFlashViewControllerClassName)]) {
            NSString *msgId = QingFlashPhotoMessageIdOfViewController(viewController);
            QingFlashConvertEntry *entry = msgId.length ? QingFlashConvertEntries()[msgId] : nil;
            if (QingRecallGuardKeptContains(msgId)) {
                // Never let the host viewer open for a recalled flash photo.
                handled = YES;
                QingFlashPhotoNoteViewerIntercepted();
                QingFlashConvertLog(@"recalled preview tapped msg=%@ state=%ld, host viewer blocked",
                                    msgId, (long)(entry ? entry.state : QingFlashConvertStateFailed));
                if (entry && entry.state == QingFlashConvertStateReady && entry.image) {
                    QingPresentCapturedImage(entry.image, entry.filePath);
                } else {
                    QingPresentRecalledPreview(entry.preview, msgId, YES);
                }
            } else if (entry && entry.state == QingFlashConvertStateFailed && entry.attempts >= kQingFlashConvertMaxAttempts) {
                // Final failure: let the manual tap open the original viewer.
                QingFlashConvertLog(@"viewer passthrough msg=%@ (final failure), opening original viewer", msgId);
            } else if (entry) {
                // Extend the capture module's report-block window: the viewer
                // object would otherwise post the inferred "as viewed" report.
                handled = YES;
                QingFlashPhotoNoteViewerIntercepted();
                QingFlashConvertLog(@"viewer blocked msg=%@ state=%ld, direct fetch in charge",
                                    msgId, (long)entry.state);
            }
        }
    }
    @catch (NSException *exception) {
        QingFlashConvertLog(@"push hook exception: %@", exception);
    }
    if (!handled && QingOrigPushViewController) {
        QingOrigPushViewController(self, _cmd, viewController, animated);
    }
}

// Applies the converted look to a flash-photo cell. Runs on every layout pass;
// idempotent. Recalled flash photos (whose entry is not Ready yet) show the
// local preview overlay and drive the direct fetch from here. Other waiting
// states (Restoring/Pending) show the loading placeholder and (re)start the
// direct detail fetch, Ready shows the image, final failure restores the host
// look.
static void QingFlashConvertApplyLook(UITableViewCell *cell) {
    NSString *msgId = QingFlashPhotoMessageIdOfCell(cell);
    if (!msgId.length) {
        QingFlashConvertLogUndecodableCellMsgId(cell);
        return;
    }
    NSMutableDictionary *entries = QingFlashConvertEntries();
    QingFlashConvertEntry *entry = entries[msgId];

    BOOL recalled = QingRecallGuardKeptContains(msgId);
    if (!entry) {
        QingFlashConvertRemoveConvertedLook(cell);
        if (!recalled) QingFlashConvertApplyLoadingLook(cell, msgId);
        QingFlashConvertStartLocalLookup(msgId, cell);
        return;
    }
    if (recalled && entry.state != QingFlashConvertStateReady) {
        UIImageView *bubble = QingFlashPhotoContentImageViewOfCell(cell);
        if (!entry.preview) entry.preview = QingPhotoPreview(QingRecallPreviewHash(cell));
        if (!bubble.superview) {
            return;
        }
        if (!entry.preview) {
            // The descriptor (its thumbHash) is not in the store yet, and
            // nothing else would re-layout this cell once it lands, so keep
            // the flow alive from here: the readiness wait re-polls every
            // 0.5 s until the descriptor arrives or the 20 s cap fails the
            // entry. Pending entries only — a Restoring entry must keep its
            // state until the local lookup completes, and that completion
            // refreshes the cell by itself.
            QingFlashConvertRemoveConvertedLook(cell);
            if (entry.state == QingFlashConvertStatePending) {
                QingFlashConvertWaitForDetailReadiness(msgId, entry, @"descriptor");
            }
            return;
        }
        // Disable the host gestures: the overlay owns every tap now. A tap on
        // the failed overlay retries through QingPresentRecalledPreview, and
        // the push hook keeps the host viewer closed for recalled photos
        // anyway.
        QingFlashConvertSetCellGesturesEnabled(cell, NO, 0);
        QingFlashConvertedView *overlay = objc_getAssociatedObject(cell, &kQingFlashConvertOverlayKey);
        if (!overlay) {
            overlay = [[QingFlashConvertedView alloc] initWithFrame:bubble.frame];
            objc_setAssociatedObject(cell, &kQingFlashConvertOverlayKey, overlay, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        }
        if (overlay.superview != bubble.superview) [bubble.superview addSubview:overlay];
        overlay.frame = bubble.frame;
        [overlay showImage:nil filePath:nil cornerRadius:bubble.layer.cornerRadius];
        if (entry.state == QingFlashConvertStatePending) {
            // A recalled flash photo auto-tries one direct fetch on its first
            // layout; while it waits for the descriptor / runs, show progress.
            // The log prints only before this attempt's first request goes out
            // (requestedAt is 0 until then; the retry observer resets it to 0).
            if (!entry.fetching && entry.requestedAt <= 0) {
                QingFlashConvertLog(@"recalled auto fetch msg=%@", msgId);
            }
            if (!entry.fetching) {
                QingFlashConvertStartDetailFetch(msgId, entry);
            }
            [overlay showRecalledPreview:entry.preview badge:@"已拦截撤回 · 获取原图中…" tappable:NO msgID:msgId];
        } else if (entry.state == QingFlashConvertStateRestoring) {
            [overlay showRecalledPreview:entry.preview badge:@"已拦截撤回" tappable:NO msgID:msgId];
        } else {
            // Failed: tapping the overlay opens the manual retry flow (the
            // entry stays Failed with attempts exhausted — no auto retry).
            [overlay showRecalledPreview:entry.preview badge:@"已拦截撤回 · 点击查看" tappable:YES msgID:msgId];
        }
        [bubble.superview bringSubviewToFront:overlay];
        return;
    }

    switch (entry.state) {
        case QingFlashConvertStateRestoring:
        case QingFlashConvertStatePending: {
            // Loading placeholder while waiting; host taps stay disabled so the
            // user cannot re-trigger the host flow mid-conversion.
            QingFlashConvertApplyLoadingLook(cell, msgId);
            QingFlashConvertStartDetailFetch(msgId, entry);
            break;
        }
        case QingFlashConvertStateFailed: {
            if (entry.attempts < kQingFlashConvertMaxAttempts) {
                entry.attempts += 1;
                entry.state = QingFlashConvertStatePending;
                entry.requestedAt = [NSDate date].timeIntervalSince1970;
                entry.startRetries = 0;
                entry.startWaitSince = 0;
                entry.startWaitReason = nil;
                QingFlashConvertLog(@"retry msg=%@ attempt=%ld", msgId, (long)entry.attempts);
                QingFlashConvertStartDetailFetch(msgId, entry);
            } else {
                // Final failure: remove the overlay and restore the host look.
                QingFlashConvertRemoveConvertedLook(cell);
            }
            break;
        }
        case QingFlashConvertStateReady: {
            UIImageView *contentImageView = QingFlashPhotoContentImageViewOfCell(cell);
            if (!contentImageView) {
                break;
            }
            QingFlashConvertedView *overlay = objc_getAssociatedObject(cell, &kQingFlashConvertOverlayKey);
            if (!overlay) {
                overlay = [[QingFlashConvertedView alloc] initWithFrame:contentImageView.frame];
                objc_setAssociatedObject(cell, &kQingFlashConvertOverlayKey, overlay, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
                [contentImageView.superview addSubview:overlay];
            }
            if (overlay.mode != QingFlashConvertedViewModeImage) {
                QingFlashConvertLog(@"converted look applied msg=%@", msgId);
            }
            [overlay showImage:entry.image filePath:entry.filePath cornerRadius:contentImageView.layer.cornerRadius];
            if (recalled) {
                if (!entry.preview) {
                    CGFloat side = MAX(entry.image.size.width, entry.image.size.height);
                    CGFloat ratio = side > 0 ? MIN(1.0, 240.0 / side) : 1;
                    CGSize size = CGSizeMake(MAX(1, round(entry.image.size.width * ratio)),
                                             MAX(1, round(entry.image.size.height * ratio)));
                    UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
                    format.scale = 1;
                    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
                    entry.preview = [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
                        (void)context;
                        [entry.image drawInRect:(CGRect){CGPointZero, size}];
                    }];
                }
                [overlay showRecalledPreview:entry.preview badge:@"已拦截撤回 · 查看原图" tappable:YES msgID:msgId];
            }
            overlay.frame = contentImageView.frame;
            [contentImageView.superview bringSubviewToFront:overlay];
            QingFlashConvertSetCellGesturesEnabled(cell, NO, 0);
            break;
        }
    }
}

// Hook body for the added -layoutSubviews override: original first, then the
// conversion look and the unified gray status line (QingRecallGuardApplyBadge
// re-derives its text/action from the flash entry's current state on every
// layout pass), exceptions contained.
static void QingHookFlashCellLayoutSubviews(id self, SEL _cmd) {
    if (QingOrigFlashCellLayoutSubviews) {
        QingOrigFlashCellLayoutSubviews(self, _cmd);
    }
    @try {
        QingFlashConvertApplyLook((UITableViewCell *)self);
        QingRecallGuardApplyBadge((UITableViewCell *)self);
    }
    @catch (NSException *exception) {
        QingFlashConvertLog(@"apply look exception cell=%p: %@", self, exception);
    }
}

// ---------------------------------------------------------------------------
// Hook installation (pure ObjC runtime, no Substrate/Logos)
// ---------------------------------------------------------------------------

// Adds a layoutSubviews override on the flash-photo cell class. The cell does
// not implement layoutSubviews itself, so the inherited method (usually
// UITableViewCell's) is resolved, its IMP saved as the original, and the
// override added with class_addMethod. The inherited method is never touched
// with method_setImplementation (that would patch UITableViewCell).
static BOOL QingInstallFlashCellLayoutHook(void) {
    Class cellClass = NSClassFromString(kQingFlashCellClassName);
    if (!cellClass) {
        QingFlashConvertLog(@"cell class %@ not found, layout hook skipped", kQingFlashCellClassName);
        return NO;
    }
    Method inheritedMethod = class_getInstanceMethod(cellClass, @selector(layoutSubviews));
    if (!inheritedMethod) {
        QingFlashConvertLog(@"layoutSubviews not found on %@, layout hook skipped", cellClass);
        return NO;
    }
    QingOrigFlashCellLayoutSubviews = (void (*)(id, SEL))method_getImplementation(inheritedMethod);
    BOOL added = class_addMethod(cellClass, @selector(layoutSubviews),
                                 (IMP)QingHookFlashCellLayoutSubviews,
                                 method_getTypeEncoding(inheritedMethod));
    if (!added) {
        QingOrigFlashCellLayoutSubviews = nil;
        QingFlashConvertLog(@"class_addMethod layoutSubviews failed on %@, layout hook skipped", cellClass);
        return NO;
    }
    return YES;
}

// Installs the push hook on UINavigationController via the capture module's
// replace helper; reports success through QingPushHookInstalled.
static void QingInstallPushHook(void) {
    IMP originalIMP = QingReplaceInstanceImplementation([UINavigationController class],
                                                        @selector(pushViewController:animated:),
                                                        (IMP)QingHookPushViewController);
    if (!originalIMP) {
        QingFlashConvertLog(@"pushViewController:animated: not found, push hook skipped");
        return;
    }
    QingOrigPushViewController = (void (*)(id, SEL, UIViewController *, BOOL))originalIMP;
    QingPushHookInstalled = YES;
}

// Resolves the flash-photo cell class (it may not be loaded yet when the dylib
// constructor runs) and installs the layoutSubviews override, mirroring the
// Alamofire class retry in QingFlashPhotoCapture.h: up to
// kQingFlashConvertInstallAttempts retries, kQingFlashConvertInstallRetryDelay
// apart, on the main queue. The final "convert hooks installed" summary is
// printed exactly once, when the retry succeeds or gives up.
static void QingInstallFlashCellLayoutHookWithRetry(void) {
    static NSInteger retryCount = 0;
    if (QingInstallFlashCellLayoutHook()) {
        QingFlashConvertLog(@"convert hooks installed cell=%d push=%d", 1, (int)QingPushHookInstalled);
        return;
    }
    if (retryCount >= kQingFlashConvertInstallAttempts) {
        QingFlashConvertLog(@"cell class %@ not found after %ld retries, give up",
                            kQingFlashCellClassName, (long)retryCount);
        QingFlashConvertLog(@"convert hooks installed cell=%d push=%d", 0, (int)QingPushHookInstalled);
        return;
    }
    retryCount += 1;
    QingFlashConvertLog(@"cell class %@ not found (retry %ld/%ld in %.1fs)",
                        kQingFlashCellClassName,
                        (long)retryCount, (long)kQingFlashConvertInstallAttempts,
                        kQingFlashConvertInstallRetryDelay);
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(kQingFlashConvertInstallRetryDelay * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        QingInstallFlashCellLayoutHookWithRetry();
    });
}

// Starts the timeout sweep timer on the main run loop (NSRunLoopCommonModes).
// The run loop retains the scheduled timer; no extra reference is kept.
static void QingFlashConvertStartTimeoutTimer(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        NSTimer *timer = [NSTimer timerWithTimeInterval:kQingFlashConvertSweepInterval
                                                 repeats:YES
                                                   block:^(__unused NSTimer *firedTimer) {
            QingFlashConvertSweepTimedOut();
        }];
        [[NSRunLoop mainRunLoop] addTimer:timer forMode:NSRunLoopCommonModes];
    });
}

// Single public entry point. Idempotent: safe to call multiple times; the dylib
// constructor calls it once after QingInstallFlashPhotoCaptureHooks(). Registers
// the network-capture and manual-retry observers, installs the push hook and the
// timeout sweep immediately, and installs the layout override as soon as the
// flash-photo cell class resolves (with retries). The "convert hooks installed
// cell=%d push=%d" summary reflects the final result and is printed once.
static void QingInstallFlashPhotoConvertHooks(void) {
#if QING_FLASH_PHOTO_CONVERT_ENABLED
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            QingFlashConvertObserverToken = [[NSNotificationCenter defaultCenter]
                                             addObserverForName:kQingFlashPhotoURLCapturedNotification
                                             object:nil
                                             queue:nil
                                             usingBlock:^(NSNotification *notification) {
                NSDictionary *userInfo = notification.userInfo;
                dispatch_async(dispatch_get_main_queue(), ^{
                    QingFlashConvertConsumeCapturedURL(userInfo);
                });
            }];
            // Manual retry for recalled flash photos: the capture module posts
            // this when the user taps "retry" on a recalled-preview overlay.
            // Re-arms the entry for one more direct detail fetch; the attempt
            // bump invalidates any still-queued completion from before.
            QingFlashConvertObserverToken = [[NSNotificationCenter defaultCenter]
                                             addObserverForName:kQingFlashPhotoRetryRequestedNotification
                                             object:nil
                                             queue:nil
                                             usingBlock:^(NSNotification *notification) {
                NSString *retryMsgId = notification.userInfo[kQingFlashPhotoMsgIDKey];
                dispatch_async(dispatch_get_main_queue(), ^{
                    if (!retryMsgId.length) {
                        return;
                    }
                    QingFlashConvertEntry *entry = QingFlashConvertEntries()[retryMsgId];
                    if (!entry || entry.state != QingFlashConvertStateFailed) {
                        return;
                    }
                    QingFlashConvertLog(@"retry requested msg=%@", retryMsgId);
                    entry.state = QingFlashConvertStatePending;
                    entry.attempts = 1;
                    entry.requestedAt = 0;
                    entry.startRetries = 0;
                    entry.startWaitSince = 0;
                    entry.startWaitReason = nil;
                    entry.attempt += 1;
                    QingFlashConvertRefreshVisibleCells(retryMsgId);
                });
            }];
        }
        @catch (NSException *exception) {
            QingFlashConvertLog(@"observer install exception: %@", exception);
        }
        // The push hook and the timeout sweep install immediately; the layout
        // override waits for the cell class to resolve (retry loop below).
        // Migrate older archives without opening their conversations. A filename
        // without a message UUID cannot be safely linked to a particular flash.
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            NSString *directory = QingFlashPhotoArchiveDirectory();
            if (!directory.length) return;
            NSArray<NSString *> *files = [[NSFileManager defaultManager] contentsOfDirectoryAtPath:directory error:NULL];
            for (NSString *file in files) {
                @autoreleasepool {
                    NSString *msgId = file.stringByDeletingPathExtension;
                    if (![[NSUUID alloc] initWithUUIDString:msgId] || QingPhotoHasOriginal(msgId)) continue;
                    NSData *bytes = [NSData dataWithContentsOfFile:[directory stringByAppendingPathComponent:file]];
                    if (bytes.length && [UIImage imageWithData:bytes]) QingPhotoWrite(msgId, bytes, YES, nil);
                }
            }
        });
        QingInstallPushHook();
        QingFlashConvertStartTimeoutTimer();
        QingInstallFlashCellLayoutHookWithRetry();
    });
#else
    QingFlashConvertLog(@"convert disabled by QING_FLASH_PHOTO_CONVERT_ENABLED, skip install");
#endif
}
