// Simulator harness app for the unified status line in
// qingXHookDylib/Logos/QingRecallGuard.h (docs/harness/pill, driven by run.sh;
// runs on an iOS simulator with mock chat cells). The status-line code itself
// is extracted VERBATIM from the live project header by extract.py into
// pill.inc / install.inc; this file only builds mock chat cells around it and
// prints measurements + rendered PNGs (light / dark).
#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#include <stdio.h>
// Host-side dependency of the extracted tap target; never called in this check.
static void QingRecallPerformLineAction(NSString *msgId) {}

#include "pill.inc"

static void QingRecallGuardLog(NSString *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:arguments];
    va_end(arguments);
    printf("[RecallGuard] %s\n", message.UTF8String);
}

// A synthetic "photo" with fine detail, so any blur / scaling would be visible.
static UIImage *MockPhoto(void) {
    CGSize size = CGSizeMake(600, 450);
    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:size];
    return [renderer imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
        CGContextRef c = ctx.CGContext;
        CGColorRef colors[] = {[UIColor colorWithRed:0.98 green:0.62 blue:0.26 alpha:1].CGColor,
                               [UIColor colorWithRed:0.35 green:0.48 blue:0.93 alpha:1].CGColor};
        CGGradientRef gradient = CGGradientCreateWithColors(NULL, (CFArrayRef)@[(__bridge id)colors[0], (__bridge id)colors[1]], NULL);
        CGContextDrawLinearGradient(c, gradient, CGPointZero, CGPointMake(size.width, size.height), 0);
        CGGradientRelease(gradient);
        [[UIColor whiteColor] setFill];
        CGContextFillRect(c, CGRectMake(60, 60, 480, 330));
        [[UIColor colorWithRed:0.1 green:0.1 blue:0.1 alpha:1] setFill];
        for (int i = 0; i < 30; i++) {
            CGContextFillRect(c, CGRectMake(80 + i * 15, 90, 7, 270));
        }
    }];
}

// Mock of the host's message cell: the two ivars ApplyBadge looks up by name
// plus the content view (photo or text bubble) inside rootView.
@interface MockCell : UITableViewCell {
@public
    UIView *rootView;
    UIImageView *headerImgView;
    UIImageView *photo;
    UIView *bubble;
    CGFloat hostHeight;
    CGFloat hostInset;
}
- (void)buildPhoto:(BOOL)isPhoto fallback:(BOOL)fallback;
@end

@implementation MockCell

