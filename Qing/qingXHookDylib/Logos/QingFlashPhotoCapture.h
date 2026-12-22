//
//  QingFlashPhotoCapture.h
//
//  QingXHook red-team PoC module for Qing iOS 1.7.4. This module owns the
//  network-layer side of the flash-photo feature: it recognizes the flash-photo
//  detail API response, captures the image_url it carries and publishes it as
//  kQingFlashPhotoURLCapturedNotification, harvests the host's outgoing API
//  request headers (QingHarvestedAPIHeaders) and issues the flash-photo detail
//  request directly (QingFetchFlashPhotoDetail) for QingFlashPhotoConvert.h,
//  downloads and archives images through the generic QingFetchFlashPhotoImage
//  interface, and shows the viewer overlay.
//  The "convert received flash photos into inline images" flow lives in the
//  sibling QingFlashPhotoConvert.h, which consumes captured urls and reuses the
//  fetch / archive lookup / overlay helpers defined here.
//
//  2026-12-21: the direct detail request is signed before send by the HOST's
//  own signer — QingHostApplySignature bridges to
//  QNetworkClient.applySignature(to:) on QNetworkClient.shared, which writes
//  X-Date / X-Nonce / X-Signature itself (replaying headers harvested from
//  other requests always returned HTTP 400: the signature covers the request
//  target). If anything misbehaves on device, set QING_HOST_SIGNATURE_ENABLED
//  to 0 first: direct detail requests are then sent unsigned (HTTP 400 like
//  before) and no host Swift code is ever called from this module.
//  2026-12-21 lesson: dlsym on Darwin prepends the underscore itself — Swift
//  names must be passed WITHOUT it ("$s…"), even though nm and the symbol
//  table show "_$s…". Symbols (nm spelling) and unslid offsets to re-verify
//  when the app bundle changes:
//    _$s8QNetwork0A6ClientC6sharedACvgZ                    QNetwork  +0x1e480
//    _$s8QNetwork0A6ClientC14applySignature2toy10Foundation10URLRequestVz_tF
//                                                          QNetwork  +0x1f9dc
//    _$s10Foundation10URLRequestVMa                        Foundation (dlsym only)
//
//  Host facts this module is built on (verified in advance — do not re-research):
//  - Flash photo detail endpoint: https://api.qing2000.com/v2/api/chat/msg/flash-photo
//    (Moya target multi-payload labels 9/10; both cases share this path). The host
//    production base URL is https://api.qing2000.com.
//  - Response JSON shape:
//    { "code": Int, "msg": String,
//      "data": { "image_url": String, "remain_view_count": Int, "view_duration": Int },
//      "extra": {...} }
//  - Networking stack: Moya -> Alamofire 5.10.2 -> NSURLSession. Every task delegate
//    callback passes through the ObjC-visible methods of the runtime class
//    _TtC9Alamofire15SessionDelegate (Swift Alamofire.SessionDelegate):
//      URLSession:dataTask:didReceiveResponse:completionHandler:
//      URLSession:dataTask:didReceiveData:
//      URLSession:task:didCompleteWithError:
//  - Host Info.plist already contains NSPhotoLibraryAddUsageDescription, so the
//    add-only photo library prompt works without touching the host bundle.
//
//  Single-include header: it contains one @implementation, so include it from
//  exactly one Objective-C++ (.mm) translation unit of the injected dylib. All C
//  symbols are `static`; the only global symbol added is the ObjC class.
//  Designed for ARC + modules; #import <Photos/Photos.h> auto-links Photos.
//
//  No third-party libraries, no Logos / CydiaSubstrate / fishhook — pure
//  Objective-C runtime swizzling. Every hook body is wrapped in @try/@catch so
//  the host can never crash here and the original implementation is never
//  swallowed.
//

#pragma once

#import <UIKit/UIKit.h>
#import <Photos/Photos.h>
#import <objc/runtime.h>
#import <objc/message.h>
#import <dlfcn.h>
#import <mach/mach.h>
#import <mach-o/dyld.h>
#import <string.h>

// ---------------------------------------------------------------------------
// Switch and constants
// ---------------------------------------------------------------------------

// Module kill switch. Set to 0 to make the install entry point a no-op.
#define QING_FLASH_PHOTO_CAPTURE_ENABLED 1
// Kill switch for the HOST signer bridge (QingHostApplySignature -> the host's
// QNetworkClient.applySignature(to:)). Set to 0 to leave direct detail requests
// unsigned — they will then be rejected with HTTP 400 like before, but no host
// Swift code is ever called from this module.
#define QING_HOST_SIGNATURE_ENABLED 1
#import "QingPhotoStore.h"

static NSString *const kQingFlashPhotoLogTag = @"[qingXHook][FlashPhoto]";
static NSString *const kQingFlashPhotoRequestPath = @"/v2/api/chat/msg/flash-photo";
// Runtime name of Swift Alamofire.SessionDelegate (Moya -> Alamofire 5.10.2 host fact).
static NSString *const kQingFlashPhotoSessionDelegateClass = @"_TtC9Alamofire15SessionDelegate";
// When the Alamofire class is not loaded yet at constructor time, retry on the
// main queue at most this many times, kQingFlashPhotoInstallRetryDelay apart.
static const NSInteger kQingFlashPhotoInstallAttempts = 5;
static const NSTimeInterval kQingFlashPhotoInstallRetryDelay = 2.0;
// One final resume-subclass scan happens this long after install, on the main
// queue: CFNetwork's concrete NSURLSessionTask subclasses can register even
// later than the Alamofire SessionDelegate class and all install retry rounds.
static const NSTimeInterval kQingFlashPhotoResumeScanFinalDelay = 30.0;

// Posted on the main thread when a flash-photo response carried an image_url.
// userInfo: kQingFlashPhotoImageURLKey (always), kQingFlashPhotoRequestURLKey
// (the detail request URL — device-verified: the request is a GET with the
// parameters in the query string and no body, so this is the primary attribution
// key), kQingFlashPhotoRequestBodyKey (only when a request body could be read)
// and kQingFlashPhotoRequestHeadersKey (the detail request's headers, forwarded
// to the authenticated image download). Consumed by QingFlashPhotoConvert.h to
// attribute the url to a chat message; nothing here downloads or shows anything
// by itself anymore.
static NSNotificationName const kQingFlashPhotoURLCapturedNotification = @"qingXHook.FlashPhoto.URLCaptured";
// Posted on the main thread every time a flash-photo detail request is FIRST
// marked (resume hook, or the late backfill in didReceiveResponse). userInfo:
// kQingFlashPhotoRequestURLKey (absoluteString of the request URL). Consumed by
// QingFlashPhotoConvert.h to flag the matching per-message entry as
// "request really sent" (a per-message replacement for a global timestamp).
static NSNotificationName const kQingFlashPhotoRequestStartedNotification = @"qingXHook.FlashPhoto.RequestStarted";
static NSString *const kQingFlashPhotoImageURLKey = @"imageURL";
static NSString *const kQingFlashPhotoRequestBodyKey = @"requestBody";
static NSString *const kQingFlashPhotoRequestURLKey = @"requestURL";
static NSString *const kQingFlashPhotoRequestHeadersKey = @"requestHeaders";
// Posted on the main thread when the user taps "重试获取原图" in the
// recalled-preview overlay (QingPresentRecalledPreview below). userInfo:
// kQingFlashPhotoMsgIDKey. Consumed by QingFlashPhotoConvert.h to re-run the
// direct detail request for that message.
static NSNotificationName const kQingFlashPhotoRetryRequestedNotification = @"qingXHook.FlashPhoto.RetryRequested";
// userInfo key carrying the chat message id a retry belongs to.
static NSString *const kQingFlashPhotoMsgIDKey = @"msgID";

// ---------------------------------------------------------------------------
// "Report flash photo as viewed" blocking
// ---------------------------------------------------------------------------

// Device-verified: after the viewer push is intercepted, the host viewer object
// still fires its own async detail request and then reports the photo as viewed
// after view_duration (~8 s) to the SAME path but WITHOUT query parameters
// (response code=0, 41 bytes). The report meaning is inferred from the log
// shape, not reversed — so the interception stays narrow (same path, no query,
// only inside the window below) and sits behind this switch.
// 2026-12-21 device log correction: the claim above did NOT reproduce. The log
// shows the host viewer displaying an unrecalled flash photo with its detail
// request completing, yet not a single "task marked" / "task marked (late)"
// line — the resume hook installed on [NSURLSessionTask class] never fired for
// that request path (the concrete NSURLSessionTask subclass most likely
// overrides -resume in its own method list; see QingScanAndHookResumeSubclasses
// below), and no host detail request followed the viewer interception either.
// The convert flow therefore stopped driving the host viewer and now sends its
// own detail request (QingFetchFlashPhotoDetail below).
#define QING_FLASH_PHOTO_BLOCK_REPORT_ENABLED 1

// How long after the latest viewer interception report requests stay blocked.
static const NSTimeInterval kQingFlashPhotoReportBlockWindow = 120.0;

// Absolute deadline until which report requests are dropped (extended by
// QingFlashPhotoNoteViewerIntercepted, read by the resume hook).
static NSTimeInterval QingFlashPhotoReportBlockUntil = 0.0;

// Associated-object keys: which task is a flash-photo task, its response body
// buffer, and the per-task dispatching marker of the resume hook.
static char kQingFlashPhotoMarkedKey;
static char kQingFlashPhotoBufferKey;
// QingHookResume dispatch marker: NSValue wrapping the Class whose original
// -resume implementation is currently running for this task; absent on the
// outermost entry (the host's real resume dispatch).
static char kQingResumeDispatchingClassKey;

// Per-hook "installed" flags, reported by the one-shot summary log.
static BOOL QingResumeHookInstalled = NO;
static BOOL QingResponseHookInstalled = NO;
static BOOL QingDataHookInstalled = NO;
static BOOL QingCompleteHookInstalled = NO;

// Original implementations, saved right before each replacement is installed.
static void (*QingOrigResume)(id, SEL);
static void (*QingOrigDidReceiveResponse)(id, SEL, NSURLSession *, NSURLSessionDataTask *, NSURLResponse *, void (^)(NSURLSessionResponseDisposition));
static void (*QingOrigDidReceiveData)(id, SEL, NSURLSession *, NSURLSessionDataTask *, NSData *);
static void (*QingOrigDidComplete)(id, SEL, NSURLSession *, NSURLSessionTask *, NSError *);

// ---------------------------------------------------------------------------
// Public entry point (see definition at the bottom of this file)
// ---------------------------------------------------------------------------

// Idempotent; called once from the dylib constructor.
static void QingInstallFlashPhotoCaptureHooks(void);

// ---------------------------------------------------------------------------
// Logging
// ---------------------------------------------------------------------------

// Single logging funnel for this module: every line gets the fixed [qingXHook][FlashPhoto] tag.
static void QingFlashPhotoLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void QingFlashPhotoLog(NSString *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:arguments];
    va_end(arguments);
    NSLog(@"%@ %@", kQingFlashPhotoLogTag, message);
}

// Truncates a UTF-8 decoded request body to 512 characters for log lines;
// returns nil when there is no (decodable) body.
static NSString *QingFlashPhotoLogRequestBody(NSData *body) {
    if (!body.length) {
        return nil;
    }
    NSString *string = [[NSString alloc] initWithData:body encoding:NSUTF8StringEncoding];
    if (string.length > 512) {
        string = [string substringToIndex:512];
    }
    return string.length ? string : nil;
}

// ---------------------------------------------------------------------------
// Target request matching
// ---------------------------------------------------------------------------

// Matches the flash-photo detail path on the production API host only:
// host equal to api.qing2000.com or any *.qing2000.com subdomain, path equal
// to /v2/api/chat/msg/flash-photo (the shared path of Moya labels 9/10).
static BOOL QingRequestTargetsFlashPhoto(NSURL *url) {
    if (!url) {
        return NO;
    }
    NSString *host = url.host.lowercaseString;
    NSString *path = url.path;
    if (!host.length || !path.length) {
        return NO;
    }
    BOOL hostMatches = ([host isEqualToString:@"api.qing2000.com"] || [host hasSuffix:@".qing2000.com"]);
    BOOL pathMatches = [path isEqualToString:kQingFlashPhotoRequestPath];
    return hostMatches && pathMatches;
}

