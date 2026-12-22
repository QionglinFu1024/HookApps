#pragma once
#import "BearPhotoDiagnostics.h"
#import <CommonCrypto/CommonDigest.h>
#import <objc/message.h>
#import <limits.h>

static NSString *BearPhotoDataDigest(NSData *data) {
    if (!data) return @"<no data>";
    if (data.length > UINT_MAX) return @"<digest unavailable: data exceeds UINT_MAX>";
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data.bytes, (CC_LONG)data.length, digest);
    NSMutableString *result = [NSMutableString stringWithCapacity:CC_SHA256_DIGEST_LENGTH * 2];
    for (NSUInteger i = 0; i < CC_SHA256_DIGEST_LENGTH; ++i) [result appendFormat:@"%02x", digest[i]];
    return result;
}

// All watch state and file reads belong to this serial utility queue.
static dispatch_queue_t BearPhotoFileQueue(void) {
    static dispatch_queue_t queue;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        queue = dispatch_queue_create("bear.photo.files", dispatch_queue_attr_make_with_qos_class(
            DISPATCH_QUEUE_SERIAL, QOS_CLASS_UTILITY, 0));
    });
    return queue;
}

static NSMutableDictionary<NSString *, NSDictionary *> *BearPhotoDirectoryStates(void) {
    static NSMutableDictionary *states;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ states = [NSMutableDictionary dictionary]; });
    return states;
}

static void BearPhotoScanDirectory(NSString *uid) {
    @autoreleasepool {
        @try {
            NSFileManager *manager = NSFileManager.defaultManager;
            NSString *documents = [manager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject.path;
            NSString *root = [[documents stringByAppendingPathComponent:@"BluedHook/Sessions"] stringByAppendingPathComponent:uid];
            NSDictionary *previous = BearPhotoDirectoryStates()[uid];
            NSDictionary *previousFiles = previous[@"files"];
            NSError *error = nil;
            NSArray<NSString *> *paths = [manager subpathsOfDirectoryAtPath:root error:&error];
            NSMutableDictionary *files = [NSMutableDictionary dictionary];
            for (NSString *relativePath in [paths sortedArrayUsingSelector:@selector(compare:)]) {
                NSString *path = [root stringByAppendingPathComponent:relativePath];
                NSError *attributeError = nil;
                NSDictionary *attributes = [manager attributesOfItemAtPath:path error:&attributeError];
                NSDictionary *signature = @{
                    @"bytes": attributes[NSFileSize] ?: @0,
                    @"modified": @([attributes[NSFileModificationDate] timeIntervalSince1970]),
                    @"type": attributes[NSFileType] ?: @"unknown",
                    @"error": attributeError.description ?: @""
                };
                NSDictionary *old = previousFiles[relativePath];
                if ([old[@"attributes"] isEqual:signature]) {
                    files[relativePath] = old;
                    continue;
                }
                NSMutableDictionary *entry = [NSMutableDictionary dictionaryWithDictionary:@{
                    @"path": path, @"attributes": signature
                }];
                if ([attributes[NSFileType] isEqual:NSFileTypeRegular]) {
                    NSError *readError = nil;
                    NSData *data = [NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:&readError];
                    entry[@"sha256"] = BearPhotoDataDigest(data);
                    entry[@"readError"] = readError.description ?: @"";
                    if ([path.pathExtension.lowercaseString isEqualToString:@"plist"] && data) {
                        NSError *plistError = nil;
                        id plist = [NSPropertyListSerialization propertyListWithData:data options:NSPropertyListImmutable
                                                                             format:NULL error:&plistError];
                        entry[@"plistContents"] = [plist description] ?: plistError.description ?: @"<empty>";
                    }
                }
                files[relativePath] = entry;
            }
            NSDictionary *current = @{@"uid": uid, @"directory": root, @"files": files,
                                      @"listingError": error.description ?: @"", @"listed": @(paths != nil)};
            if ([previous isEqual:current]) return;
            NSMutableArray *removed = [NSMutableArray array];
            // Only a successful listing establishes that a previously seen file disappeared.
            if (paths) {
                for (NSString *key in previousFiles) if (!files[key]) [removed addObject:previousFiles[key]];
            }
            BearPhotoLog(@"Files", BearPhotoJSON(@{@"snapshot": current, @"removed": removed,
                                                   @"baseline": @(previous == nil)}));
            BearPhotoDirectoryStates()[uid] = current;
        } @catch (NSException *exception) {
            BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"directory uid=%@ %@ %@",
                         uid, exception.name, exception.reason]);
        }
    }
}

