#import <UIKit/UIKit.h>

// 底部弹起的小尾巴选择器（高度是屏幕的一半；第一行「搜索 / 输入」切换加输入框，下面是列表），用在 WechatPro3 的注入库里。
// current 是现在设置里的值。点列表里的一行，或在「输入」里点了「确定」时调 onConfirm，传进去 AppID（自己输入的就是输入框里的字，可能是空的）；取消不调。
void HBTailSheetPresent(NSString *title, NSString *current, void (^onConfirm)(NSString *appid));

// 应用自己的各个窗口（不含选择器那个窗口），和其中当前是 key 的那个。
NSArray<UIWindow *> *HBTailAppWindows(void);
UIWindow *HBTailAppKeyWindow(void);
