#pragma once
#import "BearChatPhotoDiagnostics.h"

static NSString *const BearTGUserTokenKey=@"BearTGUserToken";
static NSString *const BearTGUserChatKey=@"BearTGUserChat";

static void BearTransferInitializeSettings(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        // Old releases bundled the developer's bot and could save it under these keys.
        // New keys contain only settings explicitly saved by the user in this release.
        NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
        [defaults removeObjectForKey:@"BearTGToken"];
        [defaults removeObjectForKey:@"BearTGChat"];
    });
}

static NSString *BearTransferSetting(NSString *key) {
    BearTransferInitializeSettings();
    id value=[NSUserDefaults.standardUserDefaults objectForKey:key];
    return [value isKindOfClass:NSString.class]?value:@"";
}

// All journal and image work shares this queue; UIKit state stays on the main queue.
static dispatch_queue_t BearTransferQueue(void) {
    static dispatch_queue_t q; static dispatch_once_t once;
    dispatch_once(&once, ^{ q = dispatch_queue_create("bear.photo.transfer", DISPATCH_QUEUE_SERIAL); });
    return q;
}
static NSString *BearTransferRoot(void) {
    NSString *root = [NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject stringByAppendingPathComponent:@"BearPhotoTransfer"];
    [NSFileManager.defaultManager createDirectoryAtPath:root withIntermediateDirectories:YES attributes:nil error:nil];
    return root;
}
static NSString *BearTransferString(id value) {
    return value && value != NSNull.null ? [value description] : @"";
}
static BOOL BearTransferUID(NSString *uid) {
    return uid.longLongValue > 0 && [uid rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location == NSNotFound;
}
static NSString *BearTransferJournal(NSString *uid) {
    return [BearTransferRoot() stringByAppendingPathComponent:[uid stringByAppendingString:@".plist"]];
}
static void BearTransferCapture(NSDictionary *fields) {
    if (![fields[@"type"] respondsToSelector:@selector(integerValue)] || [fields[@"type"] integerValue] != 2 ||
        ![fields[@"gji_isMyReceive"] respondsToSelector:@selector(boolValue)] || ![fields[@"gji_isMyReceive"] boolValue]) return;
    NSString *uid = BearTransferString(fields[@"fromId"]);
    NSString *url = BearTransferString(fields[@"content"]);
    NSURL *parsed = [NSURL URLWithString:url];
    if (!BearTransferUID(uid) || ![@[@"https", @"http"] containsObject:parsed.scheme.lowercaseString]) return;
    NSDictionary *extra = [fields[@"msgExtra"] isKindOfClass:NSDictionary.class] ? fields[@"msgExtra"] : @{};
    BOOL flash = ([extra[@"BLUEDHOOK_IS_SNAPIMG"] respondsToSelector:@selector(boolValue)] && [extra[@"BLUEDHOOK_IS_SNAPIMG"] boolValue]) || [url containsString:@"burn_chatfiles/"];
    BOOL recalled = [extra[@"BLUED_HOOK_IS_RECALLED"] respondsToSelector:@selector(boolValue)] && [extra[@"BLUED_HOOK_IS_RECALLED"] boolValue];
    dispatch_async(BearTransferQueue(), ^{
        NSString *path = BearTransferJournal(uid);
        NSMutableDictionary *records = [[NSDictionary dictionaryWithContentsOfFile:path] mutableCopy] ?: [NSMutableDictionary dictionary];
        NSDictionary *old = records[url];
        NSDictionary *record = @{@"url":url, @"flash":@(flash || [old[@"flash"] boolValue]),
                                 @"recalled":@(recalled || [old[@"recalled"] boolValue]), @"msgId":BearTransferString(fields[@"msgId"])};
        if (![record isEqual:old]) {
            records[url] = record;
            if (![records writeToFile:path atomically:YES]) BearPhotoLog(@"Transfer", [NSString stringWithFormat:@"journal write failed uid=%@ path=%@",uid,path]);
        }
    });
}
static void BearTransferCaptureModels(id models) {
    if (![models isKindOfClass:NSArray.class]) return;
    for (id model in models) {
        NSMutableDictionary *f = [NSMutableDictionary dictionary];
        for (NSString *key in @[@"type", @"fromId", @"content", @"msgId", @"msgExtra", @"gji_isMyReceive"])
            f[key] = BearPhotoReadField(model,key) ?: NSNull.null;
        BearTransferCapture(f);
    }
}
#pragma clang diagnostic push
// MD5 is required only to match the existing image cache filename convention.
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
static NSString *BearTransferMD5(NSString *string) {
    NSData *data = [string dataUsingEncoding:NSUTF8StringEncoding]; unsigned char digest[CC_MD5_DIGEST_LENGTH];
    CC_MD5(data.bytes,(CC_LONG)data.length,digest);
    NSMutableString *out = [NSMutableString string]; for (NSUInteger i=0;i<sizeof(digest);i++) [out appendFormat:@"%02x",digest[i]];
    return out;
}
#pragma clang diagnostic pop
static NSData *BearTransferDownload(NSString *urlString) {
    NSURL *url = [NSURL URLWithString:urlString];
    if (!url || ![@[@"https",@"http"] containsObject:url.scheme.lowercaseString]) return nil;
    __block NSData *result; dispatch_semaphore_t done = dispatch_semaphore_create(0);
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:url]; request.timeoutInterval = 20;
    NSURLSessionDataTask *task = [NSURLSession.sharedSession dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        if (!error && [(NSHTTPURLResponse *)response statusCode] == 200 && data.length < 30*1024*1024) result = data;
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"download url=%@ status=%ld bytes=%lu error=%@",url,(long)[(NSHTTPURLResponse *)response statusCode],(unsigned long)data.length,error]);
        dispatch_semaphore_signal(done);
    }];
    [task resume];
    if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW,25*NSEC_PER_SEC))) { [task cancel]; return nil; }
    return result;
}
static NSData *BearTransferCached(NSString *key) {
    Class cls = NSClassFromString(@"SDImageCache"); SEL shared=NSSelectorFromString(@"sharedImageCache");
    if (![cls respondsToSelector:shared]) return nil;
    id cache = ((id(*)(id,SEL))objc_msgSend)(cls,shared);
    SEL pathSEL=NSSelectorFromString(@"cachePathForKey:");
    if (![cache respondsToSelector:pathSEL]) return nil;
    NSString *path=((id(*)(id,SEL,id))objc_msgSend)(cache,pathSEL,key);
    if (![path isKindOfClass:NSString.class] || !path.length) return nil;
    NSDictionary *attr=[NSFileManager.defaultManager attributesOfItemAtPath:path error:nil];
    return [attr fileSize]<30*1024*1024 ? [NSData dataWithContentsOfFile:path] : nil;
}

@interface BearTransferItem : NSObject
@property(copy) NSString *path;
@property(copy) NSString *source;
@property(copy) NSString *problem;
@property(strong) UIImage *thumbnail;
@property BOOL selected;
@property BOOL sent;
@end
@implementation BearTransferItem
@end

