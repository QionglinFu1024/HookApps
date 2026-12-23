//
//  QingRecallGuard.h
//
//  QingXHook red-team PoC module for Qing iOS 1.7.4: keeps messages RECALLED
//  BY THE PEER visible in private (1:1) chats. When the peer recalls a
//  message, markRecalled writes the notice into extraJSON. For text,
//  read content directly from the WCDB entity and leave the host tip
//  intact when no original is available. Recovered content is
//  rendered by the host and a pale-yellow status line (a small rounded
//  pill) sits below the cell — for peer text and peer normal photos when
//  kept (msgType 1/2), and for PEER flash photos in private chats always
//  (msgType 9, where the line also carries the fetch state and action); the
//  flash photos' in-image pink badge is gone. Group chats, box sessions and OWN
//  recalls are left untouched (they keep the host's original
//  "撤回了一条消息" tip). Because the database
//  always stays in the recalled state, every reload, restart and offline
//  recall sync flows through the same transform path and is covered
//  automatically — recalls that happened while the app was not running are
//  kept too.
//
//  Host facts this module is built on (verified in advance — do not
//  re-research; offsets/symbols/calling conventions below are all confirmed
//  against Qing 1.7.4 / QIMKit):
//  - QMessageItem (Swift struct, size 0x138): msgID String at +0x08 (two
//    64-bit words); convID String +0x18; convType u8 +0x28 (0=box, 1=private,
//    2=group); msgType u8 +0x29; model (QMessageContentModel enum, 24 bytes)
//    at +0x30 — the first word's low 60 bits are the model object pointer and
//    the high 4 bits the case number, case 9 = tip model; isRecalled u8 +0x59;
//    fromQid String +0xb0.
//  - QMessageEntity (Swift class, instance size 0x128): msgID +0x18; convType
//    u8 +0x38; msgType u8 +0x39; content String? +0x40; extraJSON String?
//    +0x50; isRecalled u8 +0x68. A Swift String? is nil iff its second word
//    is 0. Native Swift Strings are decoded with QingDecodeSwiftString()
//    (QingSwiftString.h).
//  - QIMKit exported functions (resolve via dlsym first, image base + offset
//    as fallback; image base = _dyld_get_image_header of the QIMKit image):
//      _$s6QIMKit15QMessageServiceC6sharedACvgZ                       offset 0x2485c8
//        QMessageService.shared — returns +1, held forever here;
//        called as void *(*)(void).
//      _$s6QIMKit13QMessageStoreC3get5msgIDAA0B6EntityCSgSS_tF        offset 0x25c2a0
//        QMessageStore.get(msgID:) -> QMessageEntity? — synchronous database
//        read; called as void *(*)(uint64_t w0, uint64_t w1) where the two
//        words are the String value, self is ignored; returns +1 entity or
//        NULL (release with objc_release).
//      _$s6QIMKit15QMessageServiceC16makeContentModel4fromAA0beF0OAA0B6EntityC_tFZ
//        offset 0x24858c
//        QMessageService.makeContentModel(from:) — builds the content model
//        from an entity. The Swift implementation returns the three
//        model words directly in x0, x1 and x2 (see 0x2529f4–0x252a1c).
//      _$s6QIMKit12QMessageItemVMa                                    offset 0x240060
//      _$s6QIMKit20QMessageContentModelOMa                            offset 0x23a47c
//        Swift metadata accessors, called as const void *(*)(void).
//      _$s6QIMKit15QMessageServiceC27configureDisplayTransformeryyAA0B4ItemVAFcF
//        offset 0x248720
//        configureDisplayTransformer — used ONLY to validate the main-image
//        GOT slot below.
//  - Value witness tables: vwt = *(void***)((uint8_t *)metadata - 8);
//    layout +0x00 initializeBufferWithCopy, +0x08 destroy, +0x10
//    initializeWithCopy, +0x18 assignWithCopy, +0x20 initializeWithTake,
//    +0x28 assignWithTake, +0x40 size, +0x48 stride.
//    initializeWithCopy/assignWithTake/destroy are plain C function pointers
//    ((dest, src) / (ptr)) that handle reference counts correctly. Before use
//    the size field is validated: QMessageItem must be 0x138 and
//    QMessageContentModel must be 0x18 — otherwise the module disables itself
//    and logs.
//  - Display transformer: fields of the QMessageService.shared instance —
//    closure function pointer at +0x50, closure context at +0x58, NSLock
//    object at +0x60. Defaults: fn = QIMKit+0x248618 (identity closure),
//    context = 0. QIMKit's assemble invokes it with x20 = context, x0 =
//    pointer to a read-only-guaranteed QMessageItem and x8 = caller-provided
//    result buffer; the callee must leave an OWNING QMessageItem in the x8
//    buffer; the return value is ignored. QIMKit swift_retain/release's the
//    context around the call; context 0 is legal (the default state).
//  - The main app calls -[QMessageService configureDisplayTransformer] at
//    startup with its own remark-name closure (context 0). Its import slot
//    (GOT) in the main image is fixed at unslid address 0x102464348
//    (__DATA_CONST,__got). At call time x0 = closure function pointer, x1 =
//    context, x20 = self.
//  - Current user qid (to tell "peer" from "self" recalls). Preferred source:
//    QMessageService.shared+0x40 is the host's own currentUserID (Swift
//    String, an empty string — words 0 and 0xE000000000000000 — when not yet
//    configured), guarded by an NSLock at shared+0x38; makeContentModel reads
//    the user id from this very field. Fallback: main image slot
//    X = *(void **)(mainBase + 0x2a0f290) (0 = not initialized); userObj
//    = *(void **)(X + 0x18); the qid is the Swift String at userObj + 0x90.
//    The host itself compares item.fromQid against this to pick the "mine"
//    vs. "peer" bubble. mainBase = _dyld_get_image_header(0) (unslid base
//    0x100000000, so every main-image offset is added as mainBase +
//    (offset - 0x100000000), i.e. mainBase + raw offset).
//  - Chat controller and cells: _TtC8Qing_ios24QMessageDetailController
//    (ObjC-visible methods tableView:cellForRowAtIndexPath:,
//    tableView:willDisplayCell:forRowAtIndexPath:, viewDidLoad). Its ivar
//    conversationModel is an inlined QConversationItem: convID String +0x00,
//    convType u8 +0x10, toQid String? +0x18 (nil iff second word 0). Another
//    ANONYMOUS ivar holds the [QMessageItem] array; its byte offset is stored
//    at *(uint64_t *)(mainBase + 0x27c4348) (unslid address 0x1027c4348);
//    array buffer: count at +0x10,
//    elements start at +0x20, stride 0x138. The host's Swift
//    cellForRowAtIndexPath: copies the row's item, reads +0x59 and renders
//    the tip cell (QMessageDetailTipCell) when it is 1.
//    _TtC8Qing_ios22QMessageDetailBaseCell: ivar itemModel is an inlined
//    QMessageItem (located via ivar_getOffset, msgID at +0x08 within it),
//    with the ObjC method prepareForReuse.
//
//  Single-include header: include it from the same single Objective-C++ (.mm)
//  translation unit as the other QingXHook headers. Everything is `static`
//  except the two naked assembly trampolines and the extern "C" transform
//  entry they jump to. Designed for ARC. QingSwiftString.h decodes native
//  Swift Strings.
//
//  No third-party libraries, no Substrate / Logos hooks — the ObjC methods
//  are replaced with method_setImplementation, the GOT slot with mprotect +
//  a plain write, the transformer fields with the host's own NSLock held
//  around the write. Every hook body is wrapped in @try/@catch so the host
//  can never crash here; on any failed check the module yields to the
//  original host behavior.
//

#pragma once

#import <UIKit/UIKit.h>
#import <Foundation/Foundation.h>
#import <mach/mach.h>
#import <mach-o/dyld.h>
#import <dlfcn.h>
#import <sys/mman.h>
#import <unistd.h>
#import <errno.h>
#import <string.h>
#import <stdlib.h>
#import <objc/runtime.h>
#import <objc/message.h>
#import "QingSwiftString.h"

// The ARC runtime functions are not visible in this translation unit (the
// project's vendor headers shadow the SDK's <objc/objc.h>), so declare the
// runtime entry points directly, matching the runtime's own prototypes.
// void * parameters (not id) so raw pointers can be passed without casts.
extern "C" void *objc_retain(void *object);
extern "C" void objc_release(void *object);

// ---------------------------------------------------------------------------
// Switch and constants
// ---------------------------------------------------------------------------

// Module kill switch. Set to 0 to make the install entry point a no-op.
#define QING_RECALL_GUARD_ENABLED 1

static NSString *const kQingRecallLogTag = @"[qingXHook][RecallGuard]";
// Runtime names of the two Swift host classes this module works with.
static NSString *const kQingRecallControllerClassName = @"_TtC8Qing_ios24QMessageDetailController";
static NSString *const kQingRecallBaseCellClassName = @"_TtC8Qing_ios22QMessageDetailBaseCell";
// Crash protection: NSUserDefaults BOOL flag kept set while a transform is in
// flight. At install time a leftover YES means the previous process died
// inside the first transform, so the module stays off this launch.
static NSString *const kQingRecallInTransformDefaultsKey = @"qingXHook.RecallGuard.inTransform";
// Status line text for recovered peer text and peer normal photos; also the
// base text of the flash-photo status line.
static NSString *const kQingRecallBadgeText = @"已拦截撤回";

// QMessageItem field offsets (Swift struct, size 0x138 — verified).
static const uintptr_t kQingRecallItemIdOffset = 0x08;       // msgID: String (two words)
static const uintptr_t kQingRecallItemConvIdOffset = 0x18;   // convID: String
static const uintptr_t kQingRecallItemConvTypeOffset = 0x28; // convType: u8 (0=box 1=private 2=group)
static const uintptr_t kQingRecallItemMsgTypeOffset = 0x29;  // msgType: u8
static const uintptr_t kQingRecallItemModelOffset = 0x30;    // model: QMessageContentModel (24 bytes)
static const uintptr_t kQingRecallItemRecalledOffset = 0x59; // isRecalled: u8
static const uintptr_t kQingRecallItemFromQidOffset = 0xb0;  // fromQid: String
// QMessageContentModel enum (24 bytes): word 0's low 60 bits = payload object
// pointer, high 4 bits = case number; case 9 is the tip model.
static const unsigned int kQingRecallModelTipTag = 9;
static const unsigned int kQingRecallModelTextTag = 0;
static const uint64_t kQingRecallModelPayloadMask = 0x0FFFFFFFFFFFFFFFULL;
// QMessageEntity field offsets (Swift class, instance size 0x128 — verified).
static const uintptr_t kQingRecallEntityContentOffset = 0x40; // content.getter at 0x169ee8
static const uintptr_t kQingRecallEntityRecalledOffset = 0x68; // isRecalled: u8
// Inlined QConversationItem inside the controller's conversationModel ivar.
static const uintptr_t kQingRecallConvItemConvIdOffset = 0x00;   // convID: String
static const uintptr_t kQingRecallConvItemConvTypeOffset = 0x10; // convType: u8
static const uintptr_t kQingRecallConvItemToQidOffset = 0x18;    // toQid: String? (nil iff word 1 == 0)
// QMessageService.shared instance fields.
static const uintptr_t kQingRecallServiceUserLockOffset = 0x38; // NSLock guarding currentUserID
static const uintptr_t kQingRecallServiceUserIdOffset = 0x40;   // currentUserID: Swift String (empty = words 0 / 0xE000000000000000)
static const uintptr_t kQingRecallServiceFnOffset = 0x50;   // transformer closure function
static const uintptr_t kQingRecallServiceCtxOffset = 0x58;  // transformer closure context
static const uintptr_t kQingRecallServiceLockOffset = 0x60; // NSLock guarding the fields
// Main-image offsets (unslided base 0x100000000 — added as mainBase + offset).
static const uintptr_t kQingRecallMainUserChainOffset = 0x2a0f290;   // X slot of the current-user chain
static const uintptr_t kQingRecallMainArrayIvarSlotOffset = 0x27c4348; // holds the [QMessageItem] array ivar offset (unslid 0x1027c4348)
static const uintptr_t kQingRecallMainGotSlotOffset = 0x2464348;      // GOT slot of configureDisplayTransformer (unslid 0x102464348)
// [QMessageItem] array buffer layout (stride == sizeof QMessageItem).
static const uintptr_t kQingRecallArrayCountOffset = 0x10;
static const uintptr_t kQingRecallArrayElementOffset = 0x20;
static const uintptr_t kQingRecallItemSize = 0x138;
static const uintptr_t kQingRecallModelSize = 0x18;
static const uintptr_t kQingRecallMaxArrayIvarOffset = 2464;
// QIMKit symbol offsets (dlsym first, image base + offset as fallback).
static const uintptr_t kQingRecallSharedOffset = 0x2485c8;
static const uintptr_t kQingRecallStoreGetOffset = 0x25c2a0;
static const uintptr_t kQingRecallMakeContentModelOffset = 0x24858c;
static const uintptr_t kQingRecallItemMetaOffset = 0x240060;
static const uintptr_t kQingRecallModelMetaOffset = 0x23a47c;
static const uintptr_t kQingRecallConfigureTransformerOffset = 0x248720;
static const uintptr_t kQingRecallDefaultClosureOffset = 0x248618; // identity closure (default transformer fn)
// Mangled QIMKit symbol names for dlsym.
static const char kQingRecallSharedSymbolName[] = "_$s6QIMKit15QMessageServiceC6sharedACvgZ";
static const char kQingRecallStoreGetSymbolName[] = "_$s6QIMKit13QMessageStoreC3get5msgIDAA0B6EntityCSgSS_tF";
static const char kQingRecallMakeContentModelSymbolName[] = "_$s6QIMKit15QMessageServiceC16makeContentModel4fromAA0beF0OAA0B6EntityC_tFZ";
static const char kQingRecallItemMetaSymbolName[] = "_$s6QIMKit12QMessageItemVMa";
static const char kQingRecallModelMetaSymbolName[] = "_$s6QIMKit20QMessageContentModelOMa";
static const char kQingRecallConfigureTransformerSymbolName[] = "_$s6QIMKit15QMessageServiceC27configureDisplayTransformeryyAA0B4ItemVAFcF";
// Reserved status-line height below the content: 18pt pill + 2pt bottom inset + 6pt gap above.
static const CGFloat kQingRecallFooterHeight = 26.0;
static const uintptr_t kQingRecallTargetOffset = 0xa0; // QMessageItem.targetMsgID.getter
static char kQingRecallBadgeKey;
static char kQingRecallBottomKey;
static char kQingRecallInsetKey;
static char kQingRecallLineMsgIdKey;
static char kQingRecallLineGestureKey;
static CGFloat (*QingOrigRecallHeight)(id, SEL, UITableView *, NSIndexPath *);
static char kQingRecallMismatchLoggedKey;

