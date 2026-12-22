#pragma once
#import "../Diagnostics/BXDiagnostics.h"
#import <UIKit/UIKit.h>

// A static appearance image leaves UIKit in charge of title/back-button layout.
static UIImage *BearRainbowNavigationBackground(void) {
    static UIImage *image;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        double start = BXClock();
        CGSize size=CGSizeMake(360,4);
        UIGraphicsImageRendererFormat *format=[UIGraphicsImageRendererFormat defaultFormat];
        format.scale=1;
        format.opaque=YES;
        UIGraphicsImageRenderer *renderer=[[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
        image=[renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
            NSArray *colors=@[
                (id)[UIColor colorWithRed:1 green:0.90 blue:0.92 alpha:1].CGColor,
                (id)[UIColor colorWithRed:1 green:0.94 blue:0.87 alpha:1].CGColor,
                (id)[UIColor colorWithRed:1 green:0.98 blue:0.87 alpha:1].CGColor,
                (id)[UIColor colorWithRed:0.89 green:0.97 blue:0.90 alpha:1].CGColor,
                (id)[UIColor colorWithRed:0.88 green:0.97 blue:0.99 alpha:1].CGColor,
                (id)[UIColor colorWithRed:0.90 green:0.93 blue:1 alpha:1].CGColor,
                (id)[UIColor colorWithRed:0.95 green:0.90 blue:0.99 alpha:1].CGColor
            ];
            CGColorSpaceRef space=CGColorSpaceCreateDeviceRGB();
            CGGradientRef gradient=CGGradientCreateWithColors(space,(__bridge CFArrayRef)colors,NULL);
            CGContextDrawLinearGradient(context.CGContext,gradient,CGPointMake(0,0),
                                        CGPointMake(size.width,0),0);
            CGGradientRelease(gradient);
            CGColorSpaceRelease(space);
        }];
        BXRecord(BXLoadPalette, BXElapsed(start));
        NSLog(@"[bluedXHook][TechUI] 雾中人vip static pale rainbow background created");
    });
    return image;
}

// Reuse the navigation palette, with opacity fading smoothly from 1 to 0.
static UIImage *BearRainbowSectionBackground(void) {
    static UIImage *image;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        CGSize size=CGSizeMake(360,4);
        UIGraphicsImageRendererFormat *format=[UIGraphicsImageRendererFormat defaultFormat];
        format.scale=1;
        format.opaque=NO;
        UIGraphicsImageRenderer *renderer=[[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
        image=[renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
            [BearRainbowNavigationBackground() drawInRect:(CGRect){CGPointZero,size}];
            NSArray *maskColors=@[(id)[UIColor colorWithWhite:1 alpha:1].CGColor,
                                  (id)[UIColor colorWithWhite:1 alpha:0].CGColor];
            CGColorSpaceRef space=CGColorSpaceCreateDeviceRGB();
            CGGradientRef mask=CGGradientCreateWithColors(space,(__bridge CFArrayRef)maskColors,NULL);
            CGContextSetBlendMode(context.CGContext,kCGBlendModeDestinationIn);
            CGContextDrawLinearGradient(context.CGContext,mask,CGPointMake(0,0),
                                        CGPointMake(size.width,0),0);
            CGGradientRelease(mask);
            CGColorSpaceRelease(space);
        }];
        NSLog(@"[bluedXHook][TechUI] section rainbow background created; opacity left=1 right=0");
    });
    return image;
}

static void BearStyleRainbowSectionHeader(UITableViewHeaderFooterView *header,
                                         UIColor *backgroundColor,UIColor *textColor) {
    static const NSInteger backgroundTag=2026111701;
    UIView *background=header.backgroundView;
    if (background.tag!=backgroundTag) {
        background=[[UIView alloc] initWithFrame:header.bounds];
        background.tag=backgroundTag;
        background.userInteractionEnabled=NO;
        UIImageView *stripe=[[UIImageView alloc] initWithImage:BearRainbowSectionBackground()];
        stripe.frame=CGRectMake(12,4,MAX(0,CGRectGetWidth(header.bounds)-24),
                                MAX(0,CGRectGetHeight(header.bounds)-8));
        stripe.autoresizingMask=UIViewAutoresizingFlexibleWidth|UIViewAutoresizingFlexibleHeight;
        stripe.contentMode=UIViewContentModeScaleToFill;
        stripe.layer.cornerRadius=6;
        stripe.clipsToBounds=YES;
        stripe.isAccessibilityElement=NO;
        [background addSubview:stripe];
        header.backgroundView=background;
    }
    background.backgroundColor=backgroundColor;
    header.contentView.backgroundColor=UIColor.clearColor;
    header.textLabel.backgroundColor=UIColor.clearColor;
    header.textLabel.textColor=textColor;
    header.textLabel.font=[UIFont systemFontOfSize:12 weight:UIFontWeightSemibold];
}
