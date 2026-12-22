#pragma once
#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <string.h>
#import <stdlib.h>

// Temporary diagnostics for locating profile and photo-wall data at runtime.
// Keep payloads in plaintext. Chunking preserves the entire text in Console.
static void BearPhotoLog(NSString *event, NSString *message) {
    NSString *identifier = NSUUID.UUID.UUIDString;
    NSString *text = [message copy] ?: @"<nil>";
    NSString *timestamp = NSDate.date.description;
    static dispatch_queue_t queue;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        queue = dispatch_queue_create("bear.photo.diagnostics", DISPATCH_QUEUE_SERIAL);
    });
    dispatch_async(queue, ^{
        NSLog(@"[PhotoTrace][%@][%@] BEGIN time=%@ characters=%lu format=json-string", event, identifier,
              timestamp, (unsigned long)text.length);
        NSUInteger offset = 0;
        NSUInteger part = 0;
        while (offset < text.length) {
            NSUInteger length = MIN((NSUInteger)800, text.length - offset);
            if (offset + length < text.length &&
                CFStringIsSurrogateHighCharacter([text characterAtIndex:offset + length - 1])) {
                ++length;
            }
            NSString *chunk = [text substringWithRange:NSMakeRange(offset, length)];
            NSData *json = [NSJSONSerialization dataWithJSONObject:chunk options:NSJSONWritingFragmentsAllowed error:nil];
            // One physical line per chunk prevents unrelated logs splitting JSON objects.
            NSLog(@"[PhotoTrace][%@][%@][%lu] text=%@", event, identifier, (unsigned long)++part,
                  [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding]);
            offset += length;
        }
        NSLog(@"[PhotoTrace][%@][%@] END parts=%lu", event, identifier, (unsigned long)part);
    });
}

static BOOL BearPhotoAppClass(Class cls) {
    const char *image = cls ? class_getImageName(cls) : NULL;
    if (!image) return NO;
    NSString *path = [NSString stringWithUTF8String:image];
    return [path hasPrefix:[NSBundle.mainBundle.bundlePath stringByAppendingString:@"/"]];
}

static BOOL BearPhotoField(NSString *name) {
    NSString *lower = name.lowercaseString;
    for (NSString *word in @[@"uid", @"user", @"photo", @"album", @"flash", @"image",
                              @"avatar", @"model", @"data", @"list", @"items", @"url",
                              @"name", @"profile", @"person", @"cache"]) {
        if ([lower containsString:word]) return YES;
    }
    return NO;
}

