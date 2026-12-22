// macOS harness: runs the project's host-signer bridge section VERBATIM
// (section.inc is extracted from qingXHookDylib/Logos/QingFlashPhotoCapture.h
// by extract.py) against the stand-in QNetwork.framework built from
// FakeClient.swift.
//
//   ./harness new [iterations]   current bridge: expect PASS lines and
//                                liveRequests after pools drained=0
//   ./harness old                the 2026-12-22 crash recipe (raw
//                                NSMutableURLRequest in the URLRequest slot):
//                                expected to trap with the same message the
//                                device printed
#import <Foundation/Foundation.h>
#import <dlfcn.h>
#import <mach/mach.h>
#import <mach-o/dyld.h>
#include <stdio.h>
// ARC runtime entry points, matching the runtime's own prototypes.
extern "C" {
extern id objc_retain(id obj);
extern void objc_release(id obj);
}
#include <stdlib.h>
#include <string.h>

#define QING_HOST_SIGNATURE_ENABLED 1
#define QingFlashPhotoLog(fmt, ...) printf("%s\n", [[NSString stringWithFormat:(fmt), ##__VA_ARGS__] UTF8String])

// The project declares these runtime entry points itself because its vendor
// headers shadow the SDK's; the harness has the real ARC declarations, so the
// extraction script rewrites calls to these two thin wrappers.
static void *harness_retain(void *object) { return (__bridge void *)objc_retain((__bridge id)object); }
static void harness_release(void *object) { objc_release((__bridge id)object); }

#include "section.inc"

// Request subclass that counts live instances: 0 after the pools drain means
// neither a leak nor an over-release of the caller's request.
@interface ProbeRequest : NSMutableURLRequest
@property (class, nonatomic, readonly) NSInteger liveCount;
@end
static NSInteger gLiveRequests = 0;
@implementation ProbeRequest
- (instancetype)initWithURL:(NSURL *)URL cachePolicy:(NSURLRequestCachePolicy)policy timeoutInterval:(NSTimeInterval)timeout {
    if ((self = [super initWithURL:URL cachePolicy:policy timeoutInterval:timeout])) gLiveRequests++;
    return self;
}
- (void)dealloc { gLiveRequests--; }
+ (NSInteger)liveCount { return gLiveRequests; }
@end

// The crash recipe: the slot held the NSMutableURLRequest itself.
static void RunOldFlow(NSMutableURLRequest *request) {
    QingHostResolveSigner();
    void *slot = harness_retain((__bridge void *)request);
    QingHostApplySignatureFn(&slot, QingHostNetworkClientShared);
    harness_release(slot);
    printf("old flow returned (unexpected)\n");
}

static ProbeRequest *MakeRequest(void) {
    NSURL *url = [NSURL URLWithString:@"https://api.qing2000.com/v2/api/chat/msg/flash-photo?media_id=01a29b51-f63a-7069-a17e-795c8dde4f9c&msg_id=01a29b51-fb5d-7a1f-b8fb-e247b6657c51"];
    ProbeRequest *request = [[ProbeRequest alloc] initWithURL:url cachePolicy:NSURLRequestReloadIgnoringLocalCacheData timeoutInterval:15.0];
    request.HTTPMethod = @"GET";
    [request setValue:@"bearer-token" forHTTPHeaderField:@"Authorization"];
    [request setValue:@"25595A28-FB1A-4885-B82F-BBEAD327A5C3" forHTTPHeaderField:@"X-Device-Id"];
    [request setValue:@"1.7.4" forHTTPHeaderField:@"version_name"];
    return request;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        BOOL old = argc > 1 && strcmp(argv[1], "old") == 0;
        int iterations = (argc > 2) ? atoi(argv[2]) : 1;
        NSString *executable = [NSString stringWithUTF8String:argv[0]];
        NSString *frameworkPath = [[executable stringByDeletingLastPathComponent] stringByAppendingPathComponent:@"QNetwork.framework/QNetwork"];
        if (!dlopen(frameworkPath.fileSystemRepresentation, RTLD_NOW | RTLD_LOCAL)) {
            printf("dlopen failed: %s\n", dlerror());
            return 2;
        }
        int failures = 0;
        for (int iteration = 0; iteration < iterations; iteration++) {
            @autoreleasepool {
                ProbeRequest *request = MakeRequest();
                if (old) {
                    RunOldFlow(request);
                    continue;
                }
                @try {
                    BOOL signedOK = QingHostApplySignature(request);
                    NSString *date = [request valueForHTTPHeaderField:@"X-Date"];
                    NSString *nonce = [request valueForHTTPHeaderField:@"X-Nonce"];
                    NSString *signature = [request valueForHTTPHeaderField:@"X-Signature"];
                    BOOL pass = signedOK && [date isEqualToString:@"date|25595A28-FB1A-4885-B82F-BBEAD327A5C3"] &&
                                nonce.length > 0 && [signature isEqualToString:@"hmac(secret)"] &&
                                [[request valueForHTTPHeaderField:@"Authorization"] isEqualToString:@"bearer-token"];
                    printf("%s iteration=%d signed=%d X-Date=%s X-Nonce.length=%lu X-Signature=%s Authorization=%s liveRequests=%ld\n",
                           pass ? "PASS" : "FAIL", iteration, signedOK,
                           date.UTF8String ?: "(nil)", (unsigned long)nonce.length,
                           signature.UTF8String ?: "(nil)",
                           [request valueForHTTPHeaderField:@"Authorization"].UTF8String ?: "(nil)",
                           (long)ProbeRequest.liveCount);
                    if (!pass) failures++;
                }
                @catch (NSException *exception) {
                    printf("FAIL iteration=%d exception=%s\n", iteration, exception.description.UTF8String);
                    failures++;
                }
            }
        }
        printf("liveRequests after pools drained=%ld\n", (long)ProbeRequest.liveCount);
        return failures ? 1 : 0;
    }
}
