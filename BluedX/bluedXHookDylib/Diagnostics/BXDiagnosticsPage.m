#import "BXDiagnosticsPage.h"
#import "BXDiagnostics.h"
#import "BXLogUpload.h"
#import <objc/runtime.h>

static void Notice(UIViewController *vc, NSString *title, NSString *message) {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"好" style:UIAlertActionStyleDefault handler:nil]];
    [vc presentViewController:alert animated:YES completion:nil];
}

static NSString *const UploadHistoryKey = @"BXDiagnosticsUploadHistory";

static NSDateFormatter *HistoryDateFormatter(void) {
    static NSDateFormatter *formatter;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        formatter = [NSDateFormatter new];
        formatter.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
        formatter.timeZone = NSTimeZone.localTimeZone;
        formatter.dateFormat = @"yyyy-MM-dd HH:mm:ss";
    });
    return formatter;
}

NSArray<NSDictionary *> *BXLoadUploadHistory(void) {
    id stored = [NSUserDefaults.standardUserDefaults objectForKey:UploadHistoryKey];
    if (![stored isKindOfClass:NSArray.class]) return @[];
    NSMutableArray *kept = [NSMutableArray array];
    for (NSDictionary *item in stored) {
        if (![item isKindOfClass:NSDictionary.class]) continue;
        NSString *recordID = item[@"id"], *key = item[@"key"];
        if (![recordID isKindOfClass:NSString.class] || !recordID.length) continue;
        if (![key isKindOfClass:NSString.class] || !key.length) continue;
        if (![item[@"date"] isKindOfClass:NSNumber.class]) continue;
        [kept addObject:item];
    }
    return kept.count > 7 ? [kept subarrayWithRange:NSMakeRange(0, 7)] : kept;
}

NSArray<NSDictionary *> *BXUploadHistoryAdding(NSArray<NSDictionary *> *history, NSString *reportID, NSString *key, NSDate *date) {
    NSMutableArray *kept = [NSMutableArray array];
    for (NSDictionary *item in history)
        if (![item[@"id"] isEqual:reportID] && ![item[@"key"] isEqual:key]) [kept addObject:item];
    [kept insertObject:@{@"id": reportID, @"key": key, @"date": @(date.timeIntervalSince1970)} atIndex:0];
    return kept.count > 7 ? [kept subarrayWithRange:NSMakeRange(0, 7)] : kept;
}

void BXSaveUploadHistory(NSArray<NSDictionary *> *history) {
    [NSUserDefaults.standardUserDefaults setObject:history forKey:UploadHistoryKey];
}

@interface BXReportPreview : UIViewController <BXDiagnosticsPageNavigation>
@property (nonatomic, strong) BXReport *report;
@property (nonatomic, copy) NSString *text;
@property (nonatomic, strong) UITextView *viewer;
@property (nonatomic, strong) UIButton *previous, *next, *uploadButton;
@property (nonatomic, strong) UILabel *pageLabel;
@property (nonatomic) NSUInteger page;
@property (nonatomic) BOOL busy;
@property (nonatomic, copy) void (^received)(NSString *, NSString *);
@end

