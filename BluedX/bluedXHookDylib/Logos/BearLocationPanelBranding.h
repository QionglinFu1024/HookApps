#pragma once
#import <UIKit/UIKit.h>
#import <objc/runtime.h>

static char kBearLocationPanelBrandedKey;

static void BearApplyFoldedLocationPanelBranding(UIViewController *controller,UIImage *appIcon) {
    if (![NSUserDefaults.standardUserDefaults boolForKey:@"HeIsTrackPhysicalEnabled"]) return;
    UIView *panel=nil;
    NSString *targetName=nil;
    @try {
        panel=[controller valueForKey:@"panel"];
        targetName=[controller valueForKey:@"targetName"];
    } @catch (__unused NSException *exception) { return; }
    if (![panel isKindOfClass:UIView.class] ||
        ![targetName isKindOfClass:NSString.class] ||
        objc_getAssociatedObject(panel,&kBearLocationPanelBrandedKey)) return;

    UILabel *title=nil,*subtitle=nil;
    // These two labels are direct children of the original panel's header.
    for (UIView *view in panel.subviews) {
        if (![view isKindOfClass:UILabel.class]) continue;
        UILabel *label=(UILabel *)view;
        if ([label.text isEqualToString:@"该用户位置"]) { title=label; break; }
    }
    if (!title) return;
    for (UIView *view in panel.subviews) {
        if (view==title || ![view isKindOfClass:UILabel.class]) continue;
        UILabel *label=(UILabel *)view;
        if ([label.text isEqualToString:targetName] &&
            CGRectGetMinY(label.frame)>=CGRectGetMaxY(title.frame) &&
            CGRectGetMinY(label.frame)-CGRectGetMaxY(title.frame)<16) {
            subtitle=label;
            break;
        }
    }
    if (!subtitle) return;

    UIImageView *headerIcon=nil;
    UIView *iconContainer=nil;
    for (UIView *view in panel.subviews) {
        CGRect frame=view.frame;
        if (CGRectGetMaxX(frame)>CGRectGetMinX(title.frame) ||
            CGRectGetMaxY(frame)<=CGRectGetMinY(title.frame) ||
            CGRectGetMinY(frame)>=CGRectGetMaxY(subtitle.frame)) continue;
        for (UIView *child in view.subviews) {
            if (![child isKindOfClass:UIImageView.class]) continue;
            headerIcon=(UIImageView *)child;
            iconContainer=view;
            break;
        }
        if (headerIcon) break;
    }
    if (!headerIcon || !appIcon) return;

    title.text=targetName;
    title.numberOfLines=1;
    title.adjustsFontSizeToFitWidth=YES;
    title.minimumScaleFactor=0.8;
    subtitle.text=@"该用户位置";
    headerIcon.image=[appIcon imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];
    headerIcon.contentMode=UIViewContentModeScaleAspectFit;
    headerIcon.frame=iconContainer.bounds;
    headerIcon.autoresizingMask=UIViewAutoresizingFlexibleWidth|UIViewAutoresizingFlexibleHeight;
    iconContainer.backgroundColor=UIColor.clearColor;
    iconContainer.layer.cornerRadius=10;
    iconContainer.clipsToBounds=YES;
    objc_setAssociatedObject(panel,&kBearLocationPanelBrandedKey,@YES,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    NSLog(@"[bluedXHook][LocationPanel] folded location header updated: title=%@ subtitle=该用户位置 icon=MeetProIcon60x60@3x",targetName);
}
