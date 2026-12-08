import SwiftUI

/// A donut of one side's parent categories. Each slice's icon floats like a balloon above the middle of its slice, and
/// balloons that would collide push each other apart (``DonutLayout``). Each leg runs straight from its icon to the middle
/// of its slice on the ring's edge, and each percent sits just past its icon, on the icon's ray, in the slice's color. How
/// many categories get a slice of their own depends on the room the donut has: the rest share Everything else.
/// VoiceOver reads each icon as the category's name and its share. With nothing above zero it is an empty ring.
struct CategoryDonut: View {
    /// Which donut this is: the Category report card's, small and one of two side by side, or the details', on its own.
    enum Kind {
        case report
        case details
    }

    let breakdown: CategoryBreakdown
    let donut: Kind

    /// The icon's radius: a little smaller on the Report's small donuts.
    private var iconRadius: CGFloat {
        switch donut {
        case .report: 10
        case .details: 11
        }
    }
    /// The gap between an icon and its percent.
    private let gap: CGFloat = 3
    /// The room kept between two icons.
    private let spacing: CGFloat = 3
    /// How tall a percent is.
    private let percentHeight: CGFloat = 12
    /// How thick a leg is.
    private let legWidth: CGFloat = 1.5

    var body: some View {
        GeometryReader { proxy in
            let side = min(proxy.size.width, proxy.size.height)
            let center = CGPoint(x: proxy.size.width / 2, y: proxy.size.height / 2)
            // From the outside in: room for an icon and a two-digit percent beside it at three or nine o'clock, the widest
            // a percent reaches out. Only a lone slice's is "100%", and it sits under its icon.
            let radii = DonutLayout.Radii(
                side: side, icon: iconRadius, spacing: spacing, gap: gap, percentWidth: Self.percentWidth("99%"),
                leg: legWidth
            )
            let fit = DonutLayout.fit(shares: breakdown.shares, radii: radii)
            let arcs = placedSlices(breakdown.slices(ownCount: fit.ownCount))
            // Every own slice has a balloon; Everything else, the last, only when it's wide enough for one.
            let withBalloons = Array(arcs.indices.filter { $0 < fit.ownCount || fit.everythingElseHasBalloon })
            let layout = DonutLayout(
                fractions: arcs.map { $0.end - $0.start }, withBalloons: withBalloons, center: center, radii: radii
            )
            ZStack {
                // Under the ring, each leg runs on past its landing just far enough for its end to tuck under the ring's
                // edge, so it meets the edge cleanly however slanted it is.
                Canvas { context, _ in
                    for balloon in layout.balloons {
                        var leg = Path()
                        leg.move(to: balloon.icon)
                        leg.addLine(to: tucked(balloon))
                        context.stroke(leg, with: .color(arcs[balloon.slice].color), lineWidth: legWidth)
                    }
                }
                ring(of: arcs, radius: radii.ring, ringWidth: radii.band)
                ForEach(layout.balloons, id: \.slice) { balloon in
                    let arc = arcs[balloon.slice]
                    let percent = breakdown.share(of: arc.amount).formatted(.percent.precision(.fractionLength(0)))
                    icon(for: arc.slice)
                        .position(balloon.icon)
                    Text(percent)
                        .font(.caption2.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(arc.color)
                        .accessibilityHidden(true)
                        .position(percentCenter(of: percent, icon: balloon.icon, angle: balloon.angle))
                }
            }
            .frame(width: proxy.size.width, height: proxy.size.height)
        }
        .aspectRatio(1, contentMode: .fit)
    }

    /// The ring: each slice's arc, or an empty ring when no slice has anything in it.
    @ViewBuilder
    private func ring(of placedSlices: [PlacedSlice], radius: CGFloat, ringWidth: CGFloat) -> some View {
        if placedSlices.isEmpty {
            Circle()
                .stroke(Color.secondary.opacity(0.25), lineWidth: ringWidth)
                .frame(width: (radius - ringWidth / 2) * 2, height: (radius - ringWidth / 2) * 2)
        } else {
            ForEach(Array(placedSlices.enumerated()), id: \.offset) { _, placed in
                DonutSegment(
                    startFraction: placed.start, endFraction: placed.end,
                    innerRatio: max(radius - ringWidth, 0) / max(radius, 1)
                )
                .fill(placed.color)
                .frame(width: radius * 2, height: radius * 2)
                .accessibilityHidden(true)
            }
        }
    }

    /// The icon of one slice, read to VoiceOver as its name and share.
    @ViewBuilder
    private func icon(for slice: CategoryBreakdown.Slice) -> some View {
        switch slice {
        case .category(let total):
            CategoryIcon(category: total.category, size: iconRadius * 2)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Self.label(total.category.name, share: breakdown.share(of: total.total)))
        case .everythingElse(let amount):
            SymbolCircle(symbolName: "ellipsis", color: .gray, size: iconRadius * 2)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Self.label(String(localized: Strings.Report.everythingElse), share: breakdown.share(of: amount)))
        }
    }

    /// Where a leg's drawn end goes: past its landing on the ring's edge, along the leg, by as much as the slant pushes the
    /// end's far corner outward, so the end tucks under the ring without reaching past the slice.
    private func tucked(_ balloon: DonutLayout.Balloon) -> CGPoint {
        let dx = balloon.landing.x - balloon.icon.x
        let dy = balloon.landing.y - balloon.icon.y
        let length = max(hypot(dx, dy), 1)
        let past = legWidth / 2 * CGFloat(tan(balloon.slant)) + 0.5
        return CGPoint(x: balloon.landing.x + dx / length * past, y: balloon.landing.y + dy / length * past)
    }

    /// Where a percent goes: on its icon's ray, past the icon by the gap and the percent's own half-size along the ray, its
    /// half-width across, its half-height up or down, and between the two on a slant.
    private func percentCenter(of percent: String, icon: CGPoint, angle: Double) -> CGPoint {
        let reach = iconRadius + gap
            + abs(sin(angle)) * Self.percentWidth(percent) / 2 + abs(cos(angle)) * percentHeight / 2
        return DonutLayout.point(from: icon, distance: reach, angle: angle)
    }

    /// About how wide `percent` is in the percents' font: a digit's width for each character, with a little more for the
    /// percent sign.
    private static func percentWidth(_ percent: String) -> CGFloat {
        CGFloat(percent.count) * 6.5 + 3
    }

    private static func label(_ name: String, share: Double) -> String {
        String(localized: Strings.Report.sliceLabel(name, share.formatted(.percent.precision(.fractionLength(0)))))
    }

    /// Where a slice sits on the ring: its arc as fractions of the way round, clockwise from the top.
    private struct PlacedSlice {
        let slice: CategoryBreakdown.Slice
        let start: Double
        let end: Double
        var amount: Money { slice.amount }
        var color: Color {
            switch slice {
            case .category(let total): total.category.color.color
            case .everythingElse: PaletteColor.gray.color
            }
        }
    }

    /// Every slice with its arc, the slices largest first, clockwise from the top.
    private func placedSlices(_ slices: [CategoryBreakdown.Slice]) -> [PlacedSlice] {
        let amounts = slices.map { $0.amount.cents }
        let sum = amounts.reduce(0, +)
        guard sum > 0 else { return [] }
        var start = 0.0
        return zip(slices, amounts).map { slice, cents in
            let end = start + Double(cents) / Double(sum)
            defer { start = end }
            return PlacedSlice(slice: slice, start: start, end: end)
        }
    }
}