@implementation BXReportPreview
- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = @"确认报告内容";
    self.view.backgroundColor = UIColor.systemBackgroundColor;
    self.viewer = [UITextView new];
    self.viewer.editable = NO;
    self.viewer.font = [UIFont monospacedSystemFontOfSize:12 weight:UIFontWeightRegular];
    self.viewer.accessibilityLabel = @"待上传的完整报告，分页显示";
    self.previous = [UIButton buttonWithType:UIButtonTypeSystem];
    self.next = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.previous setTitle:@"上一页" forState:UIControlStateNormal];
    [self.next setTitle:@"下一页" forState:UIControlStateNormal];
    [self.previous addTarget:self action:@selector(backPage) forControlEvents:UIControlEventTouchUpInside];
    [self.next addTarget:self action:@selector(nextPage) forControlEvents:UIControlEventTouchUpInside];
    self.pageLabel = [UILabel new];
    self.pageLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleFootnote];
    self.pageLabel.textAlignment = NSTextAlignmentCenter;
    UIStackView *pager = [[UIStackView alloc] initWithArrangedSubviews:@[self.previous,self.pageLabel,self.next]];
    UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:@[self.viewer,pager]];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:stack];
    self.uploadButton = [UIButton buttonWithType:UIButtonTypeCustom];
    UIButtonConfiguration *uploadConfig = [UIButtonConfiguration filledButtonConfiguration];
    uploadConfig.cornerStyle = UIButtonConfigurationCornerStyleMedium;
    uploadConfig.title = @"上传诊断日志";
    self.uploadButton.configuration = uploadConfig;
    self.uploadButton.translatesAutoresizingMaskIntoConstraints = NO;
    [self.uploadButton addTarget:self action:@selector(confirm) forControlEvents:UIControlEventTouchUpInside];
    [self.view addSubview:self.uploadButton];
    UILayoutGuide *guide = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [stack.topAnchor constraintEqualToAnchor:guide.topAnchor],
        [stack.leadingAnchor constraintEqualToAnchor:guide.leadingAnchor constant:12],
        [stack.trailingAnchor constraintEqualToAnchor:guide.trailingAnchor constant:-12],
        [stack.bottomAnchor constraintEqualToAnchor:self.uploadButton.topAnchor constant:-12],
        [pager.heightAnchor constraintEqualToConstant:48],
        [self.uploadButton.leadingAnchor constraintEqualToAnchor:guide.leadingAnchor constant:12],
        [self.uploadButton.trailingAnchor constraintEqualToAnchor:guide.trailingAnchor constant:-12],
        [self.uploadButton.bottomAnchor constraintEqualToAnchor:guide.bottomAnchor],
        [self.uploadButton.heightAnchor constraintEqualToConstant:48]]];
    [self showPage];
}
- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.navigationController setNavigationBarHidden:NO animated:NO];
}
- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [self.navigationController setNavigationBarHidden:NO animated:NO];
}
- (BOOL)bxNeedsNavigationBar { return YES; }
- (void)backPage { if (self.page) self.page--; [self showPage]; }
- (void)nextPage { if (self.next.enabled) self.page++; [self showPage]; }
- (void)showPage {
    NSUInteger chunk = 4096, offset = self.page * chunk;
    NSUInteger total = (self.text.length + chunk - 1) / chunk;
    self.viewer.text = [self.text substringWithRange:NSMakeRange(offset, MIN(chunk,self.text.length-offset))];
    [self.viewer setContentOffset:CGPointZero animated:NO];
    self.pageLabel.text = [NSString stringWithFormat:@"%lu / %lu · %lu 字节", (unsigned long)self.page+1,
        (unsigned long)total, (unsigned long)self.report.body.length];
    self.previous.enabled = self.page > 0;
    self.next.enabled = self.page+1 < total;
}
- (void)confirm {
    if (self.busy) return;
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:@"上传这份诊断日志？"
        message:@"确认后将本次预览的文本发送到 Cloudflare。返回即可取消。" preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
    [alert addAction:[UIAlertAction actionWithTitle:@"确认上传" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action) {
        if (self.busy) return;
        self.busy = YES;
        self.title = @"正在上传…";
        self.uploadButton.enabled = NO;
        [BXLogUpload sendConfirmedBody:self.report.body completion:^(NSString *reportID, NSString *key, NSString *error) {
            self.busy = NO;
            self.title = @"确认报告内容";
            self.uploadButton.enabled = error != nil;
            if (error) {
                if (self.view.window) Notice(self, @"上传失败", error);
                return;
            }
            self.received(reportID, key);
            [self.navigationController popViewControllerAnimated:YES];
        }];
    }]];
    [self presentViewController:alert animated:YES completion:nil];
}
@end

