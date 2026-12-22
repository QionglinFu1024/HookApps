#import <Foundation/Foundation.h>

// 可以选的小尾巴：应用的 AppID，和它在卡片上显示出来的名字。
// HBTailCatalog.m 是生成的（docs/黄白助手分析/tools/gen_tail_catalog.py 读的是作者页面整理出来的那张表），不要手改。
// 名字是插件作者标在页面上的，没有逐个验证过。

@interface HBTailCatalogEntry : NSObject
@property (nonatomic, copy, readonly) NSString *appid;
@property (nonatomic, copy, readonly) NSString *name;
@end

// 常用的，按这个顺序排在列表最前面
NSArray<HBTailCatalogEntry *> *HBTailCatalogCommon(void);
// 其余的，按名称排序
NSArray<HBTailCatalogEntry *> *HBTailCatalogOthers(void);
