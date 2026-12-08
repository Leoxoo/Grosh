import Charts
import SwiftUI

/// The chart of a Month graph tab: the running total as a line in the tab's color across the whole month, from zero
/// at the left edge, over the gray line it is compared with and the Difference shading between the two, then dotted
/// from today to the month's end with what is still scheduled, each while Settings → Month graph shows it
/// (``MonthGraphDisplay``), and a marker with a popup on the selected day. Scrubbing across the chart moves the marker
/// from day to day. A few days are named along the bottom, and a few amounts up the right side, shortened as in "5K".
struct MonthGraphChart: View {
    /// The dots of the line of what is still scheduled, which the legend matches.
    static let scheduledStroke = StrokeStyle(lineWidth: 2.5, lineCap: .round, lineJoin: .round, dash: [0, 5])

    let graph: MonthGraph
    /// The day the marker and popup are on.
    @Binding var selection: CalendarDay

    @Environment(\.monthGraphDisplay) private var display
    /// Room above the plot for the popup, growing with the text size.
    @ScaledMetric(relativeTo: .subheadline) private var popupHeight: CGFloat = 66
    /// More room above the plot for each Occurrence the popup lists.
    @ScaledMetric(relativeTo: .caption) private var occurrenceHeight: CGFloat = 16
    /// How wide the chart is, which the popup may be no wider than.
    @State private var width = CGFloat.infinity
    /// How tall the plot is, which places the amounts up its side.
    @State private var plotHeight: CGFloat = 0

    var body: some View {
        let popup = graph.popup(on: selection)
        Chart {
            RuleMark(x: .value(Strings.Common.day, graph.position(of: selection)))
                .foregroundStyle(Color.secondary.opacity(0.5))
                .lineStyle(StrokeStyle(lineWidth: 1))
                .annotation(position: .top, spacing: 0, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                    MonthGraphPopup(
                        popup: popup, currencyCode: graph.currencyCode, comparison: graph.comparison,
                        showsScheduled: display.showsScheduledLine,
                        differencePlacement: display.showsDifferenceInPopup ? display.differencePlacement : nil
                    )
                    .proposingWidth(width)
                }

            if let comparisonLine = graph.comparisonLine {
                line(comparisonLine, series: "Comparison")
                    .foregroundStyle(.comparison)
                    .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
            }

            line(graph.line, series: "Month")
                .foregroundStyle(graph.side.color)
                .lineStyle(StrokeStyle(lineWidth: 2.5, lineCap: .round, lineJoin: .round))

            if let scheduledLine {
                // In steps, so each payment rises on its own due day instead of sloping across it.
                line(scheduledLine, series: "Scheduled")
                    .interpolationMethod(.stepEnd)
                    .foregroundStyle(graph.side.color)
                    .lineStyle(Self.scheduledStroke)
            }

            if let comparison = popup.comparison {
                marker(at: comparison)
                    .foregroundStyle(.comparison)
            }
            // On the line through today, or on the dotted line after it while it is drawn.
            if let total = popup.total ?? (display.showsScheduledLine ? popup.expected : nil) {
                marker(at: total)
                    .foregroundStyle(graph.side.color)
            }
        }
        .chartXScale(domain: 0.0...1.0)
        .chartYScale(domain: totalsDomain)
        .chartXAxis {
            AxisMarks(values: labeledDays.map { graph.position(of: $0) }) { value in
                AxisGridLine()
                // A week's last day sits on the right edge, where a centered label wouldn't fit and would be dropped.
                AxisValueLabel(anchor: graph.span.length == .week && value.index == labeledDays.count - 1 ? .topTrailing : .top) {
                    let day = labeledDays[value.index]
                    if graph.span.labelsMonths {
                        Text(day.date(), format: .dateTime.month(.abbreviated))
                    } else {
                        Text(day.day, format: .number)
                    }
                }
            }
        }
        // A line across for each amount (``TotalsAxis``), and all the amounts in the zero line's name, which never comes
        // or goes (``MonthGraphAmounts``).
        .chartYAxis {
            AxisMarks(position: .trailing, values: TotalsAxis.values(in: totalsDomain)) { _ in
                AxisGridLine()
            }
            AxisMarks(position: .trailing, values: [0.0]) { _ in
                AxisValueLabel(anchor: .leading) {
                    MonthGraphAmounts(plotHeight: plotHeight, domain: totalsDomain)
                }
            }
        }
        .chartBackground { proxy in
            if display.showsDifferenceShading {
                MonthGraphDifferenceShading(segments: graph.differenceShading, proxy: proxy)
            }
        }
        .chartOverlay { proxy in
            GeometryReader { geometry in
                Rectangle()
                    .fill(.clear)
                    .contentShape(Rectangle())
                    .onScrub { select(atX: $0, proxy: proxy, geometry: geometry) }
                Color.clear
                    .onChange(of: proxy.plotFrame.map { geometry[$0].height } ?? 0, initial: true) { plotHeight = $1 }
            }
        }
        // The headline already says the amount so far, and the line's positions mean nothing read aloud.
        .accessibilityHidden(true)
        .frame(height: 150)
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = $0 }
        // Room for the longest popup, so the plot stays put as the marker moves.
        .padding(.top, popupHeight + occurrenceHeight * CGFloat(extraPopupRows))
    }

    /// The most caption rows the popup adds to its date, total and gray line's rows on any day: what is scheduled, while
    /// the dotted line is drawn, and the Difference's own row, while Difference style puts it there.
    private var extraPopupRows: Int {
        let scheduled = display.showsScheduledLine ? graph.mostScheduledOnADay : 0
        let differenceRow = display.showsDifferenceInPopup && display.differencePlacement == .ownRow
            && graph.comparisonLine != nil ? 1 : 0
        return scheduled + differenceRow
    }

    /// The dotted line, or `nil` while Settings → Month graph hides it.
    private var scheduledLine: [MonthGraph.Point]? {
        display.showsScheduledLine ? graph.scheduledLine : nil
    }

    /// `points` joined into one line, kept apart from the chart's other lines by `series`.
    private func line(_ points: [MonthGraph.Point], series: String) -> some ChartContent {
        ForEach(points, id: \.position) { point in
            LineMark(
                x: .value(Strings.Common.day, point.position),
                y: .value(Strings.Common.total, Double(point.total.cents)),
                series: .value(Strings.Common.line, series)
            )
        }
    }

    /// A dot on the selected day at `total`.
    private func marker(at total: Money) -> some ChartContent {
        PointMark(x: .value(Strings.Common.day, graph.position(of: selection)), y: .value(Strings.Common.total, Double(total.cents)))
    }

    /// The days named along the bottom (``GraphSpan/labeledDays``).
    private var labeledDays: [CalendarDay] {
        graph.span.labeledDays
    }

    /// From zero, or below it when refunds take Spent under zero, to the highest total of any line, and at least one
    /// whole unit of money tall, so a flat line at zero sits at the bottom of an axis that reads in whole amounts.
    private var totalsDomain: ClosedRange<Double> {
        let lines = graph.line + (graph.comparisonLine ?? []) + (scheduledLine ?? [])
        let totals = lines.map { Double($0.total.cents) }
        let lowest = min(totals.min() ?? 0, 0)
        return lowest...max(totals.max() ?? 0, lowest + 100)
    }

    /// Moves the marker to the day nearest `x`, a position across the overlay `geometry` measures.
    private func select(atX x: CGFloat, proxy: ChartProxy, geometry: GeometryProxy) {
        guard let plotFrame = proxy.plotFrame,
              let position = proxy.value(atX: x - geometry[plotFrame].origin.x, as: Double.self)
        else { return }
        selection = graph.day(nearest: position)
    }
}

