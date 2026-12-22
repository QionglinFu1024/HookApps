#import "BXDiagnostics.h"
#import "BXLogUpload.h"
#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>
#import <stdatomic.h>
#import <math.h>

typedef struct { __unsafe_unretained NSString *level, *name; } BXEventInfo;
static const BXEventInfo Events[BXEventCount] = {
    {@"INFO", @"startup.begin"}, {@"PERFORMANCE", @"startup.end"},
    {@"PERFORMANCE", @"settings.read_preferences"}, {@"PERFORMANCE", @"startup.defaults_setup"},
    {@"PERFORMANCE", @"startup.notice_setup"}, {@"PERFORMANCE", @"settings.initialize_preferences"},
    {@"PERFORMANCE", @"startup.logos_init_returned"},
    {@"INFO", @"settings.cell_hook_installed"}, {@"WARN", @"settings.cell_method_missing"},
    {@"WARN", @"notice.method_missing"}, {@"WARN", @"settings.entry_unavailable"},
    {@"WARN", @"splash.method_missing"}, {@"PERFORMANCE", @"resources.load_entry_icon"},
    {@"WARN", @"resources.entry_icon_missing"}, {@"PERFORMANCE", @"resources.render_navigation_palette"},
    {@"PERFORMANCE", @"settings.apply_style"}, {@"ERROR", @"settings.internal_exception"},
    {@"PERFORMANCE", @"main.stall_unknown_stack"}, {@"PERFORMANCE", @"settings.stall_unknown_stack"},
    {@"WARN", @"system.memory_warning"}, {@"ERROR", @"diagnostics.test_exception"},
    {@"DEBUG", @"diagnostics.events_suppressed"},
    {@"PERFORMANCE", @"launch.hook_init_returned"}, {@"PERFORMANCE", @"settings.hook_init_returned"},
    {@"PERFORMANCE", @"presentation.hook_init_returned"}, {@"WARN", @"upload.http_401"},
    {@"WARN", @"upload.http_413"}, {@"ERROR", @"upload.http_415"}, {@"WARN", @"upload.http_429"},
    {@"ERROR", @"upload.http_5xx"}, {@"WARN", @"upload.timeout"}, {@"WARN", @"upload.offline"},
    {@"ERROR", @"upload.invalid_receipt"}
};
static const NSUInteger FileLimit = 128 * 1024, FileCount = 8;
static const NSTimeInterval Retention = 7 * 86400;
static atomic_bool Enabled = true;
static atomic_uint Overflow;
static NSString *const DisabledKey = @"BXDiagnosticsRecordingDisabled";

BOOL BXRecording(void) { return atomic_load(&Enabled); }
double BXClock(void) { return CACurrentMediaTime(); }
double BXElapsed(double start) { return (BXClock() - start) * 1000; }

static dispatch_queue_t Worker(void) {
    static dispatch_queue_t q;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        q = dispatch_queue_create("com.bear.bx.diagnostics.store",
            dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL, QOS_CLASS_UTILITY, 0));
    });
    return q;
}

// The following state belongs exclusively to Worker().
static NSMutableData *pending;
static double lastEvent[BXEventCount];
static unsigned suppressed;
static BOOL scheduled;
static NSURL *folder;
static NSString *session;
static NSISO8601DateFormatter *formatter;

static NSString *Stamp(NSDate *date) {
    if (!formatter) {
        formatter = [NSISO8601DateFormatter new];
        formatter.formatOptions = NSISO8601DateFormatWithInternetDateTime | NSISO8601DateFormatWithFractionalSeconds;
    }
    return [formatter stringFromDate:date];
}

