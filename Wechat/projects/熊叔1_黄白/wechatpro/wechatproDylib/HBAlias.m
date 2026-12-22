#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <string.h>

// 把界面上显示的「黄白助手」改成「熊叔助手」（WechatPro3 专用）。
// 插件文件里的文字是加密的，也不去改它：这里只在文字显示到界面上时替换，插件的逻辑、授权、服务器通信都不碰。
// 两层保证：
// 1. UILabel / UIButton 设置文字时替换。整个应用里用 UIKit 文字显示这个名字的地方都会生效，包括「我」页的入口。
// 2. 插件自己的页面显示出来后，把页面和导航栏上的文字再扫一遍，补上那些不走父类方法的子类。
// 只对界面上显示的文字生效：插件服务器下发或弹出的提示如果带原名，不在这里的范围内。

static NSString *const kHBAName = @"黄白助手";
static NSString *const kHBAlias = @"熊叔助手";

void HBAliasInstall(void);
BOOL HBAIsPluginController(UIViewController *controller);
BOOL HBAIsAlertController(UIViewController *controller);
void HBASweep(UIView *root);

static BOOL HBAContains(NSString *text) {
    return [text containsString:kHBAName];
}

static NSString *HBARename(NSString *text) {
    return HBAContains(text) ? [text stringByReplacingOccurrencesOfString:kHBAName withString:kHBAlias] : text;
}

// 带格式的文字：只换字，格式不动。
static NSAttributedString *HBRenameAttributed(NSAttributedString *text) {
    if (!HBAContains(text.string)) return text;
    NSMutableAttributedString *copy = [text mutableCopy];
    NSRange range = [copy.string rangeOfString:kHBAName];
    while (range.location != NSNotFound) {
        [copy replaceCharactersInRange:range withString:kHBAlias];
        NSRange rest = NSMakeRange(range.location + kHBAlias.length, copy.length - range.location - kHBAlias.length);
        range = rest.length ? [copy.string rangeOfString:kHBAName options:0 range:rest] : NSMakeRange(NSNotFound, 0);
    }
    return copy;
}

// 换上新的实现，原来的实现存下来。UILabel / UIButton 自己都定义了这些方法，走的是替换那一步。
static void HBAHook(Class cls, SEL selector, IMP imp, IMP *original) {
    Method method = class_getInstanceMethod(cls, selector);
    if (!method || class_addMethod(cls, selector, imp, method_getTypeEncoding(method))) return;
    *original = method_setImplementation(method, imp);
}

static IMP gHBAOriginalSetText;
static IMP gHBAOriginalSetAttributedText;
static IMP gHBAOriginalSetTitle;

static void HBASetText(id label, SEL selector, NSString *text) {
    if (gHBAOriginalSetText) ((void (*)(id, SEL, NSString *))gHBAOriginalSetText)(label, selector, HBARename(text));
}

static void HBASetAttributedText(id label, SEL selector, NSAttributedString *text) {
    if (gHBAOriginalSetAttributedText) {
        ((void (*)(id, SEL, NSAttributedString *))gHBAOriginalSetAttributedText)(label, selector, HBRenameAttributed(text));
    }
}

static void HBASetTitle(id button, SEL selector, NSString *title, UIControlState state) {
    if (gHBAOriginalSetTitle) {
        ((void (*)(id, SEL, NSString *, UIControlState))gHBAOriginalSetTitle)(button, selector, HBARename(title), state);
    }
}

void HBAliasInstall(void) {
    HBAHook([UILabel class], @selector(setText:), (IMP)HBASetText, &gHBAOriginalSetText);
    HBAHook([UILabel class], @selector(setAttributedText:), (IMP)HBASetAttributedText, &gHBAOriginalSetAttributedText);
    HBAHook([UIButton class], @selector(setTitle:forState:), (IMP)HBASetTitle, &gHBAOriginalSetTitle);
    NSLog(@"[MonkeyDev] HB alias: installed (%@ -> %@)", kHBAName, kHBAlias);
}

BOOL HBAIsPluginController(UIViewController *controller) {
    const char *image = class_getImageName(controller.class);
    return image && strstr(image, "HBWechatHelper");
}

// 弹窗类页面。弹窗的标题不一定走 UILabel 的标准方法设进去，显示出来后要再扫一遍。
BOOL HBAIsAlertController(UIViewController *controller) {
    return [controller isKindOfClass:UIAlertController.class] || [NSStringFromClass(controller.class) containsString:@"Alert"];
}

// 把一棵视图树里的文字扫一遍：UILabel、UITextView、UIButton 里带原名的一律替换。
// 这里直接写入替换后的文字，不依赖第 1 层，所以子类有没有走父类的方法都能补上。
void HBASweep(UIView *root) {
    if (!root) return;
    if ([root isKindOfClass:UILabel.class]) {
        UILabel *label = (UILabel *)root;
        if (label.attributedText) {
            if (HBAContains(label.attributedText.string)) label.attributedText = HBRenameAttributed(label.attributedText);
        } else if (HBAContains(label.text)) {
            label.text = HBARename(label.text);
        }
    } else if ([root isKindOfClass:UITextView.class]) {
        UITextView *view = (UITextView *)root;
        if (view.attributedText) {
            if (HBAContains(view.attributedText.string)) view.attributedText = HBRenameAttributed(view.attributedText);
        } else if (HBAContains(view.text)) {
            view.text = HBARename(view.text);
        }
    } else if ([root isKindOfClass:UIButton.class]) {
        UIButton *button = (UIButton *)root;
        if (HBAContains([button titleForState:UIControlStateNormal])) {
            UIControlState states[] = {UIControlStateNormal, UIControlStateHighlighted, UIControlStateSelected, UIControlStateSelected | UIControlStateHighlighted};
            for (NSUInteger i = 0; i < sizeof(states) / sizeof(states[0]); i++) {
                NSString *title = [button titleForState:states[i]];
                if (HBAContains(title)) [button setTitle:HBARename(title) forState:states[i]];
            }
        }
    }
    for (UIView *child in root.subviews) HBASweep(child);
}