/// The popup over the marker: the selected day's date, the running total through it or, on a day still to come, the
/// total expected by then and what is scheduled that day while the dotted line is drawn, and the gray line's total there
/// under the legend's name for it, and the Difference, tinted red where it is worse and green where it is better, while
/// Settings → Month graph shows it and the lines don't meet: signed after the gray line's total, or on a row of its own,
/// "$107.59 over average", as Difference style has it. Where its row is too wide, the Difference drops its cents.
private struct MonthGraphPopup: View {
    let popup: MonthGraph.Popup
    /// The currency the graph's totals are in, which what is scheduled counts in.
    let currencyCode: String
    /// What the gray line is, which the popup names it after as the legend does: "Average" or "Last year".
    let comparison: MonthGraphComparison
    /// Whether the dotted line is drawn, and so whether the popup says what is expected and scheduled on a day to come.
    let showsScheduled: Bool
    /// Where the popup names the Difference, or `nil` while it doesn't.
    let differencePlacement: DifferencePlacement?

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(popup.day.date().formatted(.dateTime.month(.abbreviated).day()))
                .font(.caption)
                .foregroundStyle(.secondary)
            if let total = popup.total {
                Text(total.formatted())
                    .font(.subheadline.weight(.semibold))
                    .monospacedDigit()
            }
            if showsScheduled, let expected = popup.expected {
                Text(Strings.Home.expected(expected.formatted()))
                    .font(.subheadline.weight(.semibold))
                    .monospacedDigit()
            }
            ForEach(showsScheduled ? popup.scheduled : []) { occurrence in
                // Each counts toward the tab, by what it adds to the tab's total.
                if let counted = occurrence.countedAmount(in: currencyCode) {
                    Text(Strings.Home.namedAmount(occurrence.recurring.name, counted.amount.formatted()))
                        .font(.caption)
                        .monospacedDigit()
                        .lineLimit(1)
                }
            }
            if let total = popup.comparison {
                ViewThatFits(in: .horizontal) {
                    comparisonRow(total, showsCents: true)
                    comparisonRow(total, showsCents: false)
                }
            }
            if differencePlacement == .ownRow, let difference = popup.difference {
                ViewThatFits(in: .horizontal) {
                    differenceRow(difference, showsCents: true)
                    differenceRow(difference, showsCents: false)
                }
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(Color.secondary.opacity(0.12), in: .rect(cornerRadius: 8))
    }

