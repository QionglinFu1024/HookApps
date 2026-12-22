#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <objc/message.h>

// 黄白变体专用（用户 2026-12-08 定的）：文字消息带「消息小尾巴」，点歌卡片带自己的「音乐尾巴来源」，两边各用各的。
// 插件给应用消息加「消息小尾巴」，是在微信的 -[CMessageMgr AddAppMsg:MsgWrap:Data:Scene:] 上挂钩子做的：先改写，再调原方法。
// 点歌卡片（类型 49、子类型 76 的应用消息）也是从这个方法发出去的，所以会被它改成消息尾巴。
// 插件文件不改。做法是抢在插件加载之前，先在同一个方法上挂一层；插件后挂，会把这一层当成「原方法」包在外面。
// 于是卡片的顺序是：插件钩子改写 → 这里认出点歌卡片、把 AppID 改回去 → 微信原方法。别的消息这里什么都不做。
// 「随机尾巴来源」开着时卡片上的 AppID 取自搜歌结果，这里拿不到，所以不处理（卡片仍是消息尾巴）。
// HBTailCardInstall() 必须在加载插件之前调用，晚了这一层就包在插件钩子外面，顺序反过来。

// 只声明用到的几个方法（微信的类，不在任何头文件里）。运行时按名字取，不引用这两个类的符号。
@interface CMessageWrap : NSObject
- (unsigned int)m_uiMessageType;
- (id)m_extendInfoWithMsgType;
@end

@interface CExtendInfoOfAPP : NSObject
- (unsigned int)m_uiAppMsgInnerType;
- (NSString *)m_nsAppID;
- (void)setM_nsAppID:(NSString *)appid;
- (void)setM_nsSourceUsername:(NSString *)name;
- (void)setM_nsSourceDisplayname:(NSString *)name;
@end

// 排查日志：构建时带 HB_TAIL_CARD_LOG=1 才有。进控制台和应用沙盒的 Documents/md-tail-card.log，
// 只记消息类型、子类型、AppID 和几个开关。平时的包不带，这一段不编进去。
#if HB_TAIL_CARD_LOG
static void HBTailCardLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void HBTailCardLog(NSString *format, ...) {
    va_list args;
    va_start(args, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:args];
    va_end(args);
    NSLog(@"[MonkeyDev] HB tail card: %@", message);
    static NSString *path;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        path = [NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject
                stringByAppendingPathComponent:@"md-tail-card.log"];
    });
    NSDateFormatter *formatter = [[NSDateFormatter alloc] init];
    formatter.dateFormat = @"HH:mm:ss.SSS";
    NSString *row = [NSString stringWithFormat:@"%@ %@\n", [formatter stringFromDate:[NSDate date]], message];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:path];
    if (!handle) {
        [row writeToFile:path atomically:YES encoding:NSUTF8StringEncoding error:nil];
        return;
    }
    [handle seekToEndOfFile];
    [handle writeData:[row dataUsingEncoding:NSUTF8StringEncoding]];
    [handle closeFile];
}
#else
#define HBTailCardLog(...) do {} while (0)
#endif

static IMP gHBTailCardOriginal;      // 挂上去之前这个方法自己的实现