@interface BXDiagnosticsPage : UITableViewController <BXDiagnosticsPageNavigation>
@property (nonatomic, copy) NSString *stats, *issue;
@property (nonatomic, copy) NSArray<NSDictionary *> *uploads;
@property (nonatomic) BOOL preparing;
@property (nonatomic) NSUInteger revision;
@end
@implementation BXDiagnosticsPage
- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = @"诊断与日志";
    self.navigationItem.largeTitleDisplayMode = UINavigationItemLargeTitleDisplayModeNever;
    self.navigationItem.backButtonDisplayMode = UINavigationItemBackButtonDisplayModeMinimal;
    self.uploads = BXLoadUploadHistory();
}
- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.navigationController setNavigationBarHidden:NO animated:NO];
    [self refresh];
}
- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [self.navigationController setNavigationBarHidden:NO animated:NO];
}
- (BOOL)bxNeedsNavigationBar { return YES; }
- (void)refresh {
    NSUInteger current = ++self.revision;
    [BXDiagnostics reportForIssue:@"" completion:^(BXReport *report, NSString *error) {
        if (current != self.revision) return;
        self.stats = report.summary ?: error;
        [self.tableView reloadData];
    }];
}
- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView { return self.uploads.count ? 4 : 3; }
- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return section == 0 ? 2 : section == 1 ? ([BXLogUpload hasCredential] ? 2 : 3) : section == 2 ? 2 : self.uploads.count;
}
- (NSString *)tableView:(UITableView *)tableView titleForHeaderInSection:(NSInteger)section {
    return @[@"本机记录",@"提交报告",@"维护",@"上传成功 · 点按复制文件路径"][section];
}
- (NSString *)tableView:(UITableView *)tableView titleForFooterInSection:(NSInteger)section {
    if (section == 0) return @"仅在前台监测主线程卡顿。崩溃详情可在 iOS 的「分析数据」中按时间查看。";
    if (section == 1) return @"问题描述会原样写进报告。确认上传后，报告才会发送到 Cloudflare。";
    return nil;
}
- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)path {
    NSInteger section = path.section, row = path.row;
    if (section == 1 && row == 1) {
        UITableViewCell *cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:nil];
        cell.selectionStyle = UITableViewCellSelectionStyleNone;
        UIButton *upload = [UIButton buttonWithType:UIButtonTypeCustom];
        UIButtonConfiguration *config = [UIButtonConfiguration filledButtonConfiguration];
        config.cornerStyle = UIButtonConfigurationCornerStyleMedium;
        config.title = self.preparing ? @"正在生成预览…" : @"上传诊断日志";
        upload.configuration = config;
        upload.enabled = !self.preparing;
        upload.translatesAutoresizingMaskIntoConstraints = NO;
        __weak BXDiagnosticsPage *weakPage = self;
        [upload addAction:[UIAction actionWithHandler:^(__kindof UIAction *action) {
            [weakPage preview];
        }] forControlEvents:UIControlEventTouchUpInside];
        [cell.contentView addSubview:upload];
        [NSLayoutConstraint activateConstraints:@[
            [upload.leadingAnchor constraintEqualToAnchor:cell.contentView.leadingAnchor constant:16],
            [upload.trailingAnchor constraintEqualToAnchor:cell.contentView.trailingAnchor constant:-16],
            [upload.topAnchor constraintEqualToAnchor:cell.contentView.topAnchor constant:12],
            [upload.bottomAnchor constraintEqualToAnchor:cell.contentView.bottomAnchor constant:-12],
            [upload.heightAnchor constraintGreaterThanOrEqualToConstant:44]]];
        return cell;
    }
    UITableViewCell *cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:nil];
    cell.detailTextLabel.numberOfLines = 0;
    cell.detailTextLabel.textColor = UIColor.secondaryLabelColor;
    if (section == 0) {
        cell.textLabel.text = row ? @"占用空间与事件时间" : @"记录本地诊断日志";
        cell.selectionStyle = UITableViewCellSelectionStyleNone;
        if (row) cell.detailTextLabel.text = self.stats ?: @"正在读取…";
        else {
            UISwitch *toggle = [UISwitch new];
            toggle.on = BXRecording();
            [toggle addTarget:self action:@selector(toggle:) forControlEvents:UIControlEventValueChanged];
            cell.accessoryView = toggle;
        }
    } else if (section == 1) {
        cell.textLabel.text = @[@"问题描述", @"上传诊断日志", @"配置上传密钥"][row];
        cell.detailTextLabel.text = row == 0 ? (self.issue.length ? self.issue : @"例如：打开聊天页面卡顿") :
            row == 1 ? (self.preparing ? @"正在生成预览…" : @"先预览本次完整报告") : @"开发测试 · 本机 Keychain";
        cell.accessoryType = UITableViewCellAccessoryDisclosureIndicator;
    } else if (section == 2) {
        cell.textLabel.text = row ? @"清除本地诊断日志" : @"记录一次测试异常";
        if (row) cell.textLabel.textColor = UIColor.systemRedColor;
    } else {
        NSDictionary *upload = self.uploads[row];
        cell.textLabel.text = [HistoryDateFormatter() stringFromDate:[NSDate dateWithTimeIntervalSince1970:[upload[@"date"] doubleValue]]];
        cell.detailTextLabel.text = upload[@"key"];
    }
    return cell;
}
- (void)toggle:(UISwitch *)sender { BXSetRecording(sender.on); }
- (void)edit:(BOOL)secret {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:secret ? @"开发测试上传密钥" : @"问题描述"
        message:secret ? @"输入新密钥，留空保存可移除本机密钥。" : @"描述操作与现象，例如「打开聊天页面卡顿」。请勿粘贴聊天内容或账号信息。"
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addTextFieldWithConfigurationHandler:^(UITextField *field) {
        field.secureTextEntry = secret;
        field.autocorrectionType = UITextAutocorrectionTypeNo;
        field.autocapitalizationType = UITextAutocapitalizationTypeNone;
        field.spellCheckingType = UITextSpellCheckingTypeNo;
        field.textContentType = secret ? UITextContentTypeOneTimeCode : nil;
        field.placeholder = secret ? @"UPLOAD_SECRET" : @"最多 256 个字符";
        if (!secret) field.text = self.issue;
    }];
    [alert addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
    [alert addAction:[UIAlertAction actionWithTitle:@"保存" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action) {
        NSString *value = alert.textFields.firstObject.text ?: @"";
        alert.textFields.firstObject.text = @"";
        if (secret) {
            [BXLogUpload saveSecret:value completion:^(NSString *error) {
                Notice(self, error ? @"保存失败" : @"配置完成", error ?: (value.length ? @"已保存到本机 Keychain。" : @"本机密钥已移除。"));
            }];
        } else if (value.length > 256) Notice(self, @"描述过长", @"请将问题描述缩短到 256 个字符。");
        else { self.issue = value; [self.tableView reloadData]; }
    }]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)preview {
    if (self.preparing) return;
    self.preparing = YES;
    [self.tableView reloadData];
    [BXDiagnostics reportForIssue:self.issue ?: @"" completion:^(BXReport *report, NSString *error) {
        self.preparing = NO;
        [self.tableView reloadData];
        if (self.navigationController.topViewController != self) return;
        if (error || !report.body.length || report.body.length > BXUploadLimit) {
            Notice(self, @"无法上传", error ?: (report.body.length ? @"报告超过 2 MiB。" : @"没有可上传的诊断事件。"));
            return;
        }
        BXReportPreview *page = [BXReportPreview new];
        page.report = report;
        page.text = report.text;
        page.received = ^(NSString *reportID, NSString *key) {
            self.uploads = BXUploadHistoryAdding(self.uploads, reportID, key, NSDate.date);
            BXSaveUploadHistory(self.uploads);
            [self.tableView reloadData];
            [self.tableView scrollToRowAtIndexPath:[NSIndexPath indexPathForRow:0 inSection:3]
                                  atScrollPosition:UITableViewScrollPositionMiddle animated:NO];
        };
        [self.navigationController pushViewController:page animated:YES];
    }];
}
- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)path {
    [tableView deselectRowAtIndexPath:path animated:YES];
    if (path.section == 1) {
        if (path.row == 0) [self edit:NO];
        else if (![BXLogUpload hasCredential] && path.row == 2) [self edit:YES];
    } else if (path.section == 2 && path.row == 0) {
        if (!BXRecording()) { Notice(self, @"记录已关闭", @"请先打开本地诊断记录。"); return; }
        [BXDiagnostics recordTestException];
        [self refresh];
        Notice(self, @"测试异常已触发", @"预览中可查找 diagnostics.test_exception。");
    } else if (path.section == 2) {
        UIAlertController *alert = [UIAlertController alertControllerWithTitle:@"清除本地诊断日志？"
            message:@"将删除本机保留的所有会话日志。" preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
        [alert addAction:[UIAlertAction actionWithTitle:@"清除" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *a) {
            [BXDiagnostics clear:^(BOOL ok) {
                [self refresh];
                if (!ok) Notice(self, @"清除失败", @"请解锁设备后重试。");
            }];
        }]];
        [self presentViewController:alert animated:YES completion:nil];
    } else if (path.section == 3) {
        NSString *key = self.uploads[path.row][@"key"];
        UIPasteboard.generalPasteboard.string = key;
        Notice(self, @"已复制文件路径", key);
    }
}
@end