static id BearPhotoModel(id object, NSUInteger depth, NSMutableSet<NSValue *> *seen) {
    if (!object) return NSNull.null;
    if ([object isKindOfClass:NSString.class] || [object isKindOfClass:NSNumber.class] ||
        [object isKindOfClass:NSNull.class]) return object;
    if ([object isKindOfClass:NSURL.class]) return [(NSURL *)object absoluteString];
    if ([object isKindOfClass:NSData.class]) {
        return [NSString stringWithFormat:@"<%@ bytes=%lu>", NSStringFromClass([object class]),
                (unsigned long)[(NSData *)object length]];
    }
    NSString *identity = [NSString stringWithFormat:@"<%@:%p>", NSStringFromClass([object class]), object];
    NSValue *pointer = [NSValue valueWithPointer:(__bridge const void *)object];
    if ([seen containsObject:pointer]) return [identity stringByAppendingString:@" (reference)"];
    if (depth > 5) return [identity stringByAppendingString:@" (nested object, inspect separately)"];
    [seen addObject:pointer];
    @try {
        if ([object isKindOfClass:NSDictionary.class]) {
            NSMutableDictionary *values = [NSMutableDictionary dictionary];
            for (id key in object) values[[key description]] = BearPhotoModel(object[key], depth + 1, seen);
            return values;
        }
        if ([object isKindOfClass:NSArray.class] || [object isKindOfClass:NSSet.class]) {
            NSMutableArray *values = [NSMutableArray array];
            for (id value in object) [values addObject:BearPhotoModel(value, depth + 1, seen)];
            return values;
        }
        if (!BearPhotoAppClass([object class])) return identity;
        BOOL isUI = [object isKindOfClass:UIView.class] || [object isKindOfClass:UIViewController.class];
        NSMutableDictionary *values = [NSMutableDictionary dictionaryWithObject:identity forKey:@"object"];
        for (Class cls = [object class]; BearPhotoAppClass(cls); cls = class_getSuperclass(cls)) {
            unsigned count = 0;
            Ivar *ivars = class_copyIvarList(cls, &count);
            @try {
                for (unsigned i = 0; i < count; ++i) {
                    const char *rawName = ivar_getName(ivars[i]);
                    const char *type = ivar_getTypeEncoding(ivars[i]);
                    if (!rawName || !type) continue;
                    NSString *name = [NSString stringWithUTF8String:rawName];
                    if (isUI && !BearPhotoField(name)) continue;
                    NSString *key = [NSString stringWithFormat:@"%@.%@ (%s)", NSStringFromClass(cls), name, type];
                    @try {
                        id value = nil;
                        if (type[0] == '@' && type[1] != '?') {
                            value = object_getIvar(object, ivars[i]);
                        } else if (type[0] && strchr("BcCsSiIlLqQfd", type[0])) {
                            value = [object valueForKey:name];
                        } else {
                            values[key] = @"<type metadata only>";
                            continue;
                        }
                        values[key] = BearPhotoModel(value, depth + 1, seen);
                    } @catch (NSException *exception) {
                        values[key] = [NSString stringWithFormat:@"read error %@ %@", exception.name, exception.reason];
                    }
                }
            } @finally {
                free(ivars);
            }
        }
        return values;
    } @finally {
        [seen removeObject:pointer];
    }
}

static NSString *BearPhotoJSON(id value) {
    NSError *error = nil;
    NSData *data = [NSJSONSerialization dataWithJSONObject:value options:NSJSONWritingPrettyPrinted error:&error];
    return data ? [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] :
        [NSString stringWithFormat:@"%@\nserialization error=%@", value, error];
}

static id BearPhotoReadField(id object, NSString *key) {
    @try {
        return [object valueForKey:key];
    } @catch (__unused NSException *exception) {
        return nil;
    }
}

static BOOL BearPhotoPageCandidate(UIViewController *controller) {
    return [@[@"PrivateChatViewController", @"BDHomeViewController", @"BDHomePhotoWallViewController",
              @"BDPhotoBrowserController", @"Blued.BDSCallPhotoBrowserController",
              @"SetNoteViewController", @"PersonSetingNoteVController"]
            containsObject:NSStringFromClass(controller.class)];
}

static void BearPhotoPageSnapshot(UIViewController *controller, NSString *phase) {
    @try {
        NSMutableDictionary *fields = [NSMutableDictionary dictionary];
        for (NSString *key in @[@"userId", @"toUId", @"uid", @"userName", @"sessionName",
                                @"dataArr", @"currentImages", @"note", @"noteName"]) {
            id value = BearPhotoReadField(controller, key);
            if (value) fields[key] = BearPhotoModel(value, 0, [NSMutableSet set]);
        }
        id user = BearPhotoReadField(controller, @"userInfo");
        for (NSString *key in @[@"uid", @"name", @"note", @"album", @"photos_count"]) {
            id value = BearPhotoReadField(user, key);
            if (value) fields[[@"userInfo." stringByAppendingString:key]] = BearPhotoModel(value, 0, [NSMutableSet set]);
        }
        BearPhotoLog(@"PageData", [NSString stringWithFormat:@"phase=%@ controller=<%@:%p> fields=%@",
                     phase, NSStringFromClass(controller.class), controller, BearPhotoJSON(fields)]);
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"page=%@ %@ %@",
                     NSStringFromClass(controller.class), exception.name, exception.reason]);
    }
}

