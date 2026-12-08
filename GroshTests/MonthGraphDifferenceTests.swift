import Foundation
import Testing
@testable import Grosh

/// The Difference between a Month graph tab's line and its gray line: the Difference shading between them, red where it
/// is worse and green where it is better, and the signed Difference the popup shows. Most compare with Last year, which
/// for this 31-day October is last October's running total day by day, so each day's gray total is plain to read.
@MainActor
@Suite(.namedInTheLog)
struct MonthGraphDifferenceTests {
    private let store: MonthGraphFixture
    private var today: CalendarDay { store.today }

    init() throws {
        store = try MonthGraphFixture()
    }

    /// Where the end of the `number`th day of October sits across the month.
    private func endOf(_ number: Int) -> Double {
        Double(number) / 31
    }

    // MARK: Difference shading

    /// Both lines start at zero, so the shading starts where the line first leaves the gray line, on the 1st, and runs
    /// through today, the 12th, though the gray line goes on to the month's end.
    @Test func spentOverTheGrayLineIsWorseThroughToday() throws {
        try store.record(-10_00, "Café", on: day(2025, 10, 1))
        try store.record(-50_00, "Café", on: day(2026, 10, 1))

        let shading = try store.graph(.spent, comparingWith: .lastYear).differenceShading

        try #require(shading.count == 1)
        #expect(shading[0].verdict == .worse)
        #expect(shading[0].points.map(\.position) == [0] + (1...12).map(endOf))
        #expect(shading[0].points[1].lineCents == 50_00)
        #expect(shading[0].points[1].comparisonCents == 10_00)
        #expect(shading[0].points.last?.lineCents == 50_00)
    }

    @Test func incomeOverTheGrayLineIsBetter() throws {
        try store.record(100_00, "Salary", .income, on: day(2025, 10, 1))
        try store.record(300_00, "Salary", .income, on: day(2026, 10, 1))

        let shading = try store.graph(.income, comparingWith: .lastYear).differenceShading

        #expect(shading.map(\.verdict) == [.better])
    }

    /// Spent goes $100 over last year's $0 on the 2nd, then $100 under once last year's $200 lands on the 5th: the gray
    /// line climbs from $0 to $200 between the ends of the 4th and the 5th and meets the line's $100 halfway, where the
    /// worse segment hands over to the better one.
    @Test func whereTheLinesCrossTheShadingSplitsAtTheCrossing() throws {
        try store.record(-200_00, "Rentals", on: day(2025, 10, 5))
        try store.record(-100_00, "Rentals", on: day(2026, 10, 2))

        let shading = try store.graph(.spent, comparingWith: .lastYear).differenceShading

        try #require(shading.count == 2)
        let worse = shading[0].points
        let better = shading[1].points
        #expect(shading[0].verdict == .worse)
        #expect(Array(worse.dropLast().map(\.position)) == (1...4).map(endOf))
        #expect(shading[1].verdict == .better)
        #expect(Array(better.dropFirst().map(\.position)) == (5...12).map(endOf))
        let crossing = try #require(worse.last)
        #expect(better.first == crossing)
        #expect(abs(crossing.position - 4.5 / 31) < 1e-12)
        #expect(crossing.lineCents == 100_00)
        #expect(crossing.comparisonCents == 100_00)
    }

    /// Spent is $10 over through the 2nd, meets last year's $30 on the 3rd and stays level with it until $5 more on the
    /// 6th: no shading from the 3rd to the 5th, and a new segment from the 5th, where the line leaves the gray line.
    @Test func whereTheLinesMeetThereIsNoShading() throws {
        try store.record(-30_00, "Café", on: day(2025, 10, 3))
        try store.record(-10_00, "Café", on: day(2026, 10, 1))
        try store.record(-20_00, "Café", on: day(2026, 10, 3))
        try store.record(-5_00, "Café", on: day(2026, 10, 6))

        let shading = try store.graph(.spent, comparingWith: .lastYear).differenceShading

        try #require(shading.count == 2)
        #expect(shading[0].points.map(\.position) == [0] + (1...3).map(endOf))
        #expect(shading[1].points.map(\.position) == (5...12).map(endOf))
        #expect(shading.map(\.verdict) == [.worse, .worse])
    }

