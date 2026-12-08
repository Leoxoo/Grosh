import SwiftData
import Testing
@testable import Grosh

/// The Month graph generalized to a week, month, quarter or year, as the Income and Spent details' comparison card draws
/// it: the Average of up to three complete earlier periods of the same length, and the Wallet selector's choice.
@MainActor
@Suite(.namedInTheLog)
struct PeriodGraphTests {
    private let store: MonthGraphFixture
    private var today: CalendarDay { store.today }

    init() throws {
        store = try MonthGraphFixture()
    }

    /// The graph of `side` for `period` as of today, Oct 12 2026, compared with `choice`, in the Total, as the
    /// Income and Spent details draw it.
    private func graph(
        _ side: SpentOrIncome = .spent, _ period: Period, comparingWith choice: MonthGraphComparison = .average
    ) throws -> MonthGraph {
        try #require(
            store.history().graph(side, in: period, recurring: .none, today: today, comparingWith: choice)
        )
    }

    /// A week's Average is the mean of the three earlier weeks: 140, nothing, and 70, so 70.
    @Test func aWeeksAverageIsTheMeanOfTheThreeEarlierWeeks() throws {
        try store.record(-70_00, "Café", on: day(2026, 9, 9))
        try store.record(-140_00, "Café", on: day(2026, 9, 22))
        try store.record(-35_00, "Café", on: day(2026, 9, 30))

        let week = try graph(.spent, .week(startingOn: day(2026, 9, 28)))
        #expect(week.headline == Money(cents: 35_00))
        #expect(week.comparisonLine?.last?.total == Money(cents: 70_00))
    }

    /// The week holding the first transaction that counts is the earliest one the Average takes, so a week before it is
    /// left out rather than counted as nothing: the Average is 120 and 60, so 90.
    @Test func earlierWeeksBeforeTheFirstCountedTransactionAreLeftOut() throws {
        try store.record(-60_00, "Café", on: day(2026, 9, 15))
        try store.record(-120_00, "Café", on: day(2026, 9, 22))
        try store.record(-35_00, "Café", on: day(2026, 9, 30))

        let week = try graph(.spent, .week(startingOn: day(2026, 9, 28)))
        #expect(week.comparisonLine?.last?.total == Money(cents: 90_00))
    }

    /// A week that starts on a Sunday takes the Sunday weeks before it, so the 35 in the week shown is not one of them:
    /// 140 and 60 make 100, whichever day the calendar's weeks start on.
    @Test func aWeekStartingOnASundayAveragesTheSundayWeeksBeforeIt() throws {
        try store.record(-60_00, "Café", on: day(2026, 9, 15))
        try store.record(-140_00, "Café", on: day(2026, 9, 22))
        try store.record(-35_00, "Café", on: day(2026, 9, 27))

        let week = try graph(.spent, .week(startingOn: day(2026, 9, 27)))
        #expect(week.headline == Money(cents: 35_00))
        #expect(week.comparisonLine?.last?.total == Money(cents: 100_00))
    }

    /// A quarter's earlier quarters are each stretched to its length: 300, nothing and 50, a mean of 116.67 at its end.
    @Test func aQuarterAveragesTheEarlierQuartersStretchedToItsLength() throws {
        try store.record(-50_00, "Café", on: day(2025, 10, 15))
        try store.record(-300_00, "Café", on: day(2026, 4, 10))

        let quarter = try graph(.spent, .quarter(year: 2026, quarter: 3))
        #expect(quarter.comparisonLine?.last?.total == Money(cents: 116_67))
    }

    /// Only the current period draws the dotted line; a past one has none.
    @Test func aPastPeriodHasNoDottedLine() throws {
        try store.record(-35_00, "Café", on: day(2026, 9, 30))
        #expect(try graph(.spent, .week(startingOn: day(2026, 9, 28))).scheduledLine == nil)
    }

    // MARK: With the "vs last year" switch on

    /// The switch compares a week with the week before: $70, not the Average of $70, $140 and nothing.
    @Test func aWeekComparesWithLastWeek() throws {
        try store.record(-140_00, "Café", on: day(2026, 9, 15))
        try store.record(-70_00, "Café", on: day(2026, 9, 22))
        try store.record(-35_00, "Café", on: day(2026, 9, 30))

        let week = try graph(.spent, .week(startingOn: day(2026, 9, 28)), comparingWith: .lastYear)
        #expect(week.isLastYearAvailable)
        #expect(week.comparison == .lastWeek)
        #expect(week.comparison.name == "Last week")
        #expect(week.comparisonLine?.last?.total == Money(cents: 70_00))
    }

    /// The switch compares Q3 2026 with Q3 2025, leaving out the quarters between.
    @Test func aQuarterComparesWithTheSameQuarterLastYear() throws {
        try store.record(-90_00, "Café", on: day(2025, 8, 10))
        try store.record(-300_00, "Café", on: day(2026, 4, 10))

        let quarter = try graph(.spent, .quarter(year: 2026, quarter: 3), comparingWith: .lastYear)
        #expect(quarter.comparison == .lastYear)
        #expect(quarter.comparison.name == "Last year")
        #expect(quarter.comparisonLine?.last?.total == Money(cents: 90_00))
    }

    /// The switch compares 2026 with 2025.
    @Test func aYearComparesWithTheYearBefore() throws {
        try store.record(-500_00, "Café", on: day(2025, 3, 1))
        try store.record(-80_00, "Café", on: day(2024, 6, 1))

        let year = try graph(.spent, .year(2026), comparingWith: .lastYear)
        #expect(year.comparison == .lastYear)
        #expect(year.comparisonLine?.last?.total == Money(cents: 500_00))
    }

    /// With nothing counted in Q3 2025, Last year isn't available: the switch greys out and the card shows the Average.
    @Test func aQuarterWithNothingLastYearShowsTheAverage() throws {
        try store.record(-300_00, "Café", on: day(2026, 4, 10))

        let quarter = try graph(.spent, .quarter(year: 2026, quarter: 3), comparingWith: .lastYear)
        #expect(!quarter.isLastYearAvailable)
        #expect(quarter.comparison == .average)
    }
}
