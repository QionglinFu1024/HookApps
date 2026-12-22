#line 1 "/Users/bear/Desktop/HookApps/Qing/qingXHookDylib/Logos/qingXHookDylib.xm"
;
#import <UIKit/UIKit.h>
#import "QingFlashPhotoCapture.h"
#import "QingFlashPhotoConvert.h"
#import "QingRecallGuard.h"








static __attribute__((constructor)) void _logosLocalCtor_3d22e308(int __unused argc, char __unused **argv, char __unused **envp) {
    NSLog(@"[qingXHook] dylib loaded");
    QingInstallFlashPhotoCaptureHooks();
    QingInstallFlashPhotoConvertHooks();
    QingInstallRecallGuard();
}