// Matches the inferred "report flash photo as viewed" request: same flash-photo
// path but WITHOUT query parameters (the detail request carries media_id/msg_id
// in the query; the report carries none). Only compiled with the blocking
// switch on, because the report meaning is inferred, not reversed.
#if QING_FLASH_PHOTO_BLOCK_REPORT_ENABLED
static BOOL QingRequestIsFlashPhotoReport(NSURL *url) {
    return QingRequestTargetsFlashPhoto(url) && url.query.length == 0;
}
#endif

// Extends the report-block window from now. Called by the convert module every
// time it intercepts a flash-photo viewer push.
static void QingFlashPhotoNoteViewerIntercepted(void) {
    QingFlashPhotoReportBlockUntil = [NSDate date].timeIntervalSince1970 + kQingFlashPhotoReportBlockWindow;
}

// ---------------------------------------------------------------------------
// Harvested API request headers
// ---------------------------------------------------------------------------

// YES only while QingFetchFlashPhotoDetail's own task is inside [task resume]:
// the resume hook runs synchronously on the same thread, so the flag lets the
// hook tell the module's own detail request apart from host requests and skip
// harvesting it.
static BOOL QingFlashPhotoOwnRequest = NO;

// Latest API request headers harvested from the host, keyed by header field
// name. Every access goes through QingHarvestedHeadersLock().
static NSMutableDictionary<NSString *, NSString *> *QingHarvestedHeadersStore(void) {
    static NSMutableDictionary *store;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{ store = [NSMutableDictionary dictionary]; });
    return store;
}

// Names logged by the most recent "api headers harvested" line; a new line is
// logged only when the name set changes.
static NSMutableSet<NSString *> *QingHarvestedLoggedNames(void) {
    static NSMutableSet *loggedNames;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{ loggedNames = [NSMutableSet set]; });
    return loggedNames;
}

static NSLock *QingHarvestedHeadersLock(void) {
    static NSLock *lock;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{ lock = [[NSLock alloc] init]; });
    return lock;
}

// Header fields QingHarvestedAPIHeaders must never replay. host / content-length /
// connection / transfer-encoding are managed by the URL loading system itself
// (the session recomputes them per request and replaying stale values would
// corrupt the next request); a GET carries no Content-Type; and X-Date /
// X-Nonce / X-Signature are the target of the host's HMAC request signature —
// QingHostApplySignature (QNetworkClient.applySignature(to:)) writes fresh
// values right before send, so any harvested (stale) value would break it.
static BOOL QingHeaderIsTransportManaged(NSString *name) {
    static NSSet<NSString *> *transportManagedNames;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        transportManagedNames = [NSSet setWithArray:@[
            @"host", @"content-length", @"connection", @"transfer-encoding",
            @"content-type", @"x-date", @"x-nonce", @"x-signature"]];
    });
    return [transportManagedNames containsObject:name.lowercaseString];
}

// Contract accessor for QingFlashPhotoConvert.h: copy of the latest harvested
// API request headers minus the transport-managed fields (including Content-Type
// and the host-signature trio X-Date / X-Nonce / X-Signature — see
// QingHeaderIsTransportManaged), or nil when nothing has been harvested yet.
static NSDictionary<NSString *, NSString *> *QingHarvestedAPIHeaders(void) {
    [QingHarvestedHeadersLock() lock];
    NSDictionary<NSString *, NSString *> *snapshot = [QingHarvestedHeadersStore() copy];
    [QingHarvestedHeadersLock() unlock];
    if (!snapshot.count) {
        return nil;
    }
    NSMutableDictionary<NSString *, NSString *> *filtered = [NSMutableDictionary dictionaryWithCapacity:snapshot.count];
    for (NSString *name in snapshot) {
        if (!QingHeaderIsTransportManaged(name)) {
            filtered[name] = snapshot[name];
        }
    }
    return filtered.count ? [filtered copy] : nil;
}

// Copies request.allHTTPHeaderFields into the store as the latest harvested
// headers (each API request overwrites the previous one, keeping the auth
// token fresh). Empty header maps never overwrite the store. Logs the header
// NAMES only — never any value — on the first successful harvest and again
// only when the name set changes.
static void QingHarvestAPIHeadersFromRequest(NSURLRequest *request) {
    NSDictionary<NSString *, NSString *> *headers = request.allHTTPHeaderFields;
    if (!headers.count) {
        return;
    }
    NSDictionary<NSString *, NSString *> *snapshot = [headers copy];
    NSArray<NSString *> *sortedNames = [snapshot.allKeys sortedArrayUsingSelector:@selector(compare:)];
    NSSet<NSString *> *nameSet = [NSSet setWithArray:sortedNames];
    BOOL shouldLog = NO;
    [QingHarvestedHeadersLock() lock];
    @try {
        BOOL storeWasEmpty = (QingHarvestedHeadersStore().count == 0);
        [QingHarvestedHeadersStore() removeAllObjects];
        [QingHarvestedHeadersStore() addEntriesFromDictionary:snapshot];
        NSMutableSet<NSString *> *loggedNames = QingHarvestedLoggedNames();
        shouldLog = (storeWasEmpty || ![loggedNames isEqualToSet:nameSet]);
        if (shouldLog) {
            [loggedNames removeAllObjects];
            [loggedNames addObjectsFromArray:sortedNames];
        }
    }
    @finally {
        [QingHarvestedHeadersLock() unlock];
    }
    if (shouldLog) {
        QingFlashPhotoLog(@"api headers harvested method=%@ path=%@ names=%@",
                          request.HTTPMethod ?: @"(none)", request.URL.path ?: @"(none)", sortedNames);
    }
}

// ---------------------------------------------------------------------------
// Archive directory and file naming
// ---------------------------------------------------------------------------

// Archive directory inside the host sandbox: Documents/QingXHook/FlashPhotos.
static NSString *QingFlashPhotoArchiveDirectory(void) {
    NSString *documents = [NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES) firstObject];
    if (!documents.length) {
        return nil;
    }
    return [documents stringByAppendingPathComponent:@"QingXHook/FlashPhotos"];
}

// File-safe timestamp <yyyy-MM-dd_HH-mm-ss-SSS>. en_US_POSIX keeps the format
// stable regardless of the user's locale/calendar.
static NSString *QingFlashPhotoTimestampString(void) {
    NSDateFormatter *formatter = [[NSDateFormatter alloc] init];
    formatter.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
    formatter.dateFormat = @"yyyy-MM-dd_HH-mm-ss-SSS";
    return [formatter stringFromDate:[NSDate date]];
}

// ---------------------------------------------------------------------------
// Save to Photos (add-only; never asks for album read access)
// ---------------------------------------------------------------------------

// Performs the actual library change (PHAssetChangeRequest creationRequestForAssetFromImage:,
// add-only per host fact: NSPhotoLibraryAddUsageDescription already present).
static void QingSaveImageToPhotosNow(UIImage *image, void (^completion)(BOOL saved)) {
    @try {
        [[PHPhotoLibrary sharedPhotoLibrary] performChanges:^{
            [PHAssetChangeRequest creationRequestForAssetFromImage:image];
        } completionHandler:^(BOOL success, NSError *error) {
            if (success) {
                QingFlashPhotoLog(@"saved to Photos");
            } else {
                QingFlashPhotoLog(@"save failed: %@", error);
            }
            completion(success);
        }];
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"save exception: %@", exception);
        completion(NO);
    }
}

// Saves an image with add-only authorization and always invokes completion(BOOL)
// on the main thread. Authorized saves directly; NotDetermined requests first;
// Restricted/Denied only log "no permission: <status>".
static void QingSaveImageToPhotos(UIImage *image, void (^completion)(BOOL saved)) {
    void (^mainThreadCompletion)(BOOL) = ^(BOOL saved) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (completion) {
                completion(saved);
            }
        });
    };
    @try {
        if (!image) {
            QingFlashPhotoLog(@"save skipped: image is nil");
            mainThreadCompletion(NO);
            return;
        }
        PHAuthorizationStatus status = [PHPhotoLibrary authorizationStatusForAccessLevel:PHAccessLevelAddOnly];
        switch (status) {
            case PHAuthorizationStatusAuthorized: {
                QingSaveImageToPhotosNow(image, mainThreadCompletion);
                break;
            }
            case PHAuthorizationStatusNotDetermined: {
                [PHPhotoLibrary requestAuthorizationForAccessLevel:PHAccessLevelAddOnly handler:^(PHAuthorizationStatus newStatus) {
                    if (newStatus == PHAuthorizationStatusAuthorized) {
                        QingSaveImageToPhotosNow(image, mainThreadCompletion);
                    } else {
                        QingFlashPhotoLog(@"no permission: %ld", (long)newStatus);
                        mainThreadCompletion(NO);
                    }
                }];
                break;
            }
            case PHAuthorizationStatusRestricted:
            case PHAuthorizationStatusDenied:
            default: {
                QingFlashPhotoLog(@"no permission: %ld", (long)status);
                mainThreadCompletion(NO);
                break;
            }
        }
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"save exception: %@", exception);
        mainThreadCompletion(NO);
    }
}

// ---------------------------------------------------------------------------
// Overlay view
// ---------------------------------------------------------------------------

// Full-screen viewer overlay: near-opaque black backdrop, aspect-fit image in
// the middle, bottom row with "save to Photos" and "close" system buttons.
@interface QingFlashPhotoOverlayView : UIView
@end

@implementation QingFlashPhotoOverlayView {
    UIImage *_image;
    UIImageView *_imageView;
    UIButton *_saveButton;
    UIButton *_closeButton;
}

// Designated initializer; callers pass the decoded image and the archive file path.
- (instancetype)initWithImage:(UIImage *)image filePath:(NSString *)filePath {
    self = [super initWithFrame:CGRectMake(0.0, 0.0, 0.0, 0.0)];
    if (self) {
        _image = image;
        self.backgroundColor = [UIColor colorWithWhite:0.0 alpha:0.92];

        _imageView = [[UIImageView alloc] initWithImage:image];
        _imageView.contentMode = UIViewContentModeScaleAspectFit;
        [self addSubview:_imageView];

        _saveButton = [UIButton buttonWithType:UIButtonTypeSystem];
        [_saveButton setTitle:@"保存到相册" forState:UIControlStateNormal];
        [_saveButton setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
        _saveButton.titleLabel.font = [UIFont systemFontOfSize:16.0 weight:UIFontWeightSemibold];
        _saveButton.backgroundColor = [UIColor colorWithWhite:1.0 alpha:0.16];
        _saveButton.layer.cornerRadius = 12.0;
        _saveButton.accessibilityIdentifier = @"qingxhook.flashphoto.save";
        [_saveButton addTarget:self action:@selector(saveButtonTapped:) forControlEvents:UIControlEventTouchUpInside];
        [self addSubview:_saveButton];

        _closeButton = [UIButton buttonWithType:UIButtonTypeSystem];
        [_closeButton setTitle:@"关闭" forState:UIControlStateNormal];
        [_closeButton setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
        _closeButton.titleLabel.font = [UIFont systemFontOfSize:16.0 weight:UIFontWeightSemibold];
        _closeButton.backgroundColor = [UIColor colorWithWhite:1.0 alpha:0.16];
        _closeButton.layer.cornerRadius = 12.0;
        _closeButton.accessibilityIdentifier = @"qingxhook.flashphoto.close";
        [_closeButton addTarget:self action:@selector(closeButtonTapped:) forControlEvents:UIControlEventTouchUpInside];
        [self addSubview:_closeButton];

        QingFlashPhotoLog(@"overlay created filePath=%@", filePath);
    }
    return self;
}

// Frame-based layout: image fills the safe area above the button row; the two
// buttons share the bottom row and respect the window safe area insets.
- (void)layoutSubviews {
    [super layoutSubviews];
    UIEdgeInsets insets = self.safeAreaInsets;
    CGFloat buttonHeight = 44.0;
    CGFloat horizontalPadding = 16.0;
    CGFloat verticalPadding = 16.0;
    CGFloat buttonGap = 12.0;
    CGFloat contentWidth = self.bounds.size.width - insets.left - insets.right - horizontalPadding * 2.0;
    CGFloat buttonWidth = (contentWidth - buttonGap) / 2.0;
    if (buttonWidth < 0.0) {
        buttonWidth = 0.0;
    }
    CGFloat buttonY = self.bounds.size.height - insets.bottom - verticalPadding - buttonHeight;
    _saveButton.frame = CGRectMake(insets.left + horizontalPadding, buttonY, buttonWidth, buttonHeight);
    _closeButton.frame = CGRectMake(insets.left + horizontalPadding + buttonWidth + buttonGap, buttonY, buttonWidth, buttonHeight);
    CGFloat imageHeight = buttonY - verticalPadding - insets.top;
    if (imageHeight < 0.0) {
        imageHeight = 0.0;
    }
    _imageView.frame = CGRectMake(insets.left, insets.top, self.bounds.size.width - insets.left - insets.right, imageHeight);
}

- (void)closeButtonTapped:(id)sender {
    QingFlashPhotoLog(@"overlay closed");
    [self removeFromSuperview];
}

- (void)saveButtonTapped:(id)sender {
    __weak typeof(self) weakSelf = self;
    QingSaveImageToPhotos(_image, ^(BOOL saved) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) {
            return;
        }
        [strongSelf->_saveButton setTitle:(saved ? @"已保存" : @"未保存") forState:UIControlStateNormal];
        if (saved) {
            strongSelf->_saveButton.enabled = NO;
        }
    });
}