// ---------------------------------------------------------------------------
// Resolved QIMKit symbols / host state
// ---------------------------------------------------------------------------

typedef void *(*QingRecallSharedFn)(void);
// QMessageStore.get(msgID:): the two uint64_t are the String value's words;
// self is ignored. Returns +1 QMessageEntity or NULL.
typedef void *(*QingRecallStoreGetFn)(uint64_t idWord0, uint64_t idWord1);
// Swift returns these three words in registers. A C call would instead
// pass an indirect result buffer in x8, which the callee never writes.
typedef struct QingRecallContentModel {
    uint64_t w[3];
} QingRecallContentModel;
typedef QingRecallContentModel (__attribute__((swiftcall)) *QingRecallMakeContentModelFn)(void *entity);
typedef const void *(*QingRecallMetadataFn)(void);

// Swift value witness table (arm64 layout — verified). Entries this module
// uses: initializeWithCopy/assignWithTake/destroy are plain C functions that
// handle the payload reference counts correctly.
typedef struct QingRecallValueWitnessTable {
    void *initializeBufferWithCopy; // +0x00
    void *destroy;                  // +0x08  (ptr)
    void *initializeWithCopy;       // +0x10  (dest, src)
    void *assignWithCopy;           // +0x18
    void *initializeWithTake;       // +0x20
    void *assignWithTake;           // +0x28  (dest, src)
    void *unused0;                  // +0x30
    void *unused1;                  // +0x38
    uint64_t size;                  // +0x40
    uint64_t stride;                // +0x48
} QingRecallValueWitnessTable;

static QingRecallSharedFn QingRecallSharedFnPtr = NULL;
static QingRecallStoreGetFn QingRecallStoreGetFnPtr = NULL;
static QingRecallMakeContentModelFn QingRecallMakeContentModelFnPtr = NULL;
static QingRecallMetadataFn QingRecallItemMetaFnPtr = NULL;
static QingRecallMetadataFn QingRecallModelMetaFnPtr = NULL;
// QMessageService.shared instance; the +1 reference returned by the getter is
// deliberately held for the process lifetime (never released).
static void *QingRecallSharedService = NULL;
// NSLock at shared+0x60 guarding the transformer fields (owned by the service).
static void *QingRecallHostLockObject = NULL;
static QingRecallValueWitnessTable *QingRecallItemVWT = NULL;
static QingRecallValueWitnessTable *QingRecallModelVWT = NULL;
static const void *QingRecallModelMetadata = NULL;
// QIMKit + 0x248618 — the default (identity) transformer closure.
static void *QingRecallDefaultClosureFn = NULL;
// Snapshot of the HOST's transformer closure (captured either from the
// intercepted configureDisplayTransformer GOT call or from the fields before
// wrapping). Guarded by QingRecallClosureLock().
static void *QingRecallHostClosureFn = NULL;
static void *QingRecallHostClosureCtx = NULL;
// Install-time status flags, reported by the final summary log.
static BOOL QingRecallGotPatched = NO;
static BOOL QingRecallDisabled = NO;

// Original IMPs saved before the replacements.
static UITableViewCell *(*QingOrigRecallDetailCellForRow)(id, SEL, UITableView *, NSIndexPath *);
static void (*QingOrigRecallDetailWillDisplay)(id, SEL, UITableView *, UITableViewCell *, NSIndexPath *);
static void (*QingOrigRecallDetailViewDidLoad)(id, SEL);
static void (*QingOrigRecallBaseCellPrepareForReuse)(id, SEL);

// ---------------------------------------------------------------------------
// Public entry point (see definition at the bottom of this file)
// ---------------------------------------------------------------------------

// Idempotent; called once from the Logos constructor, right after
// QingInstallFlashPhotoConvertHooks().
static void QingInstallRecallGuard(void);

// ---------------------------------------------------------------------------
// Logging
// ---------------------------------------------------------------------------

// Single logging funnel for this module: every line gets the fixed tag.
static void QingRecallGuardLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void QingRecallGuardLog(NSString *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:arguments];
    va_end(arguments);
    NSLog(@"%@ %@", kQingRecallLogTag, message);
}

// ---------------------------------------------------------------------------
// Locked module state (kept set, skip-logged set, peer qid cache)
// ---------------------------------------------------------------------------

static NSLock *QingRecallClosureLock(void) {
    static NSLock *lock = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        lock = [[NSLock alloc] init];
    });
    return lock;
}

static NSLock *QingRecallStateLock(void) {
    static NSLock *lock = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        lock = [[NSLock alloc] init];
    });
    return lock;
}

// Msg ids whose original content this module kept visible; the badge is only
// shown for cells whose message id is in here. Access under QingRecallStateLock().
static NSMutableSet<NSString *> *QingRecallKeptSet(void) {
    static NSMutableSet<NSString *> *kept = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        kept = [NSMutableSet set];
    });
    return kept;
}

// Dedupe keys for the once-per-message diagnostic logs. Access under
// QingRecallStateLock().
static NSMutableSet<NSString *> *QingRecallSkipLoggedSet(void) {
    static NSMutableSet<NSString *> *logged = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        logged = [NSMutableSet set];
    });
    return logged;
}

// convType values whose "non-private" skip line was already logged (deduped
// by value, not per message — the private-only filter rejects most traffic).
// Access under QingRecallStateLock().
static NSMutableSet<NSNumber *> *QingRecallNonPrivateLoggedSet(void) {
    static NSMutableSet<NSNumber *> *logged = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        logged = [NSMutableSet set];
    });
    return logged;
}

// convID -> peer qid, filled by the viewDidLoad hook of the chat controller
// (private conversations only). Access under QingRecallStateLock().
static NSMutableDictionary<NSString *, NSString *> *QingRecallPeerCache(void) {
    static NSMutableDictionary<NSString *, NSString *> *cache = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        cache = [NSMutableDictionary dictionary];
    });
    return cache;
}

static BOOL QingRecallGuardKeptContains(NSString *msgId) {
    if (!msgId.length) {
        return NO;
    }
    NSLock *stateLock = QingRecallStateLock();
    [stateLock lock];
    BOOL contained = [QingRecallKeptSet() containsObject:msgId];
    [stateLock unlock];
    return contained;
}

static void QingRecallGuardMarkKept(NSString *msgId) {
    if (!msgId.length) {
        return;
    }
    NSLock *stateLock = QingRecallStateLock();
    [stateLock lock];
    [QingRecallKeptSet() addObject:msgId];
    [stateLock unlock];
}

// Logs `message` once per msgID (falls back to the item address when the id
// cannot be decoded), deduped through the locked skip-logged set.
static void QingRecallGuardLogOncePerMessage(NSString *kind, NSString *msgId, void *item, NSString *message) {
    NSString *key = [NSString stringWithFormat:@"%@:%@",
                     kind, msgId.length ? msgId : [NSString stringWithFormat:@"ptr:%p", item]];
    NSLock *stateLock = QingRecallStateLock();
    [stateLock lock];
    BOOL already = [QingRecallSkipLoggedSet() containsObject:key];
    if (!already) {
        [QingRecallSkipLoggedSet() addObject:key];
    }
    [stateLock unlock];
    if (!already) {
        QingRecallGuardLog(@"%@", message);
    }
}

// ---------------------------------------------------------------------------
// Host memory access helpers
// ---------------------------------------------------------------------------

