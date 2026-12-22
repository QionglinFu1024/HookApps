#pragma once
#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>

// Keep the icon steady and the entire icon/text area tappable while letters bounce.
@interface BearMineEntryButton : UIButton
@property (nonatomic) CGSize bearIconSize;
@property (nonatomic, strong) UIView *bearIconView;
@property (nonatomic, copy) NSArray<UILabel *> *bearPromptLabels;
- (instancetype)initWithIcon:(UIImage *)icon;
@end

@implementation BearMineEntryButton
- (instancetype)initWithIcon:(UIImage *)icon {
    self=[super initWithFrame:CGRectZero];
    if (!self) return nil;
    self.backgroundColor=UIColor.clearColor;
    self.accessibilityLabel=@"雾中人vip，点我试试";
    self.accessibilityHint=@"打开插件设置";

    if (icon) {
        UIImageView *imageView=[[UIImageView alloc] initWithImage:icon];
        imageView.contentMode=UIViewContentModeScaleAspectFit;
        self.bearIconView=imageView;
    } else {
        UILabel *fallback=[[UILabel alloc] init];
        fallback.text=@"Pro";
        fallback.font=[UIFont boldSystemFontOfSize:14];
        fallback.textColor=UIColor.whiteColor;
        fallback.textAlignment=NSTextAlignmentCenter;
        self.bearIconView=fallback;
    }
    self.bearIconView.backgroundColor=[UIColor colorWithRed:0.06 green:0.08 blue:0.14 alpha:1];
    self.bearIconView.layer.cornerRadius=10;
    self.bearIconView.clipsToBounds=YES;
    self.bearIconView.userInteractionEnabled=NO;
    self.bearIconView.isAccessibilityElement=NO;
    [self addSubview:self.bearIconView];

    NSMutableArray<UILabel *> *letters=[NSMutableArray array];
    for (NSString *text in @[@"点",@"我",@"试",@"试"]) {
        UILabel *label=[[UILabel alloc] init];
        label.text=text;
        label.textAlignment=NSTextAlignmentCenter;
        label.adjustsFontSizeToFitWidth=YES;
        label.minimumScaleFactor=0.7;
        label.userInteractionEnabled=NO;
        label.isAccessibilityElement=NO;
        label.textColor=[UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *traits) {
            return traits.userInterfaceStyle==UIUserInterfaceStyleDark
                ? [UIColor colorWithRed:1 green:0.29 blue:0.33 alpha:1]
                : [UIColor colorWithRed:0.82 green:0.08 blue:0.12 alpha:1];
        }];
        [self addSubview:label];
        [letters addObject:label];
    }
    self.bearPromptLabels=letters;
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(bearMotionChanged:)
        name:UIAccessibilityReduceMotionStatusDidChangeNotification object:nil];
    return self;
}

- (UIFont *)bearPromptFont {
    return [[UIFontMetrics metricsForTextStyle:UIFontTextStyleCallout]
        scaledFontForFont:[UIFont systemFontOfSize:16 weight:UIFontWeightBold] maximumPointSize:22];
}

- (CGSize)sizeThatFits:(CGSize)size {
    UIFont *font=[self bearPromptFont];
    return CGSizeMake(self.bearIconSize.width+8+ceil(font.pointSize+1)*4,
                      MAX(44,MAX(self.bearIconSize.height,ceil(font.lineHeight)+12)));
}

- (void)layoutSubviews {
    [super layoutSubviews];
    self.bearIconView.frame=CGRectMake(0,(CGRectGetHeight(self.bounds)-self.bearIconSize.height)*0.5,
                                     self.bearIconSize.width,self.bearIconSize.height);
    UIFont *font=[self bearPromptFont];
    CGFloat textX=self.bearIconSize.width+8;
    CGFloat letterWidth=MAX(0,(CGRectGetWidth(self.bounds)-textX)/4);
    CGFloat height=ceil(font.lineHeight)+4;
    for (NSUInteger i=0;i<self.bearPromptLabels.count;i++) {
        UILabel *label=self.bearPromptLabels[i];
        label.font=font;
        label.frame=CGRectMake(textX+i*letterWidth,(CGRectGetHeight(self.bounds)-height)*0.5,
                               letterWidth,height);
    }
}

- (void)bearUpdateMotion {
    NSString *key=@"bear.entry.prompt.bounce";
    CFTimeInterval now=CACurrentMediaTime();
    for (NSUInteger i=0;i<self.bearPromptLabels.count;i++) {
        CALayer *layer=self.bearPromptLabels[i].layer;
        if (!self.window || UIAccessibilityIsReduceMotionEnabled()) {
            [layer removeAnimationForKey:key];
        } else if (![layer animationForKey:key]) {
            CAKeyframeAnimation *bounce=[CAKeyframeAnimation animationWithKeyPath:@"transform.translation.y"];
            bounce.values=@[@0,@-5,@0,@-2,@0,@0];
            bounce.keyTimes=@[@0,@0.10,@0.20,@0.28,@0.36,@1];
            bounce.duration=1.8;
            bounce.beginTime=[layer convertTime:now fromLayer:nil]+i*0.09;
            bounce.repeatCount=HUGE_VALF;
            bounce.calculationMode=kCAAnimationCubic;
            [layer addAnimation:bounce forKey:key];
        }
    }
}

- (void)didMoveToWindow {
    [super didMoveToWindow];
    [self bearUpdateMotion];
}

- (void)bearMotionChanged:(NSNotification *)notification {
    [self bearUpdateMotion];
}

- (void)setHighlighted:(BOOL)highlighted {
    [super setHighlighted:highlighted];
    self.bearIconView.alpha=highlighted?0.6:1;
    for (UILabel *label in self.bearPromptLabels) label.alpha=highlighted?0.6:1;
}

- (void)dealloc {
    [NSNotificationCenter.defaultCenter removeObserver:self];
}
@end