@end

// ---------------------------------------------------------------------------
// Presentation
// ---------------------------------------------------------------------------

// Picks the window hosting the overlay: keyWindow of a foreground-active or
// foreground-inactive UIWindowScene first, then that scene's first window, and
// finally the first window of the legacy UIApplication.windows list.
static UIWindow *QingFlashPhotoPresentationWindow(void) {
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
        if (windowScene.keyWindow) {
            return windowScene.keyWindow;
        }
        if (windowScene.windows.firstObject) {
            return windowScene.windows.firstObject;
        }
    }
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    // UIApplication.windows is deprecated since iOS 15 but still functional;
    // kept deliberately as the last-resort fallback required by the spec.
    return UIApplication.sharedApplication.windows.firstObject;
#pragma clang diagnostic pop
}

// Presents the overlay on the current key window. Must run on the main thread;
// re-dispatches itself when reached from a background queue.
static void QingPresentCapturedImage(UIImage *image, NSString *filePath) {
    if (!image) {
        return;
    }
    if (![NSThread isMainThread]) {
        dispatch_async(dispatch_get_main_queue(), ^{
            QingPresentCapturedImage(image, filePath);
        });
        return;
    }
    @try {
        UIWindow *window = QingFlashPhotoPresentationWindow();
        if (!window) {
            QingFlashPhotoLog(@"no key window found, skip overlay");
            return;
        }
        QingFlashPhotoOverlayView *overlay = [[QingFlashPhotoOverlayView alloc] initWithImage:image filePath:filePath];
        overlay.frame = window.bounds;
        overlay.autoresizingMask = (UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight);
        [window addSubview:overlay];
        QingFlashPhotoLog(@"overlay shown filePath=%@", filePath);
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"present exception: %@", exception);
    }
}

// ---------------------------------------------------------------------------
// Recalled-flash-photo preview overlay
// ---------------------------------------------------------------------------

// Full-screen overlay for a recalled flash photo whose original could not be
// obtained: the ThumbHash preview, a caption, "重试获取原图" (only when
// retryAllowed) and "关闭". Retry posts kQingFlashPhotoRetryRequestedNotification
// with kQingFlashPhotoMsgIDKey on the main thread and closes the overlay.
// Structurally mirrors QingFlashPhotoOverlayView but is deliberately a separate
// class: different content (a ~32 px blurry preview, not a full image),
// different buttons and a different action contract.
@interface QingFlashPhotoRecalledOverlayView : UIView
@end

@implementation QingFlashPhotoRecalledOverlayView {
    UIImage *_preview;
    NSString *_msgID;
    BOOL _retryAllowed;
    UIImageView *_imageView;
    UILabel *_captionLabel;
    UIButton *_retryButton;
    UIButton *_closeButton;
}

// Designated initializer. preview may be nil (the ThumbHash preview cannot
// always be decoded); the overlay then shows only the caption and the buttons.
- (instancetype)initWithPreview:(UIImage *)preview msgID:(NSString *)msgID retryAllowed:(BOOL)retryAllowed {
    self = [super initWithFrame:CGRectMake(0.0, 0.0, 0.0, 0.0)];
    if (self) {
        _preview = preview;
        _msgID = msgID;
        _retryAllowed = retryAllowed;
        self.backgroundColor = [UIColor colorWithWhite:0.0 alpha:0.92];

        _imageView = [[UIImageView alloc] initWithImage:preview];
        _imageView.contentMode = UIViewContentModeScaleAspectFit;
        _imageView.hidden = (preview == nil);
        [self addSubview:_imageView];

        _captionLabel = [[UILabel alloc] initWithFrame:CGRectZero];
        _captionLabel.text = @"对方已撤回，原图未获取";
        _captionLabel.textColor = [UIColor whiteColor];
        _captionLabel.font = [UIFont systemFontOfSize:15.0];
        _captionLabel.textAlignment = NSTextAlignmentCenter;
        _captionLabel.numberOfLines = 1;
        [self addSubview:_captionLabel];

        if (retryAllowed) {
            _retryButton = [UIButton buttonWithType:UIButtonTypeSystem];
            [_retryButton setTitle:@"重试获取原图" forState:UIControlStateNormal];
            [_retryButton setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
            _retryButton.titleLabel.font = [UIFont systemFontOfSize:16.0 weight:UIFontWeightSemibold];
            _retryButton.backgroundColor = [UIColor colorWithWhite:1.0 alpha:0.16];
            _retryButton.layer.cornerRadius = 12.0;
            _retryButton.accessibilityIdentifier = @"qingxhook.flashphoto.recalled.retry";
            [_retryButton addTarget:self action:@selector(retryButtonTapped:) forControlEvents:UIControlEventTouchUpInside];
            [self addSubview:_retryButton];
        }

        _closeButton = [UIButton buttonWithType:UIButtonTypeSystem];
        [_closeButton setTitle:@"关闭" forState:UIControlStateNormal];
        [_closeButton setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
        _closeButton.titleLabel.font = [UIFont systemFontOfSize:16.0 weight:UIFontWeightSemibold];
        _closeButton.backgroundColor = [UIColor colorWithWhite:1.0 alpha:0.16];
        _closeButton.layer.cornerRadius = 12.0;
        _closeButton.accessibilityIdentifier = @"qingxhook.flashphoto.recalled.close";
        [_closeButton addTarget:self action:@selector(closeButtonTapped:) forControlEvents:UIControlEventTouchUpInside];
        [self addSubview:_closeButton];

        QingFlashPhotoLog(@"recalled overlay created msgID=%@ retryAllowed=%d preview=%d",
                          msgID, (int)retryAllowed, (int)(preview != nil));
    }
    return self;
}

// Frame-based layout: the caption sits above the preview (or vertically
// centered when there is no preview); the bottom row has two equal-width
// buttons when retryAllowed, otherwise one full-width close button. Safe area
// insets are respected like in QingFlashPhotoOverlayView.
- (void)layoutSubviews {
    [super layoutSubviews];
    UIEdgeInsets insets = self.safeAreaInsets;
    CGFloat buttonHeight = 44.0;
    CGFloat horizontalPadding = 16.0;
    CGFloat verticalPadding = 16.0;
    CGFloat buttonGap = 12.0;
    CGFloat contentWidth = self.bounds.size.width - insets.left - insets.right - horizontalPadding * 2.0;
    CGFloat buttonWidth = (contentWidth - buttonGap) / 2.0;
    if (buttonWidth < 0.0) {
        buttonWidth = 0.0;
    }
    CGFloat buttonY = self.bounds.size.height - insets.bottom - verticalPadding - buttonHeight;
    if (_retryAllowed) {
        _retryButton.frame = CGRectMake(insets.left + horizontalPadding, buttonY, buttonWidth, buttonHeight);
        _closeButton.frame = CGRectMake(insets.left + horizontalPadding + buttonWidth + buttonGap, buttonY, buttonWidth, buttonHeight);
    } else {
        _closeButton.frame = CGRectMake(insets.left + horizontalPadding, buttonY, contentWidth, buttonHeight);
    }
    CGFloat contentTop = insets.top + verticalPadding;
    CGFloat contentHeight = buttonY - verticalPadding - contentTop;
    if (contentHeight < 0.0) {
        contentHeight = 0.0;
    }
    CGFloat captionHeight = 20.0; // one line of 15 pt text
    if (_preview) {
        _captionLabel.frame = CGRectMake(insets.left + horizontalPadding, contentTop, contentWidth, captionHeight);
        CGFloat imageTop = contentTop + captionHeight + 8.0;
        CGFloat imageHeight = contentHeight - captionHeight - 8.0;
        if (imageHeight < 0.0) {
            imageHeight = 0.0;
        }
        // Aspect-fit: the ~32 px preview renders blurry when scaled up — expected.
        _imageView.frame = CGRectMake(insets.left, imageTop, self.bounds.size.width - insets.left - insets.right, imageHeight);
    } else {
        CGFloat captionY = contentTop + (contentHeight - captionHeight) / 2.0;
        _captionLabel.frame = CGRectMake(insets.left + horizontalPadding, captionY, contentWidth, captionHeight);
    }
}

- (void)closeButtonTapped:(id)sender {
    QingFlashPhotoLog(@"recalled overlay closed msgID=%@", _msgID);
    [self removeFromSuperview];
}

- (void)retryButtonTapped:(id)sender {
    QingFlashPhotoLog(@"recalled overlay retry msgID=%@", _msgID);
    [self removeFromSuperview];
    // Tap handlers always run on the main thread (the overlay is presented on
    // the main thread only), so this post satisfies the "main thread" contract.
    NSDictionary *userInfo = (_msgID.length ? @{kQingFlashPhotoMsgIDKey: _msgID} : nil);
    [[NSNotificationCenter defaultCenter] postNotificationName:kQingFlashPhotoRetryRequestedNotification
                                                        object:nil
                                                      userInfo:userInfo];
}

@end

// Presents the recalled-preview overlay on the current key window. Must run on
// the main thread; re-dispatches itself when reached from a background queue
// (same contract as QingPresentCapturedImage). Unlike QingPresentCapturedImage,
// a nil preview is valid and still shows the overlay.
static void QingPresentRecalledPreview(UIImage *preview, NSString *msgID, BOOL retryAllowed) {
    if (![NSThread isMainThread]) {
        dispatch_async(dispatch_get_main_queue(), ^{
            QingPresentRecalledPreview(preview, msgID, retryAllowed);
        });
        return;
    }
    @try {
        UIWindow *window = QingFlashPhotoPresentationWindow();
        if (!window) {
            QingFlashPhotoLog(@"no key window found, skip recalled overlay");
            return;
        }
        QingFlashPhotoRecalledOverlayView *overlay = [[QingFlashPhotoRecalledOverlayView alloc] initWithPreview:preview msgID:msgID retryAllowed:retryAllowed];
        overlay.frame = window.bounds;
        overlay.autoresizingMask = (UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight);
        [window addSubview:overlay];
        QingFlashPhotoLog(@"recalled overlay shown msgID=%@ retryAllowed=%d", msgID, (int)retryAllowed);
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"recalled present exception: %@", exception);
    }
}

// ---------------------------------------------------------------------------
// Download and archive
// ---------------------------------------------------------------------------

// Process-wide session used only for captured image URLs; still a dispatch_once
// singleton. defaultSessionConfiguration (instead of ephemeral) shares the
// system cookie store: the image URL points at the private-flash-photo CDN path,
// which the host's own networking stack can read (device-verified), so the
// host's cookies are required for authentication.
static NSURLSession *QingFlashPhotoDownloadSession(void) {
    static NSURLSession *downloadSession = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        NSURLSessionConfiguration *configuration = [NSURLSessionConfiguration defaultSessionConfiguration];
        downloadSession = [NSURLSession sessionWithConfiguration:configuration];
    });
    return downloadSession;
}

// Writes the raw response bytes to Documents/QingXHook/FlashPhotos/<baseName>.<ext>
// (ext from the image URL, defaulting to jpg). baseName nil -> <timestamp>.<ext>.
// Same-name writes overwrite the archived file. Failures are logged only; they
// never interrupt the flow.
static NSString *QingFlashPhotoWriteImageData(NSData *data, NSURL *remoteURL, NSString *baseName) {
    NSString *directory = QingFlashPhotoArchiveDirectory();
    if (!directory.length) {
        QingFlashPhotoLog(@"documents directory unavailable, skip file write");
        return nil;
    }
    NSFileManager *fileManager = [NSFileManager defaultManager];
    if (![fileManager fileExistsAtPath:directory]) {
        NSError *createError = nil;
        if (![fileManager createDirectoryAtPath:directory withIntermediateDirectories:YES attributes:nil error:&createError]) {
            QingFlashPhotoLog(@"create directory failed: %@", createError);
            return nil;
        }
    }
    NSString *extension = remoteURL.pathExtension;
    if (!extension.length) {
        extension = @"jpg";
    }
    NSString *fileBaseName = baseName.length ? baseName : QingFlashPhotoTimestampString();
    NSString *fileName = [NSString stringWithFormat:@"%@.%@", fileBaseName, extension];
    NSString *filePath = [directory stringByAppendingPathComponent:fileName];
    if (![data writeToFile:filePath atomically:YES]) {
        QingFlashPhotoLog(@"write file failed path=%@", filePath);
        return nil;
    }
    return filePath;
}