static NSURL *Directory(void) {
    if (folder) return folder;
    NSFileManager *fm = NSFileManager.defaultManager;
    NSURL *base = [fm URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *dir = [base URLByAppendingPathComponent:@"BluedHookX/Diagnostics-v1" isDirectory:YES];
    if (![fm createDirectoryAtURL:dir withIntermediateDirectories:YES attributes:@{
        NSFileProtectionKey:NSFileProtectionCompleteUntilFirstUserAuthentication, NSFilePosixPermissions:@0700
    } error:nil] || ![dir setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil]) return nil;
    folder = dir;
    return dir;
}

// Names are private to this store. No Console, host log or arbitrary filename is read.
static NSArray<NSURL *> *Segments(void) {
    NSURL *dir = Directory();
    if (!dir) return nil;
    NSFileManager *fm = NSFileManager.defaultManager;
    NSArray *urls = [fm contentsOfDirectoryAtURL:dir includingPropertiesForKeys:@[NSURLFileSizeKey, NSURLIsRegularFileKey, NSURLIsSymbolicLinkKey]
                                         options:0 error:nil];
    if (!urls) return nil;
    NSMutableArray<NSURL *> *result = [NSMutableArray array];
    NSTimeInterval cutoff = NSDate.date.timeIntervalSince1970 - Retention;
    for (NSURL *url in urls) {
        NSString *name = url.lastPathComponent;
        if (![name hasSuffix:@".log"] || name.length != 54) continue;
        NSNumber *regular, *link, *size;
        if (![url getResourceValue:&regular forKey:NSURLIsRegularFileKey error:nil] || !regular.boolValue ||
            ![url getResourceValue:&link forKey:NSURLIsSymbolicLinkKey error:nil] || link.boolValue ||
            ![url getResourceValue:&size forKey:NSURLFileSizeKey error:nil]) continue;
        if (![[NSUUID alloc] initWithUUIDString:[name substringWithRange:NSMakeRange(14,36)]]) continue;
        if (name.longLongValue / 1000.0 < cutoff || size.unsignedLongLongValue > FileLimit) {
            if (![fm removeItemAtURL:url error:nil]) return nil;
        } else [result addObject:url];
    }
    [result sortUsingComparator:^NSComparisonResult(NSURL *a, NSURL *b) {
        return [a.lastPathComponent compare:b.lastPathComponent];
    }];
    while (result.count > FileCount) {
        if (![fm removeItemAtURL:result.firstObject error:nil]) return nil;
        [result removeObjectAtIndex:0];
    }
    return result;
}

static void Append(BXEvent event, NSDate *date, double duration, unsigned count) {
    if (!session) session = NSUUID.UUID.UUIDString;
    if (!pending) pending = [NSMutableData data];
    NSString *line = [NSString stringWithFormat:@"%@ [%@] %@ duration_ms=%.3f count=%u session=%@ plugin=%@\n",
        Stamp(date), Events[event].level, Events[event].name, duration, count, session, BX_PLUGIN_VERSION];
    [pending appendData:[line dataUsingEncoding:NSUTF8StringEncoding]];
}

static BOOL FlushStore(void) {
    suppressed += atomic_exchange(&Overflow, 0);
    if (suppressed && pending.length < 16 * 1024) {
        Append(BXRateLimited, NSDate.date, 0, suppressed);
        suppressed = 0;
    }
    if (!pending.length) return YES;
    NSArray<NSURL *> *files = Segments();
    if (!files) return NO;
    NSURL *active = files.lastObject;
    NSNumber *size = nil;
    [active getResourceValue:&size forKey:NSURLFileSizeKey error:nil];
    NSFileManager *fm = NSFileManager.defaultManager;
    BOOL newDay = active && (active.lastPathComponent.longLongValue / 86400000 != (long long)(NSDate.date.timeIntervalSince1970 / 86400));
    if (!active || newDay || !size || size.unsignedLongLongValue + pending.length > FileLimit) {
        NSUInteger remaining = files.count;
        for (NSURL *old in files) {
            if (remaining < FileCount) break;
            if (![fm removeItemAtURL:old error:nil]) return NO;
            remaining--;
        }
        NSString *name = [NSString stringWithFormat:@"%013lld-%@.log",
            (long long)(NSDate.date.timeIntervalSince1970 * 1000), NSUUID.UUID.UUIDString];
        active = [folder URLByAppendingPathComponent:name];
        if (![fm createFileAtPath:active.path contents:nil attributes:@{
            NSFileProtectionKey:NSFileProtectionCompleteUntilFirstUserAuthentication, NSFilePosixPermissions:@0600
        }]) return NO;
    }
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingToURL:active error:nil];
    if (!handle) return NO;
    @try {
        if (![handle seekToEndReturningOffset:NULL error:nil] || ![handle writeData:pending error:nil]) return NO;
        [pending setLength:0];
        return YES;
    } @finally { [handle closeAndReturnError:nil]; }
}

static void ScheduleFlush(void) {
    if (scheduled) return;
    scheduled = YES;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC), Worker(), ^{
        scheduled = NO;
        @try { FlushStore(); } @catch (__unused NSException *e) {}
    });
}

void BXFlush(void) {
    dispatch_async(Worker(), ^{ @try { FlushStore(); } @catch (__unused NSException *e) {} });
}

static void RecordAt(BXEvent event, double duration, NSDate *stamp) {
    if (!BXRecording() || event >= BXEventCount || !isfinite(duration)) return;
    static dispatch_semaphore_t slots;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ slots = dispatch_semaphore_create(128); });
    if (dispatch_semaphore_wait(slots, DISPATCH_TIME_NOW)) { atomic_fetch_add(&Overflow, 1); return; }
    NSDate *date = stamp ?: NSDate.date;
    double tick = BXClock();
    dispatch_async(Worker(), ^{
        @try {
            if (!BXRecording()) return;
            if ((lastEvent[event] && tick - lastEvent[event] < 5) || pending.length >= 16 * 1024) {
                suppressed++;
            } else {
                lastEvent[event] = tick;
                Append(event, date, fmin(86400000, fmax(0, duration)), 1);
            }
            ScheduleFlush();
        } @catch (__unused NSException *e) {}
        @finally { dispatch_semaphore_signal(slots); }
    });
}