- (void)buildPhoto:(BOOL)isPhoto fallback:(BOOL)fallback {
    UIView *content = self.contentView;
    rootView = [[UIView alloc] init];
    headerImgView = [[UIImageView alloc] init];
    headerImgView.backgroundColor = UIColor.systemGray3Color;
    headerImgView.layer.cornerRadius = 20.0;
    headerImgView.layer.masksToBounds = YES;
    [rootView addSubview:headerImgView];

    UIView *hostView;
    CGFloat hostHeight;
    CGFloat hostWidth;
    if (isPhoto) {
        photo = [[UIImageView alloc] initWithImage:MockPhoto()];
        photo.contentMode = UIViewContentModeScaleAspectFill;
        photo.layer.cornerRadius = 12.0;
        photo.layer.masksToBounds = YES;
        hostView = photo;
        hostHeight = 120.0;
        hostWidth = 160.0;
    } else {
        bubble = [[UIView alloc] init];
        bubble.backgroundColor = [UIColor colorWithRed:0.95 green:0.96 blue:0.97 alpha:1];
        bubble.layer.cornerRadius = 12.0;
        UILabel *text = [[UILabel alloc] init];
        text.text = @"这是一条被对方撤回的文字消息";
        text.font = [UIFont systemFontOfSize:16.0];
        text.textColor = UIColor.labelColor;
        text.translatesAutoresizingMaskIntoConstraints = NO;
        [bubble addSubview:text];
        [text.leadingAnchor constraintEqualToAnchor:bubble.leadingAnchor constant:12].active = YES;
        [text.trailingAnchor constraintEqualToAnchor:bubble.trailingAnchor constant:-12].active = YES;
        [text.centerYAnchor constraintEqualToAnchor:bubble.centerYAnchor].active = YES;
        hostView = bubble;
        hostHeight = 40.0;
        hostWidth = 220.0;
    }
    [rootView addSubview:hostView];
    [content addSubview:rootView];
    rootView.translatesAutoresizingMaskIntoConstraints = NO;
    headerImgView.translatesAutoresizingMaskIntoConstraints = NO;
    hostView.translatesAutoresizingMaskIntoConstraints = NO;

    // The real photo cell's bottom inset is ~0 (the first status-line build
    // touched the image); the text bubble keeps a small one.
    CGFloat hostInset = isPhoto ? 0.0 : 2.0;
    self->hostHeight = hostHeight;
    self->hostInset = hostInset;
    NSMutableArray<NSLayoutConstraint *> *cs = [NSMutableArray array];
    [cs addObject:[rootView.leadingAnchor constraintEqualToAnchor:content.leadingAnchor]];
    [cs addObject:[rootView.trailingAnchor constraintEqualToAnchor:content.trailingAnchor]];
    [cs addObject:[rootView.topAnchor constraintEqualToAnchor:content.topAnchor constant:10]];
    [cs addObject:[headerImgView.leadingAnchor constraintEqualToAnchor:rootView.leadingAnchor constant:12]];
    [cs addObject:[headerImgView.topAnchor constraintEqualToAnchor:rootView.topAnchor]];
    [cs addObject:[headerImgView.widthAnchor constraintEqualToConstant:40]];
    [cs addObject:[headerImgView.heightAnchor constraintEqualToConstant:40]];
    [cs addObject:[hostView.leadingAnchor constraintEqualToAnchor:headerImgView.trailingAnchor constant:9]];
    [cs addObject:[hostView.topAnchor constraintEqualToAnchor:rootView.topAnchor]];
    [cs addObject:[hostView.widthAnchor constraintEqualToConstant:hostWidth]];
    [cs addObject:[hostView.heightAnchor constraintEqualToConstant:hostHeight]];
    [cs addObject:[hostView.bottomAnchor constraintEqualToAnchor:rootView.bottomAnchor constant:-hostInset]];
    if (!fallback) {
        // What ApplyBadge looks for: rootView.bottom == contentView.bottom.
        [cs addObject:[rootView.bottomAnchor constraintEqualToAnchor:content.bottomAnchor]];
    }
    [NSLayoutConstraint activateConstraints:cs];
}

@end

