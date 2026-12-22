#import "HookHongguoDylib.h"
#import <UIKit/UIKit.h>
#import <objc/runtime.h>

static char limitKey, hookedKey, loggedKey;
static char creditKey;

static UILabel *buildCredit(UIScrollView *scroll, CGFloat y) {
    UILabel *label = objc_getAssociatedObject(scroll, &creditKey);
    if (!label) {
        // Keep the compiler's local wall time even if the device changes time zones.
        NSArray *months = [@"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec" componentsSeparatedByString:@" "];
        NSString *date = @__DATE__;
        NSUInteger month = [months indexOfObject:[date substringToIndex:3]] + 1;
        NSInteger day = [[date substringWithRange:NSMakeRange(4, 2)] integerValue];
        NSString *stamp = [NSString stringWithFormat:@"%@年%02lu月%02ld日 %@",
                           [date substringFromIndex:7], (unsigned long)month, (long)day, @__TIME__];
        label = [UILabel new];
        label.numberOfLines = 2;
        label.textAlignment = NSTextAlignmentCenter;
        label.textColor = UIColor.secondaryLabelColor;
        label.font = [UIFont systemFontOfSize:13];
        label.autoresizingMask = UIViewAutoresizingFlexibleWidth;
        label.text = [@"Made by Bear\n" stringByAppendingString:stamp];
        objc_setAssociatedObject(scroll, &creditKey, label, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        NSLog(@"[HookHongguo] 插件生成时间 %@", stamp);
    }
    label.hidden = NO;
    label.frame = CGRectMake(0, y, CGRectGetWidth(scroll.bounds), 72);
    return label;
}

static BOOL supportText(NSString *s) {
    if (!s.length || s.length > 150) return NO;
    for (NSString *marker in @[@"apt.mjh.im", @"@junhongdev", @"hongguo.goforit.si",
                               @"通过 PingMe 向我反馈", @"添加越狱源", @"关注tg频道"]) {
        if ([s localizedCaseInsensitiveContainsString:marker]) return YES;
    }
    return NO;
}

static BOOL containsSupport(UIView *v) {
    if ([v isKindOfClass:UILabel.class] && supportText(((UILabel *)v).text)) return YES;
    if ([v isKindOfClass:UITextView.class] && supportText(((UITextView *)v).text)) return YES;
    for (UIView *child in v.subviews) if (containsSupport(child)) return YES;
    return NO;
}

// Keep UIKit's row indexing intact by excluding only the final section.
static void trimTable(UITableView *table) {
    if (!table.window || objc_getAssociatedObject(table, &limitKey)) return;
    NSInteger last = table.numberOfSections - 1;
    if (last < 1) return;
    BOOL found = NO;
    if (!objc_getAssociatedObject(table, &loggedKey)) {
        objc_setAssociatedObject(table, &loggedKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        NSLog(@"[HookHongguo] 列表 %@ 数据源 %@ 分组数 %ld 最后一组行数 %ld",
              table, table.dataSource, (long)(last + 1), (long)[table numberOfRowsInSection:last]);
    }
    for (NSIndexPath *path in table.indexPathsForVisibleRows) {
        if (path.section == last && containsSupport([table cellForRowAtIndexPath:path])) {
            found = YES;
            break;
        }
    }
    if (!found && [table.dataSource respondsToSelector:@selector(tableView:titleForHeaderInSection:)]) {
        found = [[table.dataSource tableView:table titleForHeaderInSection:last] isEqualToString:@"关于与支持"];
    }
    if (!found) {
        UITableViewHeaderFooterView *header = [table headerViewForSection:last];
        id content = [header isKindOfClass:UITableViewHeaderFooterView.class] ? header.contentConfiguration : nil;
        if (header) {
            NSMutableArray<UIView *> *views = [NSMutableArray arrayWithObject:header];
            while (views.count && !found) {
                UIView *view = views.lastObject;
                [views removeLastObject];
                found = [view isKindOfClass:UILabel.class] && [((UILabel *)view).text isEqualToString:@"关于与支持"];
                [views addObjectsFromArray:view.subviews];
            }
        }
        if (!found && [content isKindOfClass:UIListContentConfiguration.class]) {
            found = [[(UIListContentConfiguration *)content text] isEqualToString:@"关于与支持"];
        }
    }
    if (!found) return;
    id source = table.dataSource;
    if (!source) return;
    Class cls = object_getClass(source);
    SEL sel = @selector(numberOfSectionsInTableView:);
    Method method = class_getInstanceMethod(cls, sel);
    if (!method) return;
    if (!objc_getAssociatedObject(cls, &hookedKey)) {
        NSInteger (*original)(id, SEL, UITableView *) = (void *)method_getImplementation(method);
        IMP replacement = imp_implementationWithBlock(^NSInteger(id obj, UITableView *t) {
            NSInteger count = original(obj, sel, t);
            NSNumber *limit = objc_getAssociatedObject(t, &limitKey);
            return limit && count == limit.integerValue + 1 ? count - 1 : count;
        });
        class_replaceMethod(cls, sel, replacement, method_getTypeEncoding(method));
        objc_setAssociatedObject(cls, &hookedKey, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    objc_setAssociatedObject(table, &limitKey, @(last), OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    dispatch_async(dispatch_get_main_queue(), ^{
        if (table.dataSource != source) {
            objc_setAssociatedObject(table, &limitKey, nil, OBJC_ASSOCIATION_ASSIGN);
            return;
        }
        table.tableFooterView = buildCredit(table, 0);
        [table reloadData];
        NSLog(@"[HookHongguo] 已移除关于与支持分组 %ld 并更新页脚", (long)last);
    });
}

// Some layouts render the settings cards directly inside a scroll view.
static void trimCards(UILabel *label) {
    if (!label.window || !supportText(label.text)) return;
    UIView *card = label;
    while (card.superview && ![card.superview isKindOfClass:UIScrollView.class]) {
        if ([card isKindOfClass:UITableViewCell.class]) return;
        card = card.superview;
    }
    UIScrollView *scroll = (UIScrollView *)card.superview;
    if (!scroll || [scroll isKindOfClass:UITableView.class] || [scroll isKindOfClass:UICollectionView.class]) return;
    NSMutableArray *pending = [NSMutableArray arrayWithObject:scroll];
    UILabel *header = nil;
    while (pending.count) {
        UIView *v = pending.lastObject;
        [pending removeLastObject];
        if ([v isKindOfClass:UILabel.class] && [((UILabel *)v).text isEqualToString:@"关于与支持"]) {
            header = (UILabel *)v;
            break;
        }
        [pending addObjectsFromArray:v.subviews];
    }
    if (!header) return;
    CGFloat y = CGRectGetMinY([header convertRect:header.bounds toView:scroll]);
    if (y <= 0 || y >= CGRectGetMinY([label convertRect:label.bounds toView:scroll])) return;
    [pending removeAllObjects];
    [pending addObjectsFromArray:scroll.subviews];
    while (pending.count) {
        UIView *v = pending.lastObject;
        [pending removeLastObject];
        CGRect rect = [v convertRect:v.bounds toView:scroll];
        if (CGRectGetMinY(rect) >= y - 1) v.hidden = YES;
        else if (CGRectGetMaxY(rect) > y) [pending addObjectsFromArray:v.subviews];
    }
    UILabel *credit = buildCredit(scroll, y);
    if (credit.superview != scroll) [scroll addSubview:credit];
    scroll.contentSize = CGSizeMake(scroll.contentSize.width, CGRectGetMaxY(credit.frame));
    NSLog(@"[HookHongguo] 已隐藏自定义滚动页关于与支持区域，起点 %f", y);
}

static BOOL hasAboutFooter(UIView *view) {
    if (!view) return NO;
    if ([view isKindOfClass:UITextView.class] &&
        [((UITextView *)view).delegate isKindOfClass:NSClassFromString(@"HGAboutFooterLink")]) return YES;
    for (UIView *child in view.subviews) if (hasAboutFooter(child)) return YES;
    return NO;
}

static BOOL isPurifyPage(UIViewController *vc) {
    if ([vc.title containsString:@"红果净化"] ||
        [vc.navigationItem.title containsString:@"红果净化"]) return YES;
    UIView *title = vc.navigationItem.titleView;
    if ([title isKindOfClass:UILabel.class] &&
        [((UILabel *)title).text containsString:@"红果净化"]) return YES;
    if (![vc isKindOfClass:UITableViewController.class]) return NO;
    UIView *footer = ((UITableViewController *)vc).tableView.tableFooterView;
    return hasAboutFooter(footer) || (footer && footer == objc_getAssociatedObject(((UITableViewController *)vc).tableView, &creditKey));
}

static void trimPurifyCredit(UIView *view) {
    if (view.hidden) return;
    NSString *text = nil;
    if ([view isKindOfClass:UILabel.class]) text = ((UILabel *)view).text;
    else if ([view isKindOfClass:UITextView.class]) text = ((UITextView *)view).text;
    if (!text.length || text.length > 200) return;
    text = [text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (![text.lowercaseString hasPrefix:@"made with"]) return;
    view.hidden = YES;
    NSLog(@"[HookHongguo] 已隐藏红果净化页署名 %@", text);
}

// Only observe tables belonging to a recognized settings page. UIKit creates
// the last section's cells lazily, sometimes long after viewDidAppear:.
static char observerKey;
@interface HGPurifyTableObserver : NSObject
@property(nonatomic, weak) UITableView *table;
@property(nonatomic, weak) UIViewController *page;
@property(nonatomic) BOOL pending;
@end

@implementation HGPurifyTableObserver
- (void)observeValueForKeyPath:(NSString *)path ofObject:(id)object
                        change:(NSDictionary *)change context:(void *)context {
    if (context != &observerKey) {
        [super observeValueForKeyPath:path ofObject:object change:change context:context];
        return;
    }
    if (self.pending || !self.table.window) return;
    self.pending = YES;
    dispatch_async(dispatch_get_main_queue(), ^{
        self.pending = NO;
        UITableView *table = self.table;
        UIView *root = self.page.viewIfLoaded;
        if (!root || !table.window || ![table isDescendantOfView:root]) return;
        trimTable(table);
        if (objc_getAssociatedObject(table, &limitKey)) {
            [table removeObserver:self forKeyPath:@"contentOffset" context:&observerKey];
            objc_setAssociatedObject(table, &observerKey, nil, OBJC_ASSOCIATION_ASSIGN);
        }
    });
}
@end

static void filterPage(UIViewController *page, UIView *view) {
    if (!view || view.hidden) return;
    // Do not descend into an embedded child controller's page.
    if (view != page.viewIfLoaded && [view.nextResponder isKindOfClass:UIViewController.class]) return;
    if ([view isKindOfClass:UITableView.class]) {
        UITableView *table = (UITableView *)view;
        if (hasAboutFooter(table.tableFooterView)) table.tableFooterView = buildCredit(table, 0);
        trimTable(table);
        if (!objc_getAssociatedObject(table, &limitKey) && !objc_getAssociatedObject(table, &observerKey)) {
            HGPurifyTableObserver *observer = [HGPurifyTableObserver new];
            observer.table = table;
            observer.page = page;
            objc_setAssociatedObject(table, &observerKey, observer, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            [table addObserver:observer forKeyPath:@"contentOffset" options:0 context:&observerKey];
        }
    }
    trimPurifyCredit(view);
    if ([view isKindOfClass:UILabel.class]) trimCards((UILabel *)view);
    for (UIView *child in view.subviews) filterPage(page, child);
}

__attribute__((constructor)) static void monkeyDevEntry(void) {
    dispatch_async(dispatch_get_main_queue(), ^{
        SEL appeared = @selector(viewDidAppear:);
        Method method = class_getInstanceMethod(UIViewController.class, appeared);
        void (*original)(id, SEL, BOOL) = (void *)method_getImplementation(method);
        class_replaceMethod(UIViewController.class, appeared, imp_implementationWithBlock(^(UIViewController *vc, BOOL animated) {
            original(vc, appeared, animated);
            if (!isPurifyPage(vc)) return;
            dispatch_async(dispatch_get_main_queue(), ^{
                if (!vc.viewIfLoaded.window) return;
                NSLog(@"[HookHongguo] 进入红果净化页 %@", vc);
                filterPage(vc, vc.viewIfLoaded);
            });
        }), method_getTypeEncoding(method));
        NSLog(@"[HookHongguo] 已加载红果净化页过滤器");
    });
}
