import SwiftUI

/// A small upper case label on a flat ground: REPLAY, MIXED and the like.
/// Radius 8, Inter Tight 800, +4% tracking (web/DESIGN.md section 6).
struct LabelChip: View {
    let text: String
    let ground: Color
    let ink: Color
    /// Size in points. nil uses the label style, which grows with Dynamic Type.
    var fixedSize: CGFloat?

    var body: some View {
        Text(text.uppercased())
            .font(fixedSize.map { Font.poBody(.extrabold, fixed: $0) } ?? .poLabel)
            .kerning((fixedSize ?? 13) * 0.04)
            .foregroundStyle(ink)
            .padding(.horizontal, (fixedSize ?? 13) * 0.8)
            .padding(.vertical, (fixedSize ?? 13) * 0.5)
            .background(ground, in: RoundedRectangle(cornerRadius: Radius.chip))
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// The PLACEHOLDER chip: Amber with a dashed inner outline and Ink text.
/// Outside the warning screen only.
struct PlaceholderChip: View {
    let text: String

    var body: some View {
        Text(text.uppercased())
            .font(.poLabel)
            .kerning(0.5)
            .foregroundStyle(Brand.ink)
            .padding(.horizontal, 14)
            .padding(.vertical, 7)
            .background(Brand.amber, in: RoundedRectangle(cornerRadius: Radius.chip))
            .overlay {
                RoundedRectangle(cornerRadius: Radius.chip - 3)
                    .strokeBorder(Brand.inkDeep, style: StrokeStyle(lineWidth: Stroke.dashed, dash: Stroke.dashPattern))
                    .padding(3)
            }
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Lays children out left to right and wraps to the next row when a row is
/// full, so chips and facts never clip at large text sizes.
struct WrapLayout: Layout {
    var spacing: CGFloat = 8
    var lineSpacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(width: proposal.width ?? .infinity, subviews: subviews)
        let width = rows.map(\.width).max() ?? 0
        let height = rows.map(\.height).reduce(0, +) + lineSpacing * CGFloat(max(0, rows.count - 1))
        return CGSize(width: proposal.width.map { min($0, max(width, 0)) } ?? width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in arrange(width: bounds.width, subviews: subviews) {
            var x = bounds.minX
            for index in row.indices {
                let size = subviews[index].sizeThatFits(ProposedViewSize(width: bounds.width, height: nil))
                subviews[index].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(width: size.width, height: size.height))
                x += size.width + spacing
            }
            y += row.height + lineSpacing
        }
    }

    private struct Row {
        var indices: [Int] = []
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    private func arrange(width: CGFloat, subviews: Subviews) -> [Row] {
        var rows: [Row] = []
        var row = Row()
        for index in subviews.indices {
            let size = subviews[index].sizeThatFits(ProposedViewSize(width: width, height: nil))
            let needed = row.indices.isEmpty ? size.width : row.width + spacing + size.width
            if needed > width, !row.indices.isEmpty {
                rows.append(row)
                row = Row()
            }
            row.width = row.indices.isEmpty ? size.width : row.width + spacing + size.width
            row.height = max(row.height, size.height)
            row.indices.append(index)
        }
        if !row.indices.isEmpty { rows.append(row) }
        return rows
    }
}