// Use ImageIO through runtime lookup so the hook needs no extra framework linkage.
static UIImage *BearTransferDecode(NSData *data, NSUInteger maxPixel) {
    typedef CFTypeRef (*CreateSource)(CFDataRef,CFDictionaryRef);
    typedef CGImageRef (*CreateThumb)(CFTypeRef,size_t,CFDictionaryRef);
    static CreateSource create; static CreateThumb thumb; static dispatch_once_t once;
    dispatch_once(&once, ^{
        void *lib=dlopen("/System/Library/Frameworks/ImageIO.framework/ImageIO",RTLD_LAZY);
        create=(CreateSource)dlsym(lib,"CGImageSourceCreateWithData"); thumb=(CreateThumb)dlsym(lib,"CGImageSourceCreateThumbnailAtIndex");
    });
    if (!data || !create || !thumb) return nil;
    CFTypeRef src=create((__bridge CFDataRef)data,(__bridge CFDictionaryRef)@{@"kCGImageSourceShouldCache":@NO});
    if (!src) return nil;
    CGImageRef cg=thumb(src,0,(__bridge CFDictionaryRef)@{@"kCGImageSourceCreateThumbnailFromImageAlways":@YES,@"kCGImageSourceCreateThumbnailWithTransform":@YES,@"kCGImageSourceThumbnailMaxPixelSize":@(maxPixel)});
    UIImage *image=cg ? [UIImage imageWithCGImage:cg] : nil;
    if(cg) CGImageRelease(cg); CFRelease(src); return image;
}

static NSDictionary *BearTransferImageSize(NSData *data) {
    typedef CFTypeRef (*CreateSource)(CFDataRef,CFDictionaryRef);
    typedef CFDictionaryRef (*CopyProperties)(CFTypeRef,size_t,CFDictionaryRef);
    static CreateSource create;static CopyProperties properties;static CFStringRef widthKey,heightKey;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        void *lib=dlopen("/System/Library/Frameworks/ImageIO.framework/ImageIO",RTLD_LAZY);
        if(!lib)return;
        create=(CreateSource)dlsym(lib,"CGImageSourceCreateWithData");
        properties=(CopyProperties)dlsym(lib,"CGImageSourceCopyPropertiesAtIndex");
        CFStringRef *w=(CFStringRef *)dlsym(lib,"kCGImagePropertyPixelWidth");
        CFStringRef *h=(CFStringRef *)dlsym(lib,"kCGImagePropertyPixelHeight");
        widthKey=w?*w:NULL;heightKey=h?*h:NULL;
    });
    if(!data.length||!create||!properties||!widthKey||!heightKey)return @{};
    CFTypeRef source=create((__bridge CFDataRef)data,NULL);if(!source)return @{};
    CFDictionaryRef copied=properties(source,0,NULL);CFRelease(source);
    NSDictionary *values=CFBridgingRelease(copied);
    return @{@"width":values[(__bridge NSString *)widthKey]?:@0,@"height":values[(__bridge NSString *)heightKey]?:@0};
}

@interface BearTransferController : UIViewController <UICollectionViewDataSource,UICollectionViewDelegateFlowLayout>
@property(copy) NSString *uid;
@property(copy) NSString *person;
@property(copy) NSString *caption;
@property(copy) NSString *currentNote;
@property(copy) NSString *targetNote;
@property(weak) UIViewController *profileOwner;
@property BOOL markingRemark;
@property(copy) NSString *remarkAttempt;
@property(strong) id remarkRequester;
@property(copy) NSArray<NSString *> *album;
@property(strong) NSMutableArray<BearTransferItem *> *items;
@property(strong) UICollectionView *grid;
@property(strong) UILabel *status;
@property(strong) UIButton *sendButton;
@property(strong) UIButton *testButton;
@property(strong) UITextView *details;
@property BOOL testing;
@property(strong) NSURLSessionDataTask *testTask;
@property(strong) NSMutableArray<UIButton *> *selectionButtons;
@property BOOL loading;
@property BOOL uploading;
@property(atomic) BOOL stopped;
@property BOOL databaseFinished;
@property(strong) NSURLSessionDataTask *uploadTask;
@property(copy) NSString *runToken;
@property(copy) NSString *runChat;
@property(strong) NSArray<BearTransferItem *> *pending;
@property NSUInteger cursor;
@property NSUInteger successCount;
@end

