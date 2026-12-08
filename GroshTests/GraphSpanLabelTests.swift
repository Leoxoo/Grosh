import Testing
@testable import Grosh

/// The days a Month graph names along its bottom, few enough to read whatever the period's length.
@MainActor
@Suite(.namedInTheLog)
struct GraphSpanLabelTests {
    private func span(_ period: Period) throws -> GraphSpan {
        try #require(GraphSpan(period))
    }

    /// Every day of a week, by its number.
    @Test func aWeekNamesEachDay() throws {
        let week = try span(.week(startingOn: day(2026, 12, 6)))
        #expect(week.labeledDays.map(\.day) == [6, 7, 8, 9, 10, 11, 12])
        #expect(!week.labelsMonths)
    }

    /// Every seventh day of a month from the 1st, by its number.
    @Test func aMonthNamesEverySeventhDay() throws {
        let month = try span(.month(CalendarMonth(year: 2026, month: 7)))
        #expect(month.labeledDays.map(\.day) == [1, 8, 15, 22, 29])
        #expect(!month.labelsMonths)
    }

    /// The first of each of a quarter's months, by its month.
    @Test func aQuarterNamesEachMonth() throws {
        let quarter = try span(.quarter(year: 2026, quarter: 3))
        #expect(quarter.labeledDays == [day(2026, 7, 1), day(2026, 8, 1), day(2026, 9, 1)])
        #expect(quarter.labelsMonths)
    }

    /// The first of each quarter of a year, by its month.
    @Test func aYearNamesEachQuarter() throws {
        let year = try span(.year(2026))
        #expect(year.labeledDays == [day(2026, 1, 1), day(2026, 4, 1), day(2026, 7, 1), day(2026, 10, 1)])
        #expect(year.labelsMonths)
    }
}