static void BearPhotoPageAppeared(UIViewController *controller) {
    BearPhotoLog(@"Page", [NSString stringWithFormat:@"appeared=<%@:%p> title=%@ parent=%@ navigation=%@",
                 NSStringFromClass(controller.class), controller, controller.title,
                 NSStringFromClass(controller.parentViewController.class),
                 NSStringFromClass(controller.navigationController.class)]);
    if (!BearPhotoPageCandidate(controller)) return;
    BearPhotoPageSnapshot(controller, @"appeared");
    __weak UIViewController *weakController = controller;
    for (NSNumber *delay in @[@1, @3]) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay.doubleValue * NSEC_PER_SEC)),
                       dispatch_get_main_queue(), ^{
            UIViewController *page = weakController;
            if (page.isViewLoaded && page.view.window) {
                BearPhotoPageSnapshot(page, [NSString stringWithFormat:@"after %@s", delay]);
            }
        });
    }
}

static BOOL BearRemarkRequest(NSURLRequest *request) {
    NSArray<NSString *> *parts=request.URL.path.lowercaseString.pathComponents;
    // The application's own endpoint string is users/%@/notes.
    // Match the path even when the host has been rewritten to a CDN IP.
    for (NSUInteger i=0;i+2<parts.count;i++) {
        if ([parts[i] isEqualToString:@"users"] && [parts[i+1] longLongValue]>0 &&
            [@[@"notes",@"note",@"remark",@"remarks"] containsObject:parts[i+2]]) return YES;
    }
    return NO;
}

static BOOL BearPhotoRequest(NSURLRequest *request) {
    if (BearRemarkRequest(request)) return YES;
    NSString *path = request.URL.path.lowercaseString;
    if (!path.length) return NO;
    for (NSString *word in @[@"album", @"photowall", @"chatfiles", @"profile"]) {
        if ([path containsString:word]) return YES;
    }
    NSArray<NSString *> *parts = request.URL.pathComponents;
    if (parts.count >= 3 && [parts[1] isEqualToString:@"users"] && [parts[2] longLongValue] > 0 &&
        (parts.count == 3 || (parts.count == 4 && [parts[3] isEqualToString:@"basic"]))) return YES;
    return [@[@"jpg", @"jpeg", @"png", @"webp", @"heic"] containsObject:path.pathExtension];
}

static NSString *BearPhotoBody(NSData *data) {
    if (!data.length) return @"<empty>";
    NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    return text ?: [NSString stringWithFormat:@"<binary body bytes=%lu>", (unsigned long)data.length];
}

static void BearRemarkRequestStarted(NSString *source, NSURLRequest *request, NSData *body) {
    if (!BearRemarkRequest(request)) return;
    // Do not read HTTPBodyStream: consuming it would alter the actual request.
    BearPhotoLog(@"RemarkRequest", [NSString stringWithFormat:
        @"source=%@\nmethod=%@\nurl=%@\nrequestHeaders=%@\nrequestBody=%@\nbodyStream=%d",
        source,request.HTTPMethod,request.URL.absoluteString,request.allHTTPHeaderFields,
        BearPhotoBody(body ?: request.HTTPBody),request.HTTPBodyStream!=nil]);
}

