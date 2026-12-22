#import "wechatproDylib.h"
#import <UIKit/UIKit.h>
#import <CaptainHook/CaptainHook.h>

#import <dlfcn.h>
#import <mach-o/dyld.h>
#import <string.h>
#import <dirent.h>
#import <stdlib.h>

// 自动加载 App 包内 Frameworks/ 下的全部 dylib（本工程自己的除外）。
// 名字以 libsubstrate 开头的运行库先加载。与主程序加载命令一致使用延迟绑定，失败不崩，原因打印到控制台。
static char gPath[4096];
static size_t gBase;

static void MDOpenFrameworksDir(void) {
    uint32_t size = 0;
    _NSGetExecutablePath(NULL, &size);
    char exe[size + 1];
    if (_NSGetExecutablePath(exe, &size) != 0) return;
    char *slash = strrchr(exe, '/');
    if (!slash) return;
    *slash = '\0';
    int written = snprintf(gPath, sizeof(gPath), "%s/Frameworks/", exe);
    if (written > 0 && (size_t)written < sizeof(gPath)) gBase = (size_t)written;
}

static int MDCompare(const void *a, const void *b) {
    return strcmp(*(const char *const *)a, *(const char *const *)b);
}

static int MDLoadPass(int substrateOnly) {
    if (!gBase) return 0;
    gPath[gBase] = '\0';  // 上一轮会把文件名接在路径末尾，这里恢复成目录路径。
    DIR *dir = opendir(gPath);
    if (!dir) return 0;
    const char *names[64];
    int count = 0;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL && count < 64) {
        const char *name = entry->d_name;
        size_t length = strlen(name);
        if (length < 7 || strcmp(name + length - 6, ".dylib") || !strcmp(name, "libwechatproDylib.dylib")) continue;
        if ((!strncmp(name, "libsubstrate", 12)) != substrateOnly) continue;
        names[count++] = strdup(name);
    }
    closedir(dir);
    qsort(names, count, sizeof(names[0]), MDCompare);
    for (int i = 0; i < count; i++) {
        snprintf(gPath + gBase, sizeof(gPath) - gBase, "%s", names[i]);
        void *handle = dlopen(gPath, RTLD_LAZY | RTLD_GLOBAL);
        NSLog(@"[MonkeyDev] dlopen %s => %p %s", names[i], handle, handle ? "loaded" : dlerror());
        free((void *)names[i]);
    }
    return count;
}

// Leave CHUseSubstrate undefined to use CaptainHook's internal runtime backend.
// Replace this class and selector with the method you want to investigate.
CHDeclareClass(UIViewController);

CHMethod1(void, UIViewController, viewDidAppear, BOOL, animated) {
    // Call the original implementation (including other installed hooks).
    CHSuper1(UIViewController, viewDidAppear, animated);
    static BOOL logged;
    if (!logged) {
        logged = YES;
        NSLog(@"[MonkeyDev] CaptainHook hook executed: %@", NSStringFromClass(self.class));
    }
}

__attribute__((constructor)) static void monkeyDevEntry(void) {
    NSLog(@"[MonkeyDev] Objective-C dylib loaded: wechatproDylib");
    MDOpenFrameworksDir();
    MDLoadPass(1);
    MDLoadPass(0);
    CHLoadClass(UIViewController);
    CHHook1(UIViewController, viewDidAppear);
}