// Returns the archived path of the image whose file base name equals baseName
// (any extension), or nil.
static NSString *QingFlashPhotoArchivedPath(NSString *baseName) {
    if (!baseName.length) {
        return nil;
    }
    NSString *directory = QingFlashPhotoArchiveDirectory();
    if (!directory.length) {
        return nil;
    }
    NSArray<NSString *> *fileNames = [[NSFileManager defaultManager] contentsOfDirectoryAtPath:directory error:NULL];
    for (NSString *fileName in fileNames) {
        if ([[fileName stringByDeletingPathExtension] isEqualToString:baseName]) {
            return [directory stringByAppendingPathComponent:fileName];
        }
    }
    return nil;
}

// Lossy UTF-8 snippet of the first `limit` bytes of `data`, for diagnostic log
// lines (falls back to Latin-1, which maps every byte and never fails).
static NSString *QingFlashPhotoLogResponseBody(NSData *data, NSUInteger limit) {
    if (!data.length) {
        return nil;
    }
    NSData *chunk = (data.length > limit ? [data subdataWithRange:NSMakeRange(0, limit)] : data);
    NSString *utf8 = [[NSString alloc] initWithData:chunk encoding:NSUTF8StringEncoding];
    if (utf8) {
        return utf8;
    }
    return [[NSString alloc] initWithData:chunk encoding:NSISOLatin1StringEncoding];
}

// Downloads imageURLString with the shared default-session (host cookie store),
// applying the given request headers when present (nil values are skipped), and
// archives the raw bytes. baseName non-nil -> archived as <baseName>.<ext> (same
// name overwrites); nil -> <timestamp>.<ext>. completion(image, filePath) always
// runs on the main thread; both arguments are nil on failure. completion must
// not be nil. Failure paths only log and call back (nil, nil). Non-2xx responses
// are logged as "rejected" with a body snippet and are never decoded — the
// original viewer shows this image through the host's own networking stack
// (device-verified), so a rejection is an authentication difference, not a dead
// url.
static void QingFetchFlashPhotoImage(NSString *imageURLString, NSString *baseName, NSDictionary<NSString *, NSString *> *headers, void (^completion)(UIImage *image, NSString *filePath)) {
    if (!completion) {
        QingFlashPhotoLog(@"fetch skipped: completion is nil");
        return;
    }
    void (^mainThreadCompletion)(UIImage *, NSString *) = ^(UIImage *image, NSString *filePath) {
        dispatch_async(dispatch_get_main_queue(), ^{
            completion(image, filePath);
        });
    };
    @try {
        NSURL *remoteURL = [NSURL URLWithString:imageURLString];
        if (!remoteURL) {
            QingFlashPhotoLog(@"invalid image url: %@", imageURLString);
            mainThreadCompletion(nil, nil);
            return;
        }
        NSMutableURLRequest *imageRequest = [NSMutableURLRequest requestWithURL:remoteURL];
        for (NSString *headerField in headers) {
            NSString *headerValue = headers[headerField];
            if (headerValue) {
                [imageRequest setValue:headerValue forHTTPHeaderField:headerField];
            }
        }
        [[QingFlashPhotoDownloadSession() dataTaskWithRequest:imageRequest completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
            NSHTTPURLResponse *httpResponse = ([response isKindOfClass:[NSHTTPURLResponse class]] ? (NSHTTPURLResponse *)response : nil);
            long statusCode = (httpResponse ? httpResponse.statusCode : 0);
            NSString *contentType = ([httpResponse.allHeaderFields objectForKey:@"Content-Type"] ?: @"(none)");
            if (error) {
                QingFlashPhotoLog(@"image download failed url=%@ status=%ld contentType=%@ error=%@",
                                  remoteURL, statusCode, contentType, error);
                mainThreadCompletion(nil, nil);
                return;
            }
            if (statusCode < 200 || statusCode > 299) {
                QingFlashPhotoLog(@"image download rejected url=%@ status=%ld contentType=%@ bytes=%lu body=%@",
                                  remoteURL, statusCode, contentType, (unsigned long)data.length,
                                  QingFlashPhotoLogResponseBody(data, 200) ?: @"(none)");
                mainThreadCompletion(nil, nil);
                return;
            }
            if (data.length == 0) {
                QingFlashPhotoLog(@"image download empty url=%@ status=%ld contentType=%@",
                                  remoteURL, statusCode, contentType);
                mainThreadCompletion(nil, nil);
                return;
            }
            UIImage *image = [UIImage imageWithData:data];
            if (!image) {
                QingFlashPhotoLog(@"image decode failed url=%@ status=%ld contentType=%@ bytes=%lu",
                                  remoteURL, statusCode, contentType, (unsigned long)data.length);
                mainThreadCompletion(nil, nil);
                return;
            }
            if (baseName.length) QingPhotoWrite(baseName, data, YES, imageURLString);
            NSString *filePath = QingFlashPhotoWriteImageData(data, remoteURL, baseName);
            if (!filePath) {
                QingFlashPhotoLog(@"image kept in memory only url=%@", remoteURL);
            }
            mainThreadCompletion(image, filePath);
        }] resume];
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"fetch exception: %@", exception);
        mainThreadCompletion(nil, nil);
    }
}

// ---------------------------------------------------------------------------
// Host request signature bridge (QNetworkClient.applySignature(to:))
// ---------------------------------------------------------------------------

// 2026-12-21 device evidence: replaying request headers harvested from other
// host API calls against the flash-photo detail endpoint always returned HTTP
// 400, while the host's own identical request returned 200. The host signs
// every API request in QNetwork.QNetworkClient.applySignature(to:) — the
// signature covers the request target, so borrowed signatures never match.
// This section bridges to that signer directly. QNetwork.framework facts from
// static analysis (Qing 1.7.4 — verified in advance, do not re-research):
//   - applySignature(to: inout Foundation.URLRequest) -> ()
//     _$s8QNetwork0A6ClientC14applySignature2toy10Foundation10URLRequestVz_tF
//     (QNetwork +0x1f9dc, external). Calling convention (disassembly): x0 =
//     pointer to the URLRequest value slot (inout), x20 = self (QNetworkClient
//     instance, swift_context). It reads url / httpMethod / allHTTPHeaderFields
//     / httpBody, joins segments with "\n", HMAC<SHA256> with the instance's
//     signatureSecretKey (offset +80), base64, then writes ONLY the three
//     headers X-Date / X-Nonce / X-Signature via URLRequest.setValue.
//   - QNetworkClient.shared getter _$s8QNetwork0A6ClientC6sharedACvgZ
//     (QNetwork +0x1e480, external), called as void *(*)(void), returns +1.
//   - URLRequest (8 bytes) holds ONE word that is a pointer to a PRIVATE Swift
//     storage box (instance size 0x18; the NSMutableURLRequest? lives at
//     box+0x10) — NOT the NSURLRequest itself. Putting a raw NSMutableURLRequest
//     in the slot made the host's setValue take its copy-on-write path and trap
//     on [nil copy] as! NSMutableURLRequest (2026-12-22 launch crash: "Could
//     not cast value of type 'Swift.Optional<Swift.AnyObject>' … to
//     'NSMutableURLRequest'"). The value is therefore BUILT with Foundation's
//     own bridge functions (conventions from the arm64 iOS overlay
//     disassembly; both are exported in the iPhoneOS SDK's Foundation.tbd):
//     URLRequest._unconditionallyBridgeFromObjectiveC(NSURLRequest?) ->
//     URLRequest — x8 = pointer to an 8-byte result slot (holds the box,
//     owned +1, on return), x0 = the NSURLRequest at +0 (guaranteed, NOT
//     owned — the callee does objc_retain(source) … objc_release(source)
//     around its own use, net zero; verified in the arm64 iOS overlay
//     disassembly and by a swiftc -O minimal Swift caller that compiles to a
//     bare tail branch passing the +0 parameter). It traps with brk #1 if x0
//     is nil, so the caller must check non-nil first. x20 = URLRequest
//     metatype (the implementation ignores it; pass the metadata accessor's
//     result anyway). And read back
//     with URLRequest._bridgeToObjectiveC() -> NSURLRequest — x20 = pointer to
//     the value slot, returns a +1 NSURLRequest copy in x0 (free with
//     objc_release) that carries every header, including the signature trio
//     the host just wrote. The slot is still 8 bytes: MUST be self-checked at
//     runtime through the Foundation metadata accessor
//     _$s10Foundation10URLRequestVMa (called as const void *(*)(void)):
//     value witness table = *(metadata - 8), size at vwt+0x40, stride at
//     vwt+0x48 (both uint64). Only size == 8 and stride == 8 allow building
//     the inout argument.
//
// The ARC runtime functions are not visible in this translation unit (the
// project's vendor headers shadow the SDK's <objc/objc.h>), so declare the
// runtime entry points directly, matching the runtime's own prototypes.
// void * parameters (not id) so raw pointers can be passed without casts.
// (Identical declarations exist in QingRecallGuard.h; redeclaration is legal.)
extern "C" void *objc_retain(void *object);
extern "C" void objc_release(void *object);

// Swift calling conventions: applySignature(to:) is a Swift instance method —
// swiftcall entry with self passed as swift_context; the two getters are
// plain C calls.
typedef void (*QingApplySignatureFn)(void *request, void *selfInstance __attribute__((swift_context))) __attribute__((swiftcall));
typedef void *(*QingNetworkClientSharedFn)(void);
typedef const void *(*QingURLRequestMetadataFn)(void);
// URLRequest <-> NSURLRequest bridge conventions (arm64 iOS overlay
// disassembly): clang lowers swift_indirect_result to x8 and swift_context
// to x20 inside a swiftcall type.
typedef void (*QingURLRequestBridgeFn)(void *resultSlot __attribute__((swift_indirect_result)),
                                       void *nsRequest,
                                       void *metadata __attribute__((swift_context))) __attribute__((swiftcall));
typedef void *(*QingURLRequestUnbridgeFn)(void *valueSlot __attribute__((swift_context))) __attribute__((swiftcall));

// Swift symbol names for dlsym — passed WITHOUT the leading underscore: the
// export table stores "_$s…", and Darwin's dlsym prepends the underscore
// itself, so passing "_$s…" would query "__$s…" and always miss (2026-12-21
// device log: "host signer unavailable: _$s10Foundation10URLRequestVMa" — the
// underscored spelling made dlsym fail the Foundation accessor and disable the
// whole signer bridge; QingRecallGuard.h shows the same effect: its six
// underscored names always resolved via offset fallback, its bare "$sSS…"
// names resolved via dlsym). The QNetwork offsets are unslid file addresses
// used only when dlsym fails.
static const char kQingHostSharedSymbolName[] = "$s8QNetwork0A6ClientC6sharedACvgZ";
static const char kQingHostApplySignatureSymbolName[] = "$s8QNetwork0A6ClientC14applySignature2toy10Foundation10URLRequestVz_tF";
static const char kQingHostURLRequestMetadataSymbolName[] = "$s10Foundation10URLRequestVMa";
// Foundation Swift overlay bridge functions (both exported in Foundation.tbd):
// the URLRequest value is built from / read back to an NSURLRequest through
// these, never by placing a raw reference in the slot (see the layout bullet
// above). No leading underscore — same dlsym rule as the names above.
static const char kQingHostURLRequestBridgeSymbolName[] = "$s10Foundation10URLRequestV36_unconditionallyBridgeFromObjectiveCyACSo12NSURLRequestCSgFZ";
static const char kQingHostURLRequestUnbridgeSymbolName[] = "$s10Foundation10URLRequestV19_bridgeToObjectiveCSo12NSURLRequestCyF";
static const uintptr_t kQingHostSharedOffset = 0x1e480;
static const uintptr_t kQingHostApplySignatureOffset = 0x1f9dc;
// QNetwork mirror path suffix, matched like QingRecallGuard.h matches QIMKit
// (that file is included later in this translation unit, so its helpers cannot
// be called from here — hence the local image loop and readable probe below).
static const char kQingHostNetworkImageSuffix[] = "QNetwork.framework/QNetwork";