static void BearPhotoWatchUID(id value, NSString *reason) {
    if (![value isKindOfClass:NSString.class] && ![value isKindOfClass:NSNumber.class]) return;
    NSString *uid = [[value description] copy];
    if (!uid.length || uid.longLongValue <= 0 ||
        [uid rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location != NSNotFound) return;
    dispatch_async(BearPhotoFileQueue(), ^{
        static NSMutableSet<NSString *> *watched;
        static dispatch_source_t timer;
        if (!watched) {
            watched = [NSMutableSet set];
            timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, BearPhotoFileQueue());
            dispatch_source_set_timer(timer, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC),
                                      2 * NSEC_PER_SEC, NSEC_PER_SEC / 2);
            dispatch_source_set_event_handler(timer, ^{
                for (NSString *knownUID in watched) BearPhotoScanDirectory(knownUID);
            });
            dispatch_resume(timer);
        }
        if (![watched containsObject:uid]) {
            [watched addObject:uid];
            BearPhotoLog(@"Watch", [NSString stringWithFormat:@"uid=%@ reason=%@ interval=2s", uid, reason]);
        }
        BearPhotoScanDirectory(uid);
    });
}

static void BearTransferCapture(NSDictionary *fields);

static void BearChatTraceMessages(id messages, NSString *event, id service) {
    static thread_local bool readingModel = false;
    if (readingModel) return;
    BOOL ownsGuard = NO;
    @try {
        if (!messages) return;
        if ([messages isKindOfClass:NSArray.class]) {
            for (id message in [messages copy]) BearChatTraceMessages(message, event, service);
            return;
        }
        readingModel = true;
        ownsGuard = YES;
        Class messageClass = NSClassFromString(@"GJIMMessageModel");
        if (!messageClass || ![messages isKindOfClass:messageClass]) {
            BearPhotoLog(@"MessageArgument", [NSString stringWithFormat:@"event=%@ value=%@", event,
                         BearPhotoJSON(BearPhotoModel(messages, 0, [NSMutableSet set]))]);
            return;
        }
        id token = BearPhotoReadField(service, @"sessionToken");
        NSInteger sessionType = [BearPhotoReadField(messages, @"sessionType") integerValue];
        if (!sessionType) sessionType = [BearPhotoReadField(token, @"sessionType") integerValue];
        if (sessionType != 2) return;
        NSMutableDictionary *fields = [NSMutableDictionary dictionaryWithDictionary:@{
            @"event": event,
            @"object": [NSString stringWithFormat:@"<%@:%p>", NSStringFromClass([messages class]), messages]
        }];
        for (NSString *key in @[@"sessionId", @"sessionType", @"msgId", @"localId", @"lastMsgId",
                                @"fromId", @"toId", @"fromName", @"toName", @"sendTime", @"type",
                                @"uiType", @"imageType", @"autoDestroy", @"deleteStatus", @"status",
                                @"recallType", @"isSuperRecallTip", @"content", @"destroyUrl",
                                @"msgExtra", @"msgExtraModel", @"gji_isMyReceive", @"gji_isMySend"]) {
            id value = BearPhotoReadField(messages, key);
            fields[key] = BearPhotoModel(value, 0, [NSMutableSet set]);
        }
        fields[@"serviceSessionId"] = BearPhotoReadField(token, @"sessionId") ?: NSNull.null;
        fields[@"serviceSessionType"] = BearPhotoReadField(token, @"sessionType") ?: NSNull.null;
        // Snapshot synchronously while the caller owns the model; queued logging uses immutable text.
        BearTransferCapture(fields);
        BearPhotoLog(@"Message", BearPhotoJSON(fields));
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"message event=%@ %@ %@",
                     event, exception.name, exception.reason]);
    } @finally {
        if (ownsGuard) readingModel = false;
    }
}

