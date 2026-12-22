#import <Foundation/Foundation.h>
NS_ASSUME_NONNULL_BEGIN
FOUNDATION_EXPORT NSUInteger const BXUploadLimit;
typedef void (^BXUploadResult)(NSString * _Nullable reportID, NSString * _Nullable key, NSString * _Nullable error);
@interface BXLogUpload : NSObject
// Remove a confirmed file left behind by a previous interrupted process.
+ (void)discardIdleReport;
// YES when the Keychain or the built-in credential can authenticate an upload.
+ (BOOL)hasCredential;
+ (void)saveSecret:(NSString *)secret completion:(void (^)(NSString * _Nullable error))completion;
+ (void)sendConfirmedBody:(NSData *)body completion:(BXUploadResult)completion;
@end
NS_ASSUME_NONNULL_END