void BXRecord(BXEvent event, double duration) { RecordAt(event, duration, nil); }

// The issue description goes into the report as typed by the user: one line, leading and
// trailing whitespace removed, at most 256 characters. It is shown on the confirmation
// page before anything is uploaded.
static NSString *IssueText(NSString *input) {
    NSMutableArray *parts = [NSMutableArray array];
    for (NSString *part in [input componentsSeparatedByCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]])
        if (part.length) [parts addObject:part];
    NSMutableString *text = [[parts componentsJoinedByString:@" "] mutableCopy];
    if (!text.length) return @"未指定";
    if (text.length > 256) {
        unichar edge = [text characterAtIndex:255];
        NSUInteger cut = (edge >= 0xD800 && edge <= 0xDBFF) ? 255 : 256;
        [text deleteCharactersInRange:NSMakeRange(cut, text.length - cut)];
    }
    return text;
}

// Revalidate each complete on-disk line, including the exact level/event pair, before export.
static NSRegularExpression *LineSchema(void) {
    static NSRegularExpression *schema;
    if (!schema) {
        NSMutableArray *pairs = [NSMutableArray array];
        for (NSUInteger i = 0; i < BXEventCount; i++) {
            NSString *pair = [NSString stringWithFormat:@"[%@] %@", Events[i].level, Events[i].name];
            [pairs addObject:[NSRegularExpression escapedPatternForString:pair]];
        }
        NSString *pattern = [NSString stringWithFormat:
            @"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\\.[0-9]{3}Z (?:%@) duration_ms=[0-9]{1,8}(?:\\.[0-9]{3})? count=[0-9]{1,10} session=[A-F0-9]{8}(?:-[A-F0-9]{4}){3}-[A-F0-9]{12} plugin=[0-9]{1,3}(?:\\.[0-9]{1,3}){1,3}\\z",
            [pairs componentsJoinedByString:@"|"]];
        schema = [NSRegularExpression regularExpressionWithPattern:pattern options:0 error:nil];
    }
    return schema;
}

@interface BXReport ()
@property (nonatomic, readwrite, copy) NSData *body;
@property (nonatomic, readwrite, copy) NSString *summary;
@property (nonatomic, readwrite, copy) NSString *text;
@end
@implementation BXReport
@end

@implementation BXDiagnostics
+ (void)reportForIssue:(NSString *)issue completion:(void (^)(BXReport *, NSString *))completion {
    NSString *input = issue ?: @"";
    dispatch_async(Worker(), ^{
        BXReport *report = nil;
        @try {
            NSArray *files = FlushStore() ? Segments() : nil;
            if (files) {
                NSOperatingSystemVersion os = NSProcessInfo.processInfo.operatingSystemVersion;
                NSString *host = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"];
                if (![host isKindOfClass:NSString.class] || host.length > 24 ||
                    ![host length] || [host rangeOfString:@"\\A[0-9]+(?:\\.[0-9]+){0,3}\\z" options:NSRegularExpressionSearch].location == NSNotFound) host = @"unknown";
                NSMutableString *text = [NSMutableString stringWithFormat:
                    @"BluedHookX %@ | host %@ | iOS %ld.%ld.%ld\n报告时间 UTC %@\n问题描述 %@\n\n",
                    BX_PLUGIN_VERSION, host, (long)os.majorVersion, (long)os.minorVersion, (long)os.patchVersion,
                    Stamp(NSDate.date), IssueText(input)];
                __block NSString *first = nil, *last = nil;
                NSUInteger bytes = 0;
                BOOL readable = YES;
                for (NSURL *url in files) {
                    NSData *data = [NSData dataWithContentsOfURL:url options:0 error:nil];
                    if (!data) { readable = NO; break; }
                    bytes += data.length;
                    NSString *segment = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
                    [segment enumerateLinesUsingBlock:^(NSString *line, BOOL *stop) {
                        if (line.length > 240 || ![LineSchema() firstMatchInString:line options:0 range:NSMakeRange(0,line.length)]) return;
                        NSString *stamp = [line substringToIndex:24];
                        if (!first || [stamp compare:first] == NSOrderedAscending) first = stamp;
                        if (!last || [stamp compare:last] == NSOrderedDescending) last = stamp;
                        [text appendFormat:@"%@\n", line];
                    }];
                }
                if (readable) {
                    report = [BXReport new];
                    report.text = first ? text : @"";
                    report.body = first ? [text dataUsingEncoding:NSUTF8StringEncoding] : NSData.data;
                    report.summary = [NSString stringWithFormat:@"%lu 字节 · %@",
                        (unsigned long)bytes, first ? [NSString stringWithFormat:@"%@ 至 %@（UTC）", first, last] : @"无可上传事件"];
                }
            }
        } @catch (__unused NSException *e) { report = nil; }
        dispatch_async(dispatch_get_main_queue(), ^{ completion(report, report ? nil : @"本地日志暂不可读写，请解锁设备并检查可用空间。"); });
    });
}
+ (void)clear:(void (^)(BOOL))completion {
    [BXLogUpload discardIdleReport];
    dispatch_async(Worker(), ^{
        BOOL ok = NO;
        @try {
            [pending setLength:0];
            suppressed = 0;
            atomic_store(&Overflow, 0);
            memset(lastEvent, 0, sizeof(lastEvent));
            NSURL *dir = Directory();
            ok = dir && [NSFileManager.defaultManager removeItemAtURL:dir error:nil];
            folder = nil;
        } @catch (__unused NSException *e) {}
        dispatch_async(dispatch_get_main_queue(), ^{ completion(ok); });
    });
}
+ (void)recordTestException {
    @try { [NSException raise:@"BXDiagnosticSelfTest" format:@"self-test"]; }
    @catch (__unused NSException *e) { BXRecord(BXTestException, 0); }
}
@end

