//
//  QingSwiftString.h
//
//  Decodes Swift native String values that are stored inline in host memory
//  (16 bytes, two 64-bit words) into NSString, using plain Objective-C only.
//  The host app is written in Swift while this dylib must not contain any
//  Swift code, so all decoding happens here against the Swift 5 stable ABI
//  representation.
//
//  Layout facts (measured on arm64 with the Swift 6 toolchain; iOS arm64 is
//  the same). With w0 = first word, w1 = second word, nib0 = w0 >> 60 and
//  nib1 = w1 >> 60:
//
//  1. Small string (inline, at most 15 UTF-8 bytes):
//       nib1 == 0xE for pure ASCII, 0xA when non-ASCII is present.
//       count = (w1 >> 56) & 0xF; the bytes are the first `count` bytes at
//       the value address itself (little endian: w0's 8 bytes come first).
//       Empty string: w0 == 0, w1 == 0xE000000000000000.
//  2. Large string (Swift's own storage; nib0 has bit 0 set):
//       nib0: 0xF heap ASCII, 0x3 heap non-ASCII, 0xD literal ASCII,
//             0x1 literal non-ASCII. nib0 bit 1 (0x2) set means heap
//             (tail-allocated), clear means immortal literal.
//       count = w0 & 0xFFFFFFFFFFFF; pointer = w1 & 0x7FFFFFFFFFFFFFFE
//       (clears the bit 63 tag and bit 0). UTF-8 bytes start at
//       pointer + 32 for both heap storage (_StringStorage: isa, refcount,
//       capacity and countAndFlags words) and immortal literals.
//  3. Bridged NSString (nib0 & 0x3 == 0):
//       nib0: 0xC pure ASCII, 0x0 non-ASCII. The object reference is w1 with
//       the Swift tag bits 60-62 cleared; bit 63 and the low bits stay.
//
//  Everything in this file is `static`, so it must be included at most once
//  per translation unit (same convention as the other headers in this
//  directory). It only depends on Foundation so it also compiles on macOS
//  for off-device testing.
//

#pragma once

#import <Foundation/Foundation.h>

// Decodes the Swift String stored at `address` (two 64-bit words). Returns a new
// autoreleased NSString, or nil when address is NULL or the value cannot be decoded safely.
static NSString *QingDecodeSwiftString(const void *address);

static NSString *QingDecodeSwiftString(const void *address) {
    if (address == NULL) {
        return nil;
    }

    // The value may not be 8-byte aligned (e.g. a String field inside a
    // struct), so read both words with memcpy instead of pointer casts.
    uint64_t words[2] = {0, 0};
    memcpy(words, address, sizeof(words));
    uint64_t w0 = words[0];
    uint64_t w1 = words[1];
    unsigned int nib0 = (unsigned int)(w0 >> 60);
    unsigned int nib1 = (unsigned int)(w1 >> 60);

    // 1. Small string: UTF-8 bytes stored inline in the two words.
    //    nib1 is 0xE (pure ASCII) or 0xA (non-ASCII present).
    if ((nib1 & 0xB) == 0xA) {
        NSUInteger count = (NSUInteger)((w1 >> 56) & 0xF);
        @try {
            return [[NSString alloc] initWithBytes:address
                                            length:count
                                          encoding:NSUTF8StringEncoding];
        } @catch (...) {
            return nil;
        }
    }

    // 2. Large string in Swift's own (heap or immortal literal) storage.
    if ((nib0 & 0x1) == 0x1) {
        uint64_t count = w0 & 0xFFFFFFFFFFFFULL;
        if (count == 0) {
            return @"";
        }
        if (count > (1ULL << 20)) {
            return nil;
        }
        uint64_t pointer = w1 & 0x7FFFFFFFFFFFFFFEULL;
        if (pointer < 0x1000) {
            return nil;
        }
        // Heap storage and immortal literals both keep the UTF-8 bytes
        // 32 bytes past the untagged pointer (verified with memory dumps).
        const uint8_t *bytes = (const uint8_t *)pointer + 32;
        @try {
            return [[NSString alloc] initWithBytes:bytes
                                            length:(NSUInteger)count
                                          encoding:NSUTF8StringEncoding];
        } @catch (...) {
            return nil;
        }
    }

    // 3. Bridged NSString: keep bit 63 and the low bits of w1, clear the
    //    Swift tag bits 60-62.
    if ((nib0 & 0x3) == 0x0) {
        id object = (__bridge id)(void *)(uintptr_t)(w1 & 0x8FFFFFFFFFFFFFFFULL);
        if ((uintptr_t)object < 0x1000) {
            return nil;
        }
        @try {
            if ([object isKindOfClass:[NSString class]]) {
                return [object copy];
            }
        } @catch (...) {
            return nil;
        }
    }

    return nil;
}