    /// The gray line's total under its name, then the Difference, signed, with or without its cents while it goes on
    /// this row.
    private func comparisonRow(_ total: Money, showsCents: Bool) -> some View {
        HStack(spacing: 4) {
            Text(Strings.Home.namedAmount(comparison.name, total.formatted()))
                .foregroundStyle(.secondary)
            if differencePlacement == .onGrayLinesRow, let difference = popup.difference {
                Text(difference.amount.signedFormatted(showsCents: showsCents))
                    .fontWeight(.semibold)
                    .foregroundStyle(difference.verdict.color)
            }
        }
        .font(.caption)
        .monospacedDigit()
        .lineLimit(1)
    }

    /// The Difference on a row of its own, "$107.59 over average", with or without its cents.
    private func differenceRow(_ difference: MonthGraph.Difference, showsCents: Bool) -> some View {
        Text(comparison.differenceRow(difference.amount, showsCents: showsCents))
            .font(.caption.weight(.semibold))
            .monospacedDigit()
            .foregroundStyle(difference.verdict.color)
            .lineLimit(1)
    }
}

/// The Difference shading under a Month graph's lines: each segment's gap between the line and the gray line as one shape,
/// in a gradient that is strongest at the line and clear at the gray line, red where the Difference is worse and green
/// where it is better. One shape per segment, not one per day, so no seams show between the days.
private struct MonthGraphDifferenceShading: View {
    /// How strong the tint is at the line.
    static let opacity = 0.5

    let segments: [MonthGraph.DifferenceSegment]
    /// Where the chart plots its values.
    let proxy: ChartProxy

    var body: some View {
        GeometryReader { geometry in
            Canvas { context, _ in
                guard let plotFrame = proxy.plotFrame else { return }
                let origin = geometry[plotFrame].origin
                for segment in segments {
                    let color = segment.verdict.color
                    let line = segment.points.compactMap { place($0.position, $0.lineCents, from: origin) }
                    let gray = segment.points.compactMap { place($0.position, $0.comparisonCents, from: origin) }
                    guard line.count == segment.points.count, gray.count == segment.points.count,
                          let fade = fade(from: line, to: gray)
                    else { continue }
                    // Along the line, then back along the gray line.
                    var gap = Path()
                    gap.addLines(line + gray.reversed())
                    gap.closeSubpath()
                    context.fill(gap, with: .linearGradient(
                        Gradient(colors: [color.opacity(Self.opacity), color.opacity(0)]),
                        startPoint: fade.start, endPoint: fade.end
                    ))
                }
            }
        }
    }

    /// Where the segment's tint runs, straight up or down: from the line's point farthest from the gray line to the gray
    /// line's point farthest from the line, so the whole gap fades from the line's side to the gray line's. `nil` when the
    /// two never part.
    private func fade(from line: [CGPoint], to gray: [CGPoint]) -> (start: CGPoint, end: CGPoint)? {
        let lineYs = line.map(\.y)
        let grayYs = gray.map(\.y)
        // Screen y grows downward: the line is above the gray line when its ys are smaller.
        let gap = zip(lineYs, grayYs).reduce(0) { $0 + ($1.1 - $1.0) }
        guard gap != 0, let lineMin = lineYs.min(), let lineMax = lineYs.max(),
              let grayMin = grayYs.min(), let grayMax = grayYs.max()
        else { return nil }
        let isLineAbove = gap > 0
        return (
            start: CGPoint(x: 0, y: isLineAbove ? lineMin : lineMax),
            end: CGPoint(x: 0, y: isLineAbove ? grayMax : grayMin)
        )
    }

    /// Where a total of `cents` at `position` across the period sits in the canvas, the plot's corner being at `origin`.
    private func place(_ position: Double, _ cents: Double, from origin: CGPoint) -> CGPoint? {
        proxy.position(for: (position, cents)).map { CGPoint(x: $0.x + origin.x, y: $0.y + origin.y) }
    }
}

private extension View {
    /// Proposes `width` to the view, and no more than that however much room it is offered or when it is offered none,
    /// as a chart offers its annotations, so a ``SwiftUI/ViewThatFits`` inside it can tell what fits. The view takes the
    /// size it needs within that.
    func proposingWidth(_ width: CGFloat) -> some View {
        ProposingWidth(width: width) { self }
    }
}

/// Lays out its one view at the width it is given at most: see ``SwiftUI/View/proposingWidth(_:)``.
private struct ProposingWidth: Layout {
    let width: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        subviews.first?.sizeThatFits(childProposal(proposal)) ?? .zero
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: bounds.origin, proposal: childProposal(proposal))
    }

    private func childProposal(_ proposal: ProposedViewSize) -> ProposedViewSize {
        ProposedViewSize(width: min(proposal.width ?? width, width), height: proposal.height)
    }
}
