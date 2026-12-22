#pragma once
#import <Foundation/Foundation.h>
#import <sqlite3.h>
#import <limits.h>

static NSObject *QingPhotoStoreLock(void) {
    static NSObject *lock;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ lock = [[NSObject alloc] init]; });
    return lock;
}

// Separate from the host's WCDB. Descriptor reads never load the photo BLOB.
static sqlite3 *QingPhotoDatabase(void) {
    static sqlite3 *db = NULL;
    if (db) return db;
    NSString *root = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    if (!root.length) return NULL;
    NSString *dir = [root stringByAppendingPathComponent:@"QingXHook"];
    NSError *error = nil;
    if (![[NSFileManager defaultManager] createDirectoryAtPath:dir withIntermediateDirectories:YES
        attributes:@{NSFileProtectionKey:NSFileProtectionCompleteUntilFirstUserAuthentication} error:&error]) {
        NSLog(@"[QingPhotoStore] directory error=%@", error);
        return NULL;
    }
    NSString *path = [dir stringByAppendingPathComponent:@"Photos.sqlite"];
    const char *schema =
        "CREATE TABLE IF NOT EXISTS originals(msg_id TEXT PRIMARY KEY, url TEXT, bytes BLOB NOT NULL);"
        "CREATE TABLE IF NOT EXISTS incoming_text(account TEXT NOT NULL, conv TEXT NOT NULL, sender TEXT NOT NULL, msg TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(account,conv,sender,msg));"
        "CREATE TABLE IF NOT EXISTS descriptors(photo_key TEXT PRIMARY KEY, payload BLOB NOT NULL);";
    if (sqlite3_open_v2(path.fileSystemRepresentation, &db, SQLITE_OPEN_CREATE | SQLITE_OPEN_READWRITE | SQLITE_OPEN_FULLMUTEX, NULL) != SQLITE_OK ||
        sqlite3_exec(db, schema, NULL, NULL, NULL) != SQLITE_OK) {
        NSLog(@"[QingPhotoStore] open %@ failed %s", path, sqlite3_errmsg(db));
        sqlite3_close(db);
        db = NULL;
    }
    return db;
}

static NSData *QingPhotoRead(NSString *key, BOOL original) {
    if (!key.length) return nil;
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return nil;
        sqlite3_stmt *stmt = NULL;
        const char *sql = original ? "SELECT bytes FROM originals WHERE msg_id=?"
                                   : "SELECT payload FROM descriptors WHERE photo_key=?";
        NSData *value = nil;
        if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) == SQLITE_OK) {
            sqlite3_bind_text(stmt, 1, key.UTF8String, -1, SQLITE_TRANSIENT);
            if (sqlite3_step(stmt) == SQLITE_ROW) {
                value = [NSData dataWithBytes:sqlite3_column_blob(stmt, 0) length:sqlite3_column_bytes(stmt, 0)];
            }
        } else {
            NSLog(@"[QingPhotoStore] read key=%@ error=%s", key, sqlite3_errmsg(db));
        }
        sqlite3_finalize(stmt);
        return value;
    }
}

// Newest archived descriptor whose photo_key ends with ":<msgId>:<type>"
// (photo_key is "<conv>:<sender>:<msg>:<type>", so the suffix pins the message
// and its payload type), parsed as a JSON dictionary. Nil when nothing is
// stored yet. The flash photo mediaID lives under "mediaID" or "mediaId" in a
// type-9 descriptor.
static NSDictionary *QingPhotoDescriptorForMessage(NSString *msgId, uint8_t type) {
    if (!msgId.length) return nil;
    NSDictionary *descriptor = nil;
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return nil;
        sqlite3_stmt *stmt = NULL;
        const char *sql = "SELECT payload FROM descriptors WHERE photo_key LIKE ? ORDER BY rowid DESC LIMIT 1";
        NSString *pattern = [NSString stringWithFormat:@"%%:%@:%u", msgId, (unsigned)type];
        if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) == SQLITE_OK) {
            sqlite3_bind_text(stmt, 1, pattern.UTF8String, -1, SQLITE_TRANSIENT);
            if (sqlite3_step(stmt) == SQLITE_ROW) {
                NSData *payload = [NSData dataWithBytes:sqlite3_column_blob(stmt, 0) length:sqlite3_column_bytes(stmt, 0)];
                id fields = payload.length ? [NSJSONSerialization JSONObjectWithData:payload options:0 error:NULL] : nil;
                if ([fields isKindOfClass:[NSDictionary class]]) descriptor = fields;
            }
        } else {
            NSLog(@"[QingPhotoStore] descriptor msg=%@ error=%s", msgId, sqlite3_errmsg(db));
        }
        sqlite3_finalize(stmt);
    }
    return descriptor;
}

