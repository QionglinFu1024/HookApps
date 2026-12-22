#import "BXLogUpload.h"
#import "BXDiagnostics.h"
#import <Security/Security.h>
#import "BXUploadSecret.h"

NSUInteger const BXUploadLimit = 2 * 1024 * 1024;
static NSString *const Endpoint = @"https://app-log-upload.bearone179.workers.dev/upload";

// Credential access and the single in-flight state share one serial queue.
static dispatch_queue_t UploadQueue(void) {
    static dispatch_queue_t queue;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ queue = dispatch_queue_create("com.bear.bx.diagnostics.upload", DISPATCH_QUEUE_SERIAL); });
    return queue;
}
static BOOL sending;

static NSURL *ConfirmedFile(void) {
    return [NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:@"BluedHookX-confirmed-report.txt"]];
}

static NSDictionary *Credential(void) {
    return @{(__bridge id)kSecClass:(__bridge id)kSecClassGenericPassword,
             (__bridge id)kSecAttrService:@"com.bear.bluedhookx.diagnostic-upload.v1",
             (__bridge id)kSecAttrAccount:@"dev-worker"};
}

static BOOL BuiltInAvailable(void) { return BX_BUILTIN_UPLOAD_SECRET.length > 0; }

static NSString *ResponseError(NSURLResponse *response, NSError *error) {
    if (error) {
        if (error.code == NSURLErrorTimedOut) { BXRecord(BXUploadTimeout, 0); return @"上传超时。可稍后手动重试。"; }
        if (error.code == NSURLErrorNotConnectedToInternet) { BXRecord(BXUploadOffline, 0); return @"设备离线。请联网后重试。"; }
        return @"网络连接失败。请检查网络后重试。";
    }
    NSInteger status = [response isKindOfClass:NSHTTPURLResponse.class] ? ((NSHTTPURLResponse *)response).statusCode : 0;
    switch (status) {
        case 401: BXRecord(BXUploadAuthError, 0); return @"密钥无效（401）。请重新配置上传密钥。";
        case 413: BXRecord(BXUploadSizeError, 0); return @"报告超过服务端大小限制（413）。";
        case 415: BXRecord(BXUploadTypeError, 0); return @"服务端拒绝文本格式（415）。";
        case 429: BXRecord(BXUploadRateError, 0); return @"请求过于频繁（429）。请稍后手动重试。";
    }
    if (status >= 500) { BXRecord(BXUploadServerError, 0); return [NSString stringWithFormat:@"服务端暂时不可用（%ld）。", (long)status]; }
    return status >= 200 && status < 300 ? nil : [NSString stringWithFormat:@"上传未被接受（HTTP %ld）。", (long)status];
}

static BOOL ValidReceipt(NSDictionary *json) {
    if (![json isKindOfClass:NSDictionary.class] || json[@"success"] != (__bridge id)kCFBooleanTrue) return NO;
    NSString *uuid = json[@"logId"], *key = json[@"key"];
    if (![uuid isKindOfClass:NSString.class] || uuid.length != 36 || ![[NSUUID alloc] initWithUUIDString:uuid] ||
        ![key isKindOfClass:NSString.class] || key.length != 51) return NO;
    return [key hasSuffix:[NSString stringWithFormat:@"/%@.log", uuid]] &&
        [key rangeOfString:@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}/" options:NSRegularExpressionSearch].location == 0;
}

@interface BXUploadDelegate : NSObject <NSURLSessionTaskDelegate>
@end
@implementation BXUploadDelegate
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task willPerformHTTPRedirection:(NSHTTPURLResponse *)response
        newRequest:(NSURLRequest *)request completionHandler:(void (^)(NSURLRequest *))completionHandler {
    completionHandler(nil);
}
@end

@implementation BXLogUpload
+ (void)discardIdleReport {
    dispatch_async(UploadQueue(), ^{
        @try {
            if (!sending) [NSFileManager.defaultManager removeItemAtURL:ConfirmedFile() error:nil];
        } @catch (__unused NSException *e) {}
    });
}

+ (BOOL)hasCredential {
    if (BuiltInAvailable()) return YES;
    @try {
        NSMutableDictionary *query = Credential().mutableCopy;
        query[(__bridge id)kSecReturnData] = @YES;
        CFTypeRef value = NULL;
        OSStatus status = SecItemCopyMatching((__bridge CFDictionaryRef)query, &value);
        CFBridgingRelease(value);
        return status == errSecSuccess;
    } @catch (__unused NSException *e) { return NO; }
}