    /// Nothing counts before this month, so no period counts toward the Average and the tab has no gray line.
    @Test func withoutAGrayLineThereIsNoShading() throws {
        try store.record(-50_00, "Café", on: day(2026, 10, 1))

        let spent = try store.graph(.spent)

        #expect(spent.comparisonLine == nil)
        #expect(spent.differenceShading.isEmpty)
    }

    /// September is a month before this one, so its line, and its shading, run through its last day.
    @Test func inAnEarlierMonthTheShadingRunsThroughItsLastDay() throws {
        try store.record(-10_00, "Café", on: day(2025, 9, 1))
        try store.record(-50_00, "Café", on: day(2026, 9, 1))

        let september = CalendarMonth(day(2026, 9, 1))
        let shading = try store.graph(.spent, in: september, comparingWith: .lastYear).differenceShading

        #expect(shading.map(\.verdict) == [.worse])
        #expect(shading.last?.points.last?.position == 1)
    }

    // MARK: The popup

    /// $100 spent against last year's $0, then against its $200: worse by $100, then better by $100. A day the line
    /// doesn't reach yet has no Difference.
    @Test func thePopupShowsTheSignedDifferenceThroughToday() throws {
        try store.record(-200_00, "Rentals", on: day(2025, 10, 5))
        try store.record(-100_00, "Rentals", on: day(2026, 10, 2))

        let spent = try store.graph(.spent, comparingWith: .lastYear)
        let over = spent.popup(on: day(2026, 10, 3))
        let under = spent.popup(on: today)
        let ahead = spent.popup(on: day(2026, 10, 20))

        #expect(over.difference == MonthGraph.Difference(amount: Money(cents: 100_00), verdict: .worse))
        #expect(under.difference == MonthGraph.Difference(amount: Money(cents: -100_00), verdict: .better))
        #expect(ahead.difference == nil)
    }

    /// Income $300 against last year's $100 is better by $200.
    @Test func forIncomeOverTheGrayLineIsTheBetterDifference() throws {
        try store.record(100_00, "Salary", .income, on: day(2025, 10, 2))
        try store.record(300_00, "Salary", .income, on: day(2026, 10, 2))

        let income = try store.graph(.income, comparingWith: .lastYear)

        #expect(
            income.popup(on: day(2026, 10, 2)).difference
                == MonthGraph.Difference(amount: Money(cents: 200_00), verdict: .better)
        )
    }

    /// Level with the gray line, $0 against last year's $0 on the 1st, is no Difference at all, as there is no shading
    /// where the lines meet, so the popup shows none rather than a gray "$0.00".
    @Test func whereTheLinesMeetThePopupHasNoDifference() throws {
        try store.record(100_00, "Salary", .income, on: day(2025, 10, 2))
        try store.record(300_00, "Salary", .income, on: day(2026, 10, 2))

        let level = try store.graph(.income, comparingWith: .lastYear).popup(on: day(2026, 10, 1))

        #expect(level.total == Money(cents: 0))
        #expect(level.comparison == Money(cents: 0))
        #expect(level.difference == nil)
    }

    @Test func withoutAGrayLineThePopupHasNoDifference() throws {
        try store.record(-50_00, "Café", on: day(2026, 10, 1))

        let popup = try store.graph(.spent).popup(on: today)

        #expect(popup.difference == nil)
    }
}

/// The popup's row of its own for the Difference: how far over or under the gray line, by its name.
@Suite(.namedInTheLog)
@MainActor
struct MonthGraphDifferenceRowTests {
    private let unitedStates = Locale(identifier: "en_US")

    @Test(arguments: [
        (MonthGraphComparison.average, 10759, true, "$107.59 over average"),
        (.average, -5420, true, "$54.20 under average"),
        (.lastYear, 298405, true, "$2,984.05 over last year"),
        (.lastYear, -1050, true, "$10.50 under last year"),
        (.lastWeek, 2000, true, "$20.00 over last week"),
        (.lastWeek, -2000, true, "$20.00 under last week"),
        (.average, 10759, false, "$108 over average"),
    ])
    func namesHowFarOverOrUnder(comparison: MonthGraphComparison, cents: Int, showsCents: Bool, expected: String) {
        let difference = Money(cents: cents, currencyCode: "USD")
        #expect(comparison.differenceRow(difference, showsCents: showsCents, locale: unitedStates) == expected)
    }
}
