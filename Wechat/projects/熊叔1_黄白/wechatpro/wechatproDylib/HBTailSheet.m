#import "HBTailSheet.h"
#import "HBTailCatalog.h"

// 底部弹起的小尾巴选择器，高度是屏幕的一半，做在单独一个窗口里（不动微信自己的页面层级）。
// 最上面一行是「取消」、标题、「确定」。内容区第一行是「搜索 / 输入」切换和一个输入框，下面是列表（常用的在前，其余按名称）。
// 「搜索」：输入框里敲几个字，列表按应用名或 AppID 筛；点一行就选它，面板收起、存进设置。
// 「输入」：输入框里就是要用的 AppID，自己敲，点「确定」（或键盘上的「完成」）存进去；也可以点列表里的一行。
// 列表里打勾的是现在设置里的那个。键盘弹出来时面板挪到键盘上面；点暗处、往下拖顶上的横条或点「取消」放弃。

static const CGFloat kHBTailSideMargin = 16;
static const CGFloat kHBTailHeaderHeight = 72;      // 顶上那道横条 20 + 标题那一行 52
static const CGFloat kHBTailFieldHeight = 36;
static const CGFloat kHBTailRowHeight = 50;
static const CGFloat kHBTailSectionHeight = 28;
static NSString *const kHBTailCell = @"cell";
static NSString *const kHBTailCommonTitle = @"常用";
static NSString *const kHBTailOtherTitle = @"全部";

static UIWindow *gHBTailWindow;                // 选择器自己的窗口，开着的时候不是 nil
static UIWindow *gHBTailPreviousKeyWindow;     // 弹出来之前那个 key window，收起时还给它

static UIColor *HBTailGreen(void) {
    return [UIColor colorWithRed:0.078 green:0.690 blue:0.376 alpha:1];
}

NSArray<UIWindow *> *HBTailAppWindows(void) {
    NSMutableArray<UIWindow *> *windows = [NSMutableArray array];
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
        if (![scene isKindOfClass:UIWindowScene.class]) continue;
        for (UIWindow *window in ((UIWindowScene *)scene).windows) {
            if (window != gHBTailWindow) [windows addObject:window];
        }
    }
    return windows;
}

UIWindow *HBTailAppKeyWindow(void) {
    for (UIWindow *window in HBTailAppWindows()) {
        if (window.isKeyWindow) return window;
    }
    return nil;
}

// 搜名字用的两串：拼音和拼音首字母（「网易云音乐」→ wangyiyunyinyue、wyyy），这样用拼音键盘只敲字母也能搜到。
static NSArray<NSString *> *HBTailSearchKeys(NSString *name) {
    NSMutableString *pinyin = [name mutableCopy];
    CFStringTransform((CFMutableStringRef)pinyin, NULL, kCFStringTransformMandarinLatin, NO);
    CFStringTransform((CFMutableStringRef)pinyin, NULL, kCFStringTransformStripDiacritics, NO);
    NSMutableString *initials = [NSMutableString string];
    for (NSString *word in [pinyin componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]) {
        if (word.length) [initials appendString:[word substringToIndex:1]];
    }
    [pinyin replaceOccurrencesOfString:@" " withString:@"" options:0 range:NSMakeRange(0, pinyin.length)];
    return @[[pinyin lowercaseString], initials.lowercaseString];
}

// 列表里的一行：左边是名字，右边是 AppID。
@interface HBTailSheetCell : UITableViewCell
@property (nonatomic, strong) UILabel *nameLabel;
@property (nonatomic, strong) UILabel *appidLabel;
@end

