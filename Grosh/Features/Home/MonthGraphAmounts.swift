import SwiftUI

/// The amounts up the right side of a Month graph tab, all in the one name Swift Charts gives the zero line, each moved
/// up level with its own line. As the chart moves to new totals they ride with their lines, and the ones coming or going
/// fade in or out, as Swift Charts' own names do.
///
/// Swift Charts logs "Invalid frame dimension" for a name of its own that comes or goes while the chart moves, as when
/// Spent and Income trade places. The zero line's name never comes or goes, so the amounts that do live inside it.
struct MonthGraphAmounts: View, Animatable {
    /// How tall the plot is, from the highest total down to the lowest.
    let plotHeight: CGFloat
    /// The totals the chart is moving to, in cents.
    let domain: ClosedRange<Double>
    /// The totals the chart has got as far as, which SwiftUI moves along with Swift Charts' own lines.
    private var lowest: Double
    private var highest: Double

    @Environment(\.displayScale) private var displayScale
    /// Where the chart moved from, kept through each frame of the move.
    @State private var move = Move()

    init(plotHeight: CGFloat, domain: ClosedRange<Double>) {
        self.plotHeight = plotHeight
        self.domain = domain
        lowest = domain.lowerBound
        highest = domain.upperBound
    }

    var animatableData: AnimatablePair<Double, Double> {
        get { AnimatablePair(lowest, highest) }
        set { (lowest, highest) = (newValue.first, newValue.second) }
    }

    var body: some View {
        let now = lowest...max(highest, lowest)
        let marks = TotalsAxis.marks(from: move.start(toward: domain, at: now), to: domain, at: now)
        let zero = height(of: 0, in: now)
        ZStack(alignment: .leading) {
            ForEach(marks, id: \.cents) { mark in
                Text(Decimal(Int(mark.cents.rounded())) / 100, format: .number.notation(.compactName))
                    // Until the plot is measured, only zero is where it belongs.
                    .opacity(plotHeight > 0 || mark.cents == 0 ? mark.opacity : 0)
                    .offset(y: height(of: mark.cents, in: now) - zero)
            }
        }
    }

    /// How far below the plot's top `cents` is while it shows `now`, on a whole pixel, rounded down the screen as Swift
    /// Charts places its own names.
    private func height(of cents: Double, in now: ClosedRange<Double>) -> CGFloat {
        let points = plotHeight * (now.upperBound - cents) / (now.upperBound - now.lowerBound)
        return (points * displayScale).rounded(.up) / displayScale
    }
}

/// Where the amounts' move began: the totals on screen when the chart set off toward new ones, so the amounts of both
/// can show as it goes. A plain object rather than state, since it changes on every frame without asking to redraw.
private final class Move {
    private var end: ClosedRange<Double>?
    private var start: ClosedRange<Double>?
    private var shown: ClosedRange<Double>?

    /// The totals the move toward `end` began from, now that it has got as far as `now`.
    func start(toward end: ClosedRange<Double>, at now: ClosedRange<Double>) -> ClosedRange<Double> {
        if end != self.end {
            start = shown ?? end
            self.end = end
        }
        shown = now
        return start ?? end
    }
}