// Main-run-loop state is touched only on the main thread. Waiting for input,
// time spent suspended, and the time after a nested run loop exits are excluded.
static CFRunLoopObserverRef observer;
static BOOL foreground, settingsVisible, startedInSettings;
static double busyStart;
void BXSetSettingsVisible(BOOL visible) { settingsVisible = visible; }

static void UpdateObserver(void) {
    busyStart = 0;
    if (!foreground || !BXRecording()) {
        if (observer) {
            CFRunLoopRemoveObserver(CFRunLoopGetMain(), observer, kCFRunLoopCommonModes);
            CFRelease(observer);
            observer = NULL;
        }
        return;
    }
    if (observer) return;
    CFOptionFlags phases = kCFRunLoopEntry | kCFRunLoopAfterWaiting | kCFRunLoopBeforeSources |
        kCFRunLoopBeforeWaiting | kCFRunLoopExit;
    observer = CFRunLoopObserverCreateWithHandler(NULL, phases, true, 0, ^(CFRunLoopObserverRef o, CFRunLoopActivity phase) {
        if (phase == kCFRunLoopBeforeWaiting || phase == kCFRunLoopExit) {
            double duration = busyStart ? BXElapsed(busyStart) : 0;
            busyStart = 0;
            if (duration >= 500) BXRecord(startedInSettings ? BXSettingsStall : BXMainStall, duration);
        } else if (!busyStart || phase != kCFRunLoopBeforeSources) {
            busyStart = BXClock();
            startedInSettings = settingsVisible;
        }
    });
    if (observer) CFRunLoopAddObserver(CFRunLoopGetMain(), observer, kCFRunLoopCommonModes);
}

void BXSetRecording(BOOL enabled) {
    atomic_store(&Enabled, enabled);
    [NSUserDefaults.standardUserDefaults setBool:!enabled forKey:DisabledKey];
    UpdateObserver();
}

void BXStartDiagnostics(void) {
    @try {
        NSDate *began = NSDate.date;
        double start = BXClock();
        atomic_store(&Enabled, ![NSUserDefaults.standardUserDefaults boolForKey:DisabledKey]);
        double duration = BXElapsed(start);
        RecordAt(BXStartupBegin, 0, began);
        BXRecord(BXLoadPreferences, duration);
        [BXLogUpload discardIdleReport];
        // Run retention on launch even when recording has been disabled.
        dispatch_async(Worker(), ^{ @try { Segments(); } @catch (__unused NSException *e) {} });
        dispatch_async(dispatch_get_main_queue(), ^{
            NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
            NSOperationQueue *main = NSOperationQueue.mainQueue;
            [center addObserverForName:UIApplicationDidBecomeActiveNotification object:nil queue:main usingBlock:^(NSNotification *n) {
                foreground = YES;
                UpdateObserver();
            }];
            [center addObserverForName:UIApplicationWillResignActiveNotification object:nil queue:main usingBlock:^(NSNotification *n) {
                foreground = NO;
                UpdateObserver();
                BXFlush();
            }];
            [center addObserverForName:UIApplicationDidReceiveMemoryWarningNotification object:nil queue:main usingBlock:^(NSNotification *n) {
                BXRecord(BXMemoryWarning, 0);
            }];
            foreground = UIApplication.sharedApplication.applicationState == UIApplicationStateActive;
            UpdateObserver();
        });
    } @catch (__unused NSException *e) { atomic_store(&Enabled, false); }
}
