#pragma once
#import <UIKit/UIKit.h>
#include <math.h>

// Decode a ThumbHash into a small placeholder only. It must never be stored
// as original image data. The AC coefficients use packed low-first nibbles.
static UIImage *QingPhotoPreview(NSString *hash) {
    if (![hash isKindOfClass:NSString.class] || !hash.length || hash.length > 256) return nil;
    NSData *data = [[NSData alloc] initWithBase64EncodedString:hash options:0];
    if (data.length < 6) return nil;
    const uint8_t *b = (const uint8_t *)data.bytes;
    unsigned h = b[0] | (b[1] << 8) | (b[2] << 16);
    unsigned k = b[3] | (b[4] << 8);
    bool alpha = (h >> 23) != 0, wide = (k >> 15) != 0;
    int major = alpha ? 5 : 7, minor = k & 7;
    if (!minor) return nil;
    int nx[] = {wide ? major : MAX(minor, 3), 3, 3, 5};
    int ny[] = {wide ? MAX(minor, 3) : major, 3, 3, 5};
    float dc[] = {(h & 63)/63.f, ((h >> 6)&63)/31.5f-1, ((h >> 12)&63)/31.5f-1,
                  alpha ? (b[5]&15)/15.f : 1.f};
    float scale[] = {((h >> 18)&31)/31.f, ((k >> 3)&63)/50.4f, ((k >> 9)&63)/50.4f, (b[5] >> 4)/15.f};
    int channels = alpha ? 4 : 3;
    float coeff[4][7][7] = {};
    NSUInteger nibble = alpha ? 12 : 10;
    for (int c = 0; c < channels; ++c) {
        for (int y = 0; y < ny[c]; ++y) {
            for (int x = !y; x * ny[c] + y * nx[c] < nx[c] * ny[c]; ++x) {
                if (nibble / 2 >= data.length) return nil;
                unsigned n = (b[nibble / 2] >> (4 * (nibble % 2))) & 15;
                coeff[c][y][x] = (n / 7.5f - 1) * scale[c];
                ++nibble;
            }
        }
    }
    int shorter = MAX(1, (32 * minor + major/2) / major);
    int w = wide ? 32 : shorter, height = wide ? shorter : 32;
    NSMutableData *rgba = [NSMutableData dataWithLength:w * height * 4];
    uint8_t *dst = (uint8_t *)rgba.mutableBytes;
    auto byte = [](float v) -> uint8_t { return (uint8_t)lroundf(fminf(1, fmaxf(0, v)) * 255); };
    for (int j = 0; j < height; ++j) for (int i = 0; i < w; ++i) {
        float v[4] = {dc[0], dc[1], dc[2], dc[3]};
        for (int c = 0; c < channels; ++c) {
            for (int y = 0; y < ny[c]; ++y) {
                float fy = 2 * cosf(M_PI * (j + .5f) * y / height);
                for (int x = !y; x * ny[c] + y * nx[c] < nx[c] * ny[c]; ++x)
                    v[c] += coeff[c][y][x] * fy * cosf(M_PI * (i + .5f) * x / w);
            }
        }
        float blue = v[0] - 2 * v[1] / 3, red = (3 * v[0] - blue + v[2]) / 2;
        *dst++ = byte(red); *dst++ = byte(red - v[2]); *dst++ = byte(blue); *dst++ = byte(v[3]);
    }
    CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)rgba);
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGImageRef cg = CGImageCreate(w, height, 8, 32, 4*w, space, (CGBitmapInfo)kCGImageAlphaLast,
                                  provider, NULL, true, kCGRenderingIntentDefault);
    UIImage *image = cg ? [UIImage imageWithCGImage:cg] : nil;
    if (cg) CGImageRelease(cg);
    CGColorSpaceRelease(space);
    CGDataProviderRelease(provider);
    return image;
}