// Probes `size` bytes at `address` for readability via vm_read_overwrite into
// a local stack buffer (on arm64 iOS vm_address_t is 64-bit and this is the
// same trap as the macOS-only mach_vm_read_overwrite, whose header is not
// available in the iOS SDK). Reading in 64-byte chunks never writes to the
// target address, so read-only pages (GOT slots in __DATA_CONST, code) probe
// successfully. Every chunk must return KERN_SUCCESS and report its full
// byte count.
static BOOL QingRecallReadable(const void *address, uintptr_t size) {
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

// Value witness table of a Swift metadata pointer: vwt = *(metadata - 8).
static QingRecallValueWitnessTable *QingRecallVWTableOf(const void *metadata) {
    if (!metadata || !QingRecallReadable((const uint8_t *)metadata - sizeof(void *), sizeof(void *))) {
        return NULL;
    }
    QingRecallValueWitnessTable *vwt = *(QingRecallValueWitnessTable **)((const uint8_t *)metadata - sizeof(void *));
    if (!vwt || !QingRecallReadable((const uint8_t *)vwt, sizeof(uintptr_t) * 8 + sizeof(uint64_t) * 2)) {
        return NULL;
    }
    return vwt;
}

// Decodes the Swift String stored at `address` (two 64-bit words) after a
// readability probe.
static NSString *QingRecallDecodeString(const void *address) {
    if (!address || !QingRecallReadable(address, sizeof(uint64_t) * 2)) {
        return nil;
    }
    return QingDecodeSwiftString(address);
}

// Current user qid. Preferred source: the host's own currentUserID at
// QMessageService.shared+0x40 (Swift String; an empty string means words 0
// and 0xE000000000000000), copied out under its NSLock at +0x38 —
// makeContentModel reads the user id from this same field. Fallback: the
// verified main-image chain X = *(mainBase + 0x2a0f290) (0 = not
// initialized); userObj = *(X + 0x18); qid = Swift String at userObj + 0x90.
// Returns nil when both sources fail.
static NSString *QingRecallCurrentQid(void) {
    if (QingRecallSharedService) {
        uint8_t *service = (uint8_t *)QingRecallSharedService;
        if (QingRecallReadable(service + kQingRecallServiceUserLockOffset,
                               kQingRecallServiceUserIdOffset - kQingRecallServiceUserLockOffset + sizeof(uint64_t) * 2)) {
            uint64_t userIdWords[2] = {0, 0};
            NSLock *userLock = (__bridge NSLock *)*(void **)(service + kQingRecallServiceUserLockOffset);
            if (userLock) {
                [userLock lock];
            }
            NSString *userId = nil;
            @try {
                memcpy(userIdWords, service + kQingRecallServiceUserIdOffset, sizeof(userIdWords));
                // Decode while the Swift storage is still protected by the user lock.
                userId = QingDecodeSwiftString((const void *)userIdWords);
            } @finally {
                [userLock unlock];
            }
            if (userId.length) {
                return userId;
            }
        }
    }
    const uint8_t *mainBase = (const uint8_t *)_dyld_get_image_header(0);
    if (!mainBase || !QingRecallReadable(mainBase + kQingRecallMainUserChainOffset, sizeof(void *))) {
        return nil;
    }
    uint64_t container = *(uint64_t *)(mainBase + kQingRecallMainUserChainOffset);
    if (container == 0 || !QingRecallReadable((const void *)(container + 0x18), sizeof(void *))) {
        return nil;
    }
    uint64_t userObject = *(uint64_t *)((const uint8_t *)container + 0x18);
    if (userObject == 0 || !QingRecallReadable((const void *)(userObject + 0x90), sizeof(uint64_t) * 2)) {
        return nil;
    }
    return QingRecallDecodeString((const void *)(userObject + 0x90));
}

// ---------------------------------------------------------------------------
// Item processing (the actual recall-keep logic)
// ---------------------------------------------------------------------------

typedef void (*QingRecallDestroyModel)(void *, const void *);

static NSString *QingRecallText(const void *model) {
    uint64_t word = *(const uint64_t *)model;
    if (!word || (word >> 60) != kQingRecallModelTextTag ||
        !QingRecallReadable((const void *)word, 0x20)) return nil;
    return QingRecallDecodeString((const uint8_t *)word + 0x10);
}

static BOOL QingRecallUsableText(NSString *text) {
    NSString *trimmed = [text stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    return trimmed.length && ![trimmed hasSuffix:@"撤回了一条消息"] &&
           ![trimmed hasSuffix:@"撤回了一个消息"];
}

typedef struct { uint64_t words[2]; } QingRecallStringWords;
typedef QingRecallStringWords (__attribute__((swiftcall)) *QingRecallStringInit)(const char *);
// Apply swiftcall to the function type that declares the Swift self parameter.
typedef void *QingRecallTextInitFn(void *metadata __attribute__((swift_context)))
    __attribute__((swiftcall));
typedef QingRecallTextInitFn *QingRecallTextInit;
static QingRecallTextInit QingRecallNewText = NULL;
static QingRecallMetadataFn QingRecallTextMeta = NULL;
static QingRecallStringInit QingRecallNewString = NULL;

static BOOL QingRecallRestoreText(void *dest, NSString *text) {
    if (!QingRecallUsableText(text) || !QingRecallNewText || !QingRecallTextMeta ||
        !QingRecallNewString || !QingRecallModelVWT || !text.UTF8String ||
        strlen(text.UTF8String) != [text lengthOfBytesUsingEncoding:NSUTF8StringEncoding]) return NO;
    void *object = QingRecallNewText((void *)QingRecallTextMeta());
    if (!object) return NO;
    // QTextMessageModel.init starts with an immortal empty String at +0x10.
    QingRecallStringWords words = QingRecallNewString(text.UTF8String);
    memcpy((uint8_t *)object + 0x10, &words, sizeof(words));
    QingRecallContentModel model = {{(uint64_t)object, 0, 0}};
    ((void *(*)(void *, void *, const void *))QingRecallModelVWT->assignWithTake)(
        dest, &model, QingRecallModelMetadata);
    return YES;
}

// WCDB replaces extraJSON on recall. Keep a Swift-owned model while live,
// and persist only the original image descriptor for subsequent launches.
static BOOL QingRecallIsPhoto(uint8_t type) { return type == 2 || type == 9; }
static BOOL QingRecallPhotoMatches(uint8_t type, uint64_t word) {
    return (word & kQingRecallModelPayloadMask) && (word >> 60) == (type == 2 ? 1u : 8u);
}
static NSString *QingRecallDescriptorKey(NSString *conv, NSString *sender, NSString *msg, uint8_t type) {
    if (!msg.length || !conv.length || !sender.length) return nil;
    return [NSString stringWithFormat:@"%@:%@:%@:%u", conv, sender, msg, (unsigned)type];
}
static NSString *QingRecallPhotoKey(const uint8_t *item) {
    NSString *msg = QingRecallDecodeString(item + kQingRecallItemIdOffset);
    NSString *conv = QingRecallDecodeString(item + kQingRecallItemConvIdOffset);
    NSString *from = QingRecallDecodeString(item + kQingRecallItemFromQidOffset);
    return QingRecallDescriptorKey(conv, from, msg, item[kQingRecallItemMsgTypeOffset]);
}
static NSCache<NSString *, NSData *> *QingRecallPhotos(void) {
    static NSCache *cache;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        cache = [[NSCache alloc] init];
        cache.countLimit = 128;
    });
    return cache;
}
typedef void *(*QingRecallModelCopy)(void *, const void *, const void *);
static void QingRecallRememberPhoto(const uint8_t *item) {
    if (!item || item[kQingRecallItemConvTypeOffset] != 1 || item[kQingRecallItemRecalledOffset] ||
        !QingRecallIsPhoto(item[kQingRecallItemMsgTypeOffset])) return;
    const void *model = item + kQingRecallItemModelOffset;
    if (!QingRecallPhotoMatches(item[kQingRecallItemMsgTypeOffset], *(const uint64_t *)model)) return;
    NSString *key = QingRecallPhotoKey(item);
    if (!key || [QingRecallPhotos() objectForKey:key]) return;
    NSString *from = QingRecallDecodeString(item + kQingRecallItemFromQidOffset);
    if ([from isEqualToString:QingRecallCurrentQid()]) return;
    void *owned = malloc(kQingRecallModelSize);
    if (!owned) return;
    ((QingRecallModelCopy)QingRecallModelVWT->initializeWithCopy)(owned, model, QingRecallModelMetadata);
    NSData *snapshot = [[NSData alloc] initWithBytesNoCopy:owned length:kQingRecallModelSize
        deallocator:^(void *bytes, NSUInteger length) {
            (void)length;
            ((QingRecallDestroyModel)QingRecallModelVWT->destroy)(bytes, QingRecallModelMetadata);
            free(bytes);
        }];
    [QingRecallPhotos() setObject:snapshot forKey:key];
}

static const uintptr_t kQingRecallExtraOffset = 0x50;
static NSString *QingRecallPhotoPath(NSString *key) {
    if (!key.length) return nil;
    NSString *dir = [NSSearchPathForDirectoriesInDomains(NSCachesDirectory, NSUserDomainMask, YES).firstObject
                     stringByAppendingPathComponent:@"QingXHook/PhotoDescriptors"];
    NSString *name = [[key dataUsingEncoding:NSUTF8StringEncoding] base64EncodedStringWithOptions:0];
    return [dir stringByAppendingPathComponent:[name stringByReplacingOccurrencesOfString:@"/" withString:@"_"]];
}
static NSString *QingRecallPreviewHash(UITableViewCell *cell) {
    Ivar ivar = class_getInstanceVariable(object_getClass(cell), "itemModel");
    if (!ivar) return nil;
    const uint8_t *item = (const uint8_t *)(__bridge const void *)cell + ivar_getOffset(ivar);
    NSString *key = QingRecallPhotoKey(item);
    NSData *payload = QingPhotoRead(key, NO);
    if (!payload.length) return nil;
    id fields = [NSJSONSerialization JSONObjectWithData:payload options:0 error:NULL];
    return [fields isKindOfClass:NSDictionary.class] ? fields[@"thumbHash"] : nil;
}
static BOOL QingRecallValidPhotoJSON(NSString *json, uint8_t type) {
    if (!json.length) return NO;
    id fields = [NSJSONSerialization JSONObjectWithData:[json dataUsingEncoding:NSUTF8StringEncoding] options:0 error:NULL];
    if (![fields isKindOfClass:NSDictionary.class]) return NO;
    id recallFlag = fields[@"isRecallDisplayPayload"];
    if ([recallFlag respondsToSelector:@selector(boolValue)] && [recallFlag boolValue]) return NO;
    id value = type == 2 ? fields[@"imageUrl"] : (fields[@"mediaID"] ?: fields[@"mediaId"]);
    return [value isKindOfClass:NSString.class] && [value length] > 0;
}
// Called outside the transformer so WCDB is not re-entered during assembly.
static void QingRecallArchivePhoto(const uint8_t *item) {
    uint8_t type = item[kQingRecallItemMsgTypeOffset];
    if (!QingRecallIsPhoto(type) || item[kQingRecallItemConvTypeOffset] != 1 ||
        item[kQingRecallItemRecalledOffset] || !QingRecallStoreGetFnPtr) return;
    NSString *key = QingRecallPhotoKey(item);
    NSString *path = QingRecallPhotoPath(key);
    if (!path || QingPhotoRead(key, NO).length) return;
    NSData *legacy = [NSData dataWithContentsOfFile:path];
    if (legacy.length && QingRecallValidPhotoJSON([[NSString alloc] initWithData:legacy encoding:NSUTF8StringEncoding], type)) {
        QingPhotoWrite(key, legacy, NO, nil);
        return;
    }
    NSString *from = QingRecallDecodeString(item + kQingRecallItemFromQidOffset);
    if ([from isEqualToString:QingRecallCurrentQid()]) return;
    const uint64_t *words = (const uint64_t *)(item + kQingRecallItemIdOffset);
    void *entity = ((QingRecallStoreGetFn)QingRecallStoreGetFnPtr)(words[0], words[1]);
    if (!entity) return;
    NSString *json = QingRecallDecodeString((uint8_t *)entity + kQingRecallExtraOffset);
    objc_release(entity);
    if (!QingRecallValidPhotoJSON(json, type)) return;
    NSData *payload = [json dataUsingEncoding:NSUTF8StringEncoding];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        QingPhotoWrite(key, payload, NO, nil);
    });
}

// Borrow the archived descriptor for the synchronous decoder only. Restore
// the fetched entity's original Swift fields before releasing its reference.
static QingRecallContentModel QingRecallBuildModel(uint8_t *entity, NSString *key, uint8_t type) {
    QingRecallContentModel model = {};
    typedef void (*ReleaseBridge)(void *);
    ReleaseBridge releaseBridge = (ReleaseBridge)dlsym(RTLD_DEFAULT, "swift_bridgeObjectRelease");
    QingRecallStringWords saved = {}, replacement = {};
    BOOL swap = NO;
    if (QingRecallIsPhoto(type)) {
        NSString *path = QingRecallPhotoPath(key);
        NSData *savedData = QingPhotoRead(key, NO);
        NSString *json = savedData ? [[NSString alloc] initWithData:savedData encoding:NSUTF8StringEncoding] : nil;
        if (!json.length && path) {
            json = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:NULL];
            if (QingRecallValidPhotoJSON(json, type)) {
                QingPhotoWrite(key, [json dataUsingEncoding:NSUTF8StringEncoding], NO, nil);
            }
        }
        if (QingRecallValidPhotoJSON(json, type) && QingRecallNewString && releaseBridge && [json lengthOfBytesUsingEncoding:NSUTF8StringEncoding] > 15) {
            replacement = QingRecallNewString(json.UTF8String);
            memcpy(&saved, entity + kQingRecallExtraOffset, sizeof(saved));
            memcpy(entity + kQingRecallExtraOffset, &replacement, sizeof(replacement));
            swap = YES;
        } else if (!QingRecallValidPhotoJSON(QingRecallDecodeString(entity + kQingRecallExtraOffset), type)) {
            QingRecallGuardLog(@"photo descriptor unavailable key=%@", key);
            return model;
        }
    }
    @try {
        entity[kQingRecallEntityRecalledOffset] = 0;
        model = ((QingRecallMakeContentModelFn)QingRecallMakeContentModelFnPtr)(entity);
    } @finally {
        entity[kQingRecallEntityRecalledOffset] = 1;
        if (swap) {
            memcpy(entity + kQingRecallExtraOffset, &saved, sizeof(saved));
            releaseBridge((void *)replacement.words[1]);
        }
    }
    return model;
}

static NSString *QingIncomingAccount(void);
static void QingRecallGuardProcessItem(void *item);

