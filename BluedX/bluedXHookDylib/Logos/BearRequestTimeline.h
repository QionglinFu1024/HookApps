#pragma once
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#import "../Diagnostics/BXDiagnostics.h"
#include <atomic>

static std::atomic<double> BearRequestWindowEnd{0};
static char BearRequestStateContext;

static void BearRequestPageWillAppear(UIViewController *page) {
    NSString *name = NSStringFromClass(page.class);
    if (![@[@"PrivateChatViewController", @"BDHomeViewController", @"BDSessionViewController"]
          containsObject:name]) return;
    BearRequestWindowEnd.store(BXClock() + 30);
    NSLog(@"[RequestTimeline] page=%@ phase=willAppear time=%.3f windowSeconds=30",
          name, NSDate.date.timeIntervalSince1970);
}

@interface BXRequestStateObserver : NSObject
@property(nonatomic, copy) NSString *identifier;
@property(nonatomic) BOOL started;
@end

@implementation BXRequestStateObserver
- (void)observeValueForKeyPath:(NSString *)keyPath ofObject:(id)object
                        change:(NSDictionary *)change context:(void *)context {
    if (context != &BearRequestStateContext) {
        [super observeValueForKeyPath:keyPath ofObject:object change:change context:context];
        return;
    }
    NSURLSessionTask *task = object;
    NSURLSessionTaskState state = (NSURLSessionTaskState)[change[NSKeyValueChangeNewKey] integerValue];
    @synchronized (self) {
        if (state == NSURLSessionTaskStateRunning && !self.started && BXClock() <= BearRequestWindowEnd.load()) {
            self.started = YES;
            NSURLRequest *request = task.originalRequest ?: task.currentRequest;
            NSLog(@"[RequestTimeline] start id=%@ time=%.3f method=%@ host=%@ path=%@",
                  self.identifier, NSDate.date.timeIntervalSince1970, request.HTTPMethod,
                  request.URL.host, request.URL.path);
        } else if (state == NSURLSessionTaskStateCompleted && self.started) {
            self.started = NO;
            NSHTTPURLResponse *http = [task.response isKindOfClass:NSHTTPURLResponse.class]
                ? (NSHTTPURLResponse *)task.response : nil;
            NSLog(@"[RequestTimeline] finish id=%@ time=%.3f status=%@ errorDomain=%@ errorCode=%ld",
                  self.identifier, NSDate.date.timeIntervalSince1970, http ? @(http.statusCode) : nil,
                  task.error.domain, (long)task.error.code);
        }
    }
}
@end

// Factory overloads can return the same task. Attach once, before the caller resumes it.
template <typename Task>
static Task *BearTraceCreatedTask(Task *task) {
    if (!task || BXClock() > BearRequestWindowEnd.load()) return task;
    @synchronized (task) {
        if (!objc_getAssociatedObject(task, &BearRequestStateContext)) {
            BXRequestStateObserver *observer = [BXRequestStateObserver new];
            observer.identifier = NSUUID.UUID.UUIDString;
            objc_setAssociatedObject(task, &BearRequestStateContext, observer, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            // iOS 15+ removes the KVO registration when the observed task is deallocated.
            [task addObserver:observer forKeyPath:@"state"
                      options:NSKeyValueObservingOptionInitial | NSKeyValueObservingOptionNew
                      context:&BearRequestStateContext];
        }
    }
    return task;
}