// Resolved host signer state; all written once by QingHostResolveSigner.
static QingApplySignatureFn QingHostApplySignatureFn = NULL;
static QingNetworkClientSharedFn QingHostNetworkClientSharedFn = NULL;
static QingURLRequestMetadataFn QingHostURLRequestMetadataFn = NULL;
static QingURLRequestBridgeFn QingHostURLRequestBridgeFn = NULL;
static QingURLRequestUnbridgeFn QingHostURLRequestUnbridgeFn = NULL;
// URLRequest metatype kept from the self-check; passed as the bridge call's
// swift_context argument (the implementation ignores it, but pass it anyway).
static const void *QingHostURLRequestMetadata = NULL;
// QNetworkClient.shared instance; the +1 reference returned by the getter is
// deliberately held for the process lifetime (never released) — same pattern
// as QingRecallGuard.h holding QMessageService.shared.
static void *QingHostNetworkClientShared = NULL;
// URLRequest layout self-check result (size/stride must both be 8).
static BOOL QingHostURLRequestLayoutOK = NO;

// Probes `size` bytes at `address` for readability via vm_read_overwrite into
// a local stack buffer (QingRecallGuard.h's QingRecallReadable approach; that
// helper lives later in this translation unit and cannot be reused here).
// Reading never writes to the target address, so read-only pages (code, GOT
// slots in __DATA_CONST) probe successfully. Every chunk must return
// KERN_SUCCESS and report its full byte count.
static BOOL QingFlashPhotoReadable(const void *address, uintptr_t size) {
    if ((uintptr_t)address < 0x1000) {
        return NO;
    }
    uint8_t chunkBuffer[64];
    const uintptr_t chunkCapacity = sizeof(chunkBuffer);
    for (uintptr_t offset = 0; offset < size; offset += chunkCapacity) {
        uintptr_t chunkSize = size - offset;
        if (chunkSize > chunkCapacity) {
            chunkSize = chunkCapacity;
        }
        vm_size_t readSize = 0;
        kern_return_t status = vm_read_overwrite(mach_task_self(),
                                                 (vm_address_t)((uintptr_t)address + offset),
                                                 (vm_size_t)chunkSize,
                                                 (vm_address_t)(uintptr_t)chunkBuffer,
                                                 &readSize);
        if (status != KERN_SUCCESS || readSize != (vm_size_t)chunkSize) {
            return NO;
        }
    }
    return YES;
}

// dlsym wrapper for Swift symbols: the export trie stores them with a leading
// underscore, which Darwin's dlsym adds itself — so the name is passed WITHOUT
// it first; the raw spelling is only a fallback for non-Darwin-like behavior.
static void *QingHostDlsym(void *handle, const char *symbolName) {
    void *address = dlsym(handle, symbolName);
    if (!address && symbolName && symbolName[0] != '_') {
        // Retry with the export-table spelling (leading '_') for runtimes whose
        // dlsym does not prepend it. Bounded copy: Swift names stay far below
        // 255 bytes; a longer one just skips the retry.
        char underscoredName[256];
        size_t nameLength = strlen(symbolName);
        if (nameLength + 1 < sizeof(underscoredName)) {
            underscoredName[0] = '_';
            memcpy(underscoredName + 1, symbolName, nameLength + 1);
            address = dlsym(handle, underscoredName);
        }
    }
    return address;
}

// One-time resolution: locate the QNetwork image, dlsym the five symbols
// (offset fallback with a readability probe for the two QNetwork ones only;
// the three Foundation ones — the metadata accessor and the URLRequest bridge
// pair — must come from dlsym: they have no verified offsets), fetch
// QNetworkClient.shared once and run the URLRequest layout self-check.
// Every failure logs exactly one line here and leaves the module
// permanently unsigned for this process (no retry, no repeated logs).
static void QingHostResolveSigner(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            // Locate the QNetwork image by path suffix (same loop shape as
            // QingRecallGuard.h's QIMKit lookup).
            const char *networkPath = NULL;
            uint8_t *networkBase = NULL;
            uint32_t imageCount = _dyld_image_count();
            for (uint32_t index = 0; index < imageCount; index++) {
                const char *name = _dyld_get_image_name(index);
                if (!name) {
                    continue;
                }
                size_t nameLength = strlen(name);
                size_t suffixLength = strlen(kQingHostNetworkImageSuffix);
                if (nameLength > suffixLength &&
                    strcmp(name + nameLength - suffixLength, kQingHostNetworkImageSuffix) == 0) {
                    networkPath = name;
                    networkBase = (uint8_t *)_dyld_get_image_header(index);
                    break;
                }
            }
            if (!networkPath || !networkBase) {
                QingFlashPhotoLog(@"host signer unavailable: QNetwork image not loaded");
                return;
            }
            void *handle = dlopen(networkPath, RTLD_NOLOAD);
            if (!handle) {
                QingFlashPhotoLog(@"dlopen RTLD_NOLOAD failed for %s, using offset fallback only", networkPath);
            }
            // How each of the five symbols resolved, reported by the one-shot
            // summary line below ("dlsym" or "offset").
            const char *sharedSource = "dlsym";
            const char *applySource = "dlsym";
            const char *metadataSource = "dlsym";
            const char *bridgeSource = "dlsym";
            const char *unbridgeSource = "dlsym";
            QingHostNetworkClientSharedFn = (QingNetworkClientSharedFn)QingHostDlsym(handle ? handle : RTLD_DEFAULT, kQingHostSharedSymbolName);
            QingHostApplySignatureFn = (QingApplySignatureFn)QingHostDlsym(handle ? handle : RTLD_DEFAULT, kQingHostApplySignatureSymbolName);
            // The Foundation metadata accessor is not exported by QNetwork;
            // search every loaded image instead of the QNetwork handle.
            QingHostURLRequestMetadataFn = (QingURLRequestMetadataFn)QingHostDlsym(RTLD_DEFAULT, kQingHostURLRequestMetadataSymbolName);
            // The two Foundation overlay bridges are not exported by QNetwork
            // either; search every loaded image, and there is NO offset
            // fallback for them (Foundation's slide is never computed here).
            QingHostURLRequestBridgeFn = (QingURLRequestBridgeFn)QingHostDlsym(RTLD_DEFAULT, kQingHostURLRequestBridgeSymbolName);
            QingHostURLRequestUnbridgeFn = (QingURLRequestUnbridgeFn)QingHostDlsym(RTLD_DEFAULT, kQingHostURLRequestUnbridgeSymbolName);
            // Offset fallback for the two QNetwork symbols only; probe the
            // first 4 bytes of the target address before trusting the arithmetic.
            if (!QingHostNetworkClientSharedFn) {
                void *address = networkBase + kQingHostSharedOffset;
                if (QingFlashPhotoReadable(address, 4)) {
                    QingHostNetworkClientSharedFn = (QingNetworkClientSharedFn)address;
                    sharedSource = "offset";
                }
            }
            if (!QingHostApplySignatureFn) {
                void *address = networkBase + kQingHostApplySignatureOffset;
                if (QingFlashPhotoReadable(address, 4)) {
                    QingHostApplySignatureFn = (QingApplySignatureFn)address;
                    applySource = "offset";
                }
            }
            if (!QingHostNetworkClientSharedFn) {
                QingFlashPhotoLog(@"host signer unavailable: %s", kQingHostSharedSymbolName);
                return;
            }
            if (!QingHostApplySignatureFn) {
                QingFlashPhotoLog(@"host signer unavailable: %s", kQingHostApplySignatureSymbolName);
                return;
            }
            if (!QingHostURLRequestMetadataFn) {
                QingFlashPhotoLog(@"host signer unavailable: %s", kQingHostURLRequestMetadataSymbolName);
                return;
            }
            if (!QingHostURLRequestBridgeFn) {
                QingFlashPhotoLog(@"host signer unavailable: %s", kQingHostURLRequestBridgeSymbolName);
                return;
            }
            if (!QingHostURLRequestUnbridgeFn) {
                QingFlashPhotoLog(@"host signer unavailable: %s", kQingHostURLRequestUnbridgeSymbolName);
                return;
            }
            // All five symbols resolved: one line saying HOW (dlsym/offset),
            // so the next device log shows which path each symbol took.
            QingFlashPhotoLog(@"host signer resolved shared=%s apply=%s metadata=%s bridge=%s unbridge=%s",
                              sharedSource, applySource, metadataSource, bridgeSource, unbridgeSource);
            // QNetworkClient.shared once; the returned +1 is held forever.
            QingHostNetworkClientShared = QingHostNetworkClientSharedFn();
            if (!QingHostNetworkClientShared) {
                QingFlashPhotoLog(@"host signer unavailable: QNetworkClient.shared is nil");
                return;
            }
            // URLRequest layout self-check: a mismatch means the memory facts
            // no longer hold for this bundle — disable host signing and yield
            // to the unsigned send.
            const void *metadata = QingHostURLRequestMetadataFn();
            if (!metadata || !QingFlashPhotoReadable((const uint8_t *)metadata - sizeof(void *), sizeof(void *))) {
                QingFlashPhotoLog(@"host signer unavailable: urlrequest metadata unreadable");
                return;
            }
            void *valueWitnessTable = *(void **)((const uint8_t *)metadata - sizeof(void *));
            if (!valueWitnessTable ||
                !QingFlashPhotoReadable((const uint8_t *)valueWitnessTable + 0x40, sizeof(uint64_t) * 2)) {
                QingFlashPhotoLog(@"host signer unavailable: urlrequest value witness table unreadable");
                return;
            }
            uint64_t layoutSize = *(uint64_t *)((uint8_t *)valueWitnessTable + 0x40);
            uint64_t layoutStride = *(uint64_t *)((uint8_t *)valueWitnessTable + 0x48);
            if (layoutSize != 8 || layoutStride != 8) {
                QingFlashPhotoLog(@"urlrequest layout size=%llu stride=%llu (need 8/8), host signing disabled",
                                  (unsigned long long)layoutSize, (unsigned long long)layoutStride);
                return;
            }
            // Keep the metatype for the bridge/unbridge calls in
            // QingHostApplySignature (their swift_context argument).
            QingHostURLRequestMetadata = metadata;
            QingHostURLRequestLayoutOK = YES;
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"host signer resolve exception: %@", exception);
        }
    });
}

// Signs `request` with the HOST's own signer (QNetworkClient.shared.applySignature(to:)),
// so the result carries the exact X-Date / X-Nonce / X-Signature the host would send.
// The request is bridged into a Foundation-managed URLRequest, signed by the host,
// and the signed headers are copied back onto the caller's request. Returns NO
// (and logs once) when the symbols are missing, the bridge returns nil, or no
// X-Signature header was produced.
static BOOL QingHostApplySignature(NSMutableURLRequest *request) {
#if !QING_HOST_SIGNATURE_ENABLED
    QingFlashPhotoLog(@"host signature disabled by QING_HOST_SIGNATURE_ENABLED");
    return NO;
#endif
    if (![NSThread isMainThread]) {
        // applySignature(to:) runs host code with main-thread-dependent paths
        // (isMainThread checks, deviceTimeInfo); the caller is responsible for
        // dispatching to the main thread first.
        QingFlashPhotoLog(@"host signature skipped: not on the main thread");
        return NO;
    }
    QingHostResolveSigner();
    if (!QingHostApplySignatureFn || !QingHostNetworkClientShared || !QingHostURLRequestLayoutOK ||
        !QingHostURLRequestBridgeFn || !QingHostURLRequestUnbridgeFn || !QingHostURLRequestMetadata) {
        // Resolution already logged its single failure line.
        return NO;
    }
    // 1) Build a REAL Foundation.URLRequest value from the caller's request.
    //    The bridge takes its source at +0 (guaranteed — the callee retains and
    //    releases it around its own use), so pass `request` directly; there is
    //    nothing to release for the source (the caller keeps owning `request`),
    //    and the result slot ends up owning +1 of the box.
    void *slot = NULL;   // the 8-byte URLRequest value
    QingHostURLRequestBridgeFn(&slot, (__bridge void *)request, (void *)QingHostURLRequestMetadata);
    if (!slot) {
        QingFlashPhotoLog(@"host signature skipped: urlrequest bridge returned nil");
        return NO;
    }
    @try {
        // 2) Let the HOST signer mutate the genuine URLRequest value.
        QingHostApplySignatureFn(&slot, QingHostNetworkClientShared);
        // 3) Read the signed value back through Foundation: a +1 NSURLRequest copy
        //    holding every header. `slot` may now hold a different box (copy-on-write
        //    inside setValue), so release whatever is in it — exactly one objc_release.
        void *bridgedBack = QingHostURLRequestUnbridgeFn(&slot);
        NSDictionary<NSString *, NSString *> *signedHeaders = [(__bridge id)bridgedBack allHTTPHeaderFields];
        // Release before the loop: ARC keeps `signedHeaders` (and its values)
        // alive independently, so an NSException from setValue below can no
        // longer leak the unbridged request.
        objc_release(bridgedBack);   // NULL is fine: objc_release ignores nil
        for (NSString *headerField in signedHeaders) {
            [request setValue:signedHeaders[headerField] forHTTPHeaderField:headerField];
        }
        objc_release(slot);          // Swift box: objc_release is valid for Swift class instances
        NSString *signature = [request valueForHTTPHeaderField:@"X-Signature"];
        if (signature.length == 0) {
            QingFlashPhotoLog(@"host signature produced no X-Signature header");
            return NO;
        }
        // Header NAMES only — never any value — in every log line here.
        QingFlashPhotoLog(@"host signature applied headerNames=%@",
                          request.allHTTPHeaderFields.allKeys ?: @"(none)");
        return YES;
    }
    @catch (NSException *exception) {
        objc_release(slot);
        QingFlashPhotoLog(@"host signature exception: %@", exception);
        return NO;
    }
}