// In-place processing of one 0x138-byte QMessageItem; may be called on a
// worker thread. Every failed check silently yields to the host behavior:
//   1. isRecalled (+0x59) != 1 -> leave unchanged.
//   2. convType (+0x28) != 1 (private) -> group/box sessions untouched.
//   3. Owner decision: fromQid != myQid (both decoded via the verified chain)
//      -> peer; otherwise convID present in the peer cache and equal to
//      fromQid -> peer; otherwise log once and yield. fromQid == myQid is an
//      own recall -> yield silently.
//   4. Read text directly from QMessageEntity.content. The host decoder
//      prefers extraJSON, which can contain the recall notice.
//   5. For other types, rebuild a missing model through the host decoder.
//   6. Clear isRecalled, record the msgID in the kept set (drives the badge)
//      and log.
static void QingRecallGuardProcessItem(void *item) {
    // Fast path: probe only the single isRecalled byte first — this runs on
    // every cellForRowAtIndexPath:; everything else is checked only when a
    // kept message is actually on the line.
    if (!item || !QingRecallReadable((const uint8_t *)item + kQingRecallItemRecalledOffset, 1)) {
        return;
    }
    uint8_t *itemBytes = (uint8_t *)item;
    if (itemBytes[kQingRecallItemRecalledOffset] != 1) {
        return;
    }
    if (!QingRecallReadable(item, kQingRecallItemSize)) {
        return;
    }
    if (itemBytes[kQingRecallItemConvTypeOffset] != 1) {
        // Diagnostic: once per convType VALUE (not per message), so a device
        // log reveals the actual value if the "private == 1" fact ever fails.
        unsigned int convType = (unsigned)itemBytes[kQingRecallItemConvTypeOffset];
        NSNumber *convTypeKey = @(convType);
        NSLock *stateLock = QingRecallStateLock();
        [stateLock lock];
        BOOL alreadyLogged = [QingRecallNonPrivateLoggedSet() containsObject:convTypeKey];
        if (!alreadyLogged) {
            [QingRecallNonPrivateLoggedSet() addObject:convTypeKey];
        }
        [stateLock unlock];
        if (!alreadyLogged) {
            QingRecallGuardLog(@"skip: non-private convType=%u msgType=%u",
                               convType, (unsigned)itemBytes[kQingRecallItemMsgTypeOffset]);
        }
        return;
    }
    NSString *msgId = QingRecallDecodeString(itemBytes + kQingRecallItemIdOffset);
    NSString *fromQid = QingRecallDecodeString(itemBytes + kQingRecallItemFromQidOffset);
    NSString *convId = QingRecallDecodeString(itemBytes + kQingRecallItemConvIdOffset);
    NSString *myQid = QingRecallCurrentQid();

    BOOL isPeerMessage = NO;
    if (myQid.length && fromQid.length && [fromQid isEqualToString:myQid]) {
        return; // own recall — host's original tip stays
    }
    if (myQid.length && fromQid.length) {
        isPeerMessage = YES;
    } else if (convId.length && fromQid.length) {
        NSLock *stateLock = QingRecallStateLock();
        [stateLock lock];
        NSString *cachedPeer = QingRecallPeerCache()[convId];
        [stateLock unlock];
        if (cachedPeer.length && [cachedPeer isEqualToString:fromQid]) {
            isPeerMessage = YES;
        }
    }
    if (!isPeerMessage) {
        QingRecallGuardLogOncePerMessage(@"owner", msgId, item,
                                         [NSString stringWithFormat:@"skip: cannot decide owner msg=%@ from=%@ my=%@ conv=%@",
                                          msgId, fromQid, myQid, convId]);
        return;
    }

    // Content model check / rebuild.
    uint64_t modelWord0 = *(uint64_t *)(itemBytes + kQingRecallItemModelOffset);
    unsigned int modelTag = (unsigned int)(modelWord0 >> 60);
    uint64_t modelPayload = modelWord0 & kQingRecallModelPayloadMask;
    BOOL rebuilt = NO;
    BOOL isText = itemBytes[kQingRecallItemMsgTypeOffset] == 1;
    void *dest = itemBytes + kQingRecallItemModelOffset;
    uint8_t type = itemBytes[kQingRecallItemMsgTypeOffset];
    BOOL photo = QingRecallIsPhoto(type);
    NSString *photoKey = photo ? QingRecallPhotoKey(itemBytes) : nil;
    NSData *snapshot = photoKey ? [QingRecallPhotos() objectForKey:photoKey] : nil;
    if (snapshot && QingRecallPhotoMatches(type, *(const uint64_t *)snapshot.bytes)) {
        ((QingRecallModelCopy)QingRecallModelVWT->assignWithCopy)(dest, snapshot.bytes, QingRecallModelMetadata);
        rebuilt = YES;
        QingRecallGuardLog(@"photo restored from live model msg=%@ type=%u", msgId, (unsigned)type);
    } else if (isText || (photo && !QingRecallPhotoMatches(type, modelWord0)) ||
               modelTag == kQingRecallModelTipTag || modelPayload == 0) {
        if (!QingRecallStoreGetFnPtr || !QingRecallMakeContentModelFnPtr || !QingRecallItemVWT || !QingRecallModelVWT) {
            return;
        }
        rebuilt = YES;
        void *entity = ((QingRecallStoreGetFn)QingRecallStoreGetFnPtr)(
            *(uint64_t *)(itemBytes + kQingRecallItemIdOffset),
            *(uint64_t *)(itemBytes + kQingRecallItemIdOffset + sizeof(uint64_t)));
        uint8_t *entityBytes = (uint8_t *)entity;
        BOOL readable = entity && QingRecallReadable(entityBytes, kQingRecallEntityRecalledOffset + 1);
        if (isText) {
            NSString *content = readable ? QingRecallDecodeString(entityBytes + kQingRecallEntityContentOffset) : nil;
            if (readable) objc_release(entity);
            BOOL fallback = !QingRecallUsableText(content);
            if (fallback) {
                NSString *account = myQid.length ? myQid : QingIncomingAccount();
                content = QingReadIncomingText(account, convId, fromQid, msgId);
            }
            BOOL restored = QingRecallRestoreText(dest, content);
            QingRecallGuardLog(@"%@ msg=%@ content=%@ restored=%d", fallback ? @"inbox text" : @"WCDB", msgId, content, restored);
            if (!restored) return;
        } else {
            if (!readable) {
                QingRecallGuardLog(@"WCDB not ready msg=%@ entity=%p", msgId, entity);
                return;
            }
            if (entityBytes[kQingRecallEntityRecalledOffset] != 1) {
                QingRecallGuardLog(@"WCDB recall not committed msg=%@", msgId);
                objc_release(entity);
                return;
            }
            QingRecallContentModel model = {};
            @try {
                model = QingRecallBuildModel(entityBytes, photoKey, type);
            } @finally {
                objc_release(entity);
            }
            if (photo && !model.w[0] && !model.w[1] && !model.w[2]) return;
            uint64_t newWord0 = model.w[0];
            unsigned int newTag = (unsigned int)(newWord0 >> 60);
            uint64_t newPayload = newWord0 & kQingRecallModelPayloadMask;
            BOOL usable = newTag != kQingRecallModelTipTag && newPayload != 0;
            if (photo) {
                usable = QingRecallPhotoMatches(type, newWord0);
            } else if (newTag == kQingRecallModelTextTag) {
                usable = QingRecallUsableText(QingRecallText(&model));
            }
            if (!usable) {
                ((QingRecallDestroyModel)QingRecallModelVWT->destroy)(&model, QingRecallModelMetadata);
                QingRecallGuardLogOncePerMessage(@"missing", msgId, item,
                                                 [NSString stringWithFormat:@"skip: content missing msg=%@ tag=%u",
                                                  msgId, newTag]);
                return;
            }
            // Releases the old tip model and takes ownership of the new one.
            ((void *(*)(void *, void *, const void *))QingRecallModelVWT->assignWithTake)(itemBytes + kQingRecallItemModelOffset, &model, QingRecallModelMetadata);
        }
    }

    itemBytes[kQingRecallItemRecalledOffset] = 0;
    if (isText || photo) QingRecallGuardMarkKept(msgId);
    QingRecallGuardLog(@"kept msg=%@ type=%u rebuilt=%d text=%@",
                       msgId, (unsigned)itemBytes[kQingRecallItemMsgTypeOffset], rebuilt ? 1 : 0,
                       QingRecallText(itemBytes + kQingRecallItemModelOffset));
}

// ---------------------------------------------------------------------------
// Assembly trampolines and the transform entry
// ---------------------------------------------------------------------------

extern "C" void *QingRecallTransformC(const void *item, void *out);

// Prototypes for the non-static trampolines (the project builds with
// -Wmissing-prototypes).
__attribute__((naked)) void QingRecallTransformEntry(void);
__attribute__((naked)) void *QingRecallCallClosure(const void *ctx, const void *fn, const void *item, void *out);

// Transformer entry installed into QMessageService.shared+0x50. QIMKit's
// assemble calls it with x0 = item pointer, x8 = result buffer, x20 = context
// (always 0 here, unused). Just moves the result buffer into x1 and tail-jumps
// to the C body.
__attribute__((naked)) void QingRecallTransformEntry(void) {
    __asm__("mov x1, x8\n\tb _QingRecallTransformC\n\t");
}

// Calls the host's original transformer closure: (ctx, fn, item, out) ->
// x20 = ctx, x8 = out, x0 = item, blr fn. The caller's x20 is saved and
// restored because the Swift closure expects its context there while the C
// convention requires x20 to be preserved.
__attribute__((naked)) void *QingRecallCallClosure(const void *ctx, const void *fn, const void *item, void *out) {
    __asm__("stp x29, x30, [sp, #-32]!\n\t"
            "mov x29, sp\n\t"
            "str x20, [sp, #16]\n\t"      // must save the caller's x20 before overwriting it
            "mov x20, x0\n\t"
            "mov x8, x3\n\t"
            "mov x9, x1\n\t"
            "mov x0, x2\n\t"
            "blr x9\n\t"
            "ldr x20, [sp, #16]\n\t"
            "ldp x29, x30, [sp], #32\n\t"
            "ret\n\t");
}

// C body of the transformer. Runs on whatever thread QIMKit's assemble uses.
//   1. Snapshots the host closure (fn, ctx) under QingRecallClosureLock() and
//      lets it fill the result buffer; without a captured closure a proper
//      owning copy is made with the QMessageItem initializeWithCopy.
//   2. Processes the resulting item (QingRecallGuardProcessItem).
//   3. Returns the result buffer pointer (QIMKit ignores the return value).
// Crash protection: before this process's FIRST transform a YES marker is
// written to NSUserDefaults (kQingRecallInTransformDefaultsKey) so the next
// launch knows this process died inside a transform; after that first pass
// (success or @catch) the marker is cleared. The two one-shot flags below,
// guarded by QingRecallStateLock(), make this at most one set and one clear
// per process — NSUserDefaults is never touched afterwards.
extern "C" void *QingRecallTransformC(const void *item, void *out) {
    static BOOL armed = NO;
    static BOOL done = NO;
    NSLock *stateLock = QingRecallStateLock();
    [stateLock lock];
    if (!armed && !done) {
        armed = YES;
        [[NSUserDefaults standardUserDefaults] setBool:YES forKey:kQingRecallInTransformDefaultsKey];
        [[NSUserDefaults standardUserDefaults] synchronize];
    }
    [stateLock unlock];
    @try {
        void *closureFn = NULL;
        void *closureCtx = NULL;
        NSLock *closureLock = QingRecallClosureLock();
        [closureLock lock];
        closureFn = QingRecallHostClosureFn;
        closureCtx = QingRecallHostClosureCtx;
        [closureLock unlock];
        if (closureFn) {
            QingRecallCallClosure(closureCtx, closureFn, item, out);
        } else if (!QingRecallDisabled && QingRecallItemVWT && QingRecallItemVWT->initializeWithCopy) {
            ((void (*)(void *, const void *))QingRecallItemVWT->initializeWithCopy)((void *)out, item);
        }
        if (!QingRecallDisabled) {
            QingRecallRememberPhoto((const uint8_t *)out);
            QingRecallGuardProcessItem(out);
        }
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"transform exception item=%p: %@", item, exception);
    }
    [stateLock lock];
    BOOL firstCompletion = NO;
    if (!done) {
        done = YES;
        firstCompletion = YES;
        [[NSUserDefaults standardUserDefaults] setBool:NO forKey:kQingRecallInTransformDefaultsKey];
        [[NSUserDefaults standardUserDefaults] synchronize];
    }
    [stateLock unlock];
    if (firstCompletion) {
        QingRecallGuardLog(@"first transform completed");
    }
    return out;
}

// ---------------------------------------------------------------------------
// Transformer wrapping (host closure capture + GOT interception)
// ---------------------------------------------------------------------------

// Wraps the transformer fields of QMessageService.shared with our entry:
// reads the current (fn, ctx) into the host-closure snapshot (the ctx slot we
// overwrite with 0 is leaked once — acceptable), then writes
// QingRecallTransformEntry into +0x50 and 0 into +0x58 under the host's own
// NSLock. Idempotent: returns immediately once the fields carry our entry.
// Called from install, from the intercepted configureDisplayTransformer and
// as a polling fallback from tableView:cellForRowAtIndexPath: (the host may
// reconfigure the transformer at any time).
static void QingRecallGuardWrapTransformer(void) {
    if (QingRecallDisabled || !QingRecallSharedService) {
        return;
    }
    @try {
        uint8_t *service = (uint8_t *)QingRecallSharedService;
        // Fast path, no probe: the shared instance was validated at install
        // and this runs on every cellForRowAtIndexPath:.
        void *currentFn = *(void **)(service + kQingRecallServiceFnOffset);
        if (currentFn == (void *)QingRecallTransformEntry) {
            return; // already wrapped
        }
        if (!QingRecallReadable(service + kQingRecallServiceFnOffset, 0x18)) {
            return;
        }
        void *currentCtx = *(void **)(service + kQingRecallServiceCtxOffset);
        void *lockObject = *(void **)(service + kQingRecallServiceLockOffset);
        BOOL wasDefault = (QingRecallDefaultClosureFn != NULL && currentFn == QingRecallDefaultClosureFn);
        NSLock *closureLock = QingRecallClosureLock();
        [closureLock lock];
        if (currentCtx) {
            objc_retain(currentCtx);
        }
        void *previousCtx = QingRecallHostClosureCtx;
        QingRecallHostClosureFn = currentFn;
        QingRecallHostClosureCtx = currentCtx;
        if (previousCtx) {
            objc_release(previousCtx);
        }
        [closureLock unlock];
        if (lockObject) {
            [(__bridge NSLock *)lockObject lock];
        }
        *(void **)(service + kQingRecallServiceFnOffset) = (void *)QingRecallTransformEntry;
        *(void **)(service + kQingRecallServiceCtxOffset) = NULL;
        if (lockObject) {
            [(__bridge NSLock *)lockObject unlock];
        }
        QingRecallGuardLog(@"transformer wrapped previous=%@", wasDefault ? @"default" : @"app");
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"wrap transformer exception: %@", exception);
    }
}

