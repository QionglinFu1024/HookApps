#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN
#define BX_PLUGIN_VERSION @"1.2.0"

typedef NS_ENUM(NSUInteger, BXEvent) {
    BXStartupBegin, BXStartupEnd, BXLoadPreferences, BXSetupDefaults, BXSetupNotices,
    BXTransferPreferences, BXInstallHooks, BXSettingsHooks, BXMissingSettingsMethod, BXMissingNoticeMethod,
    BXMissingEntry, BXMissingSplash, BXLoadIcon, BXMissingIcon, BXLoadPalette,
    BXStyleSettings, BXSettingsException, BXMainStall, BXSettingsStall,
    BXMemoryWarning, BXTestException, BXRateLimited, BXInstallLaunch, BXInstallSettings, BXInstallPresentation,
    BXUploadAuthError, BXUploadSizeError, BXUploadTypeError, BXUploadRateError, BXUploadServerError,
    BXUploadTimeout, BXUploadOffline, BXUploadInvalidReceipt, BXEventCount
};

FOUNDATION_EXPORT BOOL BXRecording(void);
FOUNDATION_EXPORT void BXSetRecording(BOOL enabled);
FOUNDATION_EXPORT void BXRecord(BXEvent event, double milliseconds);
FOUNDATION_EXPORT double BXClock(void);
FOUNDATION_EXPORT double BXElapsed(double start);
FOUNDATION_EXPORT void BXStartDiagnostics(void);
FOUNDATION_EXPORT void BXSetSettingsVisible(BOOL visible);
FOUNDATION_EXPORT void BXFlush(void);

// Results and errors arrive on the main queue. The immutable report is the upload body.
@interface BXReport : NSObject
@property (nonatomic, readonly) NSData *body;
@property (nonatomic, readonly) NSString *summary;
@property (nonatomic, readonly) NSString *text;
@end

@interface BXDiagnostics : NSObject
+ (void)reportForIssue:(NSString *)issue completion:(void (^)(BXReport * _Nullable, NSString * _Nullable))completion;
+ (void)clear:(void (^)(BOOL))completion;
+ (void)recordTestException;
@end
NS_ASSUME_NONNULL_END
