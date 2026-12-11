// Draws the app icon and the launch mark from the brand mark's own paths
// (web/site/public/art/mark.svg, a 64 grid). Our own art: a "turn right"
// arrow in the brand colours. No third-party logo.
//
// Run from mobile/ios:  swift Art/make_art.swift
// It writes PNG files into PullOver/Resources/Assets.xcassets.

import AppKit
import CoreGraphics
import Foundation

let signal = CGColor(srgbRed: 1.0, green: 0xD4 / 255.0, blue: 0, alpha: 1)
let ink = CGColor(srgbRed: 0x0A / 255.0, green: 0x16 / 255.0, blue: 0x33 / 255.0, alpha: 1)
let inkDeep = CGColor(srgbRed: 0x06 / 255.0, green: 0x10 / 255.0, blue: 0x2A / 255.0, alpha: 1)
let white = CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 1)

/// The arrow of the mark on its 64 grid: a stem that turns right, and a head.
func drawArrow(_ context: CGContext, color: CGColor) {
    context.setStrokeColor(color)
    context.setFillColor(color)
    context.setLineWidth(9)
    context.setLineCap(.round)
    context.setLineJoin(.round)
    // M19 53 V38 c0-10 7-15 16-15 h8
    context.move(to: CGPoint(x: 19, y: 53))
    context.addLine(to: CGPoint(x: 19, y: 38))
    context.addCurve(to: CGPoint(x: 35, y: 23), control1: CGPoint(x: 19, y: 28), control2: CGPoint(x: 26, y: 23))
    context.addLine(to: CGPoint(x: 43, y: 23))
    context.strokePath()
    // M39 9 l16 14 -16 14 z
    context.move(to: CGPoint(x: 39, y: 9))
    context.addLine(to: CGPoint(x: 55, y: 23))
    context.addLine(to: CGPoint(x: 39, y: 37))
    context.closePath()
    context.fillPath()
}

func render(pixels: Int, opaque: Bool, _ draw: (CGContext) -> Void) -> Data {
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    let info = opaque ? CGImageAlphaInfo.noneSkipLast.rawValue : CGImageAlphaInfo.premultipliedLast.rawValue
    let context = CGContext(
        data: nil, width: pixels, height: pixels, bitsPerComponent: 8, bytesPerRow: 0, space: space, bitmapInfo: info
    )!
    // Top-left origin on a 64 grid, like the SVG.
    context.translateBy(x: 0, y: CGFloat(pixels))
    context.scaleBy(x: CGFloat(pixels) / 64, y: -CGFloat(pixels) / 64)
    draw(context)
    let image = context.makeImage()!
    let rep = NSBitmapImageRep(cgImage: image)
    return rep.representation(using: .png, properties: [:])!
}

/// App icon: a full square ground (iOS rounds the corners) with the arrow and
/// its hard shadow.
func icon(ground: CGColor?, arrow: CGColor, shadow: CGColor?) -> Data {
    render(pixels: 1024, opaque: ground != nil) { context in
        if let ground {
            context.setFillColor(ground)
            context.fill(CGRect(x: 0, y: 0, width: 64, height: 64))
        }
        // The arrow sits a little smaller than on the mark, centred.
        context.translateBy(x: 32, y: 32)
        context.scaleBy(x: 0.9, y: 0.9)
        context.translateBy(x: -34.5, y: -32.5)
        if let shadow {
            context.saveGState()
            context.translateBy(x: 2.0, y: 2.75)
            drawArrow(context, color: shadow)
            context.restoreGState()
        }
        drawArrow(context, color: arrow)
    }
}

/// Launch mark: the rounded square mark on a clear ground.
func mark(pixels: Int, square: CGColor, arrow: CGColor) -> Data {
    render(pixels: pixels, opaque: false) { context in
        context.setFillColor(square)
        context.addPath(CGPath(roundedRect: CGRect(x: 0, y: 0, width: 64, height: 64), cornerWidth: 15, cornerHeight: 15, transform: nil))
        context.fillPath()
        drawArrow(context, color: arrow)
    }
}

let assets = URL(fileURLWithPath: "PullOver/Resources/Assets.xcassets")
let iconSet = assets.appendingPathComponent("AppIcon.appiconset")
let markSet = assets.appendingPathComponent("LaunchMark.imageset")
try FileManager.default.createDirectory(at: markSet, withIntermediateDirectories: true)

// Hard shadow colours: Ink deep at 34% over Signal, and black at 45% over Ink deep, as flat colours.
let shadowOnSignal = CGColor(srgbRed: 0.662, green: 0.570, blue: 0.056, alpha: 1)
let shadowOnInk = CGColor(srgbRed: 0.013, green: 0.035, blue: 0.091, alpha: 1)

try icon(ground: signal, arrow: ink, shadow: shadowOnSignal).write(to: iconSet.appendingPathComponent("AppIcon-1024.png"))
try icon(ground: inkDeep, arrow: signal, shadow: shadowOnInk).write(to: iconSet.appendingPathComponent("AppIcon-1024-dark.png"))
try icon(ground: nil, arrow: white, shadow: nil).write(to: iconSet.appendingPathComponent("AppIcon-1024-tinted.png"))

for scale in 1...3 {
    let suffix = scale == 1 ? "" : "@\(scale)x"
    try mark(pixels: 96 * scale, square: ink, arrow: signal).write(to: markSet.appendingPathComponent("LaunchMark\(suffix).png"))
    try mark(pixels: 96 * scale, square: signal, arrow: ink).write(to: markSet.appendingPathComponent("LaunchMark-dark\(suffix).png"))
}
print("art written")