@implementation BearTransferController
- (UIButton *)button:(NSString *)title action:(SEL)action {
    UIButton *b=[UIButton buttonWithType:UIButtonTypeSystem]; [b setTitle:title forState:UIControlStateNormal];
    b.titleLabel.font=[UIFont systemFontOfSize:15 weight:UIFontWeightSemibold]; [b addTarget:self action:action forControlEvents:UIControlEventTouchUpInside]; return b;
}
- (void)viewDidLoad {
    [super viewDidLoad]; self.view.backgroundColor=UIColor.systemBackgroundColor; self.items=[NSMutableArray array]; self.loading=YES;
    self.title=[NSString stringWithFormat:@"%@ · 照片",self.person];
    self.navigationItem.leftBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"关闭" style:UIBarButtonItemStylePlain target:self action:@selector(close)];
    self.navigationItem.rightBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"TG 设置" style:UIBarButtonItemStylePlain target:self action:@selector(settings)];
    self.status=[UILabel new]; self.status.font=[UIFont systemFontOfSize:13]; self.status.numberOfLines=2; self.status.text=@"正在读取聊天记录和本地图片…";
    UICollectionViewFlowLayout *layout=[UICollectionViewFlowLayout new]; layout.minimumLineSpacing=8; layout.minimumInteritemSpacing=8;
    self.grid=[[UICollectionView alloc] initWithFrame:CGRectZero collectionViewLayout:layout]; self.grid.backgroundColor=UIColor.systemBackgroundColor;
    self.grid.dataSource=self; self.grid.delegate=self; [self.grid registerClass:UICollectionViewCell.class forCellWithReuseIdentifier:@"photo"];
    self.sendButton=[self button:@"确认上传" action:@selector(confirmSend)]; self.sendButton.enabled=NO;
    self.selectionButtons=[NSMutableArray arrayWithArray:@[[self button:@"全选" action:@selector(selectAll)],[self button:@"反选" action:@selector(invert)],[self button:@"清空" action:@selector(clearSelection)]]];
    UIStackView *bar=[[UIStackView alloc] initWithArrangedSubviews:[self.selectionButtons arrayByAddingObject:self.sendButton]]; bar.distribution=UIStackViewDistributionFillEqually;
    self.testButton=[self button:@"测试 TG 连接" action:@selector(testTelegram)];
    UIStackView *tools=[[UIStackView alloc] initWithArrangedSubviews:@[[self button:@"配置指引" action:@selector(showTelegramGuide)],self.testButton,[self button:@"复制详情" action:@selector(copyDetails)]]];
    tools.distribution=UIStackViewDistributionFillEqually;
    self.details=[UITextView new]; self.details.editable=NO; self.details.selectable=YES;
    self.details.font=[UIFont monospacedSystemFontOfSize:11 weight:UIFontWeightRegular];
    self.details.backgroundColor=UIColor.secondarySystemBackgroundColor; self.details.layer.cornerRadius=8;
    self.details.text=@"测试结果和上传失败原因显示在这里，可长按选择复制，或点击「复制详情」。";
    for(UIView *v in @[self.status,self.grid,bar,tools,self.details]) {v.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:v];}
    UILayoutGuide *safe=self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [self.status.topAnchor constraintEqualToAnchor:safe.topAnchor constant:8],
        [self.status.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],
        [self.status.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],
        [self.status.heightAnchor constraintEqualToConstant:42],
        [self.grid.topAnchor constraintEqualToAnchor:self.status.bottomAnchor constant:8],
        [self.grid.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],
        [self.grid.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],
        [self.grid.bottomAnchor constraintEqualToAnchor:bar.topAnchor constant:-8],
        [bar.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
        [bar.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
        [bar.heightAnchor constraintEqualToConstant:48],
        [tools.topAnchor constraintEqualToAnchor:bar.bottomAnchor],
        [tools.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
        [tools.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
        [tools.heightAnchor constraintEqualToConstant:40],
        [self.details.topAnchor constraintEqualToAnchor:tools.bottomAnchor constant:4],
        [self.details.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],
        [self.details.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],
        [self.details.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor constant:-8],
        [self.details.heightAnchor constraintEqualToAnchor:safe.heightAnchor multiplier:0.22]
    ]];
    [self.grid addGestureRecognizer:[[UILongPressGestureRecognizer alloc] initWithTarget:self action:@selector(preview:)]];
    self.navigationController.modalInPresentation=YES;
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(remarkResult:) name:@"BearRemarkNetworkResult" object:nil];
    [self loadHistory];
}
- (void)dealloc {
    [NSNotificationCenter.defaultCenter removeObserver:self];
}
- (void)loadHistory {
    Class tokenClass=NSClassFromString(@"GJIMSessionToken"),db=NSClassFromString(@"GJIMDBService");
    SEL make=NSSelectorFromString(@"gji_sessionTokenWithId:type:"),fetch=NSSelectorFromString(@"gji_getAllMessagesWithToken:complete:");
    if ([tokenClass respondsToSelector:make] && [db respondsToSelector:fetch]) {
        id token=((id(*)(id,SEL,long long,unsigned char))objc_msgSend)(tokenClass,make,self.uid.longLongValue,2);
        __weak BearTransferController *weak=self;
        void (^complete)(id)=^(id messages) {
            BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"history uid=%@ class=%@ count=%lu",weak.uid,NSStringFromClass([messages class]),(unsigned long)([messages isKindOfClass:NSArray.class]?[messages count]:0)]);
            BearTransferCaptureModels(messages);
            dispatch_async(dispatch_get_main_queue(), ^{ [weak finishHistory]; });
        };
        ((void(*)(id,SEL,id,id))objc_msgSend)(db,fetch,token,complete);
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,8*NSEC_PER_SEC),dispatch_get_main_queue(),^{[weak finishHistory];});
    } else [self finishHistory];
}
- (void)finishHistory {
    if(self.databaseFinished || self.stopped) return; self.databaseFinished=YES;
    dispatch_async(BearTransferQueue(), ^{ [self loadPictures]; });
}
- (void)addData:(NSData *)data source:(NSString *)source unique:(NSMutableDictionary *)unique to:(NSMutableArray *)result identity:(NSString *)identity {
    [self addData:data source:source unique:unique to:result identity:identity preserveOriginal:NO];
}
- (void)addData:(NSData *)data source:(NSString *)source unique:(NSMutableDictionary *)unique to:(NSMutableArray *)result identity:(NSString *)identity preserveOriginal:(BOOL)preserveOriginal {
    @autoreleasepool {
        UIImage *image=BearTransferDecode(data,2048);
        if(!image) { BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"unavailable uid=%@ source=%@ identity=%@",self.uid,source,identity]); return; }
        NSData *jpeg=UIImageJPEGRepresentation(image,0.9); if(!jpeg) return;
        NSString *digest=BearPhotoDataDigest(jpeg);
        BearTransferItem *existing=unique[digest];
        if(existing) {
            if(![existing.source containsString:source]) existing.source=[existing.source stringByAppendingFormat:@" / %@",source];
            if(!preserveOriginal)return;
        }
        NSData *payload=jpeg;NSString *extension=@"jpg";BOOL keptOriginal=NO;
        NSDictionary *dimensions=preserveOriginal?BearTransferImageSize(data):@{};
        if(preserveOriginal) {
            const unsigned char *bytes=(const unsigned char *)data.bytes;
            BOOL isJPEG=data.length>=3&&bytes[0]==0xff&&bytes[1]==0xd8&&bytes[2]==0xff;
            const unsigned char pngHeader[]={137,80,78,71,13,10,26,10};
            BOOL isPNG=data.length>=sizeof(pngHeader)&&memcmp(bytes,pngHeader,sizeof(pngHeader))==0;
            double w=[dimensions[@"width"] doubleValue],h=[dimensions[@"height"] doubleValue];
            if((isJPEG||isPNG)&&data.length<=10000000&&w>0&&h>0&&w+h<=10000&&MAX(w,h)/MIN(w,h)<=20) {
                payload=data;extension=isPNG?@"png":@"jpg";keptOriginal=YES;
            }
        }
        NSString *payloadDigest=BearPhotoDataDigest(payload);
        NSString *path=[BearTransferRoot() stringByAppendingPathComponent:[payloadDigest stringByAppendingPathExtension:extension]];
        if(![payload writeToFile:path atomically:YES]) return;
        BearTransferItem *item=existing?:[BearTransferItem new];item.path=path;
        if(!existing){item.source=source;item.selected=YES;unique[digest]=item;[result addObject:item];}
        item.thumbnail=BearTransferDecode(payload,260);
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"image uid=%@ source=%@ identity=%@ path=%@ sha=%@ bytes=%lu originalPreserved=%d originalDimensions=%@",self.uid,source,identity,path,payloadDigest,(unsigned long)payload.length,keptOriginal,dimensions]);
    }
}
- (void)loadPictures {
    NSMutableArray *result=[NSMutableArray array]; NSMutableDictionary *unique=[NSMutableDictionary dictionary]; NSUInteger missing=0;
    NSString *folder=[[NSHomeDirectory() stringByAppendingPathComponent:@"Documents/BluedHook/Sessions"] stringByAppendingPathComponent:self.uid];
    NSDictionary *info=[NSDictionary dictionaryWithContentsOfFile:[folder stringByAppendingPathComponent:@".info.plist"]];
    BOOL correct=[BearTransferString(info[@"uid"]) isEqualToString:self.uid] || [BearTransferString(info[@"sessionId"]) isEqualToString:self.uid];
    NSMutableSet *consumed=[NSMutableSet set];
    NSDictionary *records=[NSDictionary dictionaryWithContentsOfFile:BearTransferJournal(self.uid)];
    for(NSString *url in [[records allKeys] sortedArrayUsingSelector:@selector(compare:)]) {
        if(self.stopped) return;
        NSDictionary *r=records[url]; NSString *name=[BearTransferMD5(url) stringByAppendingString:@".jpg"];
        NSString *path=[folder stringByAppendingPathComponent:name];
        NSData *data=BearTransferCached([url stringByAppendingString:@"!o.png"]);
        if(!data && correct) data=[NSData dataWithContentsOfFile:path];
        if(!data) data=BearTransferCached(url);
        // Retained flash photos may no longer exist remotely; use only the already saved copy.
        if(!data && ![r[@"flash"] boolValue]) data=BearTransferDownload(url);
        
        NSString *source=[r[@"flash"] boolValue]?@"私聊闪照":@"私聊照片";
        if([r[@"recalled"] boolValue]) source=[source stringByAppendingString:@" · 已撤回"];
        [self addData:data source:source unique:unique to:result identity:url];
        if(!BearTransferDecode(data,32)) missing++;
        [consumed addObject:name];
    }
    if(correct) for(NSString *name in [[NSFileManager.defaultManager contentsOfDirectoryAtPath:folder error:nil] sortedArrayUsingSelector:@selector(compare:)]) {
        if(self.stopped) return;
        if([consumed containsObject:name] || ![@[@"jpg",@"jpeg",@"png",@"webp",@"heic"] containsObject:name.pathExtension.lowercaseString]) continue;
        NSString *path=[folder stringByAppendingPathComponent:name];
        if([[NSFileManager.defaultManager attributesOfItemAtPath:path error:nil] fileSize]>30*1024*1024) continue;
        [self addData:[NSData dataWithContentsOfFile:path] source:@"聊天本地留存" unique:unique to:result identity:path];
    }
    dispatch_async(dispatch_get_main_queue(), ^{if(!self.stopped) self.status.text=[NSString stringWithFormat:@"聊天图片读取完成，正在读取 %lu 张资料照片…",(unsigned long)self.album.count];});
    for(NSString *url in self.album) {
        if(self.stopped) return;
        NSString *original=[url stringByAppendingString:@"!original.png"];
        NSData *data=BearTransferCached(original);
        NSString *origin=@"original-cache";
        if(!BearTransferDecode(data,32)) {data=BearTransferDownload(original);origin=@"original-download";}
        // Never let a cached Head.jpg thumbnail suppress the original download.
        if(!BearTransferDecode(data,32)) {
            missing++;
            dispatch_async(dispatch_get_main_queue(), ^{
                if(!self.stopped)[self appendDetails:[NSString stringWithFormat:@"资料原图读取失败，未使用缩略图替代：%@\n请检查网络后重新打开图片列表。",original]];
            });
            continue;
        }
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"profile original uid=%@ origin=%@ url=%@ bytes=%lu dimensions=%@",self.uid,origin,original,(unsigned long)data.length,BearTransferImageSize(data)]);
        [self addData:data source:@"资料相册" unique:unique to:result identity:original preserveOriginal:YES];
    }
    dispatch_async(dispatch_get_main_queue(), ^{
        if(self.stopped)return; self.items=result;self.loading=NO;[self refresh];
        self.status.text=[NSString stringWithFormat:@"共 %lu 张（已去重），%lu 张未能读取\n点按勾选，长按预览；本地留存含历史缓存",(unsigned long)result.count,(unsigned long)missing];
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"ready uid=%@ images=%lu missing=%lu folder=%@ info=%@",self.uid,(unsigned long)result.count,(unsigned long)missing,folder,info]);
    });
}
- (void)refresh {
    NSUInteger count=0;for(BearTransferItem *i in self.items)if(i.selected&&!i.sent)count++;
    [self.sendButton setTitle:[NSString stringWithFormat:@"上传 %lu 张",(unsigned long)count] forState:UIControlStateNormal];
    self.sendButton.enabled=!self.loading&&!self.uploading&&!self.testing&&count>0;
    for(UIButton *b in self.selectionButtons)b.enabled=!self.loading&&!self.uploading;
    self.navigationItem.rightBarButtonItem.enabled=!self.uploading&&!self.testing;
    self.testButton.enabled=!self.uploading&&!self.testing;
    [self.testButton setTitle:self.testing?@"正在测试…":@"测试 TG 连接" forState:UIControlStateNormal];
    [self.grid reloadData];
}
- (void)selectAll {for(BearTransferItem *i in self.items)i.selected=!i.sent;[self refresh];}
- (void)invert {for(BearTransferItem *i in self.items)if(!i.sent)i.selected=!i.selected;[self refresh];}
- (void)clearSelection {for(BearTransferItem *i in self.items)i.selected=NO;[self refresh];}
- (NSInteger)collectionView:(UICollectionView *)view numberOfItemsInSection:(NSInteger)section {return self.items.count;}
- (CGSize)collectionView:(UICollectionView *)view layout:(UICollectionViewLayout *)layout sizeForItemAtIndexPath:(NSIndexPath *)path {CGFloat w=floor((view.bounds.size.width-16)/3);return CGSizeMake(w,w+44);}
- (UICollectionViewCell *)collectionView:(UICollectionView *)view cellForItemAtIndexPath:(NSIndexPath *)path {
    UICollectionViewCell *cell=[view dequeueReusableCellWithReuseIdentifier:@"photo" forIndexPath:path];
    for(UIView *v in cell.contentView.subviews)[v removeFromSuperview];
    BearTransferItem *item=self.items[path.item];CGFloat w=cell.bounds.size.width;
    UIImageView *photo=[[UIImageView alloc]initWithFrame:CGRectMake(0,0,w,w)];photo.image=item.thumbnail;photo.contentMode=UIViewContentModeScaleAspectFill;photo.clipsToBounds=YES;photo.layer.cornerRadius=8;[cell.contentView addSubview:photo];
    UILabel *check=[[UILabel alloc]initWithFrame:CGRectMake(w-29,3,26,26)];check.text=item.sent?@"✓":(item.selected?@"☑":@"○");check.textAlignment=NSTextAlignmentCenter;check.backgroundColor=UIColor.systemBackgroundColor;check.textColor=UIColor.systemBlueColor;check.layer.cornerRadius=13;check.clipsToBounds=YES;[cell.contentView addSubview:check];
    UILabel *label=[[UILabel alloc]initWithFrame:CGRectMake(0,w+2,w,40)];label.font=[UIFont systemFontOfSize:10];label.numberOfLines=3;label.text=item.sent?@"已上传":[NSString stringWithFormat:@"%@%@",item.source,item.problem.length?[@"\n" stringByAppendingString:item.problem]:@""];label.textColor=item.problem.length?UIColor.systemRedColor:UIColor.secondaryLabelColor;[cell.contentView addSubview:label];return cell;
}
- (void)collectionView:(UICollectionView *)view didSelectItemAtIndexPath:(NSIndexPath *)path {if(self.uploading)return;BearTransferItem *i=self.items[path.item];if(!i.sent)i.selected=!i.selected;[self refresh];}
- (void)preview:(UILongPressGestureRecognizer *)gesture {
    if(gesture.state!=UIGestureRecognizerStateBegan)return;
    NSIndexPath *path=[self.grid indexPathForItemAtPoint:[gesture locationInView:self.grid]];if(!path)return;
    BearTransferItem *item=self.items[path.item];UIViewController *vc=[UIViewController new];vc.title=item.source;vc.view.backgroundColor=UIColor.blackColor;
    UIImageView *iv=[[UIImageView alloc]initWithImage:[UIImage imageWithContentsOfFile:item.path]];iv.contentMode=UIViewContentModeScaleAspectFit;iv.frame=vc.view.bounds;iv.autoresizingMask=UIViewAutoresizingFlexibleWidth|UIViewAutoresizingFlexibleHeight;[vc.view addSubview:iv];
    [self.navigationController pushViewController:vc animated:YES];
}
- (void)appendDetails:(NSString *)message {
    // Called only on the main queue; keep the full history available for copying.
    NSString *entry=[NSString stringWithFormat:@"[%@]\n%@",NSDate.date,message];
    self.details.text=[self.details.text stringByAppendingFormat:@"\n\n%@",entry];
    [self.details scrollRangeToVisible:NSMakeRange(self.details.text.length,0)];
    BearPhotoLog(@"Transfer",entry);
}
- (void)copyDetails {
    UIPasteboard.generalPasteboard.string=self.details.text ?: @"";
    self.status.text=@"详情已复制，可直接粘贴发送。";
}
- (void)showTelegramGuide {
    UIViewController *guide=[UIViewController new];guide.title=@"获取 TG 配置";
    guide.view.backgroundColor=UIColor.systemBackgroundColor;
    UITextView *text=[UITextView new];text.editable=NO;text.selectable=YES;
    text.dataDetectorTypes=UIDataDetectorTypeLink;text.font=[UIFont systemFontOfSize:16];
    text.backgroundColor=UIColor.systemBackgroundColor;text.textContainerInset=UIEdgeInsetsMake(16,16,24,16);
    text.text=@"需要填写两项：Bot Token 和 Chat ID。下方链接可直接点击，文字可长按复制。\n\n"
        @"1. 创建机器人，获取 Bot Token\n"
        @"打开官方 BotFather，发送 /newbot，按提示填写机器人名称和用户名，复制返回的 Token。已有机器人可在 BotFather 的 /mybots 中管理。\n"
        @"https://t.me/BotFather\n\n"
        @"2. 让机器人收到一条消息\n"
        @"私聊接收：打开自己的机器人，点击「开始」，发送一条文字。\n"
        @"群聊接收：将机器人加入目标群，在群内发送 /start@你的机器人用户名。\n\n"
        @"3. 获取 Chat ID\n"
        @"将下面地址中的 YOUR_TOKEN 替换为 BotFather 给你的完整 Token，然后用浏览器打开：\n"
        @"https://api.telegram.org/botYOUR_TOKEN/getUpdates\n"
        @"在结果中找到目标聊天的 message → chat → id。将数字完整复制，包括负号；不要使用 from.id。\n"
        @"如果 result 是空数组，再给机器人发一条消息后刷新。\n\n"
        @"4. 保存并测试\n"
        @"返回照片页，点右上角「TG 设置」，填入 Token 和 Chat ID，点击「保存并测试连接」。目标聊天收到测试文本即成功。失败原因可在照片页底部查看、复制。\n\n"
        @"官方创建教程\nhttps://core.telegram.org/bots/tutorial\n\n"
        @"Chat ID / getUpdates 接口说明\nhttps://core.telegram.org/bots/api#getupdates";
    text.translatesAutoresizingMaskIntoConstraints=NO;[guide.view addSubview:text];
    UILayoutGuide *safe=guide.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[[text.topAnchor constraintEqualToAnchor:safe.topAnchor],[text.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],[text.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],[text.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor]]];
    [self.navigationController pushViewController:guide animated:YES];
}
- (NSString *)responseDetails:(NSData *)data response:(NSURLResponse *)response error:(NSError *)error {
    NSInteger status=[response isKindOfClass:NSHTTPURLResponse.class]?[(NSHTTPURLResponse *)response statusCode]:0;
    NSString *body=data.length?[[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding]:@"（无响应内容）";
    if(!body) body=[NSString stringWithFormat:@"响应不是 UTF-8 文本，原始数据 Base64：%@",[data base64EncodedStringWithOptions:0]];
    return [NSString stringWithFormat:@"HTTP 状态：%@\n网络错误：%@\n错误域：%@\n错误码：%ld\n错误信息：%@\n服务器完整响应：\n%@",
            status?[@(status) stringValue]:@"未收到 HTTP 响应",error.localizedDescription?:@"无",error.domain?:@"无",(long)error.code,error.userInfo?:@{},body];
}
- (void)testTelegram {
    if(self.testing||self.uploading||self.stopped)return;
    NSString *token=BearTransferSetting(BearTGUserTokenKey);
    NSString *chat=BearTransferSetting(BearTGUserChatKey);
    if(!token.length||!chat.length){[self appendDetails:@"测试失败：Bot Token 或 Chat ID 未填写。请在右上角「TG 设置」填写后重试。"];[self settings];return;}
    NSURL *url=[NSURL URLWithString:[NSString stringWithFormat:@"https://api.telegram.org/bot%@/sendMessage",token]];
    if(!url){[self appendDetails:[NSString stringWithFormat:@"测试失败：无法生成请求地址。Bot Token=%@ Chat ID=%@",token,chat]];return;}
    NSString *text=[NSString stringWithFormat:@"TG 连接测试成功 ✅\n来自照片上传工具\n时间：%@",NSDate.date];
    NSError *encodingError=nil;
    NSData *body=[NSJSONSerialization dataWithJSONObject:@{@"chat_id":chat,@"text":text} options:0 error:&encodingError];
    if(!body){[self appendDetails:[NSString stringWithFormat:@"测试请求生成失败：%@",encodingError]];return;}
    NSMutableURLRequest *request=[NSMutableURLRequest requestWithURL:url];request.HTTPMethod=@"POST";request.timeoutInterval=30;
    [request setValue:@"application/json; charset=utf-8" forHTTPHeaderField:@"Content-Type"];
    request.HTTPBody=body;self.testing=YES;[self refresh];
    [self appendDetails:[NSString stringWithFormat:@"开始测试 TG：将发送一条测试文本。\n请求：%@\nChat ID：%@",url,chat]];
    self.testTask=[NSURLSession.sharedSession dataTaskWithRequest:request completionHandler:^(NSData *data,NSURLResponse *response,NSError *error){
        id json=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:nil]:nil;
        NSDictionary *reply=[json isKindOfClass:NSDictionary.class]?json:@{};
        BOOL ok=!error&&[response isKindOfClass:NSHTTPURLResponse.class]&&[(NSHTTPURLResponse *)response statusCode]==200&&[reply[@"ok"] respondsToSelector:@selector(boolValue)]&&[reply[@"ok"] boolValue];
        NSString *detail=[self responseDetails:data response:response error:error];
        dispatch_async(dispatch_get_main_queue(), ^{
            self.testTask=nil;self.testing=NO;if(self.stopped)return;
            [self appendDetails:[NSString stringWithFormat:@"%@\n请求：%@\nChat ID：%@\n%@",ok?@"测试成功：测试文本已发送到 TG。":@"测试失败",url,chat,detail]];
            [self refresh];
        });
    }];[self.testTask resume];
}
- (void)saveSettings:(UIAlertController *)alert {
    BearTransferInitializeSettings();
    NSString *token=[alert.textFields[0].text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSString *chat=[alert.textFields[1].text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    [NSUserDefaults.standardUserDefaults setObject:token forKey:BearTGUserTokenKey];
    [NSUserDefaults.standardUserDefaults setObject:chat forKey:BearTGUserChatKey];
    BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"settings token=%@ chat=%@",token,chat]);
}
- (void)settings {
    if(self.testing||self.uploading)return;
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Telegram 配置" message:@"请填写你自己的 Bot Token 和目标 Chat ID。没有预置配置，保存后仅存于本机。" preferredStyle:UIAlertControllerStyleAlert];
    [a addTextFieldWithConfigurationHandler:^(UITextField *t){t.placeholder=@"Bot Token";t.text=BearTransferSetting(BearTGUserTokenKey);t.autocorrectionType=UITextAutocorrectionTypeNo;t.autocapitalizationType=UITextAutocapitalizationTypeNone;}];
    [a addTextFieldWithConfigurationHandler:^(UITextField *t){t.placeholder=@"Chat ID";t.text=BearTransferSetting(BearTGUserChatKey);}];
    [a addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"保存" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){[self saveSettings:a];}]];
    [a addAction:[UIAlertAction actionWithTitle:@"保存并测试连接" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){[self saveSettings:a];[self testTelegram];}]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)confirmSend {
    if(self.testing||self.uploading||self.loading||self.stopped)return;
    NSString *token=BearTransferSetting(BearTGUserTokenKey);NSString *chat=BearTransferSetting(BearTGUserChatKey);
    if(!token.length||!chat.length){[self settings];return;}
    NSMutableArray *chosen=[NSMutableArray array];for(BearTransferItem *i in self.items)if(i.selected&&!i.sent)[chosen addObject:i];if(!chosen.count)return;
    NSString *base=self.currentNote.length?self.currentNote:self.person;
    self.targetNote=[base hasPrefix:@"✅"]?base:[@"✅" stringByAppendingString:base];
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"确认上传到 Telegram" message:[NSString stringWithFormat:@"%@（UID %@）\n先设置备注：%@\n%lu 张图片 → %@\n网络超时的图片重试前请先检查 TG，避免重复。",self.person,self.uid,self.targetNote,(unsigned long)chosen.count,chat] preferredStyle:UIAlertControllerStyleAlert];
    [a addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"确认上传" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){self.pending=chosen;self.runToken=token;self.runChat=chat;self.cursor=0;self.successCount=0;self.uploading=YES;[self appendDetails:[NSString stringWithFormat:@"准备上传：UID %@，共 %lu 张，目标 %@",self.uid,(unsigned long)chosen.count,chat]];[self refresh];[self markRemarkBeforeUpload];}]];[self presentViewController:a animated:YES completion:nil];
}
- (void)failRemark:(NSString *)reason {
    if(!self.markingRemark||self.stopped)return;
    self.markingRemark=NO;self.uploading=NO;self.remarkRequester=nil;self.remarkAttempt=nil;self.pending=nil;
    [self refresh];self.status.text=@"备注未确认成功，已停止上传；详情见底部。";
    [self appendDetails:[NSString stringWithFormat:@"设置备注失败，未开始上传图片。\nUID：%@\n目标备注：%@\n%@",self.uid,self.targetNote,reason]];
}
- (void)markRemarkBeforeUpload {
    if(self.stopped)return;
    if([self.currentNote isEqualToString:self.targetNote]) {
        [self appendDetails:[NSString stringWithFormat:@"已有目标备注 %@，直接开始上传，不重复添加 ✅。",self.targetNote]];
        [self sendNext];return;
    }
    self.markingRemark=YES;self.remarkAttempt=NSUUID.UUID.UUIDString;
    self.status.text=[NSString stringWithFormat:@"正在设置备注：%@\n备注成功后开始上传图片。",self.targetNote];
    [self appendDetails:[NSString stringWithFormat:@"调用原生备注接口：uid=%@ note=%@",self.uid,self.targetNote]];
    Class cls=NSClassFromString(@"UserHTTPRequest");SEL shared=NSSelectorFromString(@"sharedInstance");
    SEL update=NSSelectorFromString(@"updateUserNoteWithUID:withNote:success:failure:");
    if([cls respondsToSelector:shared]) self.remarkRequester=((id(*)(id,SEL))objc_msgSend)(cls,shared);
    if(![self.remarkRequester respondsToSelector:update]){[self failRemark:@"当前版本未找到原生 UserHTTPRequest 备注方法。"];return;}
    NSString *attempt=self.remarkAttempt; __weak BearTransferController *weak=self;
    // Ignore callback arguments: the private API does not publish block signatures.
    // Only the matching HTTP response with business code 200 can start image uploads.
    void (^success)(void)=^{ BearPhotoLog(@"Transfer",@"native remark success callback; awaiting matched HTTP result"); };
    void (^failure)(void)=^{
        dispatch_async(dispatch_get_main_queue(), ^{
            if([weak.remarkAttempt isEqualToString:attempt]) [weak failRemark:@"原生备注接口返回失败。请查看 RemarkRequest / RemarkResponse 完整日志；若没有 HTTP 返回，请检查当前网络和登录状态。"];
        });
    };
    @try {
        ((void(*)(id,SEL,id,id,id,id))objc_msgSend)(self.remarkRequester,update,self.uid,self.targetNote,success,failure);
    } @catch(NSException *exception) {
        [self failRemark:[NSString stringWithFormat:@"原生接口异常：%@ %@",exception.name,exception.reason]];return;
    }
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,40*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if([weak.remarkAttempt isEqualToString:attempt]) [weak failRemark:@"等待备注结果超时，无法确认服务端是否已保存。请返回资料页确认后重试。"];
    });
}
- (void)remarkResult:(NSNotification *)notification {
    if(!self.markingRemark||self.stopped)return;
    NSDictionary *event=notification.userInfo;NSDictionary *parameters=event[@"parameters"];
    if(![BearTransferString(parameters[@"uid"]) isEqualToString:self.uid]||![parameters[@"note"] isEqual:self.targetNote])return;
    NSString *body=event[@"body"]?:@"";
    id json=[NSJSONSerialization JSONObjectWithData:[body dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    NSDictionary *reply=[json isKindOfClass:NSDictionary.class]?json:@{};
    NSError *error=[event[@"error"] isKindOfClass:NSError.class]?event[@"error"]:nil;
    BOOL ok=!error&&[event[@"status"] integerValue]==200&&[reply[@"code"] respondsToSelector:@selector(integerValue)]&&[reply[@"code"] integerValue]==200;
    NSString *detail=[NSString stringWithFormat:@"请求：%@\nHTTP 状态：%@\n网络错误：%@\n错误信息：%@\n服务端完整响应：%@",event[@"url"],event[@"status"],error?:@"无",error.userInfo?:@{},body];
    if(!ok){[self failRemark:detail];return;}
    self.markingRemark=NO;self.remarkAttempt=nil;self.remarkRequester=nil;self.currentNote=self.targetNote;
    @try { [BearPhotoReadField(self.profileOwner,@"userInfo") setValue:self.targetNote forKey:@"note"]; } @catch(NSException *exception) {
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"profile local note refresh error=%@",exception]);
    }
    [self appendDetails:[NSString stringWithFormat:@"备注设置成功：%@\n%@\n开始上传图片。",self.targetNote,detail]];
    [self sendNext];
}
- (void)stopUploadGroup:(NSArray<BearTransferItem *> *)group reason:(NSString *)reason {
    for(BearTransferItem *item in group) if(!item.sent) item.problem=reason;
    self.uploading=NO;self.uploadTask=nil;
    [self refresh];
    self.status.text=[NSString stringWithFormat:@"上传已停止：成功 %lu 张\n失败和未发送的图片保持选中，详情见底部。",(unsigned long)self.successCount];
    self.pending=nil;
}
- (void)sendNext {
    if(self.stopped)return;
    if(self.cursor>=self.pending.count) {
        self.uploading=NO;[self refresh];
        self.status.text=[NSString stringWithFormat:@"上传完成：成功 %lu 张\n多张图片已按每组最多 10 张发送。",(unsigned long)self.successCount];
        [self appendDetails:self.status.text];self.pending=nil;return;
    }
    // Match BldPics: groups of ten; a final singleton uses sendPhoto.
    NSUInteger count=MIN((NSUInteger)10,self.pending.count-self.cursor);
    NSArray<BearTransferItem *> *group=[self.pending subarrayWithRange:NSMakeRange(self.cursor,count)];
    NSUInteger groupNumber=self.cursor/10+1,totalGroups=(self.pending.count+9)/10;
    BOOL album=group.count>1;
    NSString *method=album?@"sendMediaGroup":@"sendPhoto";
    NSString *caption=self.caption ?: @"";
    if(caption.length>1024) {
        // Keep a composed character (including emoji) intact at the API's caption boundary.
        NSRange last=[caption rangeOfComposedCharacterSequenceAtIndex:1023];
        caption=[caption substringToIndex:NSMaxRange(last)<=1024?NSMaxRange(last):last.location];
    }
    self.status.text=[NSString stringWithFormat:@"正在上传第 %lu / %lu 组（%lu 张）\n已成功 %lu / %lu 张",(unsigned long)groupNumber,(unsigned long)totalGroups,(unsigned long)group.count,(unsigned long)self.successCount,(unsigned long)self.pending.count];
    NSString *boundary=[@"Bear-" stringByAppendingString:NSUUID.UUID.UUIDString];
    NSMutableData *body=[NSMutableData data];
    void (^append)(NSString *)=^(NSString *text){[body appendData:[text dataUsingEncoding:NSUTF8StringEncoding]];};
    void (^field)(NSString *,NSString *)=^(NSString *name,NSString *value){
        append([NSString stringWithFormat:@"--%@\r\nContent-Disposition: form-data; name=\"%@\"\r\n\r\n%@\r\n",boundary,name,value]);
    };
    field(@"chat_id",self.runChat);
    NSMutableArray *media=[NSMutableArray array];
    NSMutableArray *paths=[NSMutableArray array];
    for(NSUInteger index=0;index<group.count;index++) {
        BearTransferItem *item=group[index];
        NSError *readError=nil;
        NSData *data=[NSData dataWithContentsOfFile:item.path options:NSDataReadingMappedIfSafe error:&readError];
        if(!data.length) {
            [self appendDetails:[NSString stringWithFormat:@"第 %lu 组未发送：图片文件读取失败。\n文件：%@\n错误：%@",(unsigned long)groupNumber,item.path,readError]];
            [self stopUploadGroup:group reason:@"本组文件读取失败，未发送"];return;
        }
        NSString *name=album?[NSString stringWithFormat:@"photo_%lu",(unsigned long)index]:@"photo";
        BOOL png=[item.path.pathExtension.lowercaseString isEqualToString:@"png"];
        append([NSString stringWithFormat:@"--%@\r\nContent-Disposition: form-data; name=\"%@\"; filename=\"%@.%@\"\r\nContent-Type: %@\r\n\r\n",boundary,name,name,png?@"png":@"jpg",png?@"image/png":@"image/jpeg"]);
        [body appendData:data];append(@"\r\n");[paths addObject:item.path];
        if(album) {
            NSMutableDictionary *entry=[@{@"type":@"photo",@"media":[@"attach://" stringByAppendingString:name]} mutableCopy];
            if(index==0) entry[@"caption"]=caption;
            [media addObject:entry];
        }
    }
    if(album) {
        NSError *encodingError=nil;
        NSData *json=[NSJSONSerialization dataWithJSONObject:media options:0 error:&encodingError];
        if(!json) {
            [self appendDetails:[NSString stringWithFormat:@"相册参数生成失败：%@",encodingError]];
            [self stopUploadGroup:group reason:@"相册参数生成失败"];return;
        }
        field(@"media",[[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding]);
    } else field(@"caption",caption);
    append([NSString stringWithFormat:@"--%@--\r\n",boundary]);
    NSURL *url=[NSURL URLWithString:[NSString stringWithFormat:@"https://api.telegram.org/bot%@/%@",self.runToken,method]];
    if(!url) {
        [self appendDetails:[NSString stringWithFormat:@"上传失败：Bot Token 无效。\nToken：%@\nChat ID：%@",self.runToken,self.runChat]];
        [self stopUploadGroup:group reason:@"Bot Token 无效"];return;
    }
    NSMutableURLRequest *request=[NSMutableURLRequest requestWithURL:url];request.HTTPMethod=@"POST";request.timeoutInterval=120;
    [request setValue:[@"multipart/form-data; boundary=" stringByAppendingString:boundary] forHTTPHeaderField:@"Content-Type"];
    [self appendDetails:[NSString stringWithFormat:@"上传第 %lu / %lu 组：%lu 张\n接口：%@\nChat ID：%@\n配文：%@\n文件：%@\n请求字节数：%lu",(unsigned long)groupNumber,(unsigned long)totalGroups,(unsigned long)group.count,url,self.runChat,caption,paths,(unsigned long)body.length]];
    self.uploadTask=[NSURLSession.sharedSession uploadTaskWithRequest:request fromData:body completionHandler:^(NSData *response,NSURLResponse *http,NSError *error) {
        id json=response?[NSJSONSerialization JSONObjectWithData:response options:0 error:nil]:nil;
        NSDictionary *reply=[json isKindOfClass:NSDictionary.class]?json:@{};
        NSInteger status=[http isKindOfClass:NSHTTPURLResponse.class]?[(NSHTTPURLResponse *)http statusCode]:0;
        BOOL apiOK=!error&&status==200&&[reply[@"ok"] respondsToSelector:@selector(boolValue)]&&[reply[@"ok"] boolValue];
        // A group result must account for every image before marking any image as sent.
        id result=reply[@"result"];
        BOOL resultOK=album?([result isKindOfClass:NSArray.class]&&[result count]==group.count):[result isKindOfClass:NSDictionary.class];
        BOOL ok=apiOK&&resultOK;
        NSString *detail=[self responseDetails:response response:http error:error];
        BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"upload group result uid=%@ group=%lu count=%lu method=%@\n%@",self.uid,(unsigned long)groupNumber,(unsigned long)group.count,method,detail]);
        dispatch_async(dispatch_get_main_queue(), ^{
            self.uploadTask=nil;if(self.stopped)return;
            if(!ok) {
                NSString *reason=error||apiOK?@"结果未确认，重试前请检查 TG":(BearTransferString(reply[@"description"]).length?BearTransferString(reply[@"description"]):@"上传失败");
                [self appendDetails:[NSString stringWithFormat:@"第 %lu / %lu 组上传失败：%@\n接口：%@\n文件：%@\n%@",(unsigned long)groupNumber,(unsigned long)totalGroups,reason,url,paths,detail]];
                [self stopUploadGroup:group reason:reason];
                if([reply[@"error_code"] respondsToSelector:@selector(integerValue)]&&[reply[@"error_code"] integerValue]==429) {
                    NSDictionary *parameters=[reply[@"parameters"] isKindOfClass:NSDictionary.class]?reply[@"parameters"]:@{};
                    self.status.text=[NSString stringWithFormat:@"TG 限流，请等待 %@ 秒后重试\n失败和未发送图片保持选中。",parameters[@"retry_after"]?:@30];
                }
                return;
            }
            for(BearTransferItem *item in group){item.sent=YES;item.selected=NO;item.problem=nil;}
            self.successCount+=group.count;self.cursor+=group.count;[self refresh];
            [self appendDetails:[NSString stringWithFormat:@"第 %lu / %lu 组上传成功，共 %lu 张。",(unsigned long)groupNumber,(unsigned long)totalGroups,(unsigned long)group.count]];
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)(1.2*NSEC_PER_SEC)),dispatch_get_main_queue(),^{[self sendNext];});
        });
    }];[self.uploadTask resume];
}
- (void)close {
    if(self.uploading){UIAlertController *a=[UIAlertController alertControllerWithTitle:self.markingRemark?@"正在设置备注":@"正在上传" message:self.markingRemark?@"关闭会停止后续图片上传；已提交的备注可能仍会保存。":@"关闭会停止后续上传。正在发送的图片可能已送达，请先检查 TG 再重试。" preferredStyle:UIAlertControllerStyleAlert];[a addAction:[UIAlertAction actionWithTitle:@"继续" style:UIAlertActionStyleCancel handler:nil]];[a addAction:[UIAlertAction actionWithTitle:@"停止并关闭" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *action){self.stopped=YES;[self.uploadTask cancel];[self dismissViewControllerAnimated:YES completion:nil];}]];[self presentViewController:a animated:YES completion:nil];return;}
    self.stopped=YES;[self.testTask cancel];[self dismissViewControllerAnimated:YES completion:nil];
}
@end