// 是点歌卡片、而且 AppID 被改成了别的：改回「音乐尾巴来源」，来源名清掉。其余消息什么都不做。
static void HBTailCardFix(id wrap) {
    if (![wrap respondsToSelector:@selector(m_uiMessageType)]) return;
    unsigned int type = ((unsigned int (*)(id, SEL))objc_msgSend)(wrap, @selector(m_uiMessageType));
    if (type != 49) return;
    if (![wrap respondsToSelector:@selector(m_extendInfoWithMsgType)]) return;
    CExtendInfoOfAPP *info = ((id (*)(id, SEL))objc_msgSend)(wrap, @selector(m_extendInfoWithMsgType));
    if (![info respondsToSelector:@selector(m_uiAppMsgInnerType)]) return;
    unsigned int inner = ((unsigned int (*)(id, SEL))objc_msgSend)(info, @selector(m_uiAppMsgInnerType));
    if (inner != 76) return;

    // 插件的设置就存在标准的 NSUserDefaults 里，直接读（不猜它访问方法的返回类型）。
    NSUserDefaults *defaults = NSUserDefaults.standardUserDefaults;
    NSString *music = [defaults stringForKey:@"musicNewEditWeiBaID"];
    BOOL random = [defaults boolForKey:@"openradomAppIDMsg"];
    NSString *current = [info respondsToSelector:@selector(m_nsAppID)] ? ((id (*)(id, SEL))objc_msgSend)(info, @selector(m_nsAppID)) : nil;
    // 已经是音乐尾巴就说明没被改写过（消息小尾巴关着，或者两边填的一样），不动。
    BOOL restore = !random && music.length > 0 && ![current isEqualToString:music];
#if HB_TAIL_CARD_LOG
    HBTailCardLog(@"card: appid %@ -> %@ | random %d, msg tail %d, only %d, ico %d, ico appid %@",
                  current, restore ? music : @"(kept)", random, [defaults boolForKey:@"enableMsgTail"],
                  [defaults boolForKey:@"msgTailEmoticonOnly"], [defaults boolForKey:@"enableMsgTailWithIco"],
                  [defaults stringForKey:@"msgTailWithIco"]);
#endif
    if (!restore) return;
    if ([info respondsToSelector:@selector(setM_nsAppID:)]) {
        ((void (*)(id, SEL, id))objc_msgSend)(info, @selector(setM_nsAppID:), music);
    }
    // 插件加消息尾巴时会把来源名写成它的文字（或者清空）；卡片自己不带来源名，这里清掉。
    if ([info respondsToSelector:@selector(setM_nsSourceUsername:)]) {
        ((void (*)(id, SEL, id))objc_msgSend)(info, @selector(setM_nsSourceUsername:), nil);
    }
    if ([info respondsToSelector:@selector(setM_nsSourceDisplayname:)]) {
        ((void (*)(id, SEL, id))objc_msgSend)(info, @selector(setM_nsSourceDisplayname:), nil);
    }
}

// 挂在微信发送方法上的一层。签名照微信的：没有返回值，参数是 (msg, wrap, data, scene)。
static void HBTailCardSend(id manager, SEL selector, id msg, id wrap, id data, unsigned int scene) {
#if HB_TAIL_CARD_LOG
    static unsigned long calls;
    if (calls < 3) {
        calls++;
        unsigned int type = [wrap respondsToSelector:@selector(m_uiMessageType)] ? ((unsigned int (*)(id, SEL))objc_msgSend)(wrap, @selector(m_uiMessageType)) : 0;
        HBTailCardLog(@"send #%lu: type %u", calls, type);
    }
#endif
    HBTailCardFix(wrap);
    if (gHBTailCardOriginal) {
        ((void (*)(id, SEL, id, id, id, unsigned int))gHBTailCardOriginal)(manager, selector, msg, wrap, data, scene);
    }
}

void HBTailCardInstall(void);
void HBTailCardCheck(void);

void HBTailCardInstall(void) {
    Class cls = NSClassFromString(@"CMessageMgr");
    SEL selector = NSSelectorFromString(@"AddAppMsg:MsgWrap:Data:Scene:");
    Method method = cls ? class_getInstanceMethod(cls, selector) : nil;
    IMP original = method ? method_setImplementation(method, (IMP)HBTailCardSend) : NULL;
    if (!original) {
        NSLog(@"[MonkeyDev] HB tail card: method not found, not hooked");
        return;
    }
    gHBTailCardOriginal = original;
    HBTailCardLog(@"installed before the plugin; previous implementation %p", (void *)original);
    NSLog(@"[MonkeyDev] HB tail card: hooked");
}

// 加载完插件后看一眼：这个方法现在最外面的是不是别的实现（插件挂上来了就会是）。只记日志，不改。
void HBTailCardCheck(void) {
    Class cls = NSClassFromString(@"CMessageMgr");
    SEL selector = NSSelectorFromString(@"AddAppMsg:MsgWrap:Data:Scene:");
    IMP top = cls ? class_getMethodImplementation(cls, selector) : NULL;
    BOOL wrapped = top && top != (IMP)HBTailCardSend;
    HBTailCardLog(@"after the plugin: wrapped %d, top %p", wrapped, (void *)top);
    NSLog(@"[MonkeyDev] HB tail card: plugin hooked on top: %d", wrapped);
}