static void BearChatPhotoPageAppeared(UIViewController *controller) {
    if (!BearPhotoPageCandidate(controller)) return;
    @try {
        id session = BearPhotoReadField(controller, @"currentSessionModel");
        id uid = BearPhotoReadField(session, @"sessionId") ?: BearPhotoReadField(controller, @"userId") ?:
            BearPhotoReadField(controller, @"toUId") ?: BearPhotoReadField(controller, @"uid");
        BearPhotoWatchUID(uid, NSStringFromClass(controller.class));
        id service = BearPhotoReadField(controller, @"messageService");
        BearChatTraceMessages(BearPhotoReadField(service, @"messageArr"), @"page.loadedMessages", service);
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"chat page %@ %@", exception.name, exception.reason]);
    }
}

static BOOL BearPhotoChatKey(id key) {
    return [key isKindOfClass:NSString.class] &&
        ([key containsString:@"/chatfiles/"] || [key containsString:@"/burn_chatfiles/"] ||
         [key containsString:@"/BluedHook/Sessions/"]);
}

static void BearPhotoWatchURL(NSURL *url) {
    NSArray<NSString *> *parts = url.pathComponents;
    NSString *parent = url.isFileURL ? @"Sessions" : @"users";
    NSUInteger index = [parts indexOfObject:parent];
    if (index != NSNotFound && index + 1 < parts.count && BearPhotoChatKey(url.absoluteString)) {
        BearPhotoWatchUID(parts[index + 1], @"image request");
    }
}

static void BearPhotoCacheEvent(id cache, NSString *key, NSData *data, NSString *event) {
    if (!BearPhotoChatKey(key)) return;
    @try {
        SEL selector = NSSelectorFromString(@"cachePathForKey:");
        NSString *path = nil;
        if ([cache respondsToSelector:selector]) {
            path = ((id (*)(id, SEL, id))objc_msgSend)(cache, selector, key);
        }
        NSString *capturedPath = [path isKindOfClass:NSString.class] ? [path copy] : @"";
        NSString *capturedKey = [key copy];
        NSData *capturedData = [data copy];
        NSString *eventTime = NSDate.date.description;
        BearPhotoWatchURL([NSURL URLWithString:key]);
        dispatch_async(BearPhotoFileQueue(), ^{
            @autoreleasepool {
                NSError *error = nil;
                NSDictionary *attributes = capturedPath.length ?
                    [NSFileManager.defaultManager attributesOfItemAtPath:capturedPath error:&error] : nil;
                NSError *readError = nil;
                NSData *diskData = attributes ? [NSData dataWithContentsOfFile:capturedPath
                    options:NSDataReadingMappedIfSafe error:&readError] : nil;
                BearPhotoLog(@"Cache", BearPhotoJSON(@{
                    @"event": event, @"key": capturedKey, @"path": capturedPath,
                    @"inputBytes": @(capturedData.length), @"inputSHA256": BearPhotoDataDigest(capturedData),
                    @"diskSHA256": BearPhotoDataDigest(diskData), @"readError": readError.description ?: @"",
                    @"fileExistsAtObservation": @(attributes != nil),
                    @"fileBytes": attributes[NSFileSize] ?: @0,
                    @"fileError": error.description ?: @"", @"eventTime": eventTime,
                    @"observedAt": NSDate.date.description
                }));
            }
        });
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"cache %@ %@", exception.name, exception.reason]);
    }
}

static void BearPhotoLogHookSupport(void) {
    NSDictionary *targets = @{
        @"GJIMMessageModel": @[@"initWithPushPackage:", @"setRecallType:", @"setDeleteStatus:", @"setMsgExtra:"],
        @"GJIMMessageService": @[@"addMessage:", @"addMessages:", @"updateMessage:", @"deleteMessage:"],
        @"BDMessageViewController": @[@"updateMessages:updateType:", @"receiveNewMessage:", @"showBigImageCell:clickMsg:"],
        @"SDImageCache": @[@"_storeImageDataToDisk:forKey:", @"_removeImageFromDiskForKey:", @"storeImageToMemory:forKey:"]
    };
    NSMutableDictionary *support = [NSMutableDictionary dictionary];
    for (NSString *className in targets) {
        for (NSString *selector in targets[className]) {
            Method method = class_getInstanceMethod(NSClassFromString(className), NSSelectorFromString(selector));
            support[[NSString stringWithFormat:@"%@.%@", className, selector]] = method ?
                [NSString stringWithUTF8String:method_getTypeEncoding(method)] : @"MISSING";
        }
    }
    BearPhotoLog(@"HookSupport", BearPhotoJSON(support));
}