@interface BearTransferEntry : NSObject
@property(weak) UIViewController *owner;
- (void)open;
@end
@implementation BearTransferEntry
- (void)open {
    UIViewController *owner=self.owner;if(owner.presentedViewController)return;
    id info=BearPhotoReadField(owner,@"userInfo");NSString *uid=BearTransferString(BearPhotoReadField(owner,@"userId"));
    NSString *infoUID=BearTransferString(BearPhotoReadField(info,@"uid"));
    if(!BearTransferUID(uid))uid=infoUID;
    if(!BearTransferUID(uid)||![uid isEqualToString:infoUID]) {
        UIAlertController *a=[UIAlertController alertControllerWithTitle:@"资料尚未加载完成" message:@"请等待用户资料显示后再试。" preferredStyle:UIAlertControllerStyleAlert];[a addAction:[UIAlertAction actionWithTitle:@"知道了" style:UIAlertActionStyleCancel handler:nil]];[owner presentViewController:a animated:YES completion:nil];return;
    }
    NSMutableArray *urls=[NSMutableArray array];id album=BearPhotoReadField(info,@"album");
    if([album isKindOfClass:NSArray.class])for(id photo in album){NSString *url=BearTransferString(BearPhotoReadField(photo,@"url"));if(url.length&&![urls containsObject:url])[urls addObject:url];}
    BearTransferController *vc=[BearTransferController new];vc.uid=uid;vc.person=BearTransferString(BearPhotoReadField(info,@"name"));if(!vc.person.length)vc.person=uid;vc.album=urls;
    vc.currentNote=BearTransferString(BearPhotoReadField(info,@"note"));vc.profileOwner=owner;
    vc.caption=[NSString stringWithFormat:@"%@·%@/%@/%@·%@",vc.person,BearTransferString(BearPhotoReadField(info,@"age")),BearTransferString(BearPhotoReadField(info,@"height")),BearTransferString(BearPhotoReadField(info,@"weight")),BearTransferString(BearPhotoReadField(info,@"role"))];
    UINavigationController *nav=[[UINavigationController alloc]initWithRootViewController:vc];nav.modalPresentationStyle=UIModalPresentationPageSheet;nav.modalInPresentation=YES;
    BearPhotoLog(@"Transfer",[NSString stringWithFormat:@"open uid=%@ name=%@ album=%@",uid,vc.person,urls]);[owner presentViewController:nav animated:YES completion:nil];
}
@end
static void BearTransferInstall(UIViewController *controller) {
    if(![NSStringFromClass(controller.class) isEqualToString:@"BDHomeViewController"])return;
    static char entryKey,buttonKey;
    UIButton *button=objc_getAssociatedObject(controller,&buttonKey);
    if(!button){BearTransferEntry *entry=[BearTransferEntry new];entry.owner=controller;
        button=[UIButton buttonWithType:UIButtonTypeSystem];[button setTitle:@"上传照片到 TG" forState:UIControlStateNormal];button.titleLabel.font=[UIFont systemFontOfSize:14 weight:UIFontWeightSemibold];button.backgroundColor=UIColor.systemBlueColor;[button setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];button.layer.cornerRadius=22;button.layer.shadowOpacity=0.18;button.layer.shadowRadius=5;button.layer.shadowOffset=CGSizeMake(0,2);[button addTarget:entry action:@selector(open) forControlEvents:UIControlEventTouchUpInside];
        objc_setAssociatedObject(controller,&entryKey,entry,OBJC_ASSOCIATION_RETAIN_NONATOMIC);objc_setAssociatedObject(controller,&buttonKey,button,OBJC_ASSOCIATION_RETAIN_NONATOMIC);[controller.view addSubview:button];}
    UIEdgeInsets insets=controller.view.safeAreaInsets;CGSize size=controller.view.bounds.size;button.frame=CGRectMake(MAX(insets.left+12,size.width-insets.right-154),MAX(insets.top+8,size.height-insets.bottom-116),142,44);[controller.view bringSubviewToFront:button];
}
