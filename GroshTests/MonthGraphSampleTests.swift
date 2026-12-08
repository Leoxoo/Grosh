import Testing
@testable import Grosh

/// The made-up month Settings → Month graph previews: on both tabs its line crosses the gray line, so the preview shows
/// a Difference that is worse and one that is better, and payments are still scheduled after its today, so it shows the
/// dotted line. It holds in a month of any length, as the preview shows the month the user is in.
@MainActor
@Suite(.namedInTheLog)
struct MonthGraphSampleTests {
    @Test(arguments: [
        CalendarMonth(year: 2026, month: 2), CalendarMonth(year: 2028, month: 2), CalendarMonth(year: 2026, month: 4),
        CalendarMonth(year: 2026, month: 12),
    ])
    func eachTabCrossesItsGrayLineWithPaymentsStillScheduled(month: CalendarMonth) throws {
        let sample = MonthGraphSample(month: month, currencyCode: "USD")

        for graph in [sample.spent, sample.income] {
            let gray = try #require(graph.comparisonLine, "\(graph.side) has no gray line")
            // Each day the line reaches, its total beside the gray line's at the same position.
            let days = graph.line.dropFirst().compactMap { point -> (line: Int, gray: Int)? in
                guard let grayPoint = gray.first(where: { $0.position == point.position }) else { return nil }
                return (point.total.cents, grayPoint.total.cents)
            }
            #expect(days.contains { $0.line > $0.gray }, "\(graph.side) is never over its gray line")
            #expect(days.contains { $0.line < $0.gray }, "\(graph.side) is never under its gray line")
            #expect(graph.scheduledLine != nil, "\(graph.side) has nothing scheduled")
            #expect(graph.comparison == .average)
            #expect(graph.period == .month(month))
        }
    }

    @Test func itCountsInTheCurrencyAsked() throws {
        let sample = MonthGraphSample(month: CalendarMonth(year: 2026, month: 10), currencyCode: "EUR")

        #expect(sample.spent.headline.currencyCode == "EUR")
        #expect(try #require(sample.income.expectedByPeriodEnd).currencyCode == "EUR")
    }
}
