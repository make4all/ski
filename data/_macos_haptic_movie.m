// Native macOS AVFoundation + CoreGraphics renderer for Ski Haptic Visualizer movies & video overlays.
// Compiled automatically on demand by `data/visualize_skier_haptics.py`.
//
// Supports:
//   1. Standalone `.mp4` (H.264) or transparent-alpha `.mov` (Apple ProRes 4444) haptic animations.
//   2. Direct HUD overlay compositing onto existing camera `.MOV` / `.MP4` clips (preserving upright
//      portrait/landscape orientation via `preferredTransform` and passing through original audio).

#import <AVFoundation/AVFoundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreText/CoreText.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    double t_ms;
    int duty[5];
    int amp[5];
    int flags; // 1=disc, 2=unplug_r, 4=rep_r, 8=stick_pushed, 16=both_back, 32=stick_fault
    double stick_x;
    double stick_y;
    int stick_click; // 0=off, 1=pressed, 2=latched
    int front_m5;
    int back_top;
    int back_bot;
    uint32_t banner_rgb;
    uint32_t border_rgb;
} FrameNumeric;

@interface FrameTable : NSObject
@property(nonatomic, assign) FrameNumeric *nums;
@property(nonatomic, strong) NSMutableArray<NSString *> *signalBanners;
@property(nonatomic, strong) NSMutableArray<NSString *> *subBanners;
@property(nonatomic, strong) NSMutableArray<NSString *> *engineLabels;
@property(nonatomic, strong) NSMutableArray<NSString *> *pressedLabels;
@property(nonatomic, strong) NSMutableArray<NSString *> *timeLabels;
@property(nonatomic, assign) NSInteger count;
@end

@implementation FrameTable
- (void)dealloc {
    if (_nums) {
        free(_nums);
        _nums = NULL;
    }
}
@end

static FrameTable *loadFrameTSV(NSString *path) {
    NSError *err = nil;
    NSString *content = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:&err];
    if (!content) {
        fprintf(stderr, "Failed to read TSV %s: %s\n", path.UTF8String, err.localizedDescription.UTF8String);
        return nil;
    }
    NSArray<NSString *> *lines = [content componentsSeparatedByCharactersInSet:[NSCharacterSet newlineCharacterSet]];
    NSMutableArray<NSString *> *validLines = [NSMutableArray arrayWithCapacity:lines.count];
    for (NSString *ln in lines) {
        if (ln.length > 0 && [ln characterAtIndex:0] != '#') {
            [validLines addObject:ln];
        }
    }
    NSInteger n = validLines.count;
    if (n == 0) {
        fprintf(stderr, "No frame rows found in %s\n", path.UTF8String);
        return nil;
    }
    FrameTable *tbl = [[FrameTable alloc] init];
    tbl.count = n;
    tbl.nums = (FrameNumeric *)calloc((size_t)n, sizeof(FrameNumeric));
    tbl.signalBanners = [NSMutableArray arrayWithCapacity:(NSUInteger)n];
    tbl.subBanners = [NSMutableArray arrayWithCapacity:(NSUInteger)n];
    tbl.engineLabels = [NSMutableArray arrayWithCapacity:(NSUInteger)n];
    tbl.pressedLabels = [NSMutableArray arrayWithCapacity:(NSUInteger)n];
    tbl.timeLabels = [NSMutableArray arrayWithCapacity:(NSUInteger)n];

    for (NSInteger i = 0; i < n; i++) {
        NSArray<NSString *> *cols = [validLines[(NSUInteger)i] componentsSeparatedByString:@"\t"];
        if (cols.count < 25) {
            fprintf(stderr, "Malformed TSV row %ld (cols=%lu)\n", (long)i, (unsigned long)cols.count);
            return nil;
        }
        FrameNumeric *fn = &tbl.nums[i];
        fn->t_ms = cols[0].doubleValue;
        for (int m = 0; m < 5; m++) {
            fn->duty[m] = cols[1 + m].intValue;
            fn->amp[m] = cols[6 + m].intValue;
        }
        fn->flags = cols[11].intValue;
        fn->stick_x = cols[12].doubleValue;
        fn->stick_y = cols[13].doubleValue;
        fn->stick_click = cols[14].intValue;
        fn->front_m5 = cols[15].intValue;
        fn->back_top = cols[16].intValue;
        fn->back_bot = cols[17].intValue;
        unsigned int brgb = 0x1E293B, orgb = 0x475569;
        [[NSScanner scannerWithString:cols[18]] scanHexInt:&brgb];
        [[NSScanner scannerWithString:cols[19]] scanHexInt:&orgb];
        fn->banner_rgb = brgb;
        fn->border_rgb = orgb;

        [tbl.signalBanners addObject:cols[20]];
        [tbl.subBanners addObject:cols[21]];
        [tbl.engineLabels addObject:cols[22]];
        [tbl.pressedLabels addObject:cols[23]];
        [tbl.timeLabels addObject:cols[24]];
    }
    return tbl;
}

static void setRGB(CGContextRef ctx, uint32_t hex, CGFloat alpha, BOOL stroke) {
    CGFloat r = ((hex >> 16) & 0xFF) / 255.0;
    CGFloat g = ((hex >> 8) & 0xFF) / 255.0;
    CGFloat b = (hex & 0xFF) / 255.0;
    if (stroke) {
        CGContextSetRGBStrokeColor(ctx, r, g, b, alpha);
    } else {
        CGContextSetRGBFillColor(ctx, r, g, b, alpha);
    }
}

static void addRoundedRect(CGContextRef ctx, CGRect r, CGFloat rad) {
    CGFloat maxR = fmin(r.size.width, r.size.height) * 0.5;
    if (rad > maxR) rad = maxR;
    CGPathRef p = CGPathCreateWithRoundedRect(r, rad, rad, NULL);
    CGContextAddPath(ctx, p);
    CGPathRelease(p);
}

static void fillStrokeRoundRect(
    CGContextRef ctx, CGRect r, CGFloat rad,
    uint32_t fillHex, CGFloat fillA,
    uint32_t strokeHex, CGFloat strokeA, CGFloat lw
) {
    if (fillA > 0.0) {
        addRoundedRect(ctx, r, rad);
        setRGB(ctx, fillHex, fillA, NO);
        CGContextFillPath(ctx);
    }
    if (strokeA > 0.0 && lw > 0.0) {
        addRoundedRect(ctx, r, rad);
        setRGB(ctx, strokeHex, strokeA, YES);
        CGContextSetLineWidth(ctx, lw);
        CGContextStrokePath(ctx);
    }
}

static void fillStrokeCircle(
    CGContextRef ctx, CGFloat cx, CGFloat cy, CGFloat rad,
    uint32_t fillHex, CGFloat fillA,
    uint32_t strokeHex, CGFloat strokeA, CGFloat lw
) {
    CGRect r = CGRectMake(cx - rad, cy - rad, rad * 2.0, rad * 2.0);
    if (fillA > 0.0) {
        setRGB(ctx, fillHex, fillA, NO);
        CGContextFillEllipseInRect(ctx, r);
    }
    if (strokeA > 0.0 && lw > 0.0) {
        setRGB(ctx, strokeHex, strokeA, YES);
        CGContextSetLineWidth(ctx, lw);
        CGContextStrokeEllipseInRect(ctx, r);
    }
}

