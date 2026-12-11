import SwiftUI

// The twelve state shapes, ported from `SHAPES` in web/shared/render.ts as
// vector paths on the same 100 by 100 grid, in one colour (the tone accent).
// The SVG path strings below are the dash's own, read by a small parser, so
// the phone draws the same shapes as the dash.
//
// The block arrow shows the side to pull over to (the `side` setting). It
// never shows where the siren is, and it is never animated.

/// One drawn piece of a shape, in grid units.
private enum ShapePiece {
    case fill(String)
    case stroke(String, width: CGFloat, cap: CGLineCap = .butt, join: CGLineJoin = .miter, dash: [CGFloat] = [])
    case fillCircle(cx: CGFloat, cy: CGFloat, r: CGFloat)
    case strokeCircle(cx: CGFloat, cy: CGFloat, r: CGFloat, width: CGFloat, dash: [CGFloat] = [])
    case fillRect(x: CGFloat, y: CGFloat, w: CGFloat, h: CGFloat, rx: CGFloat = 0)
    case strokeRect(x: CGFloat, y: CGFloat, w: CGFloat, h: CGFloat, rx: CGFloat, width: CGFloat)
}

private enum ShapeBook {
    static let arrow = "M4 38h50V12l42 38-42 38V62H4z"

    static func pieces(_ name: String) -> [ShapePiece] {
        switch name {
        case "ring":
            [.strokeCircle(cx: 50, cy: 50, r: 38, width: 12), .fillCircle(cx: 50, cy: 50, r: 9)]
        case "arrow-right", "arrow-left":
            [.fill(arrow)]
        case "fade":
            [.strokeCircle(cx: 50, cy: 50, r: 38, width: 12, dash: [20, 14])]
        case "diamond":
            [
                .stroke("M50 4l46 46-46 46L4 50z", width: 10, join: .round),
                .stroke("M50 30v24", width: 10, cap: .round),
                .fillCircle(cx: 50, cy: 69, r: 6),
            ]
        case "mute":
            [
                .fillRect(x: 36, y: 10, w: 28, h: 46, rx: 14),
                .stroke("M22 46a28 28 0 0 0 56 0M50 74v16", width: 9, cap: .round),
                .stroke("M12 12l76 76", width: 11, cap: .round),
            ]
        case "hold":
            [
                .strokeRect(x: 6, y: 6, w: 88, h: 88, rx: 12, width: 10),
                .fillRect(x: 30, y: 28, w: 14, h: 44),
                .fillRect(x: 56, y: 28, w: 14, h: 44),
            ]
        case "restart":
            [
                .stroke("M82 50a32 32 0 1 1-10-23", width: 11, cap: .round),
                .fill("M60 6l30 6-12 28z"),
            ]
        case "down":
            [
                .strokeRect(x: 6, y: 6, w: 88, h: 88, rx: 12, width: 10),
                .stroke("M30 30l40 40M70 30L30 70", width: 11, cap: .round),
            ]
        case "unlink":
            [
                .stroke("M6 50h28M66 50h28", width: 14, cap: .round),
                .stroke("M58 22L42 78", width: 9, cap: .round),
            ]
        case "error":
            [
                .stroke("M50 8l44 80H6z", width: 10, join: .round),
                .stroke("M50 38v24", width: 10, cap: .round),
                .fillCircle(cx: 50, cy: 75, r: 6),
            ]
        default: // "dots"
            [
                .fillCircle(cx: 18, cy: 50, r: 10),
                .fillCircle(cx: 50, cy: 50, r: 10),
                .fillCircle(cx: 82, cy: 50, r: 10),
            ]
        }
    }