// ---------------------------------------------------------------------------
// Direct flash-photo detail request
// ---------------------------------------------------------------------------

// Error codes reported through kQingFlashPhotoDetailErrorDomain by
// QingFetchFlashPhotoDetail's completion.
typedef NS_ENUM(NSInteger, QingFlashPhotoDetailError) {
    // Response parsed but code != 0 (userInfo: code, msg).
    QingFlashPhotoDetailErrorRejected = 1,
    // code == 0 but data.image_url is missing or unusable.
    QingFlashPhotoDetailErrorNoImageURL = 2,
    // Connection error, non-2xx status or unparseable JSON (userInfo: status).
    QingFlashPhotoDetailErrorTransport = 3,
    // No API request headers harvested yet, so nothing was sent.
    QingFlashPhotoDetailErrorNoHeaders = 4,
};

static NSString *const kQingFlashPhotoDetailErrorDomain = @"qingXHook.FlashPhoto.Detail";

// Sends the flash-photo detail request DIRECTLY (2026-12-21 device evidence:
// the host viewer no longer issues one on our behalf — see the correction note
// above the report-block switch). Device-verified endpoint: GET
// https://api.qing2000.com/v2/api/chat/msg/flash-photo?media_id=<mediaID>&msg_id=<msgID>,
// response {"code":Int,"msg":String,"data":{"image_url":String,
// "remain_view_count":Int,"view_duration":Int}}. Headers come from
// QingHarvestedAPIHeaders() (transport-managed fields and the signature trio
// X-Date / X-Nonce / X-Signature already stripped — see
// QingHeaderIsTransportManaged); when none were harvested yet nothing is sent
// and the completion gets QingFlashPhotoDetailErrorNoHeaders. Right before
// send the request is signed on the main queue with the HOST's own signer
// (QingHostApplySignature → QNetworkClient.applySignature(to:), which writes
// X-Date / X-Nonce / X-Signature fresh); a signing failure is logged
// ("detail request unsigned") but the request is still sent, so the log shows
// the real server verdict. Runs on the shared
// default session (system cookie store); the request carries a query, so the
// report-block matcher never drops it. completion(imageURL, requestHeaders,
// error) always runs on the main thread: on success imageURL is non-empty and
// requestHeaders are the headers actually sent; on failure both are nil.
static void QingFetchFlashPhotoDetail(NSString *mediaID, NSString *msgID,
                                       void (^completion)(NSString *imageURL, NSDictionary<NSString *, NSString *> *requestHeaders, NSError *error)) {
    if (!completion) {
        QingFlashPhotoLog(@"detail request skipped: completion is nil");
        return;
    }
    void (^mainThreadCompletion)(NSString *, NSDictionary<NSString *, NSString *> *, NSError *) = ^(NSString *imageURL, NSDictionary<NSString *, NSString *> *requestHeaders, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            completion(imageURL, requestHeaders, error);
        });
    };
    @try {
        NSDictionary<NSString *, NSString *> *headers = QingHarvestedAPIHeaders();
        if (!headers.count) {
            QingFlashPhotoLog(@"detail request skipped msg=%@: no harvested headers", msgID);
            mainThreadCompletion(nil, nil,
                                 [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                     code:QingFlashPhotoDetailErrorNoHeaders
                                                 userInfo:nil]);
            return;
        }
        NSURLComponents *components = [NSURLComponents componentsWithString:@"https://api.qing2000.com"];
        components.path = kQingFlashPhotoRequestPath;
        components.queryItems = @[[NSURLQueryItem queryItemWithName:@"media_id" value:(mediaID ?: @"")],
                                  [NSURLQueryItem queryItemWithName:@"msg_id" value:(msgID ?: @"")]];
        NSURL *detailURL = components.URL;
        if (!detailURL) {
            QingFlashPhotoLog(@"detail request skipped msg=%@: url build failed", msgID);
            mainThreadCompletion(nil, nil,
                                 [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                     code:QingFlashPhotoDetailErrorTransport
                                                 userInfo:nil]);
            return;
        }
        NSMutableURLRequest *detailRequest = [[NSMutableURLRequest alloc] initWithURL:detailURL
                                                                          cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                                                      timeoutInterval:15.0];
        detailRequest.HTTPMethod = @"GET";
        for (NSString *headerField in headers) {
            NSString *headerValue = headers[headerField];
            if (headerValue) {
                [detailRequest setValue:headerValue forHTTPHeaderField:headerField];
            }
        }
        // Signing and sending happen on the MAIN queue: applySignature(to:)
        // runs host code with main-thread-dependent paths (isMainThread checks,
        // deviceTimeInfo). A signing failure is logged but does NOT block the
        // send — the response then shows the real server verdict in the log.
        dispatch_async(dispatch_get_main_queue(), ^{
            @try {
                BOOL signedOK = QingHostApplySignature(detailRequest);
                if (!signedOK) {
                    QingFlashPhotoLog(@"detail request unsigned msg=%@: host signer unavailable", msgID);
                }
                QingFlashPhotoLog(@"detail request send msg=%@ url=%@ signed=%d headerNames=%@",
                                  msgID, detailURL, (int)signedOK,
                                  detailRequest.allHTTPHeaderFields.allKeys ?: @"(none)");
                // Weak task reference: the completion block runs while the session still
                // holds the task, and a strong capture would form a retain cycle
                // (task -> completion block -> block context -> task).
                __block __weak NSURLSessionDataTask *weakTask = nil;
                NSURLSessionDataTask *task = [QingFlashPhotoDownloadSession() dataTaskWithRequest:detailRequest completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
                    @try {
                        NSURLSessionDataTask *owningTask = weakTask;
                        NSHTTPURLResponse *httpResponse = ([response isKindOfClass:[NSHTTPURLResponse class]] ? (NSHTTPURLResponse *)response : nil);
                        long statusCode = (httpResponse ? (long)httpResponse.statusCode : 0);
                        // Headers actually sent (the session may append its own fields).
                        NSDictionary<NSString *, NSString *> *sentHeaders = owningTask.currentRequest.allHTTPHeaderFields;
                        if (!sentHeaders.count) {
                            sentHeaders = detailRequest.allHTTPHeaderFields;
                        }
                        NSDictionary *rootObject = nil;
                        if (data.length > 0) {
                            id parsedObject = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
                            if ([parsedObject isKindOfClass:[NSDictionary class]]) {
                                rootObject = parsedObject;
                            }
                        }
                        // Transport failure: connection error, non-2xx or unparseable JSON.
                        // The body snippet is the RESPONSE body (never request data), safe to log.
                        if (error || !httpResponse || statusCode < 200 || statusCode > 299 || !rootObject) {
                            QingFlashPhotoLog(@"detail request failed msg=%@ status=%@ error=%@ body=%@",
                                              msgID, @(statusCode), error,
                                              QingFlashPhotoLogResponseBody(data, 200) ?: @"(none)");
                            mainThreadCompletion(nil, nil,
                                                 [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                                     code:QingFlashPhotoDetailErrorTransport
                                                                 userInfo:@{@"status": @(statusCode)}]);
                            return;
                        }
                        id codeValue = rootObject[@"code"];
                        BOOL codeIsZero = ([codeValue isKindOfClass:[NSNumber class]] && [codeValue integerValue] == 0);
                        if (!codeIsZero) {
                            // Business rejection: response parsed but code != 0.
                            NSString *serverMessage = ([rootObject[@"msg"] isKindOfClass:[NSString class]] ? rootObject[@"msg"] : @"");
                            QingFlashPhotoLog(@"detail request rejected msg=%@ status=%ld code=%@ msg=%@",
                                              msgID, statusCode, codeValue, serverMessage);
                            mainThreadCompletion(nil, nil,
                                                 [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                                     code:QingFlashPhotoDetailErrorRejected
                                                                 userInfo:@{@"code": codeValue ?: [NSNull null],
                                                                            @"msg": serverMessage}]);
                            return;
                        }
                        NSDictionary *dataObject = ([rootObject[@"data"] isKindOfClass:[NSDictionary class]] ? rootObject[@"data"] : nil);
                        NSString *imageURLString = dataObject[@"image_url"];
                        if (![imageURLString isKindOfClass:[NSString class]] || imageURLString.length == 0) {
                            QingFlashPhotoLog(@"detail request no image_url msg=%@ code=%@", msgID, codeValue);
                            mainThreadCompletion(nil, nil,
                                                 [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                                     code:QingFlashPhotoDetailErrorNoImageURL
                                                                 userInfo:nil]);
                            return;
                        }
                        QingFlashPhotoLog(@"detail request ok msg=%@ status=%ld code=%@ image_url=%@",
                                          msgID, statusCode, codeValue, imageURLString);
                        mainThreadCompletion(imageURLString, sentHeaders, nil);
                    }
                    @catch (NSException *exception) {
                        QingFlashPhotoLog(@"detail completion exception: %@", exception);
                        mainThreadCompletion(nil, nil,
                                             [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                                 code:QingFlashPhotoDetailErrorTransport
                                                             userInfo:nil]);
                    }
                }];
                weakTask = task;
                // Flag around resume: the resume hook runs synchronously on this thread,
                // so it sees the flag and skips harvesting the module's own request.
                QingFlashPhotoOwnRequest = YES;
                @try {
                    [task resume];
                }
                @finally {
                    QingFlashPhotoOwnRequest = NO;
                }
            }
            @catch (NSException *exception) {
                QingFlashPhotoLog(@"detail request exception: %@", exception);
                mainThreadCompletion(nil, nil,
                                     [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                         code:QingFlashPhotoDetailErrorTransport
                                                     userInfo:nil]);
            }
        });
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"detail request exception: %@", exception);
        mainThreadCompletion(nil, nil,
                             [NSError errorWithDomain:kQingFlashPhotoDetailErrorDomain
                                                 code:QingFlashPhotoDetailErrorTransport
                                             userInfo:nil]);
    }
}

// ---------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------

// YES when `cls` declares `selector` in its OWN method list (class_copyMethodList
// never walks superclasses).
static BOOL QingClassDeclaresSelector(Class cls, SEL selector) {
    if (!cls || !selector) {
        return NO;
    }
    unsigned int methodCount = 0;
    Method *methods = class_copyMethodList(cls, &methodCount);
    BOOL declares = NO;
    for (unsigned int methodIndex = 0; methodIndex < methodCount; methodIndex++) {
        if (method_getName(methods[methodIndex]) == selector) {
            declares = YES;
            break;
        }
    }
    free(methods);
    return declares;
}

// Nearest class at or above `startClass`, walking the superclass chain, that
// declares `selector` itself — the class objc_msgSend resolves for an instance
// of startClass. NULL when none does.
static Class QingResumeDeclaringClass(Class startClass, SEL selector) {
    for (Class cls = startClass; cls; cls = class_getSuperclass(cls)) {
        if (QingClassDeclaresSelector(cls, selector)) {
            return cls;
        }
    }
    return NULL;
}

