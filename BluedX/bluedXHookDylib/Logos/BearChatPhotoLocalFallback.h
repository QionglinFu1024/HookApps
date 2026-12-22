#pragma once
#import "BearPhotoTransfer.h"

// The native chat image cell loads msg.content by URL and stops at the placeholder once a
// flash-photo URL has expired on the server. The third-party saver keeps a copy under
// Documents/BluedHook/Sessions/<fromId>/<md5(url)>.jpg; seeding it into SDImageCache under the
// URL key before the native lookup lets the ordinary cache path render it. Read-only on
// Documents/BluedHook: nothing here writes, moves or deletes anything.
// SDWebImage stays runtime-resolved (no header linkage), same as BearTransferCached above.
static void BearChatPhotoSeedRetainedImage(id message) {
    @try {
        NSString *content=BearPhotoReadField(message,@"content");
        if (![content isKindOfClass:NSString.class]) return;
        NSString *uid=BearTransferString(BearPhotoReadField(message,@"fromId"));
        if (!BearTransferUID(uid)) return;
        // Keys must match the native -[BDChatImageCell setupData] cache key derivation.
        NSArray<NSString *> *parts=[content componentsSeparatedByString:@"||"];
        NSArray<NSString *> *keys=nil;
        if (parts.count>=2) keys=@[parts.firstObject,parts.lastObject];
        else if ([content hasPrefix:@"http"]) keys=@[content];
        else return;
        Class cls=NSClassFromString(@"SDImageCache");
        SEL shared=NSSelectorFromString(@"sharedImageCache"),lookup=NSSelectorFromString(@"imageFromCacheForKey:");
        SEL storeData=NSSelectorFromString(@"storeImage:imageData:forKey:toDisk:completion:");
        SEL storeImage=NSSelectorFromString(@"storeImage:forKey:toDisk:completion:");
        if (!cls || ![cls respondsToSelector:shared]) return;
        id cache=((id(*)(id,SEL))objc_msgSend)(cls,shared);
        if (![cache respondsToSelector:lookup]) return;
        NSDictionary *extra=[BearPhotoReadField(message,@"msgExtra") isKindOfClass:NSDictionary.class] ? BearPhotoReadField(message,@"msgExtra") : @{};
        // Ordinary image misses stay silent; only burn/recalled photos are worth a log line.
        BOOL worthLog=([extra[@"BLUEDHOOK_IS_SNAPIMG"] respondsToSelector:@selector(boolValue)] && [extra[@"BLUEDHOOK_IS_SNAPIMG"] boolValue]) ||
            ([extra[@"BLUED_HOOK_IS_RECALLED"] respondsToSelector:@selector(boolValue)] && [extra[@"BLUED_HOOK_IS_RECALLED"] boolValue]);
        for (NSString *key in keys) if ([key containsString:@"burn_chatfiles/"]) { worthLog=YES; break; }
        NSString *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject.path;
        for (NSString *key in keys) {
            if (((id(*)(id,SEL,id))objc_msgSend)(cache,lookup,key)) continue;
            // Mirror how the saver derived the filename from the URL.
            NSString *trimmed=[key stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
            NSString *absolute=[NSURL URLWithString:trimmed].absoluteString ?: trimmed;
            NSString *path=[[[documents stringByAppendingPathComponent:@"BluedHook/Sessions"] stringByAppendingPathComponent:uid]
                stringByAppendingPathComponent:[BearTransferMD5(absolute) stringByAppendingString:@".jpg"]];
            NSString *source=keys.count==1 ? @"single" : (key==keys.firstObject ? @"first" : @"last");
            NSData *data=[NSData dataWithContentsOfFile:path];
            if (!data) {
                if (worthLog) BearPhotoLog(@"LocalFallback",[NSString stringWithFormat:@"noLocalCopy source=%@ key=%@ path=%@ bytes=0",source,key,path]);
                continue;
            }
            UIImage *image=[UIImage imageWithData:data];
            if (!image) {
                BearPhotoLog(@"LocalFallback",[NSString stringWithFormat:@"decodeFailed source=%@ key=%@ path=%@ bytes=%lu",source,key,path,(unsigned long)data.length]);
                continue;
            }
            if ([cache respondsToSelector:storeData])
                ((void(*)(id,SEL,id,id,id,BOOL,id))objc_msgSend)(cache,storeData,image,data,key,YES,nil);
            else if ([cache respondsToSelector:storeImage])
                ((void(*)(id,SEL,id,id,BOOL,id))objc_msgSend)(cache,storeImage,image,key,YES,nil);
            else {
                BearPhotoLog(@"LocalFallback",[NSString stringWithFormat:@"unsupported source=%@ key=%@ path=%@ bytes=%lu",source,key,path,(unsigned long)data.length]);
                return;
            }
            // One seeded key is enough: the cell resolves the image from the shared cache.
            BearPhotoLog(@"LocalFallback",[NSString stringWithFormat:@"seeded source=%@ key=%@ path=%@ bytes=%lu",source,key,path,(unsigned long)data.length]);
            break;
        }
    } @catch (NSException *exception) {
        BearPhotoLog(@"LocalFallback",[NSString stringWithFormat:@"error %@ %@",exception.name,exception.reason]);
    }
}