// Replacement for the main image's configureDisplayTransformer GOT entry.
// C convention (x0 = closure fn, x1 = context; the caller's x20/self is left
// untouched and unused). Captures the app's closure into the host-closure
// snapshot — the original call is deliberately NOT forwarded, so the fields
// keep our wrapped entry — then makes sure the fields are wrapped.
static void QingHookConfigureDisplayTransformer(void *fn, void *ctx) {
    @try {
        NSLock *closureLock = QingRecallClosureLock();
        [closureLock lock];
        if (ctx) {
            objc_retain(ctx);
        }
        void *previousCtx = QingRecallHostClosureCtx;
        QingRecallHostClosureFn = fn;
        QingRecallHostClosureCtx = ctx;
        if (previousCtx) {
            objc_release(previousCtx);
        }
        [closureLock unlock];
        QingRecallGuardWrapTransformer();
        QingRecallGuardLog(@"app transformer captured fn=%p ctx=%p", fn, ctx);
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"configure transformer hook exception: %@", exception);
    }
}

// Patches the main image's GOT slot of configureDisplayTransformer (fixed at
// mainBase + 0x2464348, unslid 0x102464348) with our hook. Only proceeds when
// the slot still points at the QIMKit symbol; otherwise logs and skips (the
// cellForRow polling covers this case). Uses mprotect around the write.
static void QingRecallGuardPatchGOT(void *configureTransformerAddress) {
    const uint8_t *mainBase = (const uint8_t *)_dyld_get_image_header(0);
    if (!mainBase) {
        QingRecallGuardLog(@"main image header unavailable, got patch skipped");
        return;
    }
    void **slot = (void **)(mainBase + kQingRecallMainGotSlotOffset);
    if (!QingRecallReadable(slot, sizeof(void *))) {
        QingRecallGuardLog(@"got slot unreadable at %p, patch skipped", (void *)slot);
        return;
    }
    if (*slot != configureTransformerAddress) {
        QingRecallGuardLog(@"got slot mismatch expected=%p found=%p, patch skipped (polling fallback active)",
                           configureTransformerAddress, *slot);
        return;
    }
    long pageSize = sysconf(_SC_PAGESIZE);
    if (pageSize <= 0) {
        pageSize = 4096;
    }
    uintptr_t pageStart = (uintptr_t)slot & ~((uintptr_t)pageSize - 1);
    if (mprotect((void *)pageStart, (size_t)pageSize, PROT_READ | PROT_WRITE) != 0) {
        QingRecallGuardLog(@"mprotect rw failed errno=%d, got patch skipped", errno);
        return;
    }
    *slot = (void *)QingHookConfigureDisplayTransformer;
    if (mprotect((void *)pageStart, (size_t)pageSize, PROT_READ) != 0) {
        QingRecallGuardLog(@"mprotect r restore failed errno=%d", errno);
    }
    QingRecallGotPatched = YES;
    QingRecallGuardLog(@"got patched slot=%p -> %p", (void *)slot, (void *)QingHookConfigureDisplayTransformer);
}

// ---------------------------------------------------------------------------
// Chat list repair and peer cache
// ---------------------------------------------------------------------------

// Reads the controller's anonymous [QMessageItem] array (its ivar byte offset
// is stored at mainBase + 0x27c4348) and processes the row's item in place so
// the host's own cellForRowAtIndexPath: (which copies the row item and renders
// the tip when +0x59 is 1) renders the original content instead. Called before
// the original implementation from the cellForRow hook.
static uint8_t *QingRecallRow(id controller, UITableView *tableView, NSIndexPath *indexPath) {
    @try {
        if (!controller || !tableView || !indexPath || indexPath.section != 0) {
            return NULL;
        }
        const uint8_t *mainBase = (const uint8_t *)_dyld_get_image_header(0);
        if (!mainBase || !QingRecallReadable(mainBase + kQingRecallMainArrayIvarSlotOffset, sizeof(uint64_t))) {
            return NULL;
        }
        uint64_t offset = *(uint64_t *)(mainBase + kQingRecallMainArrayIvarSlotOffset);
        if (offset == 0 || offset >= kQingRecallMaxArrayIvarOffset) {
            return NULL;
        }
        if (!QingRecallReadable((const uint8_t *)(__bridge const void *)controller + offset, sizeof(void *))) {
            return NULL;
        }
        void *buffer = *(void **)((const uint8_t *)(__bridge const void *)controller + offset);
        if (!buffer || !QingRecallReadable(buffer, kQingRecallArrayCountOffset + sizeof(uint64_t))) {
            return NULL;
        }
        uint64_t count = *(uint64_t *)((uint8_t *)buffer + kQingRecallArrayCountOffset);
        NSInteger rows = 0;
        @try {
            rows = [tableView numberOfRowsInSection:0];
        }
        @catch (NSException *innerException) {
            return NULL;
        }
        if (count != (uint64_t)rows) {
            if (!objc_getAssociatedObject(controller, &kQingRecallMismatchLoggedKey)) {
                objc_setAssociatedObject(controller, &kQingRecallMismatchLoggedKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
                QingRecallGuardLog(@"array mismatch count=%llu rows=%ld",
                                   (unsigned long long)count, (long)rows);
            }
            return NULL;
        }
        NSInteger row = indexPath.row;
        if (row < 0 || (uint64_t)row >= count) {
            return NULL;
        }
        uint8_t *item = (uint8_t *)buffer + kQingRecallArrayElementOffset + (uint64_t)row * kQingRecallItemSize;
        return QingRecallReadable(item, kQingRecallItemSize) ? item : NULL;
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"repair row exception controller=%p: %@", controller, exception);
        return NULL;
    }
}

// Fills the convID -> toQid cache from the controller's inlined
// conversationModel ivar (private conversations only). Called after the
// original viewDidLoad, used later to decide "peer" when the current-user qid
// chain is not (yet) readable.
static void QingRecallGuardCachePeerQid(id controller) {
    if (!controller) {
        return;
    }
    Ivar ivar = class_getInstanceVariable(object_getClass(controller), "conversationModel");
    if (!ivar) {
        return;
    }
    ptrdiff_t offset = ivar_getOffset(ivar);
    const uint8_t *base = (const uint8_t *)(__bridge const void *)controller + offset;
    if (!QingRecallReadable(base, kQingRecallConvItemToQidOffset + sizeof(uint64_t) * 2)) {
        return;
    }
    if (base[kQingRecallConvItemConvTypeOffset] != 1) {
        return;
    }
    NSString *convId = QingRecallDecodeString(base + kQingRecallConvItemConvIdOffset);
    if (!convId.length) {
        return;
    }
    // Swift String? is nil iff its second word is 0.
    uint64_t toQidWord1 = *(uint64_t *)(base + kQingRecallConvItemToQidOffset + sizeof(uint64_t));
    if (toQidWord1 == 0) {
        return;
    }
    NSString *toQid = QingRecallDecodeString(base + kQingRecallConvItemToQidOffset);
    if (!toQid.length) {
        return;
    }
    NSLock *stateLock = QingRecallStateLock();
    [stateLock lock];
    QingRecallPeerCache()[convId] = toQid;
    [stateLock unlock];
    QingRecallGuardLog(@"peer qid cached conv=%@ toQid=%@", convId, toQid);
}

// ---------------------------------------------------------------------------
// QMessageType.rawValue (table at QIMKit+0x2896a0) maps enum index 18
// to WCDB type 52. Only collapse events linked to a recovered message.
static const uint8_t kQingRecallEventTag = 18;
static BOOL QingRecallDuplicateTip(const uint8_t *item) {
    if (!item || item[kQingRecallItemMsgTypeOffset] != kQingRecallEventTag) return NO;
    return QingRecallGuardKeptContains(QingRecallDecodeString(item + kQingRecallTargetOffset));
}

// YES for PEER flash photos in private chats (msgType 9): these cells
// always carry the status line, recalled or not.
static BOOL QingRecallPeerFlash(const uint8_t *item) {
    if (!item || item[kQingRecallItemConvTypeOffset] != 1 || item[kQingRecallItemMsgTypeOffset] != 9) return NO;
    NSString *myQid = QingRecallCurrentQid();
    NSString *fromQid = QingRecallDecodeString(item + kQingRecallItemFromQidOffset);
    return myQid.length && fromQid.length && ![fromQid isEqualToString:myQid];
}

static CGFloat QingRecallHeight(id self, SEL cmd, UITableView *table, NSIndexPath *path) {
    uint8_t *item = QingRecallRow(self, table, path);
    if (item && item[kQingRecallItemMsgTypeOffset] == 1 && item[kQingRecallItemRecalledOffset] == 1) {
        QingRecallGuardProcessItem(item);
    }
    if (QingRecallDuplicateTip(item)) return 0;
    uint8_t type = item ? item[kQingRecallItemMsgTypeOffset] : 0;
    BOOL footer = item && (((type == 1 || type == 2) && QingRecallGuardKeptContains(QingRecallDecodeString(item + kQingRecallItemIdOffset))) ||
                           (type == 9 && QingRecallPeerFlash(item)));
    CGFloat height = QingOrigRecallHeight ? QingOrigRecallHeight(self, cmd, table, path) : table.rowHeight;
    return footer && height > 0 ? height + kQingRecallFooterHeight : height;
}

static void QingRecallRemoveFooter(UITableViewCell *cell) {
    UILabel *label = objc_getAssociatedObject(cell, &kQingRecallBadgeKey);
    if (!label) return;
    NSLayoutConstraint *bottom = objc_getAssociatedObject(label, &kQingRecallBottomKey);
    NSNumber *old = objc_getAssociatedObject(label, &kQingRecallInsetKey);
    if (bottom && old) bottom.constant = old.doubleValue;
    [label removeFromSuperview];
    objc_setAssociatedObject(cell, &kQingRecallBadgeKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}

static UIView *QingRecallSubview(UITableViewCell *cell, const char *name) {
    Ivar ivar = class_getInstanceVariable(object_getClass(cell), name);
    if (!ivar) return nil;
    id view = object_getIvar(cell, ivar);
    return [view isKindOfClass:UIView.class] && [view isDescendantOfView:cell.contentView] ? view : nil;
}

// Cells that carry the status line: the PEER text cell, the PEER
// normal-photo cell and the PEER flash-photo cell (all subclass
// QMessageDetailBaseCell). All three PEER cells carry the same status line;
// own-message cells must never match.
static BOOL QingRecallFooterCell(UITableViewCell *cell) {
    static Class textClass, imageClass, flashClass;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        textClass = NSClassFromString(@"_TtC8Qing_ios27QMessageDetailOtherTextCell");
        imageClass = NSClassFromString(@"_TtC8Qing_ios28QMessageDetailOtherImageCell");
        flashClass = NSClassFromString(@"_TtC8Qing_ios33QMessageDetailOtherFlashImageCell");
    });
    return (textClass && [cell isKindOfClass:textClass]) || (imageClass && [cell isKindOfClass:imageClass]) ||
           (flashClass && [cell isKindOfClass:flashClass]);
}

// Actions the status line can offer behind its trailing text.
typedef NS_ENUM(NSInteger, QingRecallLineAction) {
    QingRecallLineActionNone,
    QingRecallLineActionShowOriginal,  // open the archived original
    QingRecallLineActionRetryOriginal, // open the manual retry flow
};

// Decides a flash-photo cell's status line from the entry's current state:
// symbol, base text, trailing action text and the action behind it. Layout
// passes and taps both run on the main thread, so the entry lookup is safe.
static void QingRecallFlashLineContent(NSString *msgId, NSString **symbol, NSString **text,
                                       NSString **actionText, QingRecallLineAction *action) {
    QingFlashConvertEntry *entry = msgId.length ? QingFlashConvertEntries()[msgId] : nil;
    if (QingRecallGuardKeptContains(msgId)) {
        *symbol = @"arrow.uturn.backward";
        *text = kQingRecallBadgeText;
        if (entry && entry.state == QingFlashConvertStateReady && entry.image) {
            *actionText = @"查看原图";
            *action = QingRecallLineActionShowOriginal;
        } else if (entry && entry.state == QingFlashConvertStateFailed) {
            *actionText = @"点击重试";
            *action = QingRecallLineActionRetryOriginal;
        } else {
            *text = @"已拦截撤回 · 正在获取原图…";
            *actionText = nil;
            *action = QingRecallLineActionNone;
        }
        return;
    }
    *symbol = @"bolt.fill";
    if (entry && entry.state == QingFlashConvertStateReady && entry.image) {
        *text = @"闪照原图";
        *actionText = @"查看原图";
        *action = QingRecallLineActionShowOriginal;
    } else if (entry && entry.state == QingFlashConvertStateFailed) {
        *text = @"原图获取失败";
        *actionText = nil;
        *action = QingRecallLineActionNone;
    } else {
        *text = @"正在获取原图…";
        *actionText = nil;
        *action = QingRecallLineActionNone;
    }
}

// Re-derives the line's action at tap time and performs it, so a stale label
// can never trigger something the entry no longer supports.
static void QingRecallPerformLineAction(NSString *msgId) {
    NSString *symbol = nil;
    NSString *text = nil;
    NSString *actionText = nil;
    QingRecallLineAction action = QingRecallLineActionNone;
    QingRecallFlashLineContent(msgId, &symbol, &text, &actionText, &action);
    QingFlashConvertEntry *entry = msgId.length ? QingFlashConvertEntries()[msgId] : nil;
    @try {
        if (action == QingRecallLineActionShowOriginal) {
            if (entry.image) {
                QingPresentCapturedImage(entry.image, entry.filePath);
            }
        } else if (action == QingRecallLineActionRetryOriginal) {
            QingPresentRecalledPreview(entry.preview, msgId, YES);
        }
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"line action exception: %@", exception);
    }
}