    /// Every piece as a filled outline on the 100 grid.
    static func outlines(_ name: String) -> [Path] {
        pieces(name).map { piece in
            switch piece {
            case .fill(let d):
                return SVGPath.parse(d)
            case .stroke(let d, let width, let cap, let join, let dash):
                return SVGPath.parse(d).strokedPath(StrokeStyle(lineWidth: width, lineCap: cap, lineJoin: join, miterLimit: 4, dash: dash))
            case .fillCircle(let cx, let cy, let r):
                return SVGPath.circle(cx: cx, cy: cy, r: r)
            case .strokeCircle(let cx, let cy, let r, let width, let dash):
                return SVGPath.circle(cx: cx, cy: cy, r: r).strokedPath(StrokeStyle(lineWidth: width, dash: dash))
            case .fillRect(let x, let y, let w, let h, let rx):
                return Path(roundedRect: CGRect(x: x, y: y, width: w, height: h), cornerRadius: rx)
            case .strokeRect(let x, let y, let w, let h, let rx, let width):
                return Path(roundedRect: CGRect(x: x, y: y, width: w, height: h), cornerRadius: rx)
                    .strokedPath(StrokeStyle(lineWidth: width, miterLimit: 4))
            }
        }
    }
}

/// A state shape in one colour. `name` is a StateShape raw value ("ring",
/// "arrow-right" ...). It is square and scales to the space it is given.
struct StateShapeView: View {
    let name: String
    let color: Color