// Original -resume IMPs captured by QingScanAndHookResumeSubclasses, keyed by
// class name (NSStringFromClass) and stored as NSValue pointer values. The
// 2026-12-21 device log never showed "task marked" although the host clearly
// resumed its flash-photo detail request: the [NSURLSessionTask class]
// replacement cannot reach subclasses that override -resume in their own method
// list, so that scan replaces each such override with QingHookResume and this
// table lets QingHookResume dispatch each call back to the original of the
// NEAREST declaring ancestor class — which is not always the receiver's own
// class (2026-12-21 device log: the only -resume-declaring subclass found is
// __NSCFURLLocalStreamTask — "resume subclass hooked class=__NSCFURLLocalStreamTask
// total=1" — and CFNetwork's data tasks (__NSCFLocalDataTask) inherit -resume
// from it, so a data task instance resolves through that declaring ancestor
// even though it declares nothing itself). Guarded by QingResumeHooksLock() because
// the scan runs on the main queue while -resume calls arrive on session
// delegate queues.
static NSMutableDictionary<NSString *, NSValue *> *QingResumeOriginalIMPs(void) {
    static NSMutableDictionary *originalIMPs;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{ originalIMPs = [NSMutableDictionary dictionary]; });
    return originalIMPs;
}

static NSLock *QingResumeHooksLock(void) {
    static NSLock *lock;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{ lock = [[NSLock alloc] init]; });
    return lock;
}

// Cumulative number of task classes hooked by QingScanAndHookResumeSubclasses;
// reported in the one-shot summary log as resumeClasses=<n>.
static NSInteger QingResumeHookedClassCount = 0;

// Hook for -[NSURLSessionTask resume]: installed on the base class AND on
// concrete subclasses that declare -resume (QingScanAndHookResumeSubclasses
// below). The outermost entry per task — the host's real resume dispatch —
// harvests host API request headers, logs a diagnostic line for any URL
// containing "flash", and marks tasks targeting the flash-photo endpoint before
// they start (host fact: Moya labels 9/10 share that path). Every entry then
// calls through to the original implementation of the NEAREST ancestor class
// that declares -resume itself; a nested [super resume] re-enters this hook and
// only dispatches (per-task marker kQingResumeDispatchingClassKey), so each
// layer's original runs exactly once and cannot loop back to itself.
static void QingHookResume(id self, SEL _cmd) {
    // Per-task dispatching marker: NSValue wrapping the Class whose original
    // -resume is currently running, or nil on the outermost entry for this task.
    NSValue *outerDispatching = objc_getAssociatedObject(self, &kQingResumeDispatchingClassKey);
    Class dispatchingClass = (outerDispatching ? (__bridge Class)[outerDispatching pointerValue] : NULL);
    if (!dispatchingClass) {
        @try {
            NSURLSessionTask *task = (NSURLSessionTask *)self;
            NSURLRequest *request = task.currentRequest ?: task.originalRequest;
            NSURL *url = request.URL;
            // Harvest the latest host API request headers (any /v2/ path on the
            // production host) so later direct requests can replay authentication.
            // The module's own detail request skips harvesting via the flag set
            // around its synchronous [task resume].
            if (url && !QingFlashPhotoOwnRequest) {
                NSString *requestHost = url.host.lowercaseString;
                BOOL isAPIRequest = (url.path.length > 0 &&
                                     [url.path hasPrefix:@"/v2/"] &&
                                     ([requestHost isEqualToString:@"api.qing2000.com"] ||
                                      [requestHost hasSuffix:@".qing2000.com"]));
                if (isAPIRequest) {
                    QingHarvestAPIHeadersFromRequest(request);
                }
            }
            // Diagnostic ahead of the matchers: any URL mentioning "flash" gets one
            // line with header NAMES only (never values), so the next device log
            // shows the real URL even when no matcher below fires.
            if (url.absoluteString.length &&
                [url.absoluteString rangeOfString:@"flash" options:NSCaseInsensitiveSearch].location != NSNotFound) {
                QingFlashPhotoLog(@"api request task=%p method=%@ url=%@ headerNames=%@",
                                  task, request.HTTPMethod ?: @"(none)", url,
                                  request.allHTTPHeaderFields.allKeys ?: @"(none)");
            }
#if QING_FLASH_PHOTO_BLOCK_REPORT_ENABLED
            // Drop the inferred "report as viewed" request before it can start:
            // returning without calling the original implementation means the
            // request is never sent at all. Only reachable on the outermost
            // entry, so the early return cannot skip a pending dispatch restore.
            if (url && QingRequestIsFlashPhotoReport(url) &&
                [NSDate date].timeIntervalSince1970 < QingFlashPhotoReportBlockUntil) {
                QingFlashPhotoLog(@"report blocked task=%p method=%@ body=%@",
                                  task, request.HTTPMethod ?: @"(none)",
                                  QingFlashPhotoLogRequestBody(request.HTTPBody) ?: @"(none)");
                return;
            }
#endif
            if (url && QingRequestTargetsFlashPhoto(url) && !objc_getAssociatedObject(task, &kQingFlashPhotoMarkedKey)) {
                objc_setAssociatedObject(task, &kQingFlashPhotoMarkedKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
                // Announce the (first) marking per message instead of a global
                // timestamp; the convert module resolves it on the main thread.
                NSString *markedRequestURL = url.absoluteString;
                dispatch_async(dispatch_get_main_queue(), ^{
                    [[NSNotificationCenter defaultCenter] postNotificationName:kQingFlashPhotoRequestStartedNotification
                                                                        object:nil
                                                                      userInfo:@{kQingFlashPhotoRequestURLKey: markedRequestURL}];
                });
                // The spec wants [task session].delegate's class name, but NSURLSessionTask
                // has no public `session` property in the iOS SDK headers; read it via KVC
                // (runtime getter/ivar) and fall back to (nil) when unavailable.
                NSURLSession *owningSession = nil;
                @try {
                    owningSession = [task valueForKey:@"session"];
                }
                @catch (NSException *exception) {
                    owningSession = nil;
                }
                id sessionDelegate = owningSession.delegate;
                NSString *delegateName = sessionDelegate ? NSStringFromClass([sessionDelegate class]) : @"(nil)";
                QingFlashPhotoLog(@"task marked task=%p url=%@ method=%@ body=%@ sessionDelegate=%@",
                                  task, url, request.HTTPMethod ?: @"(none)",
                                  QingFlashPhotoLogRequestBody(request.HTTPBody) ?: @"(none)", delegateName);
            }
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"resume hook exception: %@", exception);
        }
    }
    // Dispatch by the NEAREST class at or above the receiver that declares
    // -resume in its OWN method list — that is the class whose implementation
    // objc_msgSend actually resolved to this hook (2026-12-21 device log: the
    // declaring subclass is __NSCFURLLocalStreamTask and a __NSCFLocalDataTask
    // instance inherits -resume from it, declaring nothing itself). On a nested
    // [super resume] entry the search starts one level
    // ABOVE the class currently dispatching, so the super call cannot hit the
    // same saved IMP again (no infinite recursion) and every layer's original
    // runs exactly once. The lock is never held while the original runs — the
    // original may re-enter this hook through [super resume].
    Class startClass = (dispatchingClass ? class_getSuperclass(dispatchingClass) : object_getClass(self));
    Class declaringClass = QingResumeDeclaringClass(startClass, _cmd);
    void (*originalResume)(id, SEL) = NULL;
    if (declaringClass == [NSURLSessionTask class]) {
        // The base class declares -resume too, but its displaced implementation
        // lives in QingOrigResume (saved by QingInstallResumeHook), not in the
        // per-subclass table.
        originalResume = QingOrigResume;
    } else if (declaringClass) {
        NSString *declaringName = NSStringFromClass(declaringClass);
        [QingResumeHooksLock() lock];
        NSValue *savedIMP = QingResumeOriginalIMPs()[declaringName];
        [QingResumeHooksLock() unlock];
        if (savedIMP) {
            originalResume = (void (*)(id, SEL))[savedIMP pointerValue];
        }
    }
    if (!originalResume) {
        // No declaring ancestor found, or its table entry is missing: fall back
        // to the base implementation. Only when even that is absent (the base
        // install failed) is the resume call dropped.
        originalResume = QingOrigResume;
    }
    if (!originalResume) {
        objc_setAssociatedObject(self, &kQingResumeDispatchingClassKey, outerDispatching, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        return;
    }
    objc_setAssociatedObject(self, &kQingResumeDispatchingClassKey, [NSValue valueWithPointer:(__bridge void *)declaringClass], OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    @try {
        originalResume(self, _cmd);
    }
    @finally {
        // Restore whatever the outer level had recorded (nil at the outermost),
        // so a [super resume] chain of any depth unwinds exactly per layer.
        objc_setAssociatedObject(self, &kQingResumeDispatchingClassKey, outerDispatching, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
}

// Repeatable, idempotent scan: replaces -resume with QingHookResume on every
// registered class that (a) really subclasses NSURLSessionTask, (b) declares
// -resume in its OWN method list (QingClassDeclaresSelector) and (c) is not
// hooked yet. Classes that inherit -resume unchanged resolve through their
// nearest declaring ancestor, so only own declarations need per-class
// replacements, and QingHookResume dispatches each call back to that ancestor's
// original — with a per-task dispatching marker (kQingResumeDispatchingClassKey)
// so a nested [super resume] only dispatches and every layer's original runs
// exactly once. CFNetwork's concrete task classes can register after this
// dylib's constructor, hence the rescan on every SessionDelegate install round
// and one final scan 30 s later. Returns the number of classes newly hooked by
// this pass.
static NSInteger QingScanAndHookResumeSubclasses(void) {
    NSInteger newlyHooked = 0;
    unsigned int classCount = 0;
    Class *allClasses = objc_copyClassList(&classCount);
    if (!allClasses) {
        return 0;
    }
    @try {
        for (unsigned int classIndex = 0; classIndex < classCount; classIndex++) {
            Class taskClass = allClasses[classIndex];
            if (!taskClass || taskClass == [NSURLSessionTask class]) {
                continue;
            }
            BOOL isTaskSubclass = NO;
            for (Class ancestor = class_getSuperclass(taskClass); ancestor; ancestor = class_getSuperclass(ancestor)) {
                if (ancestor == [NSURLSessionTask class]) {
                    isTaskSubclass = YES;
                    break;
                }
            }
            if (!isTaskSubclass) {
                continue;
            }
            NSString *className = NSStringFromClass(taskClass);
            [QingResumeHooksLock() lock];
            BOOL alreadyHooked = (QingResumeOriginalIMPs()[className] != nil);
            [QingResumeHooksLock() unlock];
            if (alreadyHooked) {
                continue;
            }
            if (!QingClassDeclaresSelector(taskClass, @selector(resume))) {
                continue;
            }
            @try {
                Method resumeMethod = class_getInstanceMethod(taskClass, @selector(resume));
                if (!resumeMethod) {
                    continue;
                }
                IMP originalIMP = method_getImplementation(resumeMethod);
                // Record BEFORE replacing: until method_setImplementation runs,
                // the method still resolves to the old IMP, so the hook cannot
                // even be entered and there is no window where a hook call finds
                // an empty table (the reverse order would open exactly that
                // window between the two statements).
                [QingResumeHooksLock() lock];
                QingResumeOriginalIMPs()[className] = [NSValue valueWithPointer:(void *)originalIMP];
                QingResumeHookedClassCount += 1;
                NSInteger hookedTotal = QingResumeHookedClassCount;
                [QingResumeHooksLock() unlock];
                method_setImplementation(resumeMethod, (IMP)QingHookResume);
                newlyHooked += 1;
                QingFlashPhotoLog(@"resume subclass hooked class=%@ total=%ld", className, (long)hookedTotal);
            }
            @catch (NSException *exception) {
                QingFlashPhotoLog(@"resume subclass hook exception class=%@: %@", className, exception);
            }
        }
    }
    @finally {
        free(allClasses);
    }
    return newlyHooked;
}

// Hook for SessionDelegate URLSession:dataTask:didReceiveResponse:completionHandler:.
// Backfills the mark for tasks that skipped the resume hook and allocates the
// response body buffer for marked tasks. completionHandler is always forwarded
// to the original implementation.
static void QingHookDidReceiveResponse(id self, SEL _cmd, NSURLSession *session, NSURLSessionDataTask *dataTask, NSURLResponse *response, void (^completionHandler)(NSURLSessionResponseDisposition)) {
    @try {
        NSURLRequest *request = dataTask.currentRequest ?: dataTask.originalRequest;
        NSURL *url = request.URL;
        BOOL marked = (objc_getAssociatedObject(dataTask, &kQingFlashPhotoMarkedKey) != nil);
        if (!marked && url && QingRequestTargetsFlashPhoto(url)) {
            objc_setAssociatedObject(dataTask, &kQingFlashPhotoMarkedKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            marked = YES;
            NSString *markedRequestURL = url.absoluteString;
            dispatch_async(dispatch_get_main_queue(), ^{
                [[NSNotificationCenter defaultCenter] postNotificationName:kQingFlashPhotoRequestStartedNotification
                                                                    object:nil
                                                                  userInfo:@{kQingFlashPhotoRequestURLKey: markedRequestURL}];
            });
            QingFlashPhotoLog(@"task marked (late) task=%p url=%@ method=%@ body=%@",
                              dataTask, url, request.HTTPMethod ?: @"(none)",
                              QingFlashPhotoLogRequestBody(request.HTTPBody) ?: @"(none)");
        }
        if (marked) {
            objc_setAssociatedObject(dataTask, &kQingFlashPhotoBufferKey, [NSMutableData data], OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            NSInteger statusCode = 0;
            if ([response isKindOfClass:[NSHTTPURLResponse class]]) {
                statusCode = [(NSHTTPURLResponse *)response statusCode];
            }
            QingFlashPhotoLog(@"response task=%p status=%ld", dataTask, (long)statusCode);
        }
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"didReceiveResponse hook exception: %@", exception);
    }
    if (QingOrigDidReceiveResponse) {
        QingOrigDidReceiveResponse(self, _cmd, session, dataTask, response, completionHandler);
    }
}

// Hook for SessionDelegate URLSession:dataTask:didReceiveData:. Appends response
// chunks to the buffer of marked tasks, then always calls the original.
static void QingHookDidReceiveData(id self, SEL _cmd, NSURLSession *session, NSURLSessionDataTask *dataTask, NSData *data) {
    @try {
        NSMutableData *buffer = objc_getAssociatedObject(dataTask, &kQingFlashPhotoBufferKey);
        if (buffer) {
            [buffer appendData:data];
        }
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"didReceiveData hook exception: %@", exception);
    }
    if (QingOrigDidReceiveData) {
        QingOrigDidReceiveData(self, _cmd, session, dataTask, data);
    }
}

// Hook for SessionDelegate URLSession:task:didCompleteWithError:. Calls the
// original first (per spec), then parses the buffered flash-photo response
// exactly once: the mark is consumed first so redirects/retries cannot
// double-process a task. On success hands image_url to the downloader.
static void QingHookDidComplete(id self, SEL _cmd, NSURLSession *session, NSURLSessionTask *task, NSError *error) {
    if (QingOrigDidComplete) {
        QingOrigDidComplete(self, _cmd, session, task, error);
    }
    @try {
        if (!objc_getAssociatedObject(task, &kQingFlashPhotoMarkedKey)) {
            return;
        }
        objc_setAssociatedObject(task, &kQingFlashPhotoMarkedKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        NSMutableData *buffer = objc_getAssociatedObject(task, &kQingFlashPhotoBufferKey);
        objc_setAssociatedObject(task, &kQingFlashPhotoBufferKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        if (error) {
            QingFlashPhotoLog(@"task failed task=%p error=%@", task, error);
            return;
        }
        NSDictionary *rootObject = nil;
        if (buffer.length > 0) {
            id parsedObject = [NSJSONSerialization JSONObjectWithData:buffer options:0 error:NULL];
            if ([parsedObject isKindOfClass:[NSDictionary class]]) {
                rootObject = parsedObject;
            }
        }
        NSDictionary *dataObject = nil;
        if ([[rootObject objectForKey:@"data"] isKindOfClass:[NSDictionary class]]) {
            dataObject = [rootObject objectForKey:@"data"];
        }
        NSString *imageURLString = dataObject[@"image_url"];
        if (![imageURLString isKindOfClass:[NSString class]] || imageURLString.length == 0) {
            QingFlashPhotoLog(@"no image_url in response code=%@ msg=%@ bytes=%lu",
                              [rootObject objectForKey:@"code"], [rootObject objectForKey:@"msg"],
                              (unsigned long)buffer.length);
            return;
        }
        QingFlashPhotoLog(@"image_url captured task=%p url=%@ remain_view_count=%@ view_duration=%@",
                          task, imageURLString,
                          dataObject[@"remain_view_count"], dataObject[@"view_duration"]);
        // No download / overlay here anymore: publish the captured url for the
        // convert module (QingFlashPhotoConvert.h). Device-verified: the detail
        // request is a GET with media_id/msg_id in the query, so the request URL
        // is the primary attribution key; a request body (when one exists) is
        // attached as a fallback and truncated to keep notifications lightweight.
        // The request headers are forwarded so the image download can replay the
        // authenticated request against the private CDN path.
        NSURL *requestURL = task.currentRequest.URL ?: task.originalRequest.URL;
        NSDictionary *requestHeaders = task.currentRequest.allHTTPHeaderFields;
        if (!requestHeaders.count) {
            requestHeaders = task.originalRequest.allHTTPHeaderFields;
        }
        NSData *requestBody = task.currentRequest.HTTPBody;
        if (!requestBody.length) {
            requestBody = task.originalRequest.HTTPBody;
        }
        NSMutableDictionary *userInfo = [NSMutableDictionary dictionaryWithObject:imageURLString forKey:kQingFlashPhotoImageURLKey];
        if (requestURL.absoluteString.length) {
            userInfo[kQingFlashPhotoRequestURLKey] = requestURL.absoluteString;
        }
        if (requestHeaders.count) {
            userInfo[kQingFlashPhotoRequestHeadersKey] = requestHeaders;
        }
        if (requestBody.length) {
            NSString *requestBodyString = [[NSString alloc] initWithData:requestBody encoding:NSUTF8StringEncoding];
            if (requestBodyString.length > 2048) {
                requestBodyString = [requestBodyString substringToIndex:2048];
            }
            if (requestBodyString.length) {
                userInfo[kQingFlashPhotoRequestBodyKey] = requestBodyString;
            }
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            [[NSNotificationCenter defaultCenter] postNotificationName:kQingFlashPhotoURLCapturedNotification
                                                                object:nil
                                                              userInfo:[userInfo copy]];
        });
    }
    @catch (NSException *exception) {
        QingFlashPhotoLog(@"didComplete hook exception: %@", exception);
    }
}

// ---------------------------------------------------------------------------
// Hook installation (pure ObjC runtime, no Substrate/Logos)
// ---------------------------------------------------------------------------

// Swaps one instance method implementation and returns the original IMP
// (nil when the method is absent from the class hierarchy).
static IMP QingReplaceInstanceImplementation(Class targetClass, SEL selector, IMP replacementIMP) {
    Method targetMethod = class_getInstanceMethod(targetClass, selector);
    if (!targetMethod) {
        return NULL;
    }
    IMP originalIMP = method_getImplementation(targetMethod);
    method_setImplementation(targetMethod, replacementIMP);
    return originalIMP;
}

// Installs the -resume hook immediately; independent of the SessionDelegate retry loop.
static void QingInstallResumeHook(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            IMP originalIMP = QingReplaceInstanceImplementation([NSURLSessionTask class], @selector(resume), (IMP)QingHookResume);
            if (!originalIMP) {
                QingFlashPhotoLog(@"resume method not found, hook skipped");
                return;
            }
            QingOrigResume = (void (*)(id, SEL))originalIMP;
            QingResumeHookInstalled = YES;
            // Base hook in place — pick up overriding subclasses right away.
            // Scanned only on a SUCCESSFUL base install: QingHookResume's
            // fallback path is QingOrigResume, which must exist for classes the
            // scan does not replace.
            QingScanAndHookResumeSubclasses();
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"resume install exception: %@", exception);
        }
    });
}

// The three SessionDelegate hooks below each install exactly once (own
// dispatch_once); they only run once the Alamofire class resolves, so a failed
// lookup never burns their dispatch_once tokens and retries can still install.
static void QingInstallResponseHook(Class delegateClass) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            IMP originalIMP = QingReplaceInstanceImplementation(delegateClass,
                @selector(URLSession:dataTask:didReceiveResponse:completionHandler:),
                (IMP)QingHookDidReceiveResponse);
            if (!originalIMP) {
                QingFlashPhotoLog(@"didReceiveResponse method not found on %@", delegateClass);
                return;
            }
            QingOrigDidReceiveResponse = (void (*)(id, SEL, NSURLSession *, NSURLSessionDataTask *, NSURLResponse *, void (^)(NSURLSessionResponseDisposition)))originalIMP;
            QingResponseHookInstalled = YES;
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"didReceiveResponse install exception: %@", exception);
        }
    });
}