// Draw single-line text in a top-down (flipped Y) CGContext.
// align: 0 = left, 1 = center, 2 = right. y is vertical center of text.
static void drawText(
    CGContextRef ctx, NSString *text,
    CGFloat x, CGFloat y, CGFloat fontSize, BOOL bold,
    uint32_t hexColor, CGFloat alpha, int align, CGFloat maxWidth
) {
    if (!text || text.length == 0) return;
    CFStringRef fontName = bold ? CFSTR("HelveticaNeue-Bold") : CFSTR("HelveticaNeue");
    CTFontRef font = CTFontCreateWithName(fontName, fontSize, NULL);
    CGFloat r = ((hexColor >> 16) & 0xFF) / 255.0;
    CGFloat g = ((hexColor >> 8) & 0xFF) / 255.0;
    CGFloat b = (hexColor & 0xFF) / 255.0;
    CGFloat comps[4] = {r, g, b, alpha};
    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    CGColorRef cgCol = CGColorCreate(cs, comps);

    NSDictionary *attrs = @{
        (__bridge NSString *)kCTFontAttributeName : (__bridge id)font,
        (__bridge NSString *)kCTForegroundColorAttributeName : (__bridge id)cgCol,
    };
    NSAttributedString *attrStr = [[NSAttributedString alloc] initWithString:text attributes:attrs];
    CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)attrStr);

    if (maxWidth > 10.0) {
        double w0 = CTLineGetTypographicBounds(line, NULL, NULL, NULL);
        if (w0 > maxWidth) {
            NSAttributedString *ell = [[NSAttributedString alloc] initWithString:@"…" attributes:attrs];
            CTLineRef tok = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)ell);
            CTLineRef trunc = CTLineCreateTruncatedLine(line, maxWidth, kCTLineTruncationEnd, tok);
            CFRelease(tok);
            if (trunc) {
                CFRelease(line);
                line = trunc;
            }
        }
    }

    CGFloat ascent = 0, descent = 0, leading = 0;
    double width = CTLineGetTypographicBounds(line, &ascent, &descent, &leading);
    CGFloat drawX = x;
    if (align == 1) drawX = x - width * 0.5;
    else if (align == 2) drawX = x - width;
    // Baseline in top-down coords so visual cap-height center lands on y
    CGFloat baselineY = y + (ascent - descent) * 0.36;

    CGContextSaveGState(ctx);
    CGContextSetTextMatrix(ctx, CGAffineTransformMakeScale(1.0, -1.0));
    CGContextSetTextPosition(ctx, drawX, baselineY);
    CTLineDraw(line, ctx);
    CGContextRestoreGState(ctx);

    CFRelease(line);
    CGColorRelease(cgCol);
    CGColorSpaceRelease(cs);
    CFRelease(font);
}

static void drawSkierSilhouette(CGContextRef ctx, CGFloat bx, CGFloat by, CGFloat bw, CGFloat bh, BOOL frontPov) {
    // Helper mapping normalized [0..1]x[0..1] body box coords to pixels
    CGFloat (^X)(CGFloat) = ^CGFloat(CGFloat u) {
        CGFloat uu = frontPov ? (1.0 - u) : u;
        return bx + uu * bw;
    };
    CGFloat (^Y)(CGFloat) = ^CGFloat(CGFloat v) {
        return by + v * bh;
    };

    // Helmet / Head
    fillStrokeCircle(ctx, X(0.50), Y(0.115), bw * 0.085, 0x1E293B, 0.96, 0x64748B, 0.95, fmax(1.4, bw * 0.006));
    // Goggles band
    fillStrokeRoundRect(
        ctx,
        CGRectMake(bx + 0.43 * bw, Y(0.095), 0.14 * bw, 0.038 * bh),
        bw * 0.015, 0x0F172A, 0.95, 0x38BDF8, 0.55, fmax(1.0, bw * 0.004)
    );

    // Torso + Arms + Legs silhouette polygon
    const CGFloat pts[][2] = {
        {0.46, 0.195}, {0.54, 0.195}, // neck
        {0.69, 0.235},                // right shoulder
        {0.89, 0.555}, {0.82, 0.595}, // right wrist outer/inner
        {0.66, 0.355},                // right armpit
        {0.64, 0.625},                // right hip
        {0.67, 0.955}, {0.55, 0.955}, // right leg
        {0.50, 0.685},                // crotch
        {0.45, 0.955}, {0.33, 0.955}, // left leg
        {0.36, 0.625},                // left hip
        {0.34, 0.355},                // left armpit
        {0.18, 0.595}, {0.11, 0.555}, // left wrist inner/outer
        {0.31, 0.235},                // left shoulder
    };
    size_t nPts = sizeof(pts) / sizeof(pts[0]);
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, X(pts[0][0]), Y(pts[0][1]));
    for (size_t i = 1; i < nPts; i++) {
        CGContextAddLineToPoint(ctx, X(pts[i][0]), Y(pts[i][1]));
    }
    CGContextClosePath(ctx);
    setRGB(ctx, 0x17253B, 0.95, NO);
    CGContextFillPath(ctx);

    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, X(pts[0][0]), Y(pts[0][1]));
    for (size_t i = 1; i < nPts; i++) {
        CGContextAddLineToPoint(ctx, X(pts[i][0]), Y(pts[i][1]));
    }
    CGContextClosePath(ctx);
    setRGB(ctx, 0x64748B, 0.85, YES);
    CGContextSetLineWidth(ctx, fmax(1.5, bw * 0.006));
    CGContextStrokePath(ctx);

    // Center spine / zipper reference line
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, X(0.50), Y(0.205));
    CGContextAddLineToPoint(ctx, X(0.50), Y(0.635));
    setRGB(ctx, 0x334155, 0.75, YES);
    CGContextSetLineWidth(ctx, fmax(1.0, bw * 0.004));
    CGContextStrokePath(ctx);
}

