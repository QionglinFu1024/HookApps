"""Generate HBTailCatalog.m (the list of selectable 小尾巴 AppIDs and their names) for the injected library of WechatPro3
from the table saved out of the plugin author's page (data/小尾巴/作者页面AppID表.tsv).
usage: gen_tail_catalog.py [<output .m>]     default output: projects/熊叔1_黄白/wechatpro/wechatproDylib/HBTailCatalog.m
The order of the 「常用」 ones is the COMMON list below; everything else is sorted by name at run time (Chinese order)."""
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); from hbpaths import *    # fixed folder layout, see tools/hbpaths.py
import re, json, sys

COMMON = [  # (AppID, 表上对应的那一行), 常用的排在列表最前面，按这个顺序
    'wx276cd3ba4592bb9f', 'wx76fdd06dde311af3', 'wx8dd6ecd81906fd84',            # 蛋仔派对、抖音、网易云音乐：插件弹窗里举例的三个
    'wx5aa333606550dfd5', 'wx79f2c4418704b4f8', 'wxc305711a2a7ad71c',            # QQ音乐、酷狗音乐、酷我音乐
    'wx904fb3ecf62c7dea', 'wx45116b30f23e0cc4', 'wxcb8d4298c6a09bcb',            # 汽水音乐、波点音乐、哔哩哔哩
    'wxb45673e2d96faa6a', 'wxe75a2e68877315fb', 'wx203a1671e701a3ae',            # 淘宝、京东、支付宝
    'wx77d53b84434b9d9a', 'wx9f6523d23a33a5b3', 'wx9b913299215a38f2',            # 拼多多、美团外卖、高德地图
    'wx95a3a4d7c627e07d', 'wxc4c0253df149f02d', 'wx1c37343fc2a86bc4',            # 王者荣耀、和平精英、原神
    'wx299208e619de7026', 'wxd3f6cb54399a8489', 'wxf5a0f2eb63b78447',            # 微博、知乎、保时捷
]


def display_name(raw):
    """the name shown in the list: the page lists some IDs under two or three names; keep what is left after dropping
    test labels, names that only differ in case, and names that are contained in another one; '' when nothing is left"""
    parts = [re.sub(r'\s+', ' ', p).strip() for p in raw.split(' / ')]
    parts = [re.sub(r'\s*[（(]两个[)）]', '', p) for p in parts]                  # 「摇一摇(两个)」是作者页面上的备注
    parts = [p for p in parts if p and not re.search(r'自测', p)]                 # 「麦当劳两个自测」不是名字
    by_key = {}
    for p in parts:                                                               # 「hello语音 / Hello语音」是同一个名字，留大写多的那个写法
        key = p.lower()
        if key not in by_key or sum(c.isupper() for c in p) > sum(c.isupper() for c in by_key[key]): by_key[key] = p
    parts = list(by_key.values())
    kept = []
    for p in parts:
        # 「保时捷智慧出行」包含「保时捷」，只留短的那个
        if any(p.lower() != q.lower() and q.lower() in p.lower() for q in parts): continue
        kept.append(p)
    return ' / '.join(kept)


rows = [l.rstrip('\n').split('\t') for l in open(_o.path.join(DATA, '小尾巴', '作者页面AppID表.tsv'), encoding='utf-8')][1:]
table = {r[0]: r[1] for r in rows if len(r) >= 2 and re.fullmatch(r'wx[0-9a-f]{16}', r[0])}
extra = {'wxccac4ab14315add3': '安全中心'}                        # 插件弹窗里举例的那个，页面上没有名字
table.update(extra)
names = {k: display_name(v) for k, v in table.items()}
unnamed = sorted(k for k in table if not names[k])
table = {k: v for k, v in table.items() if names[k]}              # 页面上没写名字的不要：列表里那一行是空的，没法挑
missing = [c for c in COMMON if c not in table]
assert not missing, 'not in the table: %s' % missing
assert len(set(COMMON)) == len(COMMON)
rest = sorted(k for k in table if k not in COMMON)
assert len(COMMON) + len(rest) == len(table)


def c(s): return '@' + json.dumps(s, ensure_ascii=False)            # an Objective-C string literal
out = sys.argv[1] if len(sys.argv) > 1 else _o.path.join(ROOT, '..', '..', 'projects/熊叔1_黄白', 'wechatpro', 'wechatproDylib', 'HBTailCatalog.m')
text = ['#import "HBTailCatalog.h"', '',
        '// 生成出来的文件，不要手改：docs/黄白助手分析/tools/gen_tail_catalog.py。',
        '// 来源是插件作者页面上的那张表（docs/黄白助手分析/data/小尾巴/作者页面AppID表.tsv），%d 个，名字是作者标的。' % len(table), '',
        '// 对外的头文件里这两个属性是只读的，这里补上 setter',
        '@interface HBTailCatalogEntry ()',
        '@property (nonatomic, copy) NSString *appid;',
        '@property (nonatomic, copy) NSString *name;',
        '@end', '',
        '@implementation HBTailCatalogEntry', '@end', '']
text += ['// 常用的 %d 个，按这个顺序排在最前面' % len(COMMON), 'static NSString *const kCommonIDs[] = {']
text += ['    %s,' % c(k) for k in COMMON]
text += ['};', 'static NSString *const kCommonNames[] = {']
text += ['    %s,' % c(names[k]) for k in COMMON]
text += ['};', '', '// 其余 %d 个（显示时按名称排序）' % len(rest), 'static NSString *const kOtherIDs[] = {']
text += ['    %s,' % c(k) for k in rest]
text += ['};', 'static NSString *const kOtherNames[] = {']
text += ['    %s,' % c(names[k]) for k in rest]
text += ['};', '', '''static NSArray<HBTailCatalogEntry *> *HBTailBuild(NSString *const *ids, NSString *const *names, NSUInteger count) {
    NSMutableArray<HBTailCatalogEntry *> *entries = [NSMutableArray arrayWithCapacity:count];
    for (NSUInteger i = 0; i < count; i++) {
        HBTailCatalogEntry *entry = [[HBTailCatalogEntry alloc] init];
        entry.appid = ids[i];
        entry.name = names[i];
        [entries addObject:entry];
    }
    return entries;
}

NSArray<HBTailCatalogEntry *> *HBTailCatalogCommon(void) {
    static NSArray<HBTailCatalogEntry *> *entries;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ entries = HBTailBuild(kCommonIDs, kCommonNames, sizeof(kCommonIDs) / sizeof(kCommonIDs[0])); });
    return entries;
}

NSArray<HBTailCatalogEntry *> *HBTailCatalogOthers(void) {
    static NSArray<HBTailCatalogEntry *> *entries;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        // 用中文的排序规则（按拼音），不随手机的语言变
        NSLocale *chinese = [NSLocale localeWithLocaleIdentifier:@"zh_Hans"];
        NSArray<HBTailCatalogEntry *> *all = HBTailBuild(kOtherIDs, kOtherNames, sizeof(kOtherIDs) / sizeof(kOtherIDs[0]));
        entries = [all sortedArrayUsingComparator:^NSComparisonResult(HBTailCatalogEntry *a, HBTailCatalogEntry *b) {
            return [a.name compare:b.name options:0 range:NSMakeRange(0, a.name.length) locale:chinese];
        }];
    });
    return entries;
}
''']
open(out, 'w', encoding='utf-8').write('\n'.join(text))
print('wrote %s: %d entries (%d common, %d others); left out, no name on the page: %s' % (_o.path.basename(out), len(table), len(COMMON), len(rest), ' '.join(unnamed)))
for k in COMMON: print('   %s %s' % (k, names[k]))