static void QingPhotoWrite(NSString *key, NSData *data, BOOL original, NSString *url) {
    if (!key.length || !data.length || data.length > INT_MAX) return;
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return;
        const char *sql = !original ? "INSERT OR REPLACE INTO descriptors(photo_key,payload) VALUES(?,?)" :
            (url.length ? "INSERT OR REPLACE INTO originals(msg_id,bytes,url) VALUES(?,?,?)" :
                          "INSERT OR IGNORE INTO originals(msg_id,bytes) VALUES(?,?)");
        sqlite3_stmt *stmt = NULL;
        BOOL ok = sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) == SQLITE_OK &&
            sqlite3_bind_text(stmt, 1, key.UTF8String, -1, SQLITE_TRANSIENT) == SQLITE_OK &&
            sqlite3_bind_blob(stmt, 2, data.bytes, (int)data.length, SQLITE_TRANSIENT) == SQLITE_OK &&
            (!original || !url.length || sqlite3_bind_text(stmt, 3, url.UTF8String, -1, SQLITE_TRANSIENT) == SQLITE_OK) &&
            sqlite3_step(stmt) == SQLITE_DONE;
        NSLog(@"[QingPhotoStore] key=%@ original=%d url=%@ bytes=%lu saved=%d error=%s",
              key, original, url, (unsigned long)data.length, ok, ok ? "" : sqlite3_errmsg(db));
        sqlite3_finalize(stmt);
    }
}

// A cheap existence check for migrating previously archived files.
static BOOL QingPhotoHasOriginal(NSString *msgId) {
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return NO;
        sqlite3_stmt *stmt = NULL;
        BOOL found = sqlite3_prepare_v2(db, "SELECT 1 FROM originals WHERE msg_id=?", -1, &stmt, NULL) == SQLITE_OK &&
            sqlite3_bind_text(stmt, 1, msgId.UTF8String, -1, SQLITE_TRANSIENT) == SQLITE_OK &&
            sqlite3_step(stmt) == SQLITE_ROW;
        sqlite3_finalize(stmt);
        return found;
    }
}

// Keep the first usable body for each incoming message. Never replace it
// with a later recall notice. The inbox monitor calls this off the UI thread.
static void QingSaveIncomingText(NSString *account, NSArray<NSDictionary *> *rows) {
    if (!account.length || !rows.count) return;
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return;
        sqlite3_stmt *stmt = NULL;
        const char *sql = "INSERT OR IGNORE INTO incoming_text(account,conv,sender,msg,body) VALUES(?,?,?,?,?)";
        if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) != SQLITE_OK) {
            NSLog(@"[QingPhotoStore] text prepare failed %s", sqlite3_errmsg(db));
            return;
        }
        BOOL ok = sqlite3_exec(db, "BEGIN", NULL, NULL, NULL) == SQLITE_OK;
        int inserted = 0;
        for (NSDictionary *row in rows) {
            if (!ok) break;
            NSArray<NSString *> *values = @[account, row[@"conv"], row[@"sender"], row[@"msg"], row[@"body"]];
            for (int i = 0; i < 5; i++) {
                if (sqlite3_bind_text(stmt, i + 1, values[i].UTF8String, -1, SQLITE_TRANSIENT) != SQLITE_OK) {
                    ok = NO;
                    break;
                }
            }
            ok = ok && sqlite3_step(stmt) == SQLITE_DONE;
            if (ok) inserted += sqlite3_changes(db);
            sqlite3_reset(stmt);
        }
        sqlite3_finalize(stmt);
        if (!ok || sqlite3_exec(db, "COMMIT", NULL, NULL, NULL) != SQLITE_OK) {
            NSLog(@"[QingPhotoStore] text write failed %s", sqlite3_errmsg(db));
            sqlite3_exec(db, "ROLLBACK", NULL, NULL, NULL);
        } else if (inserted) {
            NSLog(@"[QingPhotoStore] inbox text account=%@ saved=%d", account, inserted);
        }
    }
}

static NSString *QingReadIncomingText(NSString *account, NSString *conv, NSString *sender, NSString *msg) {
    if (!account.length || !conv.length || !sender.length || !msg.length) return nil;
    @synchronized (QingPhotoStoreLock()) {
        sqlite3 *db = QingPhotoDatabase();
        if (!db) return nil;
        NSString *body = nil;
        sqlite3_stmt *stmt = NULL;
        const char *sql = "SELECT body FROM incoming_text WHERE account=? AND conv=? AND sender=? AND msg=?";
        if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) == SQLITE_OK) {
            sqlite3_bind_text(stmt, 1, account.UTF8String, -1, SQLITE_TRANSIENT);
            sqlite3_bind_text(stmt, 2, conv.UTF8String, -1, SQLITE_TRANSIENT);
            sqlite3_bind_text(stmt, 3, sender.UTF8String, -1, SQLITE_TRANSIENT);
            sqlite3_bind_text(stmt, 4, msg.UTF8String, -1, SQLITE_TRANSIENT);
            if (sqlite3_step(stmt) == SQLITE_ROW) {
                const unsigned char *bytes = sqlite3_column_text(stmt, 0);
                if (bytes) body = [NSString stringWithUTF8String:(const char *)bytes];
            }
        }
        sqlite3_finalize(stmt);
        return body;
    }
}