static CGFloat RunScenario(UIView *stage, NSString *name, BOOL isPhoto, BOOL fallback, BOOL hasAction,
                           NSString *symbol, NSString *text, CGFloat y) {
    MockCell *cell = [[MockCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:nil];
    cell.frame = CGRectMake(0, y, stage.bounds.size.width, 215);
    cell.backgroundColor = UIColor.systemBackgroundColor;
    [stage addSubview:cell];
    [cell buildPhoto:isPhoto fallback:fallback];
    [cell layoutIfNeeded];

    NSString *msgId = name;
    NSString *actionText = hasAction ? @"查看原图" : nil;
    QingRecallLineAction action = hasAction ? QingRecallLineActionShowOriginal : QingRecallLineActionNone;
    UILabel *label = objc_getAssociatedObject(cell, &kQingRecallBadgeKey);
#include "install.inc"
    // The table sizes a row as content + the reserved status-line height.
    cell.frame = CGRectMake(0, y, stage.bounds.size.width, 10.0 + cell->hostHeight + cell->hostInset + kQingRecallFooterHeight);
    [cell setNeedsLayout];
    [cell layoutIfNeeded];

    UIView *host = isPhoto ? cell->photo : cell->bubble;
    CGRect lf = [label convertRect:label.bounds toView:cell];
    CGRect hf = [host convertRect:host.bounds toView:cell];
    CGSize intrinsic = label.intrinsicContentSize;
    CGSize fitting = [label sizeThatFits:CGSizeMake(CGFLOAT_MAX, CGFLOAT_MAX)];
    printf("REPORT name=%s intrinsic=%.1fx%.1f sizeThatFits=%.1fx%.1f label=x%.1f y%.1f w%.1f h%.1f "
           "host=(x%.1f y%.1f w%.1f h%.1f) gap=%.1f labelLeadingMinusHostLeading=%.1f ambiguous=%d\n",
           name.UTF8String, intrinsic.width, intrinsic.height, fitting.width, fitting.height,
           lf.origin.x, lf.origin.y, lf.size.width, lf.size.height,
           hf.origin.x, hf.origin.y, hf.size.width, hf.size.height,
           lf.origin.y - CGRectGetMaxY(hf), lf.origin.x - hf.origin.x,
           [cell hasAmbiguousLayout] ? 1 : 0);
    return CGRectGetMaxY(cell.frame) - y;
}

@interface SceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (nonatomic, strong) UIWindow *window;
@end

@implementation SceneDelegate

- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)connectionOptions {
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    UIViewController *controller = [UIViewController new];
    controller.view.backgroundColor = UIColor.systemBackgroundColor;
    self.window.rootViewController = controller;
    [self.window makeKeyAndVisible];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1.5 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        [self runTest];
    });
}

- (void)runTest {
    UIView *stage = self.window.rootViewController.view;
    CGFloat y = 24;
    y += RunScenario(stage, @"photo-recalled", YES, NO, YES, @"arrow.uturn.backward", @"已拦截撤回", y) + 14;
    y += RunScenario(stage, @"photo-flash", YES, NO, YES, @"bolt.fill", @"闪照原图", y) + 14;
    y += RunScenario(stage, @"text-recalled", NO, NO, NO, @"arrow.uturn.backward", @"已拦截撤回", y) + 14;
    y += RunScenario(stage, @"photo-fallback", YES, YES, YES, @"arrow.uturn.backward", @"已拦截撤回", y) + 14;
    y += RunScenario(stage, @"photo-loading", YES, NO, NO, @"arrow.uturn.backward", @"已拦截撤回 · 正在获取原图…", y) + 14;
    printf("REPORT stage height=%.1f used=%.1f\n", stage.bounds.size.height, y);
    [stage layoutIfNeeded];
    [self render:@"light"];
    fflush(stdout);
    // Trait change and the second snapshot must not share one run-loop turn:
    // drawViewHierarchyInRect:afterScreenUpdates:YES hangs right after an
    // interface-style switch.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1.0 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        [self.window setOverrideUserInterfaceStyle:UIUserInterfaceStyleDark];
    });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(2.5 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        [self render:@"dark"];
        fflush(stdout);
        exit(0);
    });
}

- (void)render:(NSString *)name {
    UIView *stage = self.window.rootViewController.view;
    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:stage.bounds.size];
    UIImage *image = [renderer imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
        [stage drawViewHierarchyInRect:stage.bounds afterScreenUpdates:YES];
    }];
    NSString *encoded = [UIImagePNGRepresentation(image) base64EncodedStringWithOptions:0];
    printf("@@%s@@%s\n@@END@@\n", name.UTF8String, encoded.UTF8String);
}

@end

@interface Delegate : UIResponder <UIApplicationDelegate>
@end

@implementation Delegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)launchOptions {
    return YES;
}
@end

int main(int argc, char *argv[]) {
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        // Never hang the harness: give up after 20 s.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(20.0 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            printf("@@WATCHDOG@@\n");
            fflush(stdout);
            exit(2);
        });
        return UIApplicationMain(argc, argv, nil, @"Delegate");
    }
}