static void drawHudCard(
    CGContextRef ctx,
    CGRect card,
    FrameTable *tbl,
    NSInteger centerIdx,
    NSInteger leadFrames,
    CGFloat cardAlpha,
    BOOL frontPov
) {
    FrameNumeric *fn = &tbl.nums[centerIdx];
    NSString *sigBanner = tbl.signalBanners[(NSUInteger)centerIdx];
    NSString *subBanner = tbl.subBanners[(NSUInteger)centerIdx];
    NSString *engLabel = tbl.engineLabels[(NSUInteger)centerIdx];
    NSString *pressedLbl = tbl.pressedLabels[(NSUInteger)centerIdx];
    NSString *timeLbl = tbl.timeLabels[(NSUInteger)centerIdx];

    CGFloat x0 = card.origin.x;
    CGFloat y0 = card.origin.y;
    CGFloat W = card.size.width;
    CGFloat H = card.size.height;
    CGFloat S = fmin(W / 480.0, H / 500.0);

    BOOL anyActive = ![engLabel isEqualToString:@"IDLE"] && ![engLabel isEqualToString:@"SLEEP"];
    uint32_t outerBorder = anyActive ? fn->border_rgb : 0x334155;

    // 1. Card Container
    fillStrokeRoundRect(
        ctx, card, 15.0 * S,
        0x080F1E, cardAlpha,
        outerBorder, anyActive ? 0.92 : 0.70, fmax(1.5, 2.2 * S)
    );

    // 2. Top Metadata Row
    drawText(ctx, timeLbl, x0 + 14.0 * S, y0 + 14.0 * S, fmax(8.5, 10.8 * S), YES, 0x94A3B8, 0.95, 0, W * 0.62);
    NSString *povTxt = frontPov ? @"FRONT POV" : @"GUIDE POV";
    drawText(ctx, povTxt, x0 + W - 14.0 * S, y0 + 14.0 * S, fmax(8.5, 10.2 * S), YES, 0xCBD5E1, 0.90, 2, W * 0.32);

    // 3. SIGNAL SENT Banner Pill Above Skier
    CGRect bannerRect = CGRectMake(x0 + 12.0 * S, y0 + 27.0 * S, W - 24.0 * S, 60.0 * S);
    fillStrokeRoundRect(
        ctx, bannerRect, 11.0 * S,
        fn->banner_rgb, anyActive ? 0.95 : 0.80,
        fn->border_rgb, 0.95, fmax(1.5, 2.1 * S)
    );
    NSString *topSig = [NSString stringWithFormat:@"SIGNAL:  %@", sigBanner];
    drawText(
        ctx, topSig,
        CGRectGetMidX(bannerRect), bannerRect.origin.y + 21.0 * S,
        fmax(11.0, 16.8 * S), YES, 0xFFFFFF, 1.0, 1, bannerRect.size.width - 18.0 * S
    );
    drawText(
        ctx, subBanner,
        CGRectGetMidX(bannerRect), bannerRect.origin.y + 43.0 * S,
        fmax(8.5, 11.2 * S), NO, 0xE2E8F0, 0.96, 1, bannerRect.size.width - 18.0 * S
    );

    // 4. Main Stage Split: Left = Skier Body & 5 Buzzers | Right = Guide Handheld Front & Back
    CGFloat stageTop = y0 + 95.0 * S;
    CGFloat stageH = H - 193.0 * S;
    CGFloat splitX = x0 + W * 0.525;

    // Vertical divider
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, splitX, stageTop + 4.0 * S);
    CGContextAddLineToPoint(ctx, splitX, stageTop + stageH - 4.0 * S);
    setRGB(ctx, 0x1E293B, 0.9, YES);
    CGContextSetLineWidth(ctx, fmax(1.0, 1.3 * S));
    CGContextStrokePath(ctx);

    // --- 4A. SKIER BODY & 5 BUZZERS ---
    CGFloat bodyBoxX = x0 + 10.0 * S;
    CGFloat bodyBoxW = (splitX - x0) - 18.0 * S;
    CGFloat bodyBoxY = stageTop + 18.0 * S;
    CGFloat bodyBoxH = stageH - 22.0 * S;

    NSString *leftHdr = frontPov ? @"SKIER R" : @"SKIER L";
    NSString *rightHdr = frontPov ? @"SKIER L" : @"SKIER R";
    drawText(ctx, leftHdr, bodyBoxX + 4.0 * S, stageTop + 9.0 * S, fmax(8.0, 10.0 * S), YES, 0x38BDF8, 0.90, 0, bodyBoxW * 0.48);
    drawText(ctx, rightHdr, bodyBoxX + bodyBoxW - 4.0 * S, stageTop + 9.0 * S, fmax(8.0, 10.0 * S), YES, 0xA78BFA, 0.90, 2, bodyBoxW * 0.48);

    drawSkierSilhouette(ctx, bodyBoxX, bodyBoxY, bodyBoxW, bodyBoxH, frontPov);

    // 5 Motor slots: chest_left, chest_right, left_arm (upper), left_arm_2 (lower), right_arm
    const CGFloat mPos[5][2] = {
        {0.405, 0.345}, // Chest L
        {0.595, 0.345}, // Chest R
        {0.255, 0.435}, // L-Arm Up
        {0.155, 0.565}, // L-Arm Low
        {0.845, 0.565}, // R-Arm
    };
    const uint32_t mCols[5] = {0x38BDF8, 0xA78BFA, 0x34D399, 0x2DD4BF, 0xFB7185};
    NSArray<NSString *> *mShort = @[@"Chest L", @"Chest R", @"L-Up", @"L-Low", @"R-Arm"];
    // Label vertical offset direction so Chest & Arm labels never collide
    const CGFloat lblDy[5] = {-25.0, -25.0, -23.0, 25.0, 25.0};

    BOOL unplugR = (fn->flags & 2) != 0;
    double phase = fmod(fn->t_ms / 220.0, 1.0);
    if (phase < 0) phase += 1.0;

    for (int m = 0; m < 5; m++) {
        CGFloat u = frontPov ? (1.0 - mPos[m][0]) : mPos[m][0];
        CGFloat mx = bodyBoxX + u * bodyBoxW;
        CGFloat my = bodyBoxY + mPos[m][1] * bodyBoxH;
        int amp = fn->amp[m];
        uint32_t col = mCols[m];
        CGFloat baseR = 10.5 * S;

        if (m == 1 && unplugR) {
            fillStrokeCircle(ctx, mx, my, baseR, 0x450A0A, 0.95, 0xEF4444, 0.95, fmax(1.5, 2.0 * S));
            drawText(ctx, @"X", mx, my, fmax(9.0, 12.0 * S), YES, 0xFCA5A5, 1.0, 1, 30.0);
            drawText(ctx, @"UNPLUG", mx, my + lblDy[m] * S, fmax(8.0, 9.5 * S), YES, 0xFCA5A5, 0.95, 1, 80.0 * S);
            continue;
        }

        if (amp > 0) {
            CGFloat norm = amp / 100.0;
            // Expanding concentric vibration rings
            for (int rIdx = 0; rIdx < 2; rIdx++) {
                CGFloat rp = fmod(phase + rIdx * 0.5, 1.0);
                CGFloat ringR = baseR + (6.0 + 22.0 * norm * rp) * S;
                CGFloat ringA = (1.0 - rp) * (0.35 + 0.50 * norm);
                fillStrokeCircle(ctx, mx, my, ringR, col, 0.0, col, ringA, fmax(1.4, 2.4 * S));
            }
            // Soft outer glow
            fillStrokeCircle(ctx, mx, my, baseR + (5.0 + 8.0 * norm) * S, col, 0.28 + 0.25 * norm, col, 0.0, 0.0);
            // Active puck
            fillStrokeCircle(
                ctx, mx, my, baseR * (1.0 + 0.22 * norm),
                col, 0.98, 0xFFFFFF, 0.98, fmax(1.5, 2.2 * S)
            );
            NSString *actTxt = [NSString stringWithFormat:@"%@ %d%%", mShort[(NSUInteger)m], amp];
            CGFloat tagW = fmax(60.0, 78.0 * S);
            CGFloat tagH = fmax(14.5, 18.0 * S);
            CGFloat tagX = fmin(fmax(mx - tagW * 0.5, x0 + 5.0 * S), splitX - tagW - 3.0 * S);
            CGRect tagR = CGRectMake(tagX, my + lblDy[m] * S - tagH * 0.5, tagW, tagH);
            fillStrokeRoundRect(ctx, tagR, 5.5 * S, 0x0F172A, 0.94, col, 0.90, fmax(1.0, 1.3 * S));
            drawText(ctx, actTxt, CGRectGetMidX(tagR), my + lblDy[m] * S, fmax(6.8, 9.2 * S), YES, 0xFFFFFF, 1.0, 1, tagW - 4.0);
        } else {
            fillStrokeCircle(ctx, mx, my, baseR * 0.82, 0x0F172A, 0.92, col, 0.45, fmax(1.0, 1.4 * S));
            drawText(ctx, mShort[(NSUInteger)m], mx, my + lblDy[m] * S, fmax(6.5, 8.8 * S), NO, 0x94A3B8, 0.82, 1, fmax(46.0, 64.0 * S));
        }
    }

    // --- 4B. GUIDE HANDHELD FRONT & BACK ---
    CGFloat hhX = splitX + 8.0 * S;
    CGFloat hhW = (x0 + W) - hhX - 10.0 * S;
    drawText(ctx, @"HANDHELD", hhX + hhW * 0.5, stageTop + 9.0 * S, fmax(8.5, 10.5 * S), YES, 0xE2E8F0, 0.95, 1, hhW);

    CGFloat shellTop = stageTop + 34.0 * S;
    CGFloat shellH = stageH - 64.0 * S;
    CGFloat shellW = fmin(hhW * 0.45, shellH * 0.42);
    CGFloat gapW = fmax(5.0 * S, (hhW - 2.0 * shellW) / 3.0);
    CGFloat frontX = hhX + gapW;
    CGFloat backX = frontX + shellW + gapW;

    drawText(ctx, @"FRONT", frontX + shellW * 0.5, shellTop - 10.0 * S, fmax(8.0, 10.0 * S), YES, 0x94A3B8, 0.92, 1, shellW);
    drawText(ctx, @"BACK", backX + shellW * 0.5, shellTop - 10.0 * S, fmax(8.0, 10.0 * S), YES, 0x94A3B8, 0.92, 1, shellW);

    // Front orange 3D-printed shell
    CGRect frontShell = CGRectMake(frontX, shellTop, shellW, shellH);
    fillStrokeRoundRect(ctx, frontShell, 16.0 * S, 0x431407, 0.96, 0xEA580C, 0.95, fmax(1.4, 2.0 * S));

    // Front Top: 2D Thumbstick Well & Cap
    BOOL stickPushed = (fn->flags & 8) != 0;
    BOOL stickFault = (fn->flags & 32) != 0;
    CGFloat jCx = CGRectGetMidX(frontShell);
    CGFloat jCy = shellTop + shellH * 0.21;
    CGFloat jWellR = fmin(shellW * 0.36, shellH * 0.14);
    uint32_t wellEdge = stickFault ? 0xEF4444 : (stickPushed ? 0x38BDF8 : 0x9A3412);
    fillStrokeCircle(ctx, jCx, jCy, jWellR, 0x0F172A, 0.96, wellEdge, 0.95, (stickPushed || stickFault) ? 2.4 * S : 1.3 * S);

    // Crosshairs
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, jCx - jWellR * 0.78, jCy);
    CGContextAddLineToPoint(ctx, jCx + jWellR * 0.78, jCy);
    CGContextMoveToPoint(ctx, jCx, jCy - jWellR * 0.78);
    CGContextAddLineToPoint(ctx, jCx, jCy + jWellR * 0.78);
    setRGB(ctx, 0x1E293B, 0.9, YES);
    CGContextSetLineWidth(ctx, fmax(0.9, 1.1 * S));
    CGContextStrokePath(ctx);

    // Deflected thumbstick cap (+Y push moves UP on screen -> -Y pixel offset)
    CGFloat capX = jCx + (CGFloat)fn->stick_x * (jWellR * 0.54);
    CGFloat capY = jCy - (CGFloat)fn->stick_y * (jWellR * 0.54);
    uint32_t capCol = stickFault ? 0xEF4444 : (fn->stick_click == 1 ? 0xFACC15 : (stickPushed ? 0x38BDF8 : 0xF97316));
    if (stickPushed || fn->stick_click == 1) {
        fillStrokeCircle(ctx, capX, capY, jWellR * 0.62, capCol, 0.36, capCol, 0.0, 0.0);
    }
    if (fn->stick_click > 0) {
        fillStrokeCircle(ctx, capX, capY, jWellR * 0.56, 0, 0.0, 0xFACC15, 0.95, fmax(1.5, 2.2 * S));
    }
    fillStrokeCircle(ctx, capX, capY, jWellR * 0.38, capCol, 0.98, 0xFFFFFF, 0.95, fmax(1.2, 1.6 * S));

    // Front Middle: M5StickS3 OLED Screen
    CGRect oledR = CGRectMake(frontX + shellW * 0.15, shellTop + shellH * 0.40, shellW * 0.70, shellH * 0.27);
    fillStrokeRoundRect(ctx, oledR, 6.0 * S, 0x020617, 0.98, 0x334155, 0.90, fmax(1.0, 1.3 * S));
    drawText(ctx, engLabel, CGRectGetMidX(oledR), CGRectGetMidY(oledR), fmax(8.0, 10.2 * S), YES, 0x38BDF8, 0.98, 1, oledR.size.width - 6.0 * S);

    // Front Bottom: M5 STOP button
    CGRect m5R = CGRectMake(frontX + shellW * 0.16, shellTop + shellH * 0.72, shellW * 0.68, shellH * 0.20);
    if (fn->front_m5 > 0) {
        fillStrokeRoundRect(
            ctx, CGRectInset(m5R, -4.0 * S, -4.0 * S), 10.0 * S,
            0xF97316, fn->front_m5 == 1 ? 0.42 : 0.20, 0, 0.0, 0.0
        );
    }
    uint32_t m5Fill = (fn->front_m5 == 1) ? 0xFB923C : ((fn->front_m5 == 2) ? 0x7C2D12 : 0x1E293B);
    fillStrokeRoundRect(
        ctx, m5R, 8.0 * S, m5Fill, 0.98,
        fn->front_m5 > 0 ? 0xFFFFFF : 0x64748B, 0.95, fn->front_m5 > 0 ? 2.0 * S : 1.2 * S
    );
    drawText(ctx, @"M5 STOP", CGRectGetMidX(m5R), CGRectGetMidY(m5R), fmax(7.5, 9.5 * S), YES, fn->front_m5 > 0 ? 0xFFFFFF : 0x94A3B8, 0.98, 1, m5R.size.width - 4.0 * S);

    // Back orange shell
    CGRect backShell = CGRectMake(backX, shellTop, shellW, shellH);
    fillStrokeRoundRect(ctx, backShell, 16.0 * S, 0x431407, 0.96, 0xEA580C, 0.95, fmax(1.4, 2.0 * S));

    BOOL bothBack = (fn->flags & 16) != 0;
    if (bothBack) {
        CGRect haloR = CGRectMake(backX + shellW * 0.08, shellTop + shellH * 0.08, shellW * 0.84, shellH * 0.84);
        fillStrokeRoundRect(ctx, haloR, 12.0 * S, 0xEF4444, 0.36, 0xFCA5A5, 0.95, fmax(1.6, 2.2 * S));
    }

    // Back Top Paddle (Blue = FASTER)
    CGRect btR = CGRectMake(backX + shellW * 0.14, shellTop + shellH * 0.12, shellW * 0.72, shellH * 0.34);
    if (fn->back_top > 0) {
        fillStrokeRoundRect(
            ctx, CGRectInset(btR, -4.0 * S, -4.0 * S), 11.0 * S,
            bothBack ? 0xEF4444 : 0x38BDF8, fn->back_top == 1 ? 0.44 : 0.20, 0, 0.0, 0.0
        );
    }
    uint32_t btFill = bothBack ? 0xDC2626 : ((fn->back_top == 1) ? 0x0284C7 : ((fn->back_top == 2) ? 0x075985 : 0x1E293B));
    fillStrokeRoundRect(
        ctx, btR, 9.0 * S, btFill, 0.98,
        fn->back_top > 0 ? 0xFFFFFF : 0x38BDF8, 0.95, fn->back_top > 0 ? 2.1 * S : 1.2 * S
    );
    drawText(ctx, @"TOP", CGRectGetMidX(btR), CGRectGetMidY(btR) - 7.0 * S, fmax(7.5, 9.5 * S), YES, fn->back_top > 0 ? 0xFFFFFF : 0x7DD3FC, 0.98, 1, btR.size.width - 4.0 * S);
    drawText(ctx, @"FASTER", CGRectGetMidX(btR), CGRectGetMidY(btR) + 7.0 * S, fmax(7.5, 9.2 * S), YES, fn->back_top > 0 ? 0xFFFFFF : 0x7DD3FC, 0.95, 1, btR.size.width - 4.0 * S);

    // Back Bottom Paddle (Red = SLOWER)
    CGRect bbR = CGRectMake(backX + shellW * 0.14, shellTop + shellH * 0.54, shellW * 0.72, shellH * 0.34);
    if (fn->back_bot > 0) {
        fillStrokeRoundRect(
            ctx, CGRectInset(bbR, -4.0 * S, -4.0 * S), 11.0 * S,
            bothBack ? 0xEF4444 : 0xF97316, fn->back_bot == 1 ? 0.44 : 0.20, 0, 0.0, 0.0
        );
    }
    uint32_t bbFill = bothBack ? 0xDC2626 : ((fn->back_bot == 1) ? 0xEA580C : ((fn->back_bot == 2) ? 0x7C2D12 : 0x1E293B));
    fillStrokeRoundRect(
        ctx, bbR, 9.0 * S, bbFill, 0.98,
        fn->back_bot > 0 ? 0xFFFFFF : 0xF87171, 0.95, fn->back_bot > 0 ? 2.1 * S : 1.2 * S
    );
    drawText(ctx, @"BOTTOM", CGRectGetMidX(bbR), CGRectGetMidY(bbR) - 7.0 * S, fmax(7.5, 9.5 * S), YES, fn->back_bot > 0 ? 0xFFFFFF : 0xFCA5A5, 0.98, 1, bbR.size.width - 4.0 * S);
    drawText(ctx, @"SLOWER", CGRectGetMidX(bbR), CGRectGetMidY(bbR) + 7.0 * S, fmax(7.5, 9.2 * S), YES, fn->back_bot > 0 ? 0xFFFFFF : 0xFCA5A5, 0.95, 1, bbR.size.width - 4.0 * S);

    // Active Input Summary Pill below Front/Back Handhelds
    BOOL hasPress = ![pressedLbl isEqualToString:@"None"];
    CGRect pressPill = CGRectMake(hhX + 4.0 * S, shellTop + shellH + 8.0 * S, hhW - 8.0 * S, 20.0 * S);
    fillStrokeRoundRect(
        ctx, pressPill, 6.0 * S,
        hasPress ? 0x1E293B : 0x0F172A, 0.92,
        hasPress ? 0xFACC15 : 0x334155, 0.85, fmax(1.0, 1.2 * S)
    );
    NSString *pSummary = [NSString stringWithFormat:@"INPUT: %@", pressedLbl];
    drawText(
        ctx, pSummary,
        CGRectGetMidX(pressPill), CGRectGetMidY(pressPill),
        fmax(7.5, 9.5 * S), YES, hasPress ? 0xFEF08A : 0x64748B, 0.98, 1, pressPill.size.width - 10.0 * S
    );

    // 5. Bottom Strip: Rolling 5-Channel Waveform Timeline (-2.5s .. NOW .. +2.5s)
    CGRect waveBox = CGRectMake(x0 + 12.0 * S, y0 + H - 90.0 * S, W - 24.0 * S, 78.0 * S);
    fillStrokeRoundRect(ctx, waveBox, 10.0 * S, 0x050B16, 0.94, 0x1E293B, 0.90, fmax(1.0, 1.3 * S));

    CGFloat labelColW = fmax(42.0, 54.0 * S);
    CGFloat plotX0 = waveBox.origin.x + labelColW;
    CGFloat plotW = waveBox.size.width - labelColW - 8.0 * S;
    CGFloat laneH = (waveBox.size.height - 10.0 * S) / 5.0;
    NSInteger winSpan = fmax(1, leadFrames);

    const int kDutyPct[16] = {0, 1, 2, 3, 5, 6, 9, 12, 16, 21, 27, 35, 46, 59, 77, 100};
    for (int m = 0; m < 5; m++) {
        CGFloat ly = waveBox.origin.y + 5.0 * S + m * laneH;
        drawText(ctx, mShort[(NSUInteger)m], waveBox.origin.x + 6.0 * S, ly + laneH * 0.5, fmax(6.4, 8.6 * S), YES, mCols[m], 0.92, 0, labelColW - 6.0);

        // Baseline
        CGFloat baseY = ly + laneH - 2.0 * S;
        CGContextBeginPath(ctx);
        CGContextMoveToPoint(ctx, plotX0, baseY);
        CGContextAddLineToPoint(ctx, plotX0 + plotW, baseY);
        setRGB(ctx, 0x1E293B, 0.65, YES);
        CGContextSetLineWidth(ctx, 0.8);
        CGContextStrokePath(ctx);

        // Filled waveform polygon across [-winSpan .. +winSpan] using exact instantaneous duty
        CGContextBeginPath(ctx);
        CGContextMoveToPoint(ctx, plotX0, baseY);
        for (NSInteger di = -winSpan; di <= winSpan; di++) {
            NSInteger rIdx = centerIdx + di;
            if (rIdx < 0) rIdx = 0;
            if (rIdx >= tbl.count) rIdx = tbl.count - 1;
            int dVal = tbl.nums[rIdx].duty[m];
            if (dVal < 0) dVal = 0;
            if (dVal > 15) dVal = 15;
            int a = kDutyPct[dVal];
            if (m == 1 && (tbl.nums[rIdx].flags & 2)) a = 0;
            CGFloat fx = plotX0 + ((CGFloat)(di + winSpan) / (CGFloat)(2 * winSpan)) * plotW;
            CGFloat fy = baseY - ((CGFloat)a / 100.0) * (laneH - 3.5 * S);
            CGContextAddLineToPoint(ctx, fx, fy);
        }
        CGContextAddLineToPoint(ctx, plotX0 + plotW, baseY);
        CGContextClosePath(ctx);
        setRGB(ctx, mCols[m], 0.36, NO);
        CGContextFillPath(ctx);

        // Top trace stroke
        CGContextBeginPath(ctx);
        for (NSInteger di = -winSpan; di <= winSpan; di++) {
            NSInteger rIdx = centerIdx + di;
            if (rIdx < 0) rIdx = 0;
            if (rIdx >= tbl.count) rIdx = tbl.count - 1;
            int dVal = tbl.nums[rIdx].duty[m];
            if (dVal < 0) dVal = 0;
            if (dVal > 15) dVal = 15;
            int a = kDutyPct[dVal];
            if (m == 1 && (tbl.nums[rIdx].flags & 2)) a = 0;
            CGFloat fx = plotX0 + ((CGFloat)(di + winSpan) / (CGFloat)(2 * winSpan)) * plotW;
            CGFloat fy = baseY - ((CGFloat)a / 100.0) * (laneH - 3.5 * S);
            if (di == -winSpan) CGContextMoveToPoint(ctx, fx, fy);
            else CGContextAddLineToPoint(ctx, fx, fy);
        }
        setRGB(ctx, mCols[m], 0.95, YES);
        CGContextSetLineWidth(ctx, fmax(1.0, 1.4 * S));
        CGContextStrokePath(ctx);
    }

    // Center NOW cursor line
    CGFloat nowX = plotX0 + plotW * 0.5;
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, nowX, waveBox.origin.y + 3.0 * S);
    CGContextAddLineToPoint(ctx, nowX, CGRectGetMaxY(waveBox) - 3.0 * S);
    setRGB(ctx, 0xFFFFFF, 0.92, YES);
    CGContextSetLineWidth(ctx, fmax(1.2, 1.8 * S));
    CGContextStrokePath(ctx);
}