static void QingInstallDataHook(Class delegateClass) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            IMP originalIMP = QingReplaceInstanceImplementation(delegateClass,
                @selector(URLSession:dataTask:didReceiveData:),
                (IMP)QingHookDidReceiveData);
            if (!originalIMP) {
                QingFlashPhotoLog(@"didReceiveData method not found on %@", delegateClass);
                return;
            }
            QingOrigDidReceiveData = (void (*)(id, SEL, NSURLSession *, NSURLSessionDataTask *, NSData *))originalIMP;
            QingDataHookInstalled = YES;
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"didReceiveData install exception: %@", exception);
        }
    });
}

static void QingInstallCompleteHook(Class delegateClass) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            IMP originalIMP = QingReplaceInstanceImplementation(delegateClass,
                @selector(URLSession:task:didCompleteWithError:),
                (IMP)QingHookDidComplete);
            if (!originalIMP) {
                QingFlashPhotoLog(@"didCompleteWithError method not found on %@", delegateClass);
                return;
            }
            QingOrigDidComplete = (void (*)(id, SEL, NSURLSession *, NSURLSessionTask *, NSError *))originalIMP;
            QingCompleteHookInstalled = YES;
        }
        @catch (NSException *exception) {
            QingFlashPhotoLog(@"didCompleteWithError install exception: %@", exception);
        }
    });
}

// Resolves _TtC9Alamofire15SessionDelegate (may not be loaded yet when the dylib
// constructor runs); retries on the main queue up to kQingFlashPhotoInstallAttempts
// times, kQingFlashPhotoInstallRetryDelay seconds apart. The resume hook is not affected.
static void QingInstallSessionDelegateHooks(void) {
    static NSInteger retryCount = 0;
    // Every round — retry, success and give-up alike — rescans for concrete
    // NSURLSessionTask subclasses that override -resume: CFNetwork may register
    // them later than this dylib's constructor ran.
    QingScanAndHookResumeSubclasses();
    Class delegateClass = NSClassFromString(kQingFlashPhotoSessionDelegateClass);
    if (!delegateClass) {
        if (retryCount >= kQingFlashPhotoInstallAttempts) {
            QingFlashPhotoLog(@"class %@ not found after %ld retries, give up",
                              kQingFlashPhotoSessionDelegateClass, (long)retryCount);
            return;
        }
        retryCount += 1;
        QingFlashPhotoLog(@"class %@ not found (retry %ld/%ld in %.1fs)",
                          kQingFlashPhotoSessionDelegateClass,
                          (long)retryCount, (long)kQingFlashPhotoInstallAttempts,
                          kQingFlashPhotoInstallRetryDelay);
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(kQingFlashPhotoInstallRetryDelay * NSEC_PER_SEC)),
                       dispatch_get_main_queue(), ^{
            QingInstallSessionDelegateHooks();
        });
        return;
    }
    QingInstallResponseHook(delegateClass);
    QingInstallDataHook(delegateClass);
    QingInstallCompleteHook(delegateClass);
    QingFlashPhotoLog(@"hooks installed resume=%d response=%d data=%d complete=%d resumeClasses=%d",
                      (int)QingResumeHookInstalled, (int)QingResponseHookInstalled,
                      (int)QingDataHookInstalled, (int)QingCompleteHookInstalled,
                      (int)QingResumeHookedClassCount);
}

// Single public entry point. Idempotent: safe to call multiple times; the dylib
// constructor calls it once. The resume hook installs immediately; the Alamofire
// SessionDelegate hooks install as soon as the class resolves (with retries).
static void QingInstallFlashPhotoCaptureHooks(void) {
#if QING_FLASH_PHOTO_CAPTURE_ENABLED
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        QingInstallResumeHook();
        QingInstallSessionDelegateHooks();
        // One final late scan on the main queue: task classes can register long
        // after the constructor and after every SessionDelegate retry round.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(kQingFlashPhotoResumeScanFinalDelay * NSEC_PER_SEC)),
                       dispatch_get_main_queue(), ^{
            QingScanAndHookResumeSubclasses();
        });
    });
#else
    QingFlashPhotoLog(@"capture disabled by QING_FLASH_PHOTO_CAPTURE_ENABLED, skip install");
#endif
}