// Status line palette: a pale yellow note that follows light / dark mode.
static UIColor *QingRecallLineBackground(void) {
    return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *traits) {
        return (traits.userInterfaceStyle == UIUserInterfaceStyleDark)
            ? [UIColor colorWithRed:1.0 green:0.84 blue:0.12 alpha:0.20]
            : [UIColor colorWithRed:1.0 green:0.965 blue:0.84 alpha:1.0];
    }];
}
static UIColor *QingRecallLineForeground(void) {
    return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *traits) {
        return (traits.userInterfaceStyle == UIUserInterfaceStyleDark)
            ? [UIColor colorWithRed:0.93 green:0.85 blue:0.55 alpha:1.0]
            : [UIColor colorWithRed:0.48 green:0.39 blue:0.12 alpha:1.0];
    }];
}

// Builds the status line: 11pt text in the status-line foreground, a small SF
// Symbol sitting on the text's middle, and an optional trailing action in
// label color preceded by " · ". Without a loadable symbol the attachment is
// skipped.
static NSAttributedString *QingRecallLineText(NSString *symbol, NSString *text, NSString *actionText) {
    UIFont *font = [UIFont systemFontOfSize:11.0];
    NSDictionary *base = @{NSFontAttributeName: font, NSForegroundColorAttributeName: QingRecallLineForeground()};
    NSMutableAttributedString *line = [[NSMutableAttributedString alloc] init];
    UIImage *icon = symbol.length ? [UIImage systemImageNamed:symbol] : nil;
    if (icon) {
        icon = [icon imageWithConfiguration:[UIImageSymbolConfiguration configurationWithPointSize:10.0
                                                                                                     weight:UIImageSymbolWeightMedium]];
        icon = [icon imageWithTintColor:QingRecallLineForeground() renderingMode:UIImageRenderingModeAlwaysTemplate];
        NSTextAttachment *attachment = [[NSTextAttachment alloc] init];
        attachment.image = icon;
        attachment.bounds = CGRectMake(0.0, (font.capHeight - icon.size.height) / 2.0, icon.size.width, icon.size.height);
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:@"\uFFFC"
                                                                     attributes:@{NSAttachmentAttributeName: attachment,
                                                                                  NSFontAttributeName: font}]];
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:@" " attributes:base]];
    }
    [line appendAttributedString:[[NSAttributedString alloc] initWithString:text attributes:base]];
    if (actionText.length) {
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:@" · "
                                     attributes:@{NSFontAttributeName: font,
                                                  NSForegroundColorAttributeName: [QingRecallLineForeground() colorWithAlphaComponent:0.55]}]];
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:actionText
                                     attributes:@{NSFontAttributeName: [UIFont systemFontOfSize:11.0 weight:UIFontWeightMedium],
                                                  NSForegroundColorAttributeName: UIColor.labelColor}]];
    }
    return line;
}

// The status line's label class: draws the pale-yellow pill (padding via text
// insets, rounded background set by QingRecallGuardApplyBadge). Its NAME is
// also the marker the flash-photo module uses to leave the line's own tap
// gesture alone (QingFlashPhotoConvert.h is included earlier and looks it up
// by name).
@interface QingRecallLineLabel : UILabel
@end

@implementation QingRecallLineLabel
// Text insets of the pill: 2pt above / below, 6pt left / right.
+ (UIEdgeInsets)textInsets {
    return UIEdgeInsetsMake(2.0, 6.0, 2.0, 6.0);
}
- (CGRect)textRectForBounds:(CGRect)bounds limitedToNumberOfLines:(NSInteger)numberOfLines {
    UIEdgeInsets insets = [QingRecallLineLabel textInsets];
    CGRect rect = [super textRectForBounds:UIEdgeInsetsInsetRect(bounds, insets)
                       limitedToNumberOfLines:numberOfLines];
    return UIEdgeInsetsInsetRect(rect, UIEdgeInsetsMake(-insets.top, -insets.left, -insets.bottom, -insets.right));
}
- (void)drawTextInRect:(CGRect)rect {
    [super drawTextInRect:UIEdgeInsetsInsetRect(rect, [QingRecallLineLabel textInsets])];
}
@end

// Tiny tap target for the status line's action part (ObjC classes cannot be
// static; the name is unique in this translation unit).
@interface QingRecallLineTapTarget : NSObject
- (void)lineTapped:(UITapGestureRecognizer *)gesture;
@end

@implementation QingRecallLineTapTarget
- (void)lineTapped:(UITapGestureRecognizer *)gesture {
    NSString *msgId = objc_getAssociatedObject(gesture.view, &kQingRecallLineMsgIdKey);
    if (msgId.length) QingRecallPerformLineAction(msgId);
}
@end

static QingRecallLineTapTarget *QingRecallLineTapTargetShared(void) {
    static QingRecallLineTapTarget *target = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        target = [[QingRecallLineTapTarget alloc] init];
    });
    return target;
}