static int renderStandaloneMovie(
    FrameTable *tbl,
    NSString *outPath,
    double fps,
    double sampleHz,
    NSInteger leadFrames,
    int width,
    int height,
    BOOL transparent,
    BOOL frontPov
) {
    [[NSFileManager defaultManager] removeItemAtPath:outPath error:nil];
    NSURL *outURL = [NSURL fileURLWithPath:outPath];
    AVFileType fileType = ([outPath.lowercaseString hasSuffix:@".mov"] || transparent)
        ? AVFileTypeQuickTimeMovie
        : AVFileTypeMPEG4;

    NSError *err = nil;
    AVAssetWriter *writer = [[AVAssetWriter alloc] initWithURL:outURL fileType:fileType error:&err];
    if (!writer) {
        fprintf(stderr, "AVAssetWriter init failed: %s\n", err.localizedDescription.UTF8String);
        return 1;
    }

    AVVideoCodecType codec = transparent ? AVVideoCodecTypeAppleProRes4444 : AVVideoCodecTypeH264;
    NSMutableDictionary *vSettings = [@{
        AVVideoCodecKey : codec,
        AVVideoWidthKey : @(width),
        AVVideoHeightKey : @(height),
    } mutableCopy];
    if (!transparent) {
        vSettings[AVVideoCompressionPropertiesKey] = @{
            AVVideoAverageBitRateKey : @(fmax(2500000, width * height * 5)),
            AVVideoProfileLevelKey : AVVideoProfileLevelH264HighAutoLevel,
        };
    }

    AVAssetWriterInput *vIn = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo outputSettings:vSettings];
    vIn.expectsMediaDataInRealTime = NO;
    NSDictionary *pbAttrs = @{
        (__bridge NSString *)kCVPixelBufferPixelFormatTypeKey : @(kCVPixelFormatType_32BGRA),
        (__bridge NSString *)kCVPixelBufferWidthKey : @(width),
        (__bridge NSString *)kCVPixelBufferHeightKey : @(height),
        (__bridge NSString *)kCVPixelBufferCGImageCompatibilityKey : @YES,
        (__bridge NSString *)kCVPixelBufferCGBitmapContextCompatibilityKey : @YES,
    };
    AVAssetWriterInputPixelBufferAdaptor *adaptor =
        [AVAssetWriterInputPixelBufferAdaptor assetWriterInputPixelBufferAdaptorWithAssetWriterInput:vIn
                                                                         sourcePixelBufferAttributes:pbAttrs];
    [writer addInput:vIn];
    if (![writer startWriting]) {
        fprintf(stderr, "startWriting failed: %s\n", writer.error.localizedDescription.UTF8String);
        return 1;
    }
    [writer startSessionAtSourceTime:kCMTimeZero];

    NSInteger activeSampleRows = tbl.count - 2 * leadFrames;
    if (activeSampleRows < 1) activeSampleRows = 1;
    double totalDurS = (double)(activeSampleRows - 1) / sampleHz;
    NSInteger outFrameCount = fmax(1, (NSInteger)llround(totalDurS * fps) + 1);
    int32_t timescale = 60000;
    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();

    for (NSInteger f = 0; f < outFrameCount; f++) {
        @autoreleasepool {
            while (!vIn.readyForMoreMediaData) {
                [NSThread sleepForTimeInterval:0.002];
            }
            CVPixelBufferRef pb = NULL;
            CVReturn cvr = CVPixelBufferPoolCreatePixelBuffer(NULL, adaptor.pixelBufferPool, &pb);
            if (cvr != kCVReturnSuccess || !pb) {
                fprintf(stderr, "PixelBuffer alloc failed (%d)\n", (int)cvr);
                CGColorSpaceRelease(cs);
                return 1;
            }
            CVPixelBufferLockBaseAddress(pb, 0);
            void *base = CVPixelBufferGetBaseAddress(pb);
            size_t bpr = CVPixelBufferGetBytesPerRow(pb);
            CGContextRef ctx = CGBitmapContextCreate(
                base, (size_t)width, (size_t)height, 8, bpr, cs,
                (CGBitmapInfo)kCGBitmapByteOrder32Little | (CGBitmapInfo)kCGImageAlphaPremultipliedFirst
            );

            CGContextClearRect(ctx, CGRectMake(0, 0, width, height));
            // Flip to top-left origin
            CGContextTranslateCTM(ctx, 0, height);
            CGContextScaleCTM(ctx, 1.0, -1.0);

            if (!transparent) {
                setRGB(ctx, 0x020617, 1.0, NO);
                CGContextFillRect(ctx, CGRectMake(0, 0, width, height));
            }

            double tS = (double)f / fps;
            NSInteger cIdx = leadFrames + (NSInteger)llround(tS * sampleHz);
            if (cIdx < leadFrames) cIdx = leadFrames;
            if (cIdx >= tbl.count - leadFrames) cIdx = tbl.count - leadFrames - 1;
            if (cIdx < 0) cIdx = 0;

            CGFloat pad = transparent ? 8.0 : 18.0;
            CGRect cardRect = CGRectMake(pad, pad, width - 2.0 * pad, height - 2.0 * pad);
            drawHudCard(ctx, cardRect, tbl, cIdx, leadFrames, transparent ? 0.88 : 1.0, frontPov);

            CGContextRelease(ctx);
            CVPixelBufferUnlockBaseAddress(pb, 0);

            CMTime pts = CMTimeMake((int64_t)llround(tS * timescale), timescale);
            if (![adaptor appendPixelBuffer:pb withPresentationTime:pts]) {
                fprintf(stderr, "appendPixelBuffer failed at frame %ld: %s\n", (long)f, writer.error.localizedDescription.UTF8String);
                CVPixelBufferRelease(pb);
                CGColorSpaceRelease(cs);
                return 1;
            }
            CVPixelBufferRelease(pb);
        }
    }

    CGColorSpaceRelease(cs);
    [vIn markAsFinished];
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    [writer finishWritingWithCompletionHandler:^{
        dispatch_semaphore_signal(sem);
    }];
    dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
    if (writer.status != AVAssetWriterStatusCompleted) {
        fprintf(stderr, "finishWriting failed: %s\n", writer.error.localizedDescription.UTF8String);
        return 1;
    }
    return 0;
}

