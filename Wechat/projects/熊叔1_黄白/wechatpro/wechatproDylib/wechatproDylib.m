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

// 黄白变体专用：插件主页精简，实现在 HBHomeMinimal.m。下面两个钩子按类名筛出主页后交给它。
BOOL MDHBPageIsHome(UIViewController *controller);
void MDHBPageWillAppear(UIViewController *controller);
void MDHBPageDidAppear(UIViewController *controller);
void MDHBHomeMinimalInstall(void);
void MDHBNameSurvey(UIViewController *controller);   // 临时排查
// 黄白变体专用：把界面上显示的「黄白助手」改成「熊叔助手」，实现在 HBAlias.m。
void HBAliasInstall(void);
BOOL HBAIsPluginController(UIViewController *controller);
BOOL HBAIsAlertController(UIViewController *controller);
void HBASweep(UIView *root);
// 黄白变体专用：把插件两处「填小尾巴 AppID」的弹窗换成底部弹起的列表选择器，实现在 HBTailPicker.m（面板 HBTailSheet.m，可选的项 HBTailCatalog.m）。
void HBTailPickerInstall(void);
// 黄白变体专用：点歌卡片保留自己的「音乐尾巴来源」，不被「消息小尾巴」改写，实现在 HBTailCard.m。
void HBTailCardInstall(void);     // 必须在加载插件之前调用（插件挂发送钩子时会把它包在里面）
void HBTailCardCheck(void);       // 加载完插件后看一眼，只记日志

// Leave CHUseSubstrate undefined to use CaptainHook's internal runtime backend.
// Replace this class and selector with the method you want to investigate.
CHDeclareClass(UIViewController);

CHMethod1(void, UIViewController, viewWillAppear, BOOL, animated) {
    // Call the original implementation (including other installed hooks).
    CHSuper1(UIViewController, viewWillAppear, animated);
    if (MDHBPageIsHome(self)) MDHBPageWillAppear(self);
}

CHMethod1(void, UIViewController, viewDidAppear, BOOL, animated) {
    // Call the original implementation (including other installed hooks).
    CHSuper1(UIViewController, viewDidAppear, animated);
    static BOOL logged;
    if (!logged) {
        logged = YES;
        NSLog(@"[MonkeyDev] CaptainHook hook executed: %@", NSStringFromClass(self.class));
    }
    if (MDHBPageIsHome(self)) MDHBPageDidAppear(self);
    // 插件自己的页面：显示出来后把它界面上的名字再扫一遍。
    if (HBAIsPluginController(self)) {
        HBASweep(self.view);
        HBASweep(self.navigationController.navigationBar);
    }
#if !HB_SKIP_NAME_SURVEY
    if (HBAIsPluginController(self)) MDHBNameSurvey(self);   // 临时排查；打给手机的正式包时用 HB_SKIP_NAME_SURVEY=1 去掉（那种包要和发布版只差新加的功能）
#endif
    // 弹窗类页面：标题不一定走 UILabel 的标准方法，显示出来后再扫一遍。
    if (HBAIsAlertController(self)) HBASweep(self.view);
}

__attribute__((constructor)) static void monkeyDevEntry(void) {
    NSLog(@"[MonkeyDev] Objective-C dylib loaded: wechatproDylib");
    MDOpenFrameworksDir();
    MDLoadPass(1);
    HBTailCardInstall();    // 要排在插件加载之前：插件挂发送钩子时把它包在里面，插件改写完才轮到它
    MDLoadPass(0);
    CHLoadClass(UIViewController);
    CHHook1(UIViewController, viewWillAppear);
    CHHook1(UIViewController, viewDidAppear);
    MDHBHomeMinimalInstall();
    HBAliasInstall();
    HBTailPickerInstall();
    HBTailCardCheck();
}