@implementation HBTailSheetCell
- (instancetype)initWithStyle:(UITableViewCellStyle)style reuseIdentifier:(NSString *)reuseIdentifier {
    if ((self = [super initWithStyle:style reuseIdentifier:reuseIdentifier])) {
        self.backgroundColor = UIColor.clearColor;
        self.contentView.layoutMargins = UIEdgeInsetsMake(0, kHBTailSideMargin, 0, 4);
        self.tintColor = HBTailGreen();
        _nameLabel = [[UILabel alloc] init];
        _nameLabel.font = [UIFont systemFontOfSize:17];
        _nameLabel.textColor = UIColor.labelColor;
        _nameLabel.lineBreakMode = NSLineBreakByTruncatingMiddle;
        [_nameLabel setContentCompressionResistancePriority:UILayoutPriorityDefaultLow forAxis:UILayoutConstraintAxisHorizontal];
        _appidLabel = [[UILabel alloc] init];
        _appidLabel.font = [UIFont monospacedDigitSystemFontOfSize:13 weight:UIFontWeightRegular];
        _appidLabel.textColor = UIColor.secondaryLabelColor;
        _appidLabel.textAlignment = NSTextAlignmentRight;
        [_appidLabel setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
        [_appidLabel setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
        [self.contentView addSubview:_nameLabel];
        [self.contentView addSubview:_appidLabel];
        _nameLabel.translatesAutoresizingMaskIntoConstraints = NO;
        _appidLabel.translatesAutoresizingMaskIntoConstraints = NO;
        UILayoutGuide *margins = self.contentView.layoutMarginsGuide;
        [NSLayoutConstraint activateConstraints:@[
            [_nameLabel.leadingAnchor constraintEqualToAnchor:margins.leadingAnchor],
            [_nameLabel.centerYAnchor constraintEqualToAnchor:self.contentView.centerYAnchor],
            [_appidLabel.leadingAnchor constraintGreaterThanOrEqualToAnchor:_nameLabel.trailingAnchor constant:10],
            [_appidLabel.trailingAnchor constraintEqualToAnchor:margins.trailingAnchor],
            [_appidLabel.centerYAnchor constraintEqualToAnchor:self.contentView.centerYAnchor],
        ]];
    }
    return self;
}
@end

@interface HBTailSheetViewController : UIViewController <UITableViewDataSource, UITableViewDelegate, UITextFieldDelegate>
- (instancetype)initWithTitle:(NSString *)title current:(NSString *)current onConfirm:(void (^)(NSString *appid))onConfirm;
@end

@interface HBTailSheetViewController ()
@property (nonatomic, copy) NSString *titleText;
@property (nonatomic, copy) NSString *initial;
@property (nonatomic, copy) NSString *value;                 // 现在设置里的那个，列表里给它打勾
@property (nonatomic, copy) void (^onConfirm)(NSString *appid);
@end

@implementation HBTailSheetViewController {
    UIView *_dim;
    UIView *_panel;
    UISegmentedControl *_segment;
    UITextField *_field;
    UITableView *_table;
    UILabel *_emptyLabel;
    NSLayoutConstraint *_panelBottom;
    NSLayoutConstraint *_panelHeight;
    NSArray<HBTailCatalogEntry *> *_common;
    NSArray<HBTailCatalogEntry *> *_others;
    NSArray<NSArray<HBTailCatalogEntry *> *> *_sections;     // 列表里现在显示的几段
    NSArray<NSString *> *_sectionTitles;
    NSDictionary<NSString *, NSArray<NSString *> *> *_searchKeys;     // AppID → 拼音、拼音首字母
    BOOL _searching;         // 现在选的是「搜索」那一段
    BOOL _dismissing;
    CGFloat _keyboardInset;       // 键盘占掉的高度（键盘收起时是 0）
}

- (instancetype)initWithTitle:(NSString *)title current:(NSString *)current onConfirm:(void (^)(NSString *appid))onConfirm {
    if ((self = [super initWithNibName:nil bundle:nil])) {
        self.titleText = title;
        self.initial = current ?: @"";
        self.onConfirm = onConfirm;
        _common = HBTailCatalogCommon();
        _others = HBTailCatalogOthers();
        NSMutableDictionary *keys = [NSMutableDictionary dictionaryWithCapacity:_common.count + _others.count];
        for (NSArray<HBTailCatalogEntry *> *group in @[_common, _others]) {
            for (HBTailCatalogEntry *entry in group) keys[entry.appid] = HBTailSearchKeys(entry.name);
        }
        _searchKeys = keys;
    }
    return self;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor = UIColor.clearColor;

    _dim = [[UIView alloc] init];
    _dim.backgroundColor = [UIColor.blackColor colorWithAlphaComponent:0.45];
    _dim.frame = self.view.bounds;
    _dim.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _dim.alpha = 0;
    [_dim addGestureRecognizer:[[UITapGestureRecognizer alloc] initWithTarget:self action:@selector(dimTapped)]];
    [self.view addSubview:_dim];

    _panel = [[UIView alloc] init];
    _panel.backgroundColor = UIColor.systemBackgroundColor;
    _panel.layer.cornerRadius = 16;
    _panel.layer.cornerCurve = kCACornerCurveContinuous;
    _panel.layer.maskedCorners = kCALayerMinXMinYCorner | kCALayerMaxXMinYCorner;
    [self.view addSubview:_panel];

    UIView *grabber = [[UIView alloc] init];
    grabber.backgroundColor = UIColor.separatorColor;
    grabber.layer.cornerRadius = 2.5;
    [_panel addSubview:grabber];

    UIView *header = [[UIView alloc] init];
    [header addGestureRecognizer:[[UIPanGestureRecognizer alloc] initWithTarget:self action:@selector(headerPan:)]];
    [_panel addSubview:header];

    UILabel *titleLabel = [[UILabel alloc] init];
    titleLabel.text = self.titleText;
    titleLabel.font = [UIFont systemFontOfSize:17 weight:UIFontWeightSemibold];
    titleLabel.textColor = UIColor.labelColor;
    titleLabel.textAlignment = NSTextAlignmentCenter;
    [header addSubview:titleLabel];

    UIButton *cancelButton = [UIButton buttonWithType:UIButtonTypeSystem];
    [cancelButton setTitle:@"取消" forState:UIControlStateNormal];
    cancelButton.titleLabel.font = [UIFont systemFontOfSize:17];
    [cancelButton addTarget:self action:@selector(cancelTapped) forControlEvents:UIControlEventTouchUpInside];
    [header addSubview:cancelButton];

    UIButton *confirmButton = [UIButton buttonWithType:UIButtonTypeSystem];
    [confirmButton setTitle:@"确定" forState:UIControlStateNormal];
    confirmButton.titleLabel.font = [UIFont systemFontOfSize:17 weight:UIFontWeightSemibold];
    [confirmButton setTitleColor:HBTailGreen() forState:UIControlStateNormal];
    [confirmButton addTarget:self action:@selector(confirmTapped) forControlEvents:UIControlEventTouchUpInside];
    [header addSubview:confirmButton];

    _segment = [[UISegmentedControl alloc] initWithItems:@[@"搜索", @"输入"]];
    _segment.selectedSegmentIndex = 0;
    [_segment addTarget:self action:@selector(segmentChanged) forControlEvents:UIControlEventValueChanged];
    [_panel addSubview:_segment];

    _field = [[UITextField alloc] init];
    _field.borderStyle = UITextBorderStyleRoundedRect;
    _field.font = [UIFont monospacedDigitSystemFontOfSize:16 weight:UIFontWeightRegular];
    _field.textColor = UIColor.labelColor;
    _field.clearButtonMode = UITextFieldViewModeWhileEditing;
    _field.autocapitalizationType = UITextAutocapitalizationTypeNone;
    _field.smartQuotesType = UITextSmartQuotesTypeNo;
    _field.smartDashesType = UITextSmartDashesTypeNo;
    _field.smartInsertDeleteType = UITextSmartInsertDeleteTypeNo;
    _field.delegate = self;
    [_field addTarget:self action:@selector(fieldChanged) forControlEvents:UIControlEventEditingChanged];
    [_panel addSubview:_field];

    _table = [[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStylePlain];
    _table.dataSource = self;
    _table.delegate = self;
    _table.rowHeight = kHBTailRowHeight;
    _table.separatorInset = UIEdgeInsetsMake(0, kHBTailSideMargin, 0, 0);
    _table.backgroundColor = UIColor.clearColor;
    _table.keyboardDismissMode = UIScrollViewKeyboardDismissModeOnDrag;
    [_table registerClass:HBTailSheetCell.class forCellReuseIdentifier:kHBTailCell];
    [_panel addSubview:_table];

    UIView *emptyBackground = [[UIView alloc] init];
    _emptyLabel = [[UILabel alloc] init];
    _emptyLabel.text = @"没有匹配的应用";
    _emptyLabel.font = [UIFont systemFontOfSize:15];
    _emptyLabel.textColor = UIColor.secondaryLabelColor;
    _emptyLabel.textAlignment = NSTextAlignmentCenter;
    [emptyBackground addSubview:_emptyLabel];
    _table.backgroundView = emptyBackground;

    for (UIView *view in @[_panel, grabber, header, titleLabel, cancelButton, confirmButton, _segment, _field, _table, _emptyLabel]) view.translatesAutoresizingMaskIntoConstraints = NO;

    _panelBottom = [_panel.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor];
    _panelHeight = [_panel.heightAnchor constraintEqualToConstant:0];
    _panelHeight.priority = UILayoutPriorityDefaultHigh;
    [NSLayoutConstraint activateConstraints:@[
        [_panel.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [_panel.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        _panelBottom,
        _panelHeight,
        // 键盘弹出来、面板挪上去以后不能顶出屏幕
        [_panel.topAnchor constraintGreaterThanOrEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor constant:8],

        [grabber.topAnchor constraintEqualToAnchor:_panel.topAnchor constant:8],
        [grabber.centerXAnchor constraintEqualToAnchor:_panel.centerXAnchor],
        [grabber.widthAnchor constraintEqualToConstant:36],
        [grabber.heightAnchor constraintEqualToConstant:5],

        [header.topAnchor constraintEqualToAnchor:_panel.topAnchor],
        [header.leadingAnchor constraintEqualToAnchor:_panel.leadingAnchor],
        [header.trailingAnchor constraintEqualToAnchor:_panel.trailingAnchor],
        [header.heightAnchor constraintEqualToConstant:kHBTailHeaderHeight],
        [titleLabel.centerXAnchor constraintEqualToAnchor:header.centerXAnchor],
        [titleLabel.centerYAnchor constraintEqualToAnchor:header.centerYAnchor constant:10],
        [cancelButton.leadingAnchor constraintEqualToAnchor:header.leadingAnchor constant:kHBTailSideMargin],
        [cancelButton.centerYAnchor constraintEqualToAnchor:header.centerYAnchor constant:10],
        [confirmButton.trailingAnchor constraintEqualToAnchor:header.trailingAnchor constant:-kHBTailSideMargin],
        [confirmButton.centerYAnchor constraintEqualToAnchor:header.centerYAnchor constant:10],
        [titleLabel.leadingAnchor constraintGreaterThanOrEqualToAnchor:cancelButton.trailingAnchor constant:8],
        [titleLabel.trailingAnchor constraintLessThanOrEqualToAnchor:confirmButton.leadingAnchor constant:-8],

        [_segment.leadingAnchor constraintEqualToAnchor:_panel.leadingAnchor constant:kHBTailSideMargin],
        [_segment.topAnchor constraintEqualToAnchor:header.bottomAnchor],
        [_segment.widthAnchor constraintEqualToConstant:128],
        [_segment.heightAnchor constraintEqualToConstant:32],
        [_segment.centerYAnchor constraintEqualToAnchor:_field.centerYAnchor],

        [_field.leadingAnchor constraintEqualToAnchor:_segment.trailingAnchor constant:8],
        [_field.trailingAnchor constraintEqualToAnchor:_panel.trailingAnchor constant:-kHBTailSideMargin],
        [_field.topAnchor constraintEqualToAnchor:header.bottomAnchor],
        [_field.heightAnchor constraintEqualToConstant:kHBTailFieldHeight],

        [_table.topAnchor constraintEqualToAnchor:_field.bottomAnchor constant:8],
        [_table.leadingAnchor constraintEqualToAnchor:_panel.leadingAnchor],
        [_table.trailingAnchor constraintEqualToAnchor:_panel.trailingAnchor],
        [_table.bottomAnchor constraintEqualToAnchor:_panel.bottomAnchor],

        [_emptyLabel.centerXAnchor constraintEqualToAnchor:emptyBackground.centerXAnchor],
        [_emptyLabel.centerYAnchor constraintEqualToAnchor:emptyBackground.centerYAnchor],
    ]];
}

// 状态栏跟着弹出来之前那个页面走，不因为多了这个窗口而变样。
- (UIViewController *)previousRoot {
    return gHBTailPreviousKeyWindow.rootViewController;
}
- (UIStatusBarStyle)preferredStatusBarStyle {
    UIViewController *previous = self.previousRoot;
    return previous ? previous.preferredStatusBarStyle : [super preferredStatusBarStyle];
}
- (BOOL)prefersStatusBarHidden {
    UIViewController *previous = self.previousRoot;
    return previous ? previous.prefersStatusBarHidden : [super prefersStatusBarHidden];
}
- (UIStatusBarAnimation)preferredStatusBarUpdateAnimation {
    return UIStatusBarAnimationNone;
}
- (UIInterfaceOrientationMask)supportedInterfaceOrientations {
    UIViewController *previous = self.previousRoot;
    UIInterfaceOrientationMask mask = previous ? previous.supportedInterfaceOrientations : 0;
    return mask ?: UIInterfaceOrientationMaskAllButUpsideDown;
}
- (BOOL)prefersHomeIndicatorAutoHidden {
    UIViewController *previous = self.previousRoot;
    return previous ? previous.prefersHomeIndicatorAutoHidden : [super prefersHomeIndicatorAutoHidden];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(keyboardWillChangeFrame:)
                                               name:UIKeyboardWillChangeFrameNotification object:nil];
    self.value = self.initial;
    [self applyMode];
    _panelHeight.constant = round(CGRectGetHeight(self.view.bounds) * 0.5);
    [self.view layoutIfNeeded];
    [self updateTableInsets];
    // 先把面板放到屏幕底下，等它出现再滑上来
    _panel.transform = CGAffineTransformMakeTranslation(0, _panelHeight.constant + self.view.safeAreaInsets.bottom);
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [UIView animateWithDuration:0.35 delay:0 options:UIViewAnimationOptionCurveEaseOut animations:^{
        self->_panel.transform = CGAffineTransformIdentity;
        self->_dim.alpha = 1;
    } completion:nil];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    // 面板高度是屏幕的一半；键盘在的时候由上面那条「不能顶出屏幕」把它压矮
    CGFloat height = round(CGRectGetHeight(self.view.bounds) * 0.5);
    if (height > 0 && _panelHeight.constant != height) _panelHeight.constant = height;
}

- (void)viewSafeAreaInsetsDidChange {
    [super viewSafeAreaInsetsDidChange];
    [self updateTableInsets];
}

// 列表底下留白：平时让开底部那道横条，键盘弹出来时面板贴着键盘，留一点就行。
- (void)updateTableInsets {
    CGFloat bottom = _keyboardInset > 0 ? 8 : self.view.safeAreaInsets.bottom + 8;
    _table.contentInset = UIEdgeInsetsMake(0, 0, bottom, 0);
    _table.verticalScrollIndicatorInsets = UIEdgeInsetsMake(0, 0, bottom, 0);
}

#pragma mark - 搜索 / 输入

// 两段共用一个输入框，含义不一样：「搜索」里是要找的字；「输入」里就是要存的 AppID。
- (void)applyMode {
    _searching = _segment.selectedSegmentIndex == 0;
    if (_searching) {
        _field.text = nil;
        _field.placeholder = @"搜应用名或 AppID";
        _field.keyboardType = UIKeyboardTypeDefault;
        _field.returnKeyType = UIReturnKeySearch;
        _field.autocorrectionType = UITextAutocorrectionTypeDefault;
        _field.spellCheckingType = UITextSpellCheckingTypeDefault;
        _field.textContentType = nil;
    } else {
        _field.text = self.value;
        _field.placeholder = @"输入 AppID（wx 开头）";
        _field.keyboardType = UIKeyboardTypeASCIICapable;
        _field.returnKeyType = UIReturnKeyDone;
        _field.autocorrectionType = UITextAutocorrectionTypeNo;
        _field.spellCheckingType = UITextSpellCheckingTypeNo;
        _field.textContentType = UITextContentTypeOneTimeCode;      // 借它关掉输入框上方的联想条
    }
    [_field reloadInputViews];
    [self reloadTable];
}

- (void)segmentChanged {
    [self applyMode];
    if (!_searching) [_field becomeFirstResponder];     // 切到「输入」就是要敲字，键盘直接出来
    [_table layoutIfNeeded];
    [_table setContentOffset:CGPointZero animated:NO];
}

- (void)fieldChanged {
    if (!_searching) self.value = _field.text ?: @"";
    [self reloadTable];
}

- (BOOL)textFieldShouldReturn:(UITextField *)textField {
    if (_searching) {
        [textField resignFirstResponder];
    } else {
        [self confirmTapped];
    }
    return YES;
}

// 按现在的方式列出内容。「搜索」时按输入框里的字筛：应用名或 AppID 里含有就算，只敲字母的话按拼音和拼音首字母算；「输入」时全列出来。
- (void)reloadTable {
    NSString *filter = [_field.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSString *letters = filter.lowercaseString;
    NSArray<HBTailCatalogEntry *> *groups[] = {_common, _others};
    NSArray<NSString *> *titles = @[kHBTailCommonTitle, kHBTailOtherTitle];
    NSMutableArray<NSArray<HBTailCatalogEntry *> *> *sections = [NSMutableArray array];
    NSMutableArray<NSString *> *sectionTitles = [NSMutableArray array];
    for (NSUInteger i = 0; i < 2; i++) {
        NSArray<HBTailCatalogEntry *> *shown = groups[i];
        if (_searching && filter.length) {
            shown = [shown filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(HBTailCatalogEntry *entry, NSDictionary *bindings) {
                if ([entry.name localizedStandardContainsString:filter] || [entry.appid localizedStandardContainsString:filter]) return YES;
                NSArray<NSString *> *keys = self->_searchKeys[entry.appid];
                return [keys[0] containsString:letters] || [keys[1] containsString:letters];
            }]];
        }
        if (!shown.count) continue;
        [sections addObject:shown];
        [sectionTitles addObject:titles[i]];
    }
    BOOL sameRows = [_sections isEqual:sections];
    _sections = sections;
    _sectionTitles = sectionTitles;
    _emptyLabel.hidden = sections.count != 0;
    if (sameRows) {
        [self refreshSelection];        // 行没变，只是打勾的位置可能变了
    } else {
        [_table reloadData];
        if (_searching) {
            [_table layoutIfNeeded];
            [_table setContentOffset:CGPointZero animated:NO];
        }
    }
}

- (HBTailCatalogEntry *)entryAtIndexPath:(NSIndexPath *)indexPath {
    NSArray<HBTailCatalogEntry *> *section = indexPath.section < (NSInteger)_sections.count ? _sections[indexPath.section] : nil;
    return section && indexPath.row < (NSInteger)section.count ? section[indexPath.row] : nil;
}

- (void)configureCell:(HBTailSheetCell *)cell atIndexPath:(NSIndexPath *)indexPath {
    HBTailCatalogEntry *entry = [self entryAtIndexPath:indexPath];
    cell.nameLabel.text = entry.name;
    cell.appidLabel.text = entry.appid;
    cell.accessoryType = [entry.appid caseInsensitiveCompare:self.value] == NSOrderedSame ? UITableViewCellAccessoryCheckmark : UITableViewCellAccessoryNone;
}

- (void)refreshSelection {
    for (NSIndexPath *path in _table.indexPathsForVisibleRows) {
        [self configureCell:(HBTailSheetCell *)[_table cellForRowAtIndexPath:path] atIndexPath:path];
    }
}

- (void)pickEntry:(HBTailCatalogEntry *)entry {
    [self dismissWithResult:entry.appid];
}

#pragma mark - 列表

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView {
    return (NSInteger)_sections.count;
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return (NSInteger)_sections[section].count;
}

- (CGFloat)tableView:(UITableView *)tableView heightForHeaderInSection:(NSInteger)section {
    return kHBTailSectionHeight;
}

- (CGFloat)tableView:(UITableView *)tableView heightForFooterInSection:(NSInteger)section {
    return 0;
}

// 段标题（「常用」「全部」）。普通样式的段标题会停在顶上，所以底下要垫一块和面板同色的底。
- (UIView *)tableView:(UITableView *)tableView viewForHeaderInSection:(NSInteger)section {
    UIView *container = [[UIView alloc] init];
    container.backgroundColor = UIColor.systemBackgroundColor;
    UILabel *label = [[UILabel alloc] init];
    label.text = section < (NSInteger)_sectionTitles.count ? _sectionTitles[section] : nil;
    label.font = [UIFont systemFontOfSize:13];
    label.textColor = UIColor.secondaryLabelColor;
    [container addSubview:label];
    label.translatesAutoresizingMaskIntoConstraints = NO;
    [NSLayoutConstraint activateConstraints:@[
        [label.leadingAnchor constraintEqualToAnchor:container.leadingAnchor constant:kHBTailSideMargin],
        [label.trailingAnchor constraintLessThanOrEqualToAnchor:container.trailingAnchor constant:-kHBTailSideMargin],
        [label.bottomAnchor constraintEqualToAnchor:container.bottomAnchor constant:-4],
    ]];
    return container;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    HBTailSheetCell *cell = [tableView dequeueReusableCellWithIdentifier:kHBTailCell forIndexPath:indexPath];
    [self configureCell:cell atIndexPath:indexPath];
    return cell;
}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    [tableView deselectRowAtIndexPath:indexPath animated:NO];
    HBTailCatalogEntry *entry = [self entryAtIndexPath:indexPath];
    if (entry) [self pickEntry:entry];
}

#pragma mark - 键盘

- (void)keyboardWillChangeFrame:(NSNotification *)notification {
    if (_dismissing) return;
    NSDictionary *info = notification.userInfo;
    NSTimeInterval duration = [info[UIKeyboardAnimationDurationUserInfoKey] doubleValue];
    UIViewAnimationOptions options = [info[UIKeyboardAnimationCurveUserInfoKey] unsignedIntegerValue] << 16;
    // 键盘的框是屏幕坐标，这个窗口就是整块屏幕，所以直接比
    CGRect keyboard = [info[UIKeyboardFrameEndUserInfoKey] CGRectValue];
    CGRect overlap = CGRectIntersection(keyboard, self.view.window.bounds);
    CGFloat inset = CGRectIsNull(overlap) || CGRectIsEmpty(overlap) ? 0 : MIN(CGRectGetHeight(overlap), CGRectGetHeight(self.view.bounds) * 0.6);
    _keyboardInset = inset;
    [UIView animateWithDuration:duration delay:0 options:options animations:^{
        self->_panelBottom.constant = -inset;       // 负数才是往上挪，挪到键盘上面
        [self updateTableInsets];
    } completion:nil];
}

#pragma mark - 取消和确定

- (void)dimTapped {
    if (_field.isFirstResponder) {
        [_field resignFirstResponder];       // 键盘开着时，点暗处只是收起键盘
    } else {
        [self cancelTapped];
    }
}

- (void)cancelTapped {
    [self dismissWithResult:nil];
}

// 「搜索」里点一行就已经存了，所以这时的「确定」只是关掉面板；「输入」里存的是输入框中的内容。
- (void)confirmTapped {
    if (_searching) {
        [self dismissWithResult:nil];
        return;
    }
    NSString *appid = [_field.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    [self dismissWithResult:appid ?: @""];
}

// 往下拖顶上那一条：拖过一段，或者甩得够快，就收起；不然弹回去。
- (void)headerPan:(UIPanGestureRecognizer *)gesture {
    CGFloat translation = [gesture translationInView:self.view].y;
    if (gesture.state == UIGestureRecognizerStateChanged) {
        CGFloat offsetY = MAX(0, translation);
        _panel.transform = CGAffineTransformMakeTranslation(0, offsetY);
        _dim.alpha = 1 - MIN(offsetY / MAX(CGRectGetHeight(_panel.bounds), 1), 0.5);
        return;
    }
    if (gesture.state != UIGestureRecognizerStateEnded && gesture.state != UIGestureRecognizerStateCancelled) return;
    CGFloat velocity = [gesture velocityInView:self.view].y;
    if (gesture.state == UIGestureRecognizerStateEnded && (translation > 80 || velocity > 800)) {
        [self dismissWithResult:nil];
        return;
    }
    [UIView animateWithDuration:0.25 delay:0 options:UIViewAnimationOptionCurveEaseOut animations:^{
        self->_panel.transform = CGAffineTransformIdentity;
        self->_dim.alpha = 1;
    } completion:nil];
}

// 收起面板；result 不是 nil 就把结果交给调用方。
- (void)dismissWithResult:(NSString *)result {
    if (_dismissing) return;
    _dismissing = YES;
    [_field resignFirstResponder];
    [NSNotificationCenter.defaultCenter removeObserver:self name:UIKeyboardWillChangeFrameNotification object:nil];
    [UIView animateWithDuration:0.25 delay:0 options:UIViewAnimationOptionCurveEaseIn animations:^{
        self->_panel.transform = CGAffineTransformMakeTranslation(0, CGRectGetHeight(self->_panel.bounds) + self.view.safeAreaInsets.bottom + self->_keyboardInset);
        self->_dim.alpha = 0;
    } completion:^(BOOL finished) {
        UIWindow *window = self.view.window;
        window.hidden = YES;
        window.rootViewController = nil;
        if (gHBTailWindow == window) gHBTailWindow = nil;
        UIWindow *previous = gHBTailPreviousKeyWindow;
        gHBTailPreviousKeyWindow = nil;
        [previous makeKeyWindow];
        if (result) self.onConfirm(result);
    }];
}

@end

void HBTailSheetPresent(NSString *title, NSString *current, void (^onConfirm)(NSString *appid)) {
    if (gHBTailWindow) return;                // 已经开着
    gHBTailPreviousKeyWindow = HBTailAppKeyWindow();
    // 面板放在微信自己的场景里（一般就是刚才那个 key window 的场景；拿不到就找正在前台的那个）
    UIWindowScene *scene = gHBTailPreviousKeyWindow.windowScene;
    if (!scene) {
        for (UIScene *candidate in UIApplication.sharedApplication.connectedScenes) {
            if ([candidate isKindOfClass:UIWindowScene.class] && candidate.activationState == UISceneActivationStateForegroundActive) {
                scene = (UIWindowScene *)candidate;
                break;
            }
        }
    }
    UIWindow *window = scene ? [[UIWindow alloc] initWithWindowScene:scene] : [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    window.windowLevel = UIWindowLevelAlert + 1;
    window.rootViewController = [[HBTailSheetViewController alloc] initWithTitle:title current:current ?: @"" onConfirm:onConfirm];
    gHBTailWindow = window;
    [window makeKeyAndVisible];
}
