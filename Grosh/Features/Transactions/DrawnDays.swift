/// How many days a list by day draws: the newest ``atATime`` at first, that many more each time the last one drawn is
/// reached. A list updates in time with every day it holds, so search results reaching back years, more than a
/// thousand days, held up each letter typed; drawn as they are scrolled to, every day is still there, newest first.
/// Other days, as a new search finds, start again from the newest.
nonisolated struct DrawnDays: Equatable {
    static let atATime = 60

    /// The days more were drawn of, by their newest and how many there are.
    private var newest: CalendarDay?
    private var dayCount = 0
    private var drawn = atATime

    /// How many of `days`, newest first, to draw.
    func count(of days: [CalendarDay]) -> Int {
        min(days.count, isOf(days) ? drawn : Self.atATime)
    }

    /// Draws ``atATime`` more of `days`, the last one drawn having been reached.
    mutating func drawMore(of days: [CalendarDay]) {
        drawn = count(of: days) + Self.atATime
        newest = days.first
        dayCount = days.count
    }

    private func isOf(_ days: [CalendarDay]) -> Bool {
        days.first == newest && days.count == dayCount
    }
}