static CGRect computeOverlayRect(int canvasW, int canvasH, int vidW, int vidH, NSString *pos, double scale) {
    if ([pos isEqualToString:@"side-by-side"]) {
        CGFloat pad = 12.0;
        CGFloat availW = (CGFloat)(canvasW - vidW) - 2.0 * pad;
        CGFloat availH = (CGFloat)canvasH - 2.0 * pad;
        CGFloat cardW = availW;
        CGFloat cardH = round(cardW * (500.0 / 480.0));
        if (cardH > availH) {
            cardH = availH;
            cardW = round(cardH * (480.0 / 500.0));
        }
        CGFloat x = (CGFloat)vidW + round(((CGFloat)(canvasW - vidW) - cardW) * 0.5);
        CGFloat y = round(((CGFloat)canvasH - cardH) * 0.5);
        return CGRectMake(x, y, cardW, cardH);
    }
    // Compact narrow ~0.96 aspect ratio (480x500) so the HUD occupies minimal horizontal width
    CGFloat refDim = fmin((CGFloat)vidW, (CGFloat)vidH);
    CGFloat cardW = fmin((CGFloat)vidW * 0.88, fmax(280.0, refDim * scale * 1.04));
    if (vidW < vidH) {
        // Portrait phone video (e.g. 1080x1920)
        cardW = fmin((CGFloat)vidW * 0.90, fmax(340.0, (CGFloat)vidW * fmin(0.86, scale * 1.50)));
    }
    CGFloat cardH = round(cardW * (500.0 / 480.0));
    if (cardH > vidH * 0.54) {
        cardH = round(vidH * 0.54);
        cardW = round(cardH * (480.0 / 500.0));
    }
    CGFloat margin = round(fmax(14.0, fmin(vidW, vidH) * 0.020));
    CGFloat x = vidW - cardW - margin;
    CGFloat y = vidH - cardH - margin;
    if ([pos hasPrefix:@"top"]) y = margin;
    if ([pos hasSuffix:@"left"]) x = margin;
    return CGRectMake(round(x), round(y), round(cardW), round(cardH));
}

