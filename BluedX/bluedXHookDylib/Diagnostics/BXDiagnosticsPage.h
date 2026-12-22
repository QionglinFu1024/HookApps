#import <UIKit/UIKit.h>
FOUNDATION_EXPORT void BXInstallDiagnosticsEntry(UIViewController *settings);

// Pages pushed on top of the plugin settings page need the navigation bar: the plugin
// re-hides it in its own viewWillDisappear: whenever the bar was hidden before it opened.
@protocol BXDiagnosticsPageNavigation <NSObject>
- (BOOL)bxNeedsNavigationBar;
@end
FOUNDATION_EXPORT void BXKeepNavigationBarForDiagnostics(UIViewController *leaving, BOOL animated);

// Successful uploads kept on this device, newest first, at most seven.
FOUNDATION_EXPORT NSArray<NSDictionary *> *BXLoadUploadHistory(void);
FOUNDATION_EXPORT NSArray<NSDictionary *> *BXUploadHistoryAdding(NSArray<NSDictionary *> *history, NSString *reportID, NSString *key, NSDate *date);
FOUNDATION_EXPORT void BXSaveUploadHistory(NSArray<NSDictionary *> *history);
