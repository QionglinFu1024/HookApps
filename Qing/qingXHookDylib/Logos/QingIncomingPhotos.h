#pragma once
#import <fcntl.h>
#import <sys/stat.h>
#import <sys/clonefile.h>
#import "QingPhotoStore.h"

// Included from QingRecallGuard.h after its WCDB helpers. Everything below
// runs on a serial queue. No chat view controller or cell is required.
static NSString *QingIncomingAccount(void) {
    NSString *account = QingRecallCurrentQid();
    if (account.length) return account;
    // During sign-in the service can still return an empty ID. Do not
    // guess which account is active if more than one database exists.
    NSString *docs = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *dir = [docs stringByAppendingPathComponent:@"wcdb"];
    NSString *only = nil;
    for (NSString *file in [NSFileManager.defaultManager contentsOfDirectoryAtPath:dir error:NULL]) {
        if (![file hasPrefix:@"im_"] || ![file hasSuffix:@".db"] || file.length <= 6) continue;
        NSString *candidate = [file substringWithRange:NSMakeRange(3, file.length - 6)];
        if ([candidate rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location != NSNotFound) continue;
        if (only) return nil;
        only = candidate;
    }
    return only;
}

static NSString *QingIncomingField(sqlite3_stmt *stmt, int column) {
    const unsigned char *value = sqlite3_column_text(stmt, column);
    return value ? [NSString stringWithUTF8String:(const char *)value] : nil;
}

static void QingIncomingReadSnapshot(NSString *path, NSString *account) {
    sqlite3 *db = NULL;
    sqlite3_stmt *stmt = NULL;
    // Re-read a short overlapping window. SQLite can deliver a batch of
    // inserts and updates as one file event, including a recall in that batch.
    const char *sql =
        "SELECT msg_id,conv_id,sender_id,msg_type,extra_json,is_recalled,content "
        "FROM QMessageEntity WHERE local_id > (SELECT coalesce(max(local_id),0)-128 FROM QMessageEntity) "
        "AND conv_type=1 AND msg_type IN (1,2,9) AND sender_id<>? AND is_deleted=0 "
        "ORDER BY is_recalled ASC,local_id DESC";
    NSMutableArray<NSDictionary *> *rows = [NSMutableArray array];
    NSMutableArray<NSDictionary *> *texts = [NSMutableArray array];
    int code = sqlite3_open_v2(path.fileSystemRepresentation, &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_FULLMUTEX, NULL);
    if (code == SQLITE_OK) {
        sqlite3_busy_timeout(db, 60);
        code = sqlite3_prepare_v2(db, sql, -1, &stmt, NULL);
    }
    if (code == SQLITE_OK) code = sqlite3_bind_text(stmt, 1, account.UTF8String, -1, SQLITE_TRANSIENT);
    if (code == SQLITE_OK) {
        while ((code = sqlite3_step(stmt)) == SQLITE_ROW) {
            NSString *msg = QingIncomingField(stmt, 0);
            NSString *conv = QingIncomingField(stmt, 1);
            NSString *sender = QingIncomingField(stmt, 2);
            if (!msg.length || !conv.length || !sender.length) continue;
            if (sqlite3_column_int(stmt, 3) == 1) {
                NSString *body = QingIncomingField(stmt, 6);
                if (QingRecallUsableText(body)) {
                    [texts addObject:@{@"msg":msg, @"conv":conv, @"sender":sender, @"body":body}];
                }
                continue;
            }
            [rows addObject:@{@"msg":msg, @"conv":conv, @"sender":sender,
                              @"type":@(sqlite3_column_int(stmt, 3)), @"json":QingIncomingField(stmt, 4) ?: @"",
                              @"recalled":@(sqlite3_column_int(stmt, 5))}];
        }
    }
    if (code != SQLITE_DONE) QingRecallGuardLog(@"inbox read path=%@ code=%d error=%s", path, code, sqlite3_errmsg(db));
    sqlite3_finalize(stmt);
    sqlite3_close(db);
    if (code != SQLITE_DONE) return;
    QingSaveIncomingText(account, texts);
    // End the read transaction before reading WAL history or writing the
    // plugin database. Never hold a host read lock while archiving.
    static dispatch_queue_t history;
    static NSCache<NSString *, NSDate *> *misses;
    if (!misses) {
        history = dispatch_queue_create("qing.incoming.history", DISPATCH_QUEUE_SERIAL);
        misses = [[NSCache alloc] init];
        misses.countLimit = 256;
    }
    for (NSDictionary *row in rows) {
        uint8_t type = [row[@"type"] unsignedCharValue];
        NSString *msg = row[@"msg"];
        NSString *key = QingRecallDescriptorKey(row[@"conv"], row[@"sender"], msg, type);
        if (!key || QingPhotoRead(key, NO).length) continue;
        NSString *json = row[@"json"];
        if (QingRecallValidPhotoJSON(json, type)) {
            NSData *payload = [json dataUsingEncoding:NSUTF8StringEncoding];
            QingPhotoWrite(key, payload, NO, nil);
            QingRecallGuardLog(@"inbox photo source=incoming key=%@ bytes=%lu", key, (unsigned long)payload.length);
            // A NEW flash photo (type 9) descriptor is now archived: hand it to
            // the convert module at once so the original image is fetched
            // before the conversation is ever opened and before the sender can
            // recall (2026-12-21 device log: this line precedes the chat
            // page's "converting look applied"). This runs on the serial
            // "qing.incoming.photos" queue, but the convert module's entry
            // table is main-thread-only, so hop before calling it.
            if (type == 9) {
                QingRecallGuardLog(@"incoming flash photo msg=%@", msg);
                NSString *flashMsgId = msg;
                dispatch_async(dispatch_get_main_queue(), ^{
                    QingFlashConvertOnIncomingFlashPhoto(flashMsgId);
                });
            }
        } else if (type == 2 && [row[@"recalled"] boolValue]) {
            NSDate *last = [misses objectForKey:key];
            if (last && last.timeIntervalSinceNow > -60) continue;
            [misses setObject:NSDate.date forKey:key];
            NSString *conv = row[@"conv"];
            dispatch_async(history, ^{
                @autoreleasepool {
                    if (QingPhotoRead(key, NO).length) return;
                    NSData *payload = QingRecallFindPhotoInWAL(account, conv, msg);
                    if (payload.length && !QingPhotoRead(key, NO).length) QingPhotoWrite(key, payload, NO, nil);
                    QingRecallGuardLog(@"inbox photo source=WAL key=%@ bytes=%lu", key, (unsigned long)payload.length);
                }
            });
        }
    }
}

// The host uses SQLCipher. Even a read-only system SQLite connection to
// the same path can participate in WAL index recovery. Never open the live
// database with sqlite3, and never copy or open the host's -shm file.
static BOOL QingIncomingUnchanged(NSString *path, const struct stat *before) {
    struct stat after = {};
    return stat(path.fileSystemRepresentation, &after) == 0 &&
        before->st_ino == after.st_ino && before->st_size == after.st_size &&
        before->st_mtimespec.tv_sec == after.st_mtimespec.tv_sec &&
        before->st_mtimespec.tv_nsec == after.st_mtimespec.tv_nsec;
}

static void QingIncomingRead(NSString *live, NSString *account) {
    NSString *wal = [live stringByAppendingString:@"-wal"];
    struct stat mainInfo = {}, walInfo = {};
    if (stat(live.fileSystemRepresentation, &mainInfo) != 0 ||
        stat(wal.fileSystemRepresentation, &walInfo) != 0) return;
    NSString *dir = [NSTemporaryDirectory() stringByAppendingPathComponent:
        [@"QingInbox-" stringByAppendingString:NSUUID.UUID.UUIDString]];
    NSFileManager *fm = NSFileManager.defaultManager;
    NSError *error = nil;
    if (![fm createDirectoryAtPath:dir withIntermediateDirectories:NO
            attributes:@{NSFileProtectionKey:NSFileProtectionCompleteUntilFirstUserAuthentication} error:&error]) {
        QingRecallGuardLog(@"inbox snapshot directory error=%@", error);
        return;
    }
    @try {
        NSString *copy = [dir stringByAppendingPathComponent:@"inbox.db"];
        NSString *copyWAL = [copy stringByAppendingString:@"-wal"];
        if (clonefile(live.fileSystemRepresentation, copy.fileSystemRepresentation, 0) != 0 ||
            clonefile(wal.fileSystemRepresentation, copyWAL.fileSystemRepresentation, 0) != 0) {
            QingRecallGuardLog(@"inbox snapshot skipped account=%@ errno=%d", account, errno);
            return;
        }
        // Discard a pair spanning a write/checkpoint. The next vnode event
        // will schedule another pass after the burst settles.
        if (!QingIncomingUnchanged(live, &mainInfo) || !QingIncomingUnchanged(wal, &walInfo)) return;
        QingIncomingReadSnapshot(copy, account);
    } @finally {
        NSError *cleanupError = nil;
        if (![fm removeItemAtPath:dir error:&cleanupError]) {
            QingRecallGuardLog(@"inbox snapshot cleanup error=%@", cleanupError);
        }
    }
}

static void QingStartIncomingPhotos(void) {
    static dispatch_queue_t queue;
    static dispatch_source_t watch;
    static dispatch_source_t timer;
    static NSString *watchedPath;
    static ino_t watchedInode;
    static NSUInteger generation;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        queue = dispatch_queue_create("qing.incoming.photos", DISPATCH_QUEUE_SERIAL);
        timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, queue);
        dispatch_source_set_event_handler(timer, ^{
            @autoreleasepool {
                NSString *account = QingIncomingAccount();
                if ([account rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location != NSNotFound) account = nil;
                NSString *docs = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
                NSString *dbPath = account.length ? [docs stringByAppendingPathComponent:
                    [NSString stringWithFormat:@"wcdb/im_%@.db", account]] : nil;
                NSString *walPath = [dbPath stringByAppendingString:@"-wal"];
                struct stat info = {};
                NSString *target = nil;
                if (walPath && stat(walPath.fileSystemRepresentation, &info) == 0) target = walPath;
                if (watch && [watchedPath isEqualToString:target] && watchedInode == info.st_ino) return;
                if (watch) {
                    dispatch_source_cancel(watch);
                    watch = nil;
                }
                if (!target) return;
                int fd = open(target.fileSystemRepresentation, O_EVTONLY | O_CLOEXEC);
                if (fd < 0) return;
                watch = dispatch_source_create(DISPATCH_SOURCE_TYPE_VNODE, fd,
                    DISPATCH_VNODE_WRITE | DISPATCH_VNODE_EXTEND | DISPATCH_VNODE_DELETE | DISPATCH_VNODE_RENAME, queue);
                if (!watch) { close(fd); return; }
                ++generation;
                watchedPath = target;
                watchedInode = info.st_ino;
                dispatch_source_set_cancel_handler(watch, ^{ close(fd); });
                dispatch_source_set_event_handler(watch, ^{
                    @autoreleasepool {
                        if (![watchedPath isEqualToString:target]) return;
                        NSUInteger current = ++generation;
                        // Coalesce writes and let the host commit before cloning.
                        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 80 * NSEC_PER_MSEC), queue, ^{
                            if (generation == current && watch) QingIncomingRead(dbPath, account);
                        });
                    }
                });
                dispatch_resume(watch);
                QingRecallGuardLog(@"inbox snapshot watching account=%@ path=%@", account, target);
                QingIncomingRead(dbPath, account);
            }
        });
        // Rebind when WCDB rotates the WAL, login finishes or the account
        // changes. Only the directory binding is polled, not the message rows.
        dispatch_source_set_timer(timer, DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC, 200 * NSEC_PER_MSEC);
        dispatch_resume(timer);
    });
}