+ (void)saveSecret:(NSString *)secret completion:(void (^)(NSString *))completion {
    dispatch_async(UploadQueue(), ^{
        NSString *error = nil;
        @try {
            NSDictionary *query = Credential();
            OSStatus status;
            if (!secret.length) {
                status = SecItemDelete((__bridge CFDictionaryRef)query);
                if (status == errSecItemNotFound) status = errSecSuccess;
            } else if (secret.length > 1024 || [secret rangeOfString:@"\\A[!-~]+\\z" options:NSRegularExpressionSearch].location == NSNotFound) {
                status = errSecParam;
            } else {
                NSDictionary *value = @{(__bridge id)kSecValueData:[secret dataUsingEncoding:NSUTF8StringEncoding],
                    (__bridge id)kSecAttrAccessible:(__bridge id)kSecAttrAccessibleWhenUnlockedThisDeviceOnly};
                status = SecItemUpdate((__bridge CFDictionaryRef)query, (__bridge CFDictionaryRef)value);
                if (status == errSecItemNotFound) {
                    NSMutableDictionary *item = query.mutableCopy;
                    [item addEntriesFromDictionary:value];
                    status = SecItemAdd((__bridge CFDictionaryRef)item, NULL);
                }
            }
            if (status != errSecSuccess) error = status == errSecParam ? @"密钥格式无效。" : @"Keychain 保存失败，请解锁设备后重试。";
        } @catch (__unused NSException *e) { error = @"无法更改本机密钥。"; }
        dispatch_async(dispatch_get_main_queue(), ^{ completion(error); });
    });
}

+ (void)sendConfirmedBody:(NSData *)body completion:(BXUploadResult)completion {
    NSData *snapshot = [body copy];
    dispatch_async(UploadQueue(), ^{
        void (^fail)(NSString *) = ^(NSString *error) {
            dispatch_async(dispatch_get_main_queue(), ^{ completion(nil, nil, error); });
        };
        if (sending) { fail(@"已有报告正在上传。"); return; }
        if (!snapshot.length || snapshot.length > BXUploadLimit) { fail(@"报告为空或超过 2 MiB。"); return; }
        NSURL *file = nil;
        @try {
            NSMutableDictionary *query = Credential().mutableCopy;
            query[(__bridge id)kSecReturnData] = @YES;
            CFTypeRef value = NULL;
            OSStatus status = SecItemCopyMatching((__bridge CFDictionaryRef)query, &value);
            NSData *data = CFBridgingRelease(value);
            NSString *secret = status == errSecSuccess ? [[NSString alloc] initWithData:data ?: NSData.data encoding:NSUTF8StringEncoding] : nil;
            if (!secret.length && BuiltInAvailable()) secret = BX_BUILTIN_UPLOAD_SECRET;
            if (!secret.length) { fail(@"请先解锁设备并配置本机上传密钥。"); return; }

            // A fixed private temporary file is replaced on each attempt. Removing its
            // directory entry after completion also covers errors without touching the log store.
            file = ConfirmedFile();
            NSError *writeError = nil;
            if (![snapshot writeToURL:file options:NSDataWritingAtomic | NSDataWritingFileProtectionComplete error:&writeError]) {
                fail(@"无法创建待上传的文本文件。"); return;
            }
            NSMutableURLRequest *req = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:Endpoint]];
            req.HTTPMethod = @"POST";
            [req setValue:@"text/plain" forHTTPHeaderField:@"Content-Type"];
            [req setValue:[@"Bearer " stringByAppendingString:secret] forHTTPHeaderField:@"Authorization"];
            NSURLSessionConfiguration *cfg = NSURLSessionConfiguration.ephemeralSessionConfiguration;
            cfg.HTTPShouldSetCookies = NO;
            cfg.HTTPCookieStorage = nil;
            cfg.URLCredentialStorage = nil;
            cfg.URLCache = nil;
            cfg.timeoutIntervalForRequest = 20;
            cfg.timeoutIntervalForResource = 45;
            NSURLSession *session = [NSURLSession sessionWithConfiguration:cfg delegate:[BXUploadDelegate new] delegateQueue:nil];
            NSURLSessionUploadTask *task = [session uploadTaskWithRequest:req fromFile:file completionHandler:^(NSData *reply, NSURLResponse *response, NSError *network) {
                dispatch_async(UploadQueue(), ^{
                    NSString *error = ResponseError(response, network);
                    NSDictionary *receipt = nil;
                    @try {
                        if (!error) {
                            if (reply.length && reply.length <= 4096) receipt = [NSJSONSerialization JSONObjectWithData:reply options:0 error:nil];
                            if (!ValidReceipt(receipt)) { BXRecord(BXUploadInvalidReceipt, 0); receipt = nil; error = @"服务端回执无效，无法确认报告编号。"; }
                        }
                    } @catch (__unused NSException *e) { receipt = nil; error = @"无法读取上传回执。"; }
                    [NSFileManager.defaultManager removeItemAtURL:file error:nil];
                    [session finishTasksAndInvalidate];
                    sending = NO;
                    dispatch_async(dispatch_get_main_queue(), ^{ completion(receipt[@"logId"], receipt[@"key"], error); });
                });
            }];
            sending = YES;
            [task resume];
        } @catch (__unused NSException *e) {
            if (file) [NSFileManager.defaultManager removeItemAtURL:file error:nil];
            sending = NO;
            fail(@"创建上传任务失败。");
        }
    });
}
@end
