import Testing
@testable import Grosh

/// A list by day draws its newest days first and more as it is scrolled, so a search reaching back years keeps every
/// update of the list, and with it typing, quick.
@Suite(.namedInTheLog)
struct DrawnDaysTests {
    /// `count` days, newest first, the newest `newest`.
    private func days(_ count: Int, newest: Int = 0) -> [CalendarDay] {
        let start = CalendarDay(year: 2026, month: 12, day: 31).adding(days: -newest)
        return (0..<count).map { start.adding(days: -$0) }
    }

    @Test func drawsTheNewestDaysFirst() {
        let drawn = DrawnDays()

        #expect(drawn.count(of: days(1_500)) == DrawnDays.atATime)
        #expect(drawn.count(of: days(12)) == 12)
    }

    @Test func drawsMoreEachTimeTheLastOneDrawnIsReached() {
        var drawn = DrawnDays()
        let all = days(150)

        drawn.drawMore(of: all)
        #expect(drawn.count(of: all) == 2 * DrawnDays.atATime)
        drawn.drawMore(of: all)
        #expect(drawn.count(of: all) == 150)
    }

    @Test func startsAgainFromTheNewestForOtherDays() {
        var drawn = DrawnDays()
        drawn.drawMore(of: days(1_500))

        #expect(drawn.count(of: days(1_500, newest: 3)) == DrawnDays.atATime)
        #expect(drawn.count(of: days(900)) == DrawnDays.atATime)
    }
}