    var body: some View {
        Canvas { context, size in
            let side = min(size.width, size.height)
            let scale = side / 100
            var transform = CGAffineTransform(translationX: (size.width - side) / 2, y: (size.height - side) / 2)
                .scaledBy(x: scale, y: scale)
            if name == "arrow-left" {
                // The same arrow, mirrored: translate(100 0) scale(-1 1).
                transform = CGAffineTransform(translationX: 100, y: 0).scaledBy(x: -1, y: 1).concatenating(transform)
            }
            for outline in ShapeBook.outlines(name) {
                context.fill(outline.applying(transform), with: .color(color))
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .accessibilityHidden(true)
    }
}

/// The brand mark: a Signal rounded square with an Ink "turn right" arrow
/// (web/site/public/art/mark.svg, a 64 grid).
struct BrandMark: View {
    var ground: Color = Brand.signal
    var arrow: Color = Brand.ink

    var body: some View {
        Canvas { context, size in
            let side = min(size.width, size.height)
            let scale = side / 64
            let transform = CGAffineTransform(translationX: (size.width - side) / 2, y: (size.height - side) / 2)
                .scaledBy(x: scale, y: scale)
            let square = Path(roundedRect: CGRect(x: 0, y: 0, width: 64, height: 64), cornerRadius: 15)
            context.fill(square.applying(transform), with: .color(ground))
            let stem = SVGPath.parse("M19 53V38c0-10 7-15 16-15h8")
                .strokedPath(StrokeStyle(lineWidth: 9, lineCap: .round, lineJoin: .round))
            context.fill(stem.applying(transform), with: .color(arrow))
            context.fill(SVGPath.parse("M39 9l16 14-16 14z").applying(transform), with: .color(arrow))
        }
        .aspectRatio(1, contentMode: .fit)
        .accessibilityHidden(true)
    }
}

/// A reader for the small part of SVG path data our shapes use:
/// M, L, H, V, C, A and Z, absolute and relative.
enum SVGPath {
    static func circle(cx: CGFloat, cy: CGFloat, r: CGFloat) -> Path {
        // Starts at three o'clock and runs toward +y, like an SVG circle, so
        // a dash pattern lands where the dash draws it.
        var path = Path()
        let steps = 96
        for i in 0...steps {
            let angle = 2 * CGFloat.pi * CGFloat(i) / CGFloat(steps)
            let point = CGPoint(x: cx + r * cos(angle), y: cy + r * sin(angle))
            if i == 0 { path.move(to: point) } else { path.addLine(to: point) }
        }
        path.closeSubpath()
        return path
    }

    static func parse(_ data: String) -> Path {
        var path = Path()
        let tokens = tokenize(data)
        var index = 0
        var command: Character = "M"
        var current = CGPoint.zero
        var start = CGPoint.zero

        func number() -> CGFloat? {
            guard index < tokens.count, case .number(let value) = tokens[index] else { return nil }
            index += 1
            return value
        }

        while index < tokens.count {
            if case .command(let letter) = tokens[index] {
                command = letter
                index += 1
                if letter == "Z" || letter == "z" {
                    path.closeSubpath()
                    current = start
                    continue
                }
            }
            let relative = command.isLowercase
            let base = relative ? current : .zero
            switch command.uppercased() {
            case "M":
                guard let x = number(), let y = number() else { return path }
                current = CGPoint(x: base.x + x, y: base.y + y)
                start = current
                path.move(to: current)
                // More pairs after a move are lines.
                command = relative ? "l" : "L"
            case "L":
                guard let x = number(), let y = number() else { return path }
                current = CGPoint(x: base.x + x, y: base.y + y)
                path.addLine(to: current)
            case "H":
                guard let x = number() else { return path }
                current = CGPoint(x: (relative ? current.x : 0) + x, y: current.y)
                path.addLine(to: current)
            case "V":
                guard let y = number() else { return path }
                current = CGPoint(x: current.x, y: (relative ? current.y : 0) + y)
                path.addLine(to: current)
            case "C":
                guard let x1 = number(), let y1 = number(), let x2 = number(), let y2 = number(),
                      let x = number(), let y = number() else { return path }
                let end = CGPoint(x: base.x + x, y: base.y + y)
                path.addCurve(
                    to: end,
                    control1: CGPoint(x: base.x + x1, y: base.y + y1),
                    control2: CGPoint(x: base.x + x2, y: base.y + y2)
                )
                current = end
            case "A":
                guard let rx = number(), let ry = number(), number() != nil,
                      let large = number(), let sweep = number(), let x = number(), let y = number() else { return path }
                let end = CGPoint(x: base.x + x, y: base.y + y)
                addArc(to: &path, from: current, to: end, rx: rx, ry: ry, largeArc: large != 0, sweep: sweep != 0)
                current = end
            default:
                return path
            }
        }
        return path
    }

    /// An SVG arc with no x-axis rotation, as short straight pieces
    /// (endpoint to centre form, SVG 1.1 appendix F.6.5).
    private static func addArc(to path: inout Path, from p1: CGPoint, to p2: CGPoint, rx: CGFloat, ry: CGFloat, largeArc: Bool, sweep: Bool) {
        var rx = abs(rx)
        var ry = abs(ry)
        guard rx > 0, ry > 0, p1 != p2 else {
            path.addLine(to: p2)
            return
        }
        let x1p = (p1.x - p2.x) / 2
        let y1p = (p1.y - p2.y) / 2
        let lambda = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
        if lambda > 1 {
            rx *= lambda.squareRoot()
            ry *= lambda.squareRoot()
        }
        let numerator = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
        let denominator = rx * rx * y1p * y1p + ry * ry * x1p * x1p
        let factor = (largeArc != sweep ? 1 : -1) * max(0, numerator / denominator).squareRoot()
        let cxp = factor * (rx * y1p / ry)
        let cyp = factor * -(ry * x1p / rx)
        let cx = cxp + (p1.x + p2.x) / 2
        let cy = cyp + (p1.y + p2.y) / 2
        let theta1 = atan2((y1p - cyp) / ry, (x1p - cxp) / rx)
        var delta = atan2((-y1p - cyp) / ry, (-x1p - cxp) / rx) - theta1
        if !sweep, delta > 0 { delta -= 2 * .pi }
        if sweep, delta < 0 { delta += 2 * .pi }
        let steps = max(8, Int(abs(delta) / (.pi / 48)))
        for i in 1...steps {
            let angle = theta1 + delta * CGFloat(i) / CGFloat(steps)
            path.addLine(to: CGPoint(x: cx + rx * cos(angle), y: cy + ry * sin(angle)))
        }
    }

    private enum Token {
        case command(Character)
        case number(CGFloat)
    }

    private static func tokenize(_ data: String) -> [Token] {
        var tokens: [Token] = []
        var digits = ""
        func flush() {
            if !digits.isEmpty, let value = Double(digits) { tokens.append(.number(CGFloat(value))) }
            digits = ""
        }
        for character in data {
            if character.isLetter {
                flush()
                tokens.append(.command(character))
            } else if character == "-" {
                // A minus sign starts a new number.
                flush()
                digits = "-"
            } else if character == "." {
                // A second point starts a new number ("1.5.5" is 1.5 and .5).
                if digits.contains(".") { flush() }
                digits.append(character)
            } else if character.isNumber {
                digits.append(character)
            } else {
                flush()
            }
        }
        flush()
        return tokens
    }
}