// Applies one status line to the footer label: attributed content, the msg id
// for the tap handler, interaction only when an action exists, and the tap
// gesture installed exactly once (tracked by kQingRecallLineGestureKey).
// Called on every flash-cell layout pass, so the label is only touched when
// something actually changed — assigning attributedText unconditionally would
// invalidate it again and keep the cell laying out forever.
static void QingRecallLineSetContent(UILabel *label, NSString *msgId, NSString *symbol, NSString *text,
                                     NSString *actionText, QingRecallLineAction action) {
    NSAttributedString *line = QingRecallLineText(symbol, text, actionText);
    if (![label.attributedText isEqualToAttributedString:line]) {
        label.attributedText = line;
    }
    objc_setAssociatedObject(label, &kQingRecallLineMsgIdKey, msgId, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    BOOL interactive = (action != QingRecallLineActionNone);
    if (label.userInteractionEnabled != interactive) {
        label.userInteractionEnabled = interactive;
    }
    // The tap gesture is installed once regardless of the action;
    // userInteractionEnabled already gates its delivery.
    if (!objc_getAssociatedObject(label, &kQingRecallLineGestureKey)) {
        UITapGestureRecognizer *tap = [[UITapGestureRecognizer alloc] initWithTarget:QingRecallLineTapTargetShared()
                                                                              action:@selector(lineTapped:)];
        [label addGestureRecognizer:tap];
        objc_setAssociatedObject(label, &kQingRecallLineGestureKey, tap, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
}

// Install before self-sizing. Reserve one line in the host's bottom spacing,
// keeping the bubble, avatar and any timestamp in their original positions.
static void QingRecallGuardApplyBadge(UITableViewCell *cell) {
    if (!QingRecallFooterCell(cell)) return;
    Ivar ivar = class_getInstanceVariable(object_getClass(cell), "itemModel");
    if (!ivar) return;
    const uint8_t *item = (const uint8_t *)(__bridge const void *)cell + ivar_getOffset(ivar);
    NSString *msgId = QingRecallDecodeString(item + kQingRecallItemIdOffset);
    BOOL flash = item[kQingRecallItemMsgTypeOffset] == 9;
    BOOL show = flash ? QingRecallPeerFlash(item) : QingRecallGuardKeptContains(msgId);
    if (!show) {
        QingRecallRemoveFooter(cell);
        return;
    }
    NSString *symbol = nil;
    NSString *text = nil;
    NSString *actionText = nil;
    QingRecallLineAction action = QingRecallLineActionNone;
    if (flash) {
        QingRecallFlashLineContent(msgId, &symbol, &text, &actionText, &action);
    } else {
        symbol = @"arrow.uturn.backward";
        text = kQingRecallBadgeText;
    }
    UILabel *label = objc_getAssociatedObject(cell, &kQingRecallBadgeKey);
    if (label) {
        // Existing footer: refresh the content only — no second constraint
        // pass, no second gesture.
        QingRecallLineSetContent(label, msgId, symbol, text, actionText, action);
        return;
    }
    UIView *content = cell.contentView;
    UIView *root = QingRecallSubview(cell, "rootView");
    UIView *avatar = QingRecallSubview(cell, "headerImgView");
    label = [[QingRecallLineLabel alloc] init];
    label.backgroundColor = QingRecallLineBackground();
    label.layer.cornerRadius = 4.0;
    label.clipsToBounds = YES;
    label.text = kQingRecallBadgeText;
    label.font = [UIFont systemFontOfSize:11];
    label.textColor = UIColor.secondaryLabelColor;
    label.translatesAutoresizingMaskIntoConstraints = NO;
    BOOL shifted = NO;
    for (NSLayoutConstraint *c in content.constraints) {
        if (c.firstAttribute != NSLayoutAttributeBottom || c.secondAttribute != NSLayoutAttributeBottom ||
            c.relation != NSLayoutRelationEqual || c.multiplier != 1) continue;
        BOOL forward = c.firstItem == content && c.secondItem == root;
        BOOL reverse = c.secondItem == content && c.firstItem == root;
        if (!root || (!forward && !reverse)) continue;
        objc_setAssociatedObject(label, &kQingRecallBottomKey, c, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        objc_setAssociatedObject(label, &kQingRecallInsetKey, @(c.constant), OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        c.constant += forward ? kQingRecallFooterHeight : -kQingRecallFooterHeight;
        shifted = YES;
        break;
    }
    [content addSubview:label];
    NSLayoutConstraint *left = avatar ? [label.leadingAnchor constraintEqualToAnchor:avatar.trailingAnchor constant:9]
                                     : [label.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:67];
    [NSLayoutConstraint activateConstraints:@[left,
        [label.heightAnchor constraintEqualToConstant:18],
        [label.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-2]]];
    if (root && !objc_getAssociatedObject(label, &kQingRecallBottomKey)) {
        NSLayoutConstraint *space = [label.topAnchor constraintGreaterThanOrEqualToAnchor:root.bottomAnchor constant:4];
        space.priority = 999;
        space.active = YES;
    }
    objc_setAssociatedObject(cell, &kQingRecallBadgeKey, label, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    QingRecallLineSetContent(label, msgId, symbol, text, actionText, action);
    QingRecallGuardLog(@"footer msg=%@ class=%@ action=%ld shifted=%d",
                       msgId, NSStringFromClass(cell.class), (long)action, shifted ? 1 : 0);
}

// Repair the first page even if the host assembled it before installing its
// display transformer. Do not retain a Swift array pointer across run loops.
static char kQingRecallScanKey;
static char kQingRecallFirstPageKey;
// The current WCDB schema serializes msg_id, conv_id, the type byte and
// extra_json consecutively when a photo has empty content. Look only for
// complete descriptors in a single page, newest first. Never map a live WAL:
// truncation during checkpointing would make mapped memory unsafe to read.
static NSData *QingRecallFindPhotoInWAL(NSString *account, NSString *conv, NSString *msg) {
    if (!account.length || !conv.length || ![[NSUUID alloc] initWithUUIDString:msg] ||
        [account rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location != NSNotFound) return nil;
    NSString *root = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *path = [root stringByAppendingPathComponent:[NSString stringWithFormat:@"wcdb/im_%@.db-wal", account]];
    NSFileHandle *file = [NSFileHandle fileHandleForReadingAtPath:path];
    if (!file) {
        QingRecallGuardLog(@"WAL open failed msg=%@ path=%@", msg, path);
        return nil;
    }
    @try {
        NSData *header = [file readDataOfLength:32];
        if (header.length != 32) return nil;
        const uint8_t *h = (const uint8_t *)header.bytes;
        if (h[0] != 0x37 || h[1] != 0x7f || h[2] != 0x06 || (h[3] & 0xfe) != 0x82) return nil;
        NSUInteger page = ((NSUInteger)h[8] << 24) | (h[9] << 16) | (h[10] << 8) | h[11];
        if (page < 512 || page > 65536 || (page & (page - 1))) return nil;
        NSUInteger stride = page + 24;
        unsigned long long end = [file seekToEndOfFile];
        if (end <= 32) return nil;
        unsigned long long frames = (end - 32) / stride;
        NSUInteger count = (NSUInteger)MIN(frames, (8ULL * 1024 * 1024) / stride);
        [file seekToFileOffset:32 + (frames - count) * stride];
        NSData *body = [file readDataOfLength:count * stride];
        if (body.length != count * stride) return nil;
        NSMutableData *marker = [[[msg stringByAppendingString:conv] dataUsingEncoding:NSUTF8StringEncoding] mutableCopy];
        uint8_t type = 2;
        [marker appendBytes:&type length:1];
        const uint8_t *bytes = (const uint8_t *)body.bytes;
        BOOL committed = NO;
        while (count) {
            NSUInteger frame = --count * stride;
            if (memcmp(h + 16, bytes + frame + 8, 8)) continue;
            if (memcmp(bytes + frame + 4, "\0\0\0\0", 4)) committed = YES;
            if (!committed) continue;
            NSRange range = NSMakeRange(frame + 24, page);
            // A page can contain both a stale descriptor and the new recall tip.
            while (range.length >= marker.length) {
                NSRange hit = [body rangeOfData:marker options:0 range:range];
                if (hit.location == NSNotFound) break;
                NSUInteger start = NSMaxRange(hit), limit = NSMaxRange(range);
                range = NSMakeRange(start, limit - start);
                if (start >= limit || bytes[start] != '{') continue;
                BOOL quoted = NO, escape = NO;
                NSInteger depth = 0;
                for (NSUInteger i = start; i < limit; ++i) {
                    uint8_t ch = bytes[i];
                    if (escape) { escape = NO; continue; }
                    if (quoted && ch == '\\') { escape = YES; continue; }
                    if (ch == '"') { quoted = !quoted; continue; }
                    if (quoted) continue;
                    if (ch == '{') ++depth;
                    if (ch != '}' || --depth != 0) continue;
                    NSData *json = [body subdataWithRange:NSMakeRange(start, i - start + 1)];
                    NSMutableDictionary *fields = [NSJSONSerialization JSONObjectWithData:json options:NSJSONReadingMutableContainers error:NULL];
                    if (![fields isKindOfClass:NSDictionary.class] || fields[@"isRecallDisplayPayload"] ||
                        ![fields[@"mediaId"] isKindOfClass:NSString.class]) break;
                    BOOL valid = YES;
                    for (NSString *field in @[@"imageUrl", @"imageThumbUrl"]) {
                        NSString *url = fields[field];
                        if (![url isKindOfClass:NSString.class] || ![url hasPrefix:@"https://cdn.qing2000.com/private-chat/"]) valid = NO;
                    }
                    for (NSString *field in @[@"width", @"height"]) {
                        id size = fields[field];
                        if (![size respondsToSelector:@selector(integerValue)] || [size integerValue] <= 0) valid = NO;
                        else fields[field] = @([size integerValue]);
                    }
                    if (valid) return [NSJSONSerialization dataWithJSONObject:fields options:0 error:NULL];
                    break;
                }
            }
        }
    } @catch (NSException *exception) {
        QingRecallGuardLog(@"WAL read msg=%@ exception=%@", msg, exception);
    } @finally {
        [file closeFile];
    }
    return nil;
}

#import "QingIncomingPhotos.h"

static char kQingRecallWALJobsKey;
static void QingRecallScheduleScan(id controller, UITableView *table, NSUInteger attempt);
static void QingRecallRecoverPhoto(id owner, UITableView *table, const uint8_t *item) {
    if (item[kQingRecallItemMsgTypeOffset] != 2 || item[kQingRecallItemConvTypeOffset] != 1) return;
    NSString *account = QingIncomingAccount();
    NSString *sender = QingRecallDecodeString(item + kQingRecallItemFromQidOffset);
    NSString *conv = QingRecallDecodeString(item + kQingRecallItemConvIdOffset);
    NSString *msg = QingRecallDecodeString(item + kQingRecallItemIdOffset);
    NSString *key = QingRecallPhotoKey(item);
    // QMessageItem.receiverID.getter at QIMKit+0x23eb14 reads +0xc0.
    NSString *receiver = QingRecallDecodeString(item + 0xc0);
    if (!account.length && conv.length && sender.length) {
        NSLock *lock = QingRecallStateLock();
        [lock lock];
        BOOL incoming = [QingRecallPeerCache()[conv] isEqualToString:sender];
        [lock unlock];
        if (incoming) account = receiver;
    }
    if (!account.length || !key || [sender isEqualToString:account]) {
        QingRecallGuardLog(@"WAL skipped msg=%@ account=%@ sender=%@ receiver=%@ conv=%@", msg, account, sender, receiver, conv);
        return;
    }
    NSData *existing = QingPhotoRead(key, NO);
    if (existing.length && QingRecallValidPhotoJSON([[NSString alloc] initWithData:existing encoding:NSUTF8StringEncoding], 2)) {
        QingRecallGuardLog(@"WAL skipped msg=%@ valid descriptor already stored", msg);
        return;
    }
    NSMutableSet *jobs = objc_getAssociatedObject(table, &kQingRecallWALJobsKey);
    if (!jobs) {
        jobs = [NSMutableSet set];
        objc_setAssociatedObject(table, &kQingRecallWALJobsKey, jobs, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    if ([jobs containsObject:key]) return;
    [jobs addObject:key];
    QingRecallGuardLog(@"WAL queued msg=%@ account=%@ receiver=%@ conv=%@", msg, account, receiver, conv);
    __weak UITableView *weakTable = table;
    __weak id weakOwner = owner;
    static dispatch_queue_t worker;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ worker = dispatch_queue_create("qing.recall.photo", DISPATCH_QUEUE_SERIAL); });
    dispatch_async(worker, ^{
        @autoreleasepool {
            NSData *payload = QingRecallFindPhotoInWAL(account, conv, msg);
            QingRecallGuardLog(@"WAL photo msg=%@ descriptor=%@", msg,
                               payload ? [[NSString alloc] initWithData:payload encoding:NSUTF8StringEncoding] : nil);
            if (payload.length) QingPhotoWrite(key, payload, NO, nil);
            BOOL saved = payload.length && [QingPhotoRead(key, NO) isEqualToData:payload];
            dispatch_async(dispatch_get_main_queue(), ^{
                [jobs removeObject:key];
                if (!saved) return;
                UITableView *live = weakTable;
                id controller = weakOwner;
                NSString *active = QingRecallCurrentQid();
                if (controller && live && (!active.length || [account isEqualToString:active])) {
                    objc_setAssociatedObject(live, &kQingRecallFirstPageKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
                    QingRecallScheduleScan(controller, live, 0);
                }
            });
        }
    });
}

static void QingRecallScheduleScan(id controller, UITableView *table, NSUInteger attempt) {
    if (!table || objc_getAssociatedObject(table, &kQingRecallScanKey)) return;
    objc_setAssociatedObject(table, &kQingRecallScanKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    __weak id weakController = controller;
    __weak UITableView *weakTable = table;
    int64_t delay = attempt == 0 ? 0 : (attempt == 1 ? 300000000 : 1000000000);
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, delay), dispatch_get_main_queue(), ^{
        UITableView *list = weakTable;
        id owner = weakController;
        if (!list || !owner) return;
        objc_setAssociatedObject(list, &kQingRecallScanKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        @try {
            QingRecallGuardWrapTransformer();
            if (!list.window || list.hasUncommittedUpdates || !list.numberOfSections) {
                if (attempt < 2) QingRecallScheduleScan(owner, list, attempt + 1);
                return;
            }
            QingRecallGuardCachePeerQid(owner);
            NSInteger count = [list numberOfRowsInSection:0];
            NSArray<NSIndexPath *> *visible = list.indexPathsForVisibleRows;
            NSMutableSet<NSIndexPath *> *candidates = [NSMutableSet setWithArray:visible ?: @[]];
            if (!objc_getAssociatedObject(list, &kQingRecallFirstPageKey)) {
                // Bound the main-thread work for long conversations.
                for (NSInteger row = MAX((NSInteger)0, count - 64); row < count; ++row) {
                    [candidates addObject:[NSIndexPath indexPathForRow:row inSection:0]];
                }
            }
            NSMutableSet<NSIndexPath *> *reload = [NSMutableSet set];
            BOOL retry = !count;
            for (NSIndexPath *path in candidates) {
                uint8_t *item = QingRecallRow(owner, list, path);
                if (!item) { retry = YES; continue; }
                if (!item[kQingRecallItemRecalledOffset]) {
                    QingRecallRememberPhoto(item);
                    if (!attempt && item[kQingRecallItemMsgTypeOffset] == 2 &&
                        !QingRecallGuardKeptContains(QingRecallDecodeString(item + kQingRecallItemIdOffset))) {
                        QingRecallArchivePhoto(item);
                    }
                    continue;
                }
                QingRecallGuardProcessItem(item);
                if (item[kQingRecallItemRecalledOffset]) {
                    QingRecallRecoverPhoto(owner, list, item);
                    retry = YES;
                } else if ([visible containsObject:path]) {
                    [reload addObject:path];
                }
            }
            if (!retry || attempt == 2) {
                objc_setAssociatedObject(list, &kQingRecallFirstPageKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            }
            for (NSIndexPath *path in visible) {
                uint8_t *item = QingRecallRow(owner, list, path);
                if (!item) continue;
                UITableViewCell *cell = [list cellForRowAtIndexPath:path];
                if (![NSStringFromClass(cell.class) hasSuffix:@"QMessageDetailTipCell"]) continue;
                if (QingRecallDuplicateTip(item) ||
                    QingRecallGuardKeptContains(QingRecallDecodeString(item + kQingRecallItemIdOffset))) {
                    [reload addObject:path];
                }
            }
            QingRecallGuardLog(@"history attempt=%lu rows=%ld reload=%@ retry=%d",
                               (unsigned long)attempt, (long)count, reload, retry);
            if (retry && attempt < 2) QingRecallScheduleScan(owner, list, attempt + 1);
            if (reload.count && !list.hasUncommittedUpdates && count == [list numberOfRowsInSection:0]) {
                [list reloadRowsAtIndexPaths:reload.allObjects withRowAnimation:UITableViewRowAnimationNone];
            }
        } @catch (NSException *exception) {
            QingRecallGuardLog(@"history exception: %@", exception);
        }
    });
}

// Hook bodies
// ---------------------------------------------------------------------------

// tableView:cellForRowAtIndexPath:: polling fallback wrap, in-place repair of
// the row's item, then the original implementation (which now sees
// isRecalled == 0 and renders the original content).
static UITableViewCell *QingHookRecallDetailCellForRow(id self, SEL _cmd, UITableView *tableView, NSIndexPath *indexPath) {
    @try {
        QingRecallGuardWrapTransformer();
        uint8_t *item = QingRecallRow(self, tableView, indexPath);
        if (item) {
            QingRecallRememberPhoto(item);
            QingRecallArchivePhoto(item);
            QingRecallGuardProcessItem(item);
            if (item[kQingRecallItemRecalledOffset]) {
                QingRecallRecoverPhoto(self, tableView, item);
            }
        }
        if (!objc_getAssociatedObject(tableView, &kQingRecallFirstPageKey) || !item ||
            item[kQingRecallItemRecalledOffset] ||
            (item[kQingRecallItemMsgTypeOffset] == kQingRecallEventTag && !QingRecallDuplicateTip(item))) {
            QingRecallScheduleScan(self, tableView, 0);
        }
        if (QingRecallDuplicateTip(item)) {
            UITableViewCell *empty = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:nil];
            empty.backgroundColor = UIColor.clearColor;
            empty.userInteractionEnabled = NO;
            return empty;
        }
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"cellForRow hook exception: %@", exception);
    }
    if (!QingOrigRecallDetailCellForRow) {
        return nil;
    }
    UITableViewCell *cell = QingOrigRecallDetailCellForRow(self, _cmd, tableView, indexPath);
    @try {
        QingRecallGuardApplyBadge(cell);
    } @catch (NSException *exception) {
        QingRecallGuardLog(@"footer exception: %@", exception);
    }
    return cell;
}

// tableView:willDisplayCell:forRowAtIndexPath:: original first, then the
// badge for kept messages.
static void QingHookRecallDetailWillDisplay(id self, SEL _cmd, UITableView *tableView, UITableViewCell *cell, NSIndexPath *indexPath) {
    if (QingOrigRecallDetailWillDisplay) {
        QingOrigRecallDetailWillDisplay(self, _cmd, tableView, cell, indexPath);
    }
    @try {
        QingRecallGuardApplyBadge(cell);
        if ([cell isKindOfClass:NSClassFromString(kQingFlashCellClassName)]) {
            [cell setNeedsLayout];
        }
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"willDisplay hook exception: %@", exception);
    }
}

// viewDidLoad: original first, then cache convID -> toQid for private
// conversations.
static void QingHookRecallDetailViewDidLoad(id self, SEL _cmd) {
    QingRecallGuardWrapTransformer();
    if (QingOrigRecallDetailViewDidLoad) {
        QingOrigRecallDetailViewDidLoad(self, _cmd);
    }
    @try {
        QingRecallGuardCachePeerQid(self);
        QingRecallGuardWrapTransformer();
    }
    @catch (NSException *exception) {
        QingRecallGuardLog(@"viewDidLoad hook exception: %@", exception);
    }
}

// prepareForReuse: original first, then remove the badge view so a recycled
// cell starts clean.
static void QingHookRecallBaseCellPrepareForReuse(id self, SEL _cmd) {
    QingRecallRemoveFooter((UITableViewCell *)self);
    if (QingOrigRecallBaseCellPrepareForReuse) {
        QingOrigRecallBaseCellPrepareForReuse(self, _cmd);
    }
}

// ---------------------------------------------------------------------------
// Hook installation (pure ObjC runtime + GOT patch, no Substrate/Logos)
// ---------------------------------------------------------------------------

// Swaps one instance method implementation and returns the original IMP
// (NULL when the class does not implement the selector).
static IMP QingRecallGuardReplaceMethod(Class targetClass, SEL selector, IMP replacementIMP) {
    Method targetMethod = class_getInstanceMethod(targetClass, selector);
    if (!targetMethod) {
        return NULL;
    }
    IMP originalIMP = method_getImplementation(targetMethod);
    method_setImplementation(targetMethod, replacementIMP);
    return originalIMP;
}

typedef struct {
    const char *name;   // mangled symbol for dlsym
    uintptr_t offset;   // QIMKit image offset fallback
    void *address;      // resolved address
    const char *source; // "dlsym" / "offset" / "missing"
} QingRecallSymbolEntry;

// Resolves one symbol: dlsym first, QIMKit image base + offset as fallback.
static void QingRecallGuardResolveSymbol(QingRecallSymbolEntry *entry, void *handle, uint8_t *imageBase) {
    entry->address = NULL;
    entry->source = "missing";
    if (handle) {
        void *address = dlsym(handle, entry->name);
        if (address) {
            entry->address = address;
            entry->source = "dlsym";
            return;
        }
    }
    if (imageBase) {
        void *address = imageBase + entry->offset;
        if (QingRecallReadable(address, sizeof(uint64_t) * 2)) {
            entry->address = address;
            entry->source = "offset";
        }
    }
}

// Single public entry point. Idempotent: safe to call multiple times; the
// Logos constructor calls it once after QingInstallFlashPhotoConvertHooks().
// Steps: interrupted-transform gate, QIMKit symbol resolution,
// shared-instance and metadata validation, GOT patch, transformer wrap,
// ObjC hooks, summary log.
static void QingInstallRecallGuard(void) {
#if QING_RECALL_GUARD_ENABLED
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        @try {
            // 1. Interrupted-transform gate: a leftover YES means the
            //    previous process died inside the first transform — stay off
            //    this launch and clear the marker.
            if ([[NSUserDefaults standardUserDefaults] boolForKey:kQingRecallInTransformDefaultsKey]) {
                [[NSUserDefaults standardUserDefaults] setBool:NO forKey:kQingRecallInTransformDefaultsKey];
                [[NSUserDefaults standardUserDefaults] synchronize];
                QingRecallGuardLog(@"disabled this launch: previous process died inside a transform");
                return;
            }

            // 2. Locate the QIMKit image and resolve the symbols.
            const char *qimkitPath = NULL;
            uint8_t *qimkitBase = NULL;
            uint32_t imageCount = _dyld_image_count();
            for (uint32_t index = 0; index < imageCount; index++) {
                const char *name = _dyld_get_image_name(index);
                if (!name) {
                    continue;
                }
                const char *suffix = "QIMKit.framework/QIMKit";
                size_t nameLength = strlen(name);
                size_t suffixLength = strlen(suffix);
                if (nameLength > suffixLength && strcmp(name + nameLength - suffixLength, suffix) == 0) {
                    qimkitPath = name;
                    qimkitBase = (uint8_t *)_dyld_get_image_header(index);
                    break;
                }
            }
            if (!qimkitPath || !qimkitBase) {
                QingRecallGuardLog(@"QIMKit image not found, recall guard not installed");
                return;
            }
            QingRecallDefaultClosureFn = qimkitBase + kQingRecallDefaultClosureOffset;
            void *handle = dlopen(qimkitPath, RTLD_NOLOAD);
            if (!handle) {
                QingRecallGuardLog(@"dlopen RTLD_NOLOAD failed for %s, using offset fallback only", qimkitPath);
            }
            QingRecallSymbolEntry symbols[] = {
                {kQingRecallSharedSymbolName, kQingRecallSharedOffset, NULL, "missing"},
                {kQingRecallStoreGetSymbolName, kQingRecallStoreGetOffset, NULL, "missing"},
                {kQingRecallMakeContentModelSymbolName, kQingRecallMakeContentModelOffset, NULL, "missing"},
                {kQingRecallItemMetaSymbolName, kQingRecallItemMetaOffset, NULL, "missing"},
                {kQingRecallModelMetaSymbolName, kQingRecallModelMetaOffset, NULL, "missing"},
                {kQingRecallConfigureTransformerSymbolName, kQingRecallConfigureTransformerOffset, NULL, "missing"},
                {"$s6QIMKit17QTextMessageModelCACycfC", 0x2332a0, NULL, "missing"},
                {"$s6QIMKit17QTextMessageModelCMa", 0x23a48c, NULL, "missing"},
            };
            for (size_t index = 0; index < sizeof(symbols) / sizeof(symbols[0]); index++) {
                QingRecallGuardResolveSymbol(&symbols[index], handle, qimkitBase);
                QingRecallGuardLog(@"symbol %s: %s", symbols[index].name, symbols[index].source);
            }
            if (!symbols[0].address || !symbols[1].address || !symbols[2].address ||
                !symbols[3].address || !symbols[4].address) {
                QingRecallGuardLog(@"required QIMKit symbols missing, recall guard not installed");
                return;
            }
            QingRecallNewText = (QingRecallTextInit)symbols[6].address;
            QingRecallTextMeta = (QingRecallMetadataFn)symbols[7].address;
            QingRecallNewString = (QingRecallStringInit)dlsym(RTLD_DEFAULT, "$sSS7cStringSSSPys4Int8VG_tcfC");
            QingRecallSharedFnPtr = (QingRecallSharedFn)symbols[0].address;
            QingRecallStoreGetFnPtr = (QingRecallStoreGetFn)symbols[1].address;
            QingRecallMakeContentModelFnPtr = (QingRecallMakeContentModelFn)symbols[2].address;
            QingRecallItemMetaFnPtr = (QingRecallMetadataFn)symbols[3].address;
            QingRecallModelMetaFnPtr = (QingRecallMetadataFn)symbols[4].address;

            // 3. Shared instance + NSLock field validation. The +1 reference
            //    returned by the getter is held for the process lifetime.
            void *shared = ((QingRecallSharedFn)QingRecallSharedFnPtr)();
            if (!shared || !QingRecallReadable((const uint8_t *)shared + kQingRecallServiceFnOffset, 0x18)) {
                QingRecallGuardLog(@"QMessageService.shared unavailable, recall guard not installed");
                return;
            }
            void *lockObject = *(void **)((uint8_t *)shared + kQingRecallServiceLockOffset);
            if (!lockObject || !QingRecallReadable(lockObject, sizeof(void *))) {
                QingRecallGuardLog(@"transformer NSLock field missing at shared+0x60, recall guard not installed");
                return;
            }
            NSString *lockClassName = NSStringFromClass(object_getClass((__bridge id)lockObject));
            if (![lockClassName hasPrefix:@"NSLock"]) {
                QingRecallGuardLog(@"shared+0x60 is %@ not NSLock, recall guard not installed", lockClassName);
                return;
            }
            QingRecallSharedService = shared;
            QingRecallHostLockObject = lockObject;

            // 4. Metadata / value witness table validation. A wrong size
            //    means the layout facts no longer hold — disable the module
            //    and yield to the host behavior.
            const void *itemMetadata = ((QingRecallMetadataFn)QingRecallItemMetaFnPtr)();
            const void *modelMetadata = ((QingRecallMetadataFn)QingRecallModelMetaFnPtr)();
            QingRecallItemVWT = QingRecallVWTableOf(itemMetadata);
            QingRecallModelMetadata = modelMetadata;
            QingRecallModelVWT = QingRecallVWTableOf(modelMetadata);
            if (!QingRecallItemVWT || !QingRecallModelVWT) {
                QingRecallDisabled = YES;
                QingRecallGuardLog(@"value witness tables unreadable, recall guard disabled");
                return;
            }
            if (QingRecallItemVWT->size != kQingRecallItemSize || QingRecallModelVWT->size != kQingRecallModelSize) {
                QingRecallDisabled = YES;
                QingRecallGuardLog(@"size mismatch item=%llu model=%llu (expected 0x138/0x18), recall guard disabled",
                                   (unsigned long long)QingRecallItemVWT->size,
                                   (unsigned long long)QingRecallModelVWT->size);
                return;
            }

            // 5. GOT patch of configureDisplayTransformer in the main image.
            //    The transformer symbol is validation-only: without it the
            //    slot cannot be verified and the polling fallback covers.
            if (symbols[5].address) {
                QingRecallGuardPatchGOT(symbols[5].address);
            } else {
                QingRecallGuardLog(@"configureDisplayTransformer symbol missing, got patch skipped (polling fallback active)");
            }

            // 6. Wrap the transformer fields right away; the cellForRow
            //    polling and the GOT hook keep it wrapped afterwards.
            QingRecallGuardWrapTransformer();

            [[NSNotificationCenter defaultCenter] addObserverForName:UIApplicationDidBecomeActiveNotification
                object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
                    (void)note;
                    QingRecallGuardWrapTransformer();
                    QingStartIncomingPhotos();
                }];

            // 7. ObjC hooks. Classes are resolved once; a missing class or
            //    selector is logged and skipped without retry.
            int cellForRowInstalled = 0;
            int willDisplayInstalled = 0;
            int viewDidLoadInstalled = 0;
            int prepareForReuseInstalled = 0;
            Class controllerClass = objc_getClass(kQingRecallControllerClassName.UTF8String);
            if (controllerClass) {
                SEL heightSelector = @selector(tableView:heightForRowAtIndexPath:);
                Method heightMethod = class_getInstanceMethod(controllerClass, heightSelector);
                if (heightMethod) {
                    QingOrigRecallHeight = (CGFloat (*)(id, SEL, UITableView *, NSIndexPath *))method_getImplementation(heightMethod);
                }
                class_replaceMethod(controllerClass, heightSelector, (IMP)QingRecallHeight,
                                    heightMethod ? method_getTypeEncoding(heightMethod) : "d@:@@");
                IMP original = QingRecallGuardReplaceMethod(controllerClass,
                                                            @selector(tableView:cellForRowAtIndexPath:),
                                                            (IMP)QingHookRecallDetailCellForRow);
                if (original) {
                    QingOrigRecallDetailCellForRow = (UITableViewCell *(*)(id, SEL, UITableView *, NSIndexPath *))original;
                    cellForRowInstalled = 1;
                } else {
                    QingRecallGuardLog(@"tableView:cellForRowAtIndexPath: not found, hook skipped");
                }
                original = QingRecallGuardReplaceMethod(controllerClass,
                                                        @selector(tableView:willDisplayCell:forRowAtIndexPath:),
                                                        (IMP)QingHookRecallDetailWillDisplay);
                if (original) {
                    QingOrigRecallDetailWillDisplay = (void (*)(id, SEL, UITableView *, UITableViewCell *, NSIndexPath *))original;
                    willDisplayInstalled = 1;
                } else {
                    QingRecallGuardLog(@"tableView:willDisplayCell:forRowAtIndexPath: not found, hook skipped");
                }
                original = QingRecallGuardReplaceMethod(controllerClass,
                                                        @selector(viewDidLoad),
                                                        (IMP)QingHookRecallDetailViewDidLoad);
                if (original) {
                    QingOrigRecallDetailViewDidLoad = (void (*)(id, SEL))original;
                    viewDidLoadInstalled = 1;
                } else {
                    QingRecallGuardLog(@"viewDidLoad not found, hook skipped");
                }
            } else {
                QingRecallGuardLog(@"class %@ not found, controller hooks skipped", kQingRecallControllerClassName);
            }
            Class baseCellClass = objc_getClass(kQingRecallBaseCellClassName.UTF8String);
            if (baseCellClass) {
                IMP original = QingRecallGuardReplaceMethod(baseCellClass,
                                                            @selector(prepareForReuse),
                                                            (IMP)QingHookRecallBaseCellPrepareForReuse);
                if (original) {
                    QingOrigRecallBaseCellPrepareForReuse = (void (*)(id, SEL))original;
                    prepareForReuseInstalled = 1;
                } else {
                    QingRecallGuardLog(@"prepareForReuse not found, hook skipped");
                }
            } else {
                QingRecallGuardLog(@"class %@ not found, prepareForReuse hook skipped", kQingRecallBaseCellClassName);
            }
            QingRecallGuardLog(@"recall hooks installed cellForRow=%d willDisplay=%d viewDidLoad=%d prepareForReuse=%d",
                               cellForRowInstalled, willDisplayInstalled, viewDidLoadInstalled, prepareForReuseInstalled);

            // 8. Summary line.
            BOOL wrapped = NO;
            if (QingRecallSharedService &&
                QingRecallReadable((const uint8_t *)QingRecallSharedService + kQingRecallServiceFnOffset, sizeof(void *))) {
                wrapped = (*(void **)((uint8_t *)QingRecallSharedService + kQingRecallServiceFnOffset)
                           == (void *)QingRecallTransformEntry);
            }
            QingRecallGuardLog(@"recall guard summary got=%d wrapped=%d shared=%s storeGet=%s makeContentModel=%s itemMeta=%s modelMeta=%s transformer=%s",
                               (int)QingRecallGotPatched, (int)wrapped,
                               symbols[0].source, symbols[1].source, symbols[2].source,
                               symbols[3].source, symbols[4].source, symbols[5].source);
        }
        @catch (NSException *exception) {
            QingRecallGuardLog(@"install exception: %@", exception);
        }
    });
#else
    QingRecallGuardLog(@"disabled by build flag");
#endif
}