static int renderOverlayMovie(
    FrameTable *tbl,
    NSString *inVideoPath,
    NSString *outPath,
    double sampleHz,
    NSInteger leadFrames,
    double trimStartS,
    double trimDurS,
    NSString *overlayPos,
    double overlayScale,
    int maxDim,
    BOOL frontPov
) {
    NSURL *inURL = [NSURL fileURLWithPath:inVideoPath];
    AVURLAsset *asset = [AVURLAsset URLAssetWithURL:inURL options:@{AVURLAssetPreferPreciseDurationAndTimingKey : @YES}];
    NSArray<AVAssetTrack *> *vTracks = [asset tracksWithMediaType:AVMediaTypeVideo];
    if (vTracks.count == 0) {
        fprintf(stderr, "No video track found in %s\n", inVideoPath.UTF8String);
        return 1;
    }
    AVAssetTrack *vTrack = vTracks[0];
    double assetDurS = CMTimeGetSeconds(asset.duration);
    double startS = fmax(0.0, trimStartS);
    double durS = (trimDurS > 0.0) ? fmin(trimDurS, assetDurS - startS) : (assetDurS - startS);
    if (durS <= 0.02) {
        fprintf(stderr, "Invalid trim range (start=%.2fs, dur=%.2fs, asset=%.2fs)\n", startS, durS, assetDurS);
        return 1;
    }
    CMTimeRange timeRange = CMTimeRangeMake(
        CMTimeMakeWithSeconds(startS, 60000),
        CMTimeMakeWithSeconds(durS, 60000)
    );

    // Compute upright display dimensions from preferredTransform, downscaling >maxDim (e.g. 3840x3840 GoPro)
    // so H.264 hardware encoding stays fast and within Level 5.1/5.2 pixel limits.
    CGSize nat = vTrack.naturalSize;
    CGAffineTransform prefT = vTrack.preferredTransform;
    CGRect trRect = CGRectApplyAffineTransform(CGRectMake(0, 0, nat.width, nat.height), prefT);
    double rawW = fabs(trRect.size.width);
    double rawH = fabs(trRect.size.height);
    double downScale = 1.0;
    if (maxDim > 0 && fmax(rawW, rawH) > (double)maxDim) {
        downScale = (double)maxDim / fmax(rawW, rawH);
    }
    int vidW = ((int)llround(rawW * downScale) + 1) & ~1;
    int vidH = ((int)llround(rawH * downScale) + 1) & ~1;
    CGAffineTransform normT = CGAffineTransformConcat(
        prefT, CGAffineTransformMakeTranslation(-trRect.origin.x, -trRect.origin.y)
    );
    if (downScale != 1.0) {
        normT = CGAffineTransformConcat(normT, CGAffineTransformMakeScale(downScale, downScale));
    }

    BOOL sideBySide = [overlayPos isEqualToString:@"side-by-side"];
    int sidePanelW = sideBySide ? (((int)llround(vidH * 0.65) + 25) & ~1) : 0;
    int canvasW = vidW + sidePanelW;
    int canvasH = vidH;

    NSError *err = nil;
    AVAssetReader *reader = [[AVAssetReader alloc] initWithAsset:asset error:&err];
    if (!reader) {
        fprintf(stderr, "AVAssetReader failed: %s\n", err.localizedDescription.UTF8String);
        return 1;
    }
    reader.timeRange = timeRange;

    // Use AVMutableVideoComposition so hardware delivers upright 32BGRA frames directly
    AVMutableVideoComposition *vComp = [AVMutableVideoComposition videoComposition];
    vComp.renderSize = CGSizeMake(vidW, vidH);
    float nomFps = vTrack.nominalFrameRate;
    if (nomFps < 1.0f || nomFps > 240.0f) nomFps = 30.0f;
    vComp.frameDuration = CMTimeMake(100, (int32_t)llround(nomFps * 100.0f));

    AVMutableVideoCompositionInstruction *inst = [AVMutableVideoCompositionInstruction videoCompositionInstruction];
    inst.timeRange = CMTimeRangeMake(kCMTimeZero, asset.duration);
    AVMutableVideoCompositionLayerInstruction *layerInst =
        [AVMutableVideoCompositionLayerInstruction videoCompositionLayerInstructionWithAssetTrack:vTrack];
    [layerInst setTransform:normT atTime:kCMTimeZero];
    inst.layerInstructions = @[layerInst];
    vComp.instructions = @[inst];

    NSDictionary *readPixAttrs = @{
        (__bridge NSString *)kCVPixelBufferPixelFormatTypeKey : @(kCVPixelFormatType_32BGRA),
    };
    AVAssetReaderVideoCompositionOutput *vOut =
        [AVAssetReaderVideoCompositionOutput assetReaderVideoCompositionOutputWithVideoTracks:@[vTrack]
                                                                                videoSettings:readPixAttrs];
    vOut.videoComposition = vComp;
    vOut.alwaysCopiesSampleData = NO;
    [reader addOutput:vOut];

    // Use separate AVURLAsset + AVAssetReader instances for video and audio so concurrent readers
    // never contend on a shared FigAsset cursor or bounded interleaved demux queue!
    AVURLAsset *aAsset = [AVURLAsset URLAssetWithURL:inURL options:@{AVURLAssetPreferPreciseDurationAndTimingKey : @YES}];
    NSArray<AVAssetTrack *> *aTracks = [aAsset tracksWithMediaType:AVMediaTypeAudio];
    double audioRate = 48000.0;
    int audioCh = 2;
    if (aTracks.count > 0 && aTracks[0].formatDescriptions.count > 0) {
        CMAudioFormatDescriptionRef fmt = (__bridge CMAudioFormatDescriptionRef)aTracks[0].formatDescriptions.firstObject;
        const AudioStreamBasicDescription *asbd = CMAudioFormatDescriptionGetStreamBasicDescription(fmt);
        if (asbd) {
            if (asbd->mSampleRate >= 8000.0 && asbd->mSampleRate <= 96000.0) {
                audioRate = asbd->mSampleRate;
            }
            if (asbd->mChannelsPerFrame >= 1 && asbd->mChannelsPerFrame <= 2) {
                audioCh = (int)asbd->mChannelsPerFrame;
            }
        }
    }
    AVAssetReader *aReader = nil;
    AVAssetReaderTrackOutput *aOut = nil;
    if (aTracks.count > 0) {
        aReader = [[AVAssetReader alloc] initWithAsset:aAsset error:nil];
        if (aReader) {
            aReader.timeRange = timeRange;
            NSDictionary *pcmRead = @{
                AVFormatIDKey : @(kAudioFormatLinearPCM),
                AVSampleRateKey : @(audioRate),
                AVNumberOfChannelsKey : @(audioCh),
                AVLinearPCMIsBigEndianKey : @NO,
                AVLinearPCMIsFloatKey : @NO,
                AVLinearPCMBitDepthKey : @(16),
                AVLinearPCMIsNonInterleavedKey : @NO,
            };
            aOut = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:aTracks[0] outputSettings:pcmRead];
            aOut.alwaysCopiesSampleData = NO;
            if ([aReader canAddOutput:aOut]) {
                [aReader addOutput:aOut];
            } else {
                aOut = nil;
                aReader = nil;
            }
        }
    }

    [[NSFileManager defaultManager] removeItemAtPath:outPath error:nil];
    NSURL *outURL = [NSURL fileURLWithPath:outPath];
    AVFileType fileType = [outPath.lowercaseString hasSuffix:@".mov"] ? AVFileTypeQuickTimeMovie : AVFileTypeMPEG4;
    AVAssetWriter *writer = [[AVAssetWriter alloc] initWithURL:outURL fileType:fileType error:&err];
    if (!writer) {
        fprintf(stderr, "AVAssetWriter failed: %s\n", err.localizedDescription.UTF8String);
        return 1;
    }

    NSDictionary *vWriteSettings = @{
        AVVideoCodecKey : AVVideoCodecTypeH264,
        AVVideoWidthKey : @(canvasW),
        AVVideoHeightKey : @(canvasH),
        AVVideoCompressionPropertiesKey : @{
            AVVideoAverageBitRateKey : @(fmax(6000000, canvasW * canvasH * 6)),
            AVVideoProfileLevelKey : AVVideoProfileLevelH264HighAutoLevel,
        },
    };
    AVAssetWriterInput *vIn = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo outputSettings:vWriteSettings];
    vIn.expectsMediaDataInRealTime = NO;
    NSDictionary *pbAttrs = @{
        (__bridge NSString *)kCVPixelBufferPixelFormatTypeKey : @(kCVPixelFormatType_32BGRA),
        (__bridge NSString *)kCVPixelBufferWidthKey : @(canvasW),
        (__bridge NSString *)kCVPixelBufferHeightKey : @(canvasH),
        (__bridge NSString *)kCVPixelBufferCGImageCompatibilityKey : @YES,
        (__bridge NSString *)kCVPixelBufferCGBitmapContextCompatibilityKey : @YES,
    };
    AVAssetWriterInputPixelBufferAdaptor *adaptor =
        [AVAssetWriterInputPixelBufferAdaptor assetWriterInputPixelBufferAdaptorWithAssetWriterInput:vIn
                                                                         sourcePixelBufferAttributes:pbAttrs];
    [writer addInput:vIn];

    AVAssetWriterInput *aIn = nil;
    if (aOut) {
        NSDictionary *aacWrite = @{
            AVFormatIDKey : @(kAudioFormatMPEG4AAC),
            AVSampleRateKey : @(audioRate),
            AVNumberOfChannelsKey : @(audioCh),
            AVEncoderBitRateKey : @(audioCh == 1 ? 96000 : 128000),
        };
        aIn = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeAudio outputSettings:aacWrite];
        aIn.expectsMediaDataInRealTime = NO;
        if ([writer canAddInput:aIn]) {
            [writer addInput:aIn];
        } else {
            aIn = nil;
        }
    }

    if (![reader startReading]) {
        fprintf(stderr, "startReading failed: %s\n", reader.error.localizedDescription.UTF8String);
        return 1;
    }
    if (aReader && ![aReader startReading]) {
        aOut = nil;
        aReader = nil;
        aIn = nil;
    }
    if (![writer startWriting]) {
        fprintf(stderr, "startWriting failed: %s\n", writer.error.localizedDescription.UTF8String);
        return 1;
    }
    [writer startSessionAtSourceTime:kCMTimeZero];

    CGRect hudRect = computeOverlayRect(canvasW, canvasH, vidW, vidH, overlayPos, overlayScale);
    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    CMTime startCM = timeRange.start;

    CMSampleBufferRef (^shiftAudioSample)(CMSampleBufferRef) = ^CMSampleBufferRef(CMSampleBufferRef rawA) {
        CMItemCount count = 0;
        CMSampleBufferGetSampleTimingInfoArray(rawA, 0, NULL, &count);
        if (count <= 0) return NULL;
        CMSampleTimingInfo *tArr = (CMSampleTimingInfo *)calloc((size_t)count, sizeof(CMSampleTimingInfo));
        CMSampleBufferGetSampleTimingInfoArray(rawA, count, tArr, &count);
        for (CMItemCount i = 0; i < count; i++) {
            tArr[i].presentationTimeStamp = CMTimeSubtract(tArr[i].presentationTimeStamp, startCM);
            if (CMTimeCompare(tArr[i].presentationTimeStamp, kCMTimeZero) < 0) {
                tArr[i].presentationTimeStamp = kCMTimeZero;
            }
            if (CMTIME_IS_VALID(tArr[i].decodeTimeStamp)) {
                tArr[i].decodeTimeStamp = CMTimeSubtract(tArr[i].decodeTimeStamp, startCM);
            }
        }
        CMSampleBufferRef shifted = NULL;
        if (CMSampleBufferCreateCopyWithNewTiming(kCFAllocatorDefault, rawA, count, tArr, &shifted) != noErr) {
            shifted = NULL;
        }
        free(tArr);
        return shifted;
    };

    // Drive video and audio on independent serial queues via requestMediaDataWhenReadyOnQueue:
    // so AVAssetWriter's muxer interleaves chunks at full hardware speed with zero horizon deadlocks.
    dispatch_group_t ioGroup = dispatch_group_create();
    dispatch_queue_t vQueue = dispatch_queue_create("ski.haptic.overlay.video", DISPATCH_QUEUE_SERIAL);
    dispatch_queue_t aQueue = dispatch_queue_create("ski.haptic.overlay.audio", DISPATCH_QUEUE_SERIAL);
    __block BOOL writeFailed = NO;
    __block BOOL vDone = NO;
    __block CMTime lastPtsOut = CMTimeMake(-1, 60000);

    dispatch_group_enter(ioGroup);
    [vIn requestMediaDataWhenReadyOnQueue:vQueue usingBlock:^{
        if (vDone) return;
        while (vIn.readyForMoreMediaData) {
            @autoreleasepool {
                if (writeFailed) {
                    vDone = YES;
                    [vIn markAsFinished];
                    dispatch_group_leave(ioGroup);
                    return;
                }
                CMSampleBufferRef sample = [vOut copyNextSampleBuffer];
                if (!sample) {
                    vDone = YES;
                    [vIn markAsFinished];
                    dispatch_group_leave(ioGroup);
                    return;
                }
                CMTime ptsOrig = CMSampleBufferGetPresentationTimeStamp(sample);
                CMTime ptsOut = CMTimeSubtract(ptsOrig, startCM);
                if (CMTimeCompare(ptsOut, kCMTimeZero) < 0) ptsOut = kCMTimeZero;
                if (CMTIME_IS_VALID(lastPtsOut) && CMTimeCompare(ptsOut, lastPtsOut) <= 0) {
                    ptsOut = CMTimeAdd(lastPtsOut, CMTimeMake(1, 60000));
                }
                lastPtsOut = ptsOut;
                double relS = CMTimeGetSeconds(ptsOut);

                CVImageBufferRef srcBuf = CMSampleBufferGetImageBuffer(sample);
                CVPixelBufferRef dstBuf = NULL;
                CVReturn cvr = CVPixelBufferPoolCreatePixelBuffer(NULL, adaptor.pixelBufferPool, &dstBuf);
                if (cvr != kCVReturnSuccess || !dstBuf || !srcBuf) {
                    if (dstBuf) CVPixelBufferRelease(dstBuf);
                    CFRelease(sample);
                    fprintf(stderr, "Overlay buffer allocation failed\n");
                    writeFailed = YES;
                    vDone = YES;
                    [vIn markAsFinished];
                    dispatch_group_leave(ioGroup);
                    return;
                }

                CVPixelBufferLockBaseAddress(srcBuf, kCVPixelBufferLock_ReadOnly);
                CVPixelBufferLockBaseAddress(dstBuf, 0);

                uint8_t *srcBase = (uint8_t *)CVPixelBufferGetBaseAddress(srcBuf);
                uint8_t *dstBase = (uint8_t *)CVPixelBufferGetBaseAddress(dstBuf);
                size_t srcBpr = CVPixelBufferGetBytesPerRow(srcBuf);
                size_t dstBpr = CVPixelBufferGetBytesPerRow(dstBuf);

                if (sideBySide) {
                    memset(dstBase, 0, dstBpr * (size_t)canvasH);
                }
                size_t copyBytes = (size_t)vidW * 4;
                for (int row = 0; row < vidH; row++) {
                    memcpy(dstBase + (size_t)row * dstBpr, srcBase + (size_t)row * srcBpr, copyBytes);
                }
                CVPixelBufferUnlockBaseAddress(srcBuf, kCVPixelBufferLock_ReadOnly);

                CGContextRef ctx = CGBitmapContextCreate(
                    dstBase, (size_t)canvasW, (size_t)canvasH, 8, dstBpr, cs,
                    (CGBitmapInfo)kCGBitmapByteOrder32Little | (CGBitmapInfo)kCGImageAlphaPremultipliedFirst
                );
                CGContextTranslateCTM(ctx, 0, canvasH);
                CGContextScaleCTM(ctx, 1.0, -1.0);

                if (sideBySide) {
                    setRGB(ctx, 0x020617, 1.0, NO);
                    CGContextFillRect(ctx, CGRectMake(vidW, 0, canvasW - vidW, canvasH));
                }

                NSInteger cIdx = leadFrames + (NSInteger)llround(relS * sampleHz);
                if (cIdx < leadFrames) cIdx = leadFrames;
                if (cIdx >= tbl.count - leadFrames) cIdx = tbl.count - leadFrames - 1;
                if (cIdx < 0) cIdx = 0;

                drawHudCard(ctx, hudRect, tbl, cIdx, leadFrames, sideBySide ? 1.0 : 0.86, frontPov);

                CGContextRelease(ctx);
                CVPixelBufferUnlockBaseAddress(dstBuf, 0);

                if (![adaptor appendPixelBuffer:dstBuf withPresentationTime:ptsOut]) {
                    fprintf(stderr, "Overlay appendPixelBuffer failed: %s\n", writer.error.localizedDescription.UTF8String);
                    CVPixelBufferRelease(dstBuf);
                    CFRelease(sample);
                    writeFailed = YES;
                    vDone = YES;
                    [vIn markAsFinished];
                    dispatch_group_leave(ioGroup);
                    return;
                }
                CVPixelBufferRelease(dstBuf);
                CFRelease(sample);
            }
        }
    }];

    if (aOut && aIn) {
        __block BOOL aDone = NO;
        dispatch_group_enter(ioGroup);
        [aIn requestMediaDataWhenReadyOnQueue:aQueue usingBlock:^{
            if (aDone) return;
            while (aIn.readyForMoreMediaData) {
                @autoreleasepool {
                    if (writeFailed) {
                        aDone = YES;
                        [aIn markAsFinished];
                        dispatch_group_leave(ioGroup);
                        return;
                    }
                    CMSampleBufferRef rawA = [aOut copyNextSampleBuffer];
                    if (!rawA) {
                        aDone = YES;
                        [aIn markAsFinished];
                        dispatch_group_leave(ioGroup);
                        return;
                    }
                    CMSampleBufferRef shifted = shiftAudioSample(rawA);
                    CFRelease(rawA);
                    if (shifted) {
                        BOOL ok = [aIn appendSampleBuffer:shifted];
                        CFRelease(shifted);
                        if (!ok) {
                            fprintf(stderr, "Overlay appendAudio failed: %s\n", writer.error.localizedDescription.UTF8String);
                            writeFailed = YES;
                            aDone = YES;
                            [aIn markAsFinished];
                            dispatch_group_leave(ioGroup);
                            return;
                        }
                    }
                }
            }
        }];
    }

    dispatch_group_wait(ioGroup, DISPATCH_TIME_FOREVER);
    CGColorSpaceRelease(cs);
    if (writeFailed) {
        [writer cancelWriting];
        return 1;
    }
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    [writer finishWritingWithCompletionHandler:^{
        dispatch_semaphore_signal(sem);
    }];
    dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
    if (writer.status != AVAssetWriterStatusCompleted) {
        fprintf(stderr, "Overlay finishWriting failed: %s\n", writer.error.localizedDescription.UTF8String);
        return 1;
    }
    return 0;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *mode = @"standalone";
        NSString *tsvPath = nil;
        NSString *outPath = nil;
        NSString *inVideo = nil;
        NSString *overlayPos = @"bottom-right";
        double fps = 30.0;
        double sampleHz = 60.0;
        NSInteger leadFrames = 150;
        int width = 1280;
        int height = 720;
        int maxDim = 1920;
        BOOL transparent = NO;
        BOOL frontPov = NO;
        double trimStartS = 0.0;
        double trimDurS = -1.0;
        double overlayScale = 0.42;

        for (int i = 1; i < argc; i++) {
            NSString *arg = [NSString stringWithUTF8String:argv[i]];
            if ([arg isEqualToString:@"--mode"] && i + 1 < argc) mode = [NSString stringWithUTF8String:argv[++i]];
            else if ([arg isEqualToString:@"--frames-tsv"] && i + 1 < argc) tsvPath = [NSString stringWithUTF8String:argv[++i]];
            else if ([arg isEqualToString:@"--out"] && i + 1 < argc) outPath = [NSString stringWithUTF8String:argv[++i]];
            else if ([arg isEqualToString:@"--input-video"] && i + 1 < argc) inVideo = [NSString stringWithUTF8String:argv[++i]];
            else if ([arg isEqualToString:@"--overlay-pos"] && i + 1 < argc) overlayPos = [NSString stringWithUTF8String:argv[++i]];
            else if ([arg isEqualToString:@"--fps"] && i + 1 < argc) fps = atof(argv[++i]);
            else if ([arg isEqualToString:@"--sample-hz"] && i + 1 < argc) sampleHz = atof(argv[++i]);
            else if ([arg isEqualToString:@"--lead-frames"] && i + 1 < argc) leadFrames = atol(argv[++i]);
            else if ([arg isEqualToString:@"--width"] && i + 1 < argc) width = atoi(argv[++i]);
            else if ([arg isEqualToString:@"--height"] && i + 1 < argc) height = atoi(argv[++i]);
            else if ([arg isEqualToString:@"--max-dim"] && i + 1 < argc) maxDim = atoi(argv[++i]);
            else if ([arg isEqualToString:@"--transparent"] && i + 1 < argc) transparent = atoi(argv[++i]) != 0;
            else if ([arg isEqualToString:@"--front-pov"] && i + 1 < argc) frontPov = atoi(argv[++i]) != 0;
            else if ([arg isEqualToString:@"--trim-start-s"] && i + 1 < argc) trimStartS = atof(argv[++i]);
            else if ([arg isEqualToString:@"--trim-duration-s"] && i + 1 < argc) trimDurS = atof(argv[++i]);
            else if ([arg isEqualToString:@"--overlay-scale"] && i + 1 < argc) overlayScale = atof(argv[++i]);
        }

        if (!tsvPath || !outPath) {
            fprintf(stderr, "Usage: ski_haptic_movie_tool --frames-tsv FILE --out OUT.mp4 [--mode standalone|overlay ...]\n");
            return 2;
        }
        FrameTable *tbl = loadFrameTSV(tsvPath);
        if (!tbl) return 1;

        if ([mode isEqualToString:@"overlay"]) {
            if (!inVideo) {
                fprintf(stderr, "--input-video required for --mode overlay\n");
                return 2;
            }
            return renderOverlayMovie(tbl, inVideo, outPath, sampleHz, leadFrames, trimStartS, trimDurS, overlayPos, overlayScale, maxDim, frontPov);
        }
        return renderStandaloneMovie(tbl, outPath, fps, sampleHz, leadFrames, width, height, transparent, frontPov);
    }
}