/// An arc of a donut from one fraction of the way round to another, clockwise from the top, with half of
/// ``DonutLayout/sliceGap`` at each end.
nonisolated private struct DonutSegment: Shape {
    let startFraction: Double
    let endFraction: Double
    /// The inner radius as a share of the outer one.
    let innerRatio: CGFloat

    /// Half of ``DonutLayout/sliceGap``, as a fraction of the way round.
    private static let halfGap = DonutLayout.sliceGap / 2 / (2 * Double.pi)

    func path(in rect: CGRect) -> Path {
        let start = startFraction + Self.halfGap
        let end = endFraction - Self.halfGap
        guard end > start else { return Path() }
        let center = CGPoint(x: rect.midX, y: rect.midY)
        let outer = min(rect.width, rect.height) / 2
        let inner = outer * innerRatio
        var path = Path()
        path.addArc(
            center: center, radius: outer,
            startAngle: Self.angle(start), endAngle: Self.angle(end), clockwise: false
        )
        path.addArc(
            center: center, radius: inner,
            startAngle: Self.angle(end), endAngle: Self.angle(start), clockwise: true
        )
        path.closeSubpath()
        return path
    }

    /// The angle of a fraction of the way round, measured as Path measures it, from the positive x axis: the top is -90°.
    private static func angle(_ fraction: Double) -> Angle {
        .degrees(fraction * 360 - 90)
    }
}