void BXKeepNavigationBarForDiagnostics(UIViewController *leaving, BOOL animated) {
    UINavigationController *nav = leaving.navigationController;
    UIViewController *top = nav.topViewController;
    // Only when the settings page is being covered by one of our own pages, not popped.
    if (!top || leaving.isMovingFromParentViewController) return;
    if (![top respondsToSelector:@selector(bxNeedsNavigationBar)]) return;
    if (nav.isNavigationBarHidden) [nav setNavigationBarHidden:NO animated:animated];
}

void BXInstallDiagnosticsEntry(UIViewController *settings) {
    static char itemKey;
    UIBarButtonItem *item = objc_getAssociatedObject(settings, &itemKey);
    if (item && [settings.navigationItem.rightBarButtonItems containsObject:item]) return;
    if (!item) {
        __weak UIViewController *owner = settings;
        UIAction *action = [UIAction actionWithTitle:@"诊断与日志" image:nil identifier:nil handler:^(UIAction *a) {
            BXDiagnosticsPage *page = [[BXDiagnosticsPage alloc] initWithStyle:UITableViewStyleInsetGrouped];
            [owner.navigationController pushViewController:page animated:YES];
        }];
        item = [[UIBarButtonItem alloc] initWithPrimaryAction:action];
        objc_setAssociatedObject(settings, &itemKey, item, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    settings.navigationItem.backButtonDisplayMode = UINavigationItemBackButtonDisplayModeMinimal;
    settings.navigationItem.rightBarButtonItems = [@[item] arrayByAddingObjectsFromArray:settings.navigationItem.rightBarButtonItems ?: @[]];
}