static char kBearRemarkOriginalRequest;
static void BearRemarkRememberRequest(NSURLSessionTask *task, NSURLRequest *request) {
    if (task && BearRemarkRequest(request))
        objc_setAssociatedObject(task,&kBearRemarkOriginalRequest,[request copy],OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}

static void BearPhotoNetwork(NSString *source, NSURLRequest *request, NSURLResponse *response,
                             NSData *data, NSError *error) {
    @try {
        NSHTTPURLResponse *http = [response isKindOfClass:NSHTTPURLResponse.class] ? (id)response : nil;
        BOOL image = [response.MIMEType.lowercaseString hasPrefix:@"image/"];
        NSString *body = BearPhotoBody(data);
        if (image) {
            body = data ? [NSString stringWithFormat:@"<image bytes=%lu>", (unsigned long)data.length] :
                @"<image metadata; received byte count is in the Task record>";
        }
        BearPhotoLog(BearRemarkRequest(request)?@"RemarkResponse":@"Network", [NSString stringWithFormat:
            @"source=%@\nmethod=%@\nurl=%@\nrequestHeaders=%@\nrequestBody=%@\nbodyStream=%d\nresponseURL=%@\nstatus=%ld\nresponseHeaders=%@\nMIME=%@\nerror=%@\nresponseBody=%@",
            source, request.HTTPMethod, request.URL.absoluteString, request.allHTTPHeaderFields,
            BearPhotoBody(request.HTTPBody), request.HTTPBodyStream != nil, response.URL.absoluteString,
            (long)http.statusCode, http.allHeaderFields, response.MIMEType, error, body]);
        if (BearRemarkRequest(request) && [request.HTTPMethod.uppercaseString isEqualToString:@"POST"]) {
            // Notify with immutable snapshots; the transfer screen matches both target UID and note.
            NSDictionary *parameters=request.HTTPBody ? [NSJSONSerialization JSONObjectWithData:request.HTTPBody options:0 error:nil] : nil;
            if ([parameters isKindOfClass:NSDictionary.class]) {
                NSDictionary *event=@{@"parameters":parameters,@"status":@(http.statusCode),
                                      @"body":body ?: @"",@"url":request.URL.absoluteString ?: @"",
                                      @"error":error ?: NSNull.null};
                dispatch_async(dispatch_get_main_queue(), ^{
                    [NSNotificationCenter.defaultCenter postNotificationName:@"BearRemarkNetworkResult" object:nil userInfo:event];
                });
            }
        }
    } @catch (NSException *exception) {
        BearPhotoLog(@"DiagnosticError", [NSString stringWithFormat:@"network %@ %@", exception.name, exception.reason]);
    }
}

static char kBearPhotoResponseData;

static void BearPhotoReceiveData(NSURLSessionDataTask *task, NSData *data) {
    if (!data.length) return;
    if (!BearPhotoRequest(task.currentRequest) && !BearPhotoRequest(task.originalRequest)) return;
    // Binary images only need URL/status/size. Their bytes remain in the app's loader.
    if ([task.response.MIMEType.lowercaseString hasPrefix:@"image/"]) return;
    @synchronized (task) {
        NSMutableData *buffer = objc_getAssociatedObject(task, &kBearPhotoResponseData);
        if (!buffer) {
            buffer = [NSMutableData data];
            objc_setAssociatedObject(task, &kBearPhotoResponseData, buffer, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        }
        [buffer appendData:data];
    }
}

static void BearPhotoTaskCompleted(NSURLSessionTask *task, NSError *error) {
    if (!BearPhotoRequest(task.currentRequest) && !BearPhotoRequest(task.originalRequest) &&
        ![task.response.MIMEType.lowercaseString hasPrefix:@"image/"]) return;
    NSData *body;
    @synchronized (task) {
        body = [objc_getAssociatedObject(task, &kBearPhotoResponseData) copy];
        objc_setAssociatedObject(task, &kBearPhotoResponseData, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    NSURLRequest *remarkRequest=objc_getAssociatedObject(task,&kBearRemarkOriginalRequest);
    BearPhotoNetwork(@"AFURLSessionManager", remarkRequest ?: task.currentRequest ?: task.originalRequest, task.response, body, error);
    BearPhotoLog(@"Task", [NSString stringWithFormat:@"url=%@ receivedBytes=%lld expectedBytes=%lld",
                 task.currentRequest.URL.absoluteString, task.countOfBytesReceived, task.countOfBytesExpectedToReceive]);
}
