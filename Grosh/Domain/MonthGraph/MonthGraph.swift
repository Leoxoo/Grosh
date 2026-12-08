import Foundation

/// One tab of the Month graph, Spent or Income, for a period as it stands on a day: everything the tab draws and says,
/// worked out here so the tab only draws it.
///
/// Its line is the period's running total, starting at zero at the start of its first day. The end of day `d` of an `N`-day
/// period sits `d/N` of the way across, so periods of different lengths span the same width. In the current period the
/// line runs through today; in an earlier one, through its last day. The gray line it is compared with, the Average or
/// Last year (``MonthGraphComparison``), runs across the whole period; the Difference shading tints the gap between the
/// two where the line reaches (``differenceShading``). In the current period, a dotted line continues from
/// today to the end of the period with what the Recurring transactions still have due (``MonthGraphProjection``).
///
/// Home's Month graph shows a month of the strip, counting the Total. The Income and Spent details' comparison shows any
/// week, month, quarter or year, counting the Wallet selector's choice.
struct MonthGraph {
    /// A point of the line: how far across the period it sits, from 0 at the start of its first day to 1 at the end of its
    /// last day, and the running total there.
    struct Point {
        let position: Double
        let total: Money
    }

    /// What the popup says about a day of the period.
    struct Popup {
        let day: CalendarDay
        /// The running total through the end of the day, or `nil` for a day the line doesn't reach yet.
        let total: Money?
        /// The gray line's total through the end of the day, or `nil` when the tab has no gray line.
        let comparison: Money?
        /// The Difference on the day: `total` less `comparison`, and whether that is better or worse for the tab, or
        /// `nil` when either is `nil` or the two are the same, where the lines meet.
        let difference: Difference?
        /// The Occurrences the Recurring transactions have due on the day, the most recently added schedule first, each
        /// adding its `countedAmount(in:)` to the tab's total: only on a day after today in the current period.
        let scheduled: [ScheduledOccurrence]
        /// Today's total plus what is due through the end of the day, on a day after today once something due has
        /// fallen on or before it; otherwise `nil`.
        let expected: Money?
    }

    let side: SpentOrIncome
    let period: Period
    /// The currency every total is in.
    let currencyCode: String
    /// The days the period covers, which the line runs across.
    let span: GraphSpan
    /// The legend's name for the line, as the strip on the card's top names the period: "This month", "Last month",
    /// "07/2026".
    let lineName: String
    /// What the gray line is, which the legend and the popup name it after: Last year, or Last week for a week, when
    /// the "vs last year" switch asks for it and it is available, otherwise the Average.
    let comparison: MonthGraphComparison
    /// Whether Last year, or Last week for a week, is available for the period, so the "vs last year" switch can be used.
    let isLastYearAvailable: Bool
    /// The running total through the end of each day the line reaches, the first day first.
    private let dailyTotals: [DailyTotal]
    /// The gray line's total through the end of each day of the period, the first day first, or `nil` when no period
    /// counts toward it.
    private let dailyComparisons: [DailyTotal]?
    /// What `recurring` still has due for the tab this period, or `nil` in an earlier period or with nothing due.
    private let projection: MonthGraphProjection?

    /// The tab for `side` showing `period`, as it stands on `today`, with what `recurring` still has due, compared with
    /// `choice`, as the "vs last year" switch is set, for the transactions of `selection`. `counted` holds at least what
    /// counts for `selection` in the periods the tab sums (a ``CountedHistory``'s, worked out once for both tabs; Home
    /// reads only those of the months ``MonthGraphHistory`` names), and `firstDay`
    /// is the first day anything counts, on either tab, or `nil` when nothing does. Every total is in `currencyCode`, the
    /// selection's (``WalletSelection/currencyCode(among:)``).
    init(
        _ side: SpentOrIncome, of counted: [CountedAmount], countingFrom firstDay: CalendarDay?,
        recurring: RecurringSchedules, in period: Period, today: CalendarDay,
        comparingWith choice: MonthGraphComparison = .average, selection: WalletSelection = .total,
        currencyCode: String
    ) {
        guard let span = GraphSpan(period) else {
            preconditionFailure("A Month graph shows a week, month, quarter or year")
        }
        let dailyTotals = counted.dailyTotals(side, in: span, through: today, currencyCode: currencyCode)
        let earlier = MonthGraphComparison.earlier(of: span.length)
        let earlierTotals = earlier.dailyTotals(
            side, of: counted, countingFrom: firstDay, for: period, currencyCode: currencyCode
        )
        self.isLastYearAvailable = earlierTotals != nil
        if choice != .average, let earlierTotals {
            self.comparison = earlier
            self.dailyComparisons = earlierTotals
        } else {
            // A switch left on shows the Average while Last year isn't available, and Last year again once it is.
            self.comparison = .average
            self.dailyComparisons = MonthGraphComparison.average.dailyTotals(
                side, of: counted, countingFrom: firstDay, for: period, currencyCode: currencyCode
            )
        }
        self.projection = MonthGraphProjection(
            side, of: recurring, in: span, selection: selection, today: today,
            todaysTotal: dailyTotals.last?.total ?? Money(cents: 0, currencyCode: currencyCode)
        )
        self.currencyCode = currencyCode
        self.side = side
        self.period = period
        self.span = span
        self.lineName = period.title(today: today)
        self.dailyTotals = dailyTotals
    }

    /// The line: zero at the start of the first day, then the running total at the end of each day it reaches.
    var line: [Point] { points(dailyTotals) }

    /// The gray line: the comparison from zero at the start of the first day to the end of the period's last day, or
    /// `nil` when no period counts toward it.
    var comparisonLine: [Point]? { dailyComparisons.map { points($0) } }

    /// The dotted line: from today's point, today's total plus what the Recurring transactions have due through the end
    /// of each day to the period's last; or `nil` in an earlier period, or when nothing is due for the tab.
    var scheduledLine: [Point]? {
        projection?.dailyTotals.map { Point(position: position(of: $0.day), total: $0.total) }
    }

    /// Expected by the period's end: where the dotted line ends, or `nil` without one.
    var expectedByPeriodEnd: Money? { projection?.dailyTotals.last?.total }

    /// The period's total so far, the tab's headline: where the line ends.
    var headline: Money { dailyTotals.last?.total ?? Money(cents: 0, currencyCode: currencyCode) }

    /// The day the marker and popup are on until the user picks another: the last day the line reaches, which in the
    /// current period is today.
    var defaultSelection: CalendarDay { dailyTotals.last?.day ?? span.first }

    /// What the "vs last year" switch reads: "vs last week" on a week, "vs last year" otherwise.
    var earlierSwitchName: LocalizedStringResource {
        span.length == .week ? Strings.Home.vsLastWeek : Strings.Home.vsLastYear
    }

    /// How the period's end is named in the legend and the popup: "month end", "week end" and so on.
    var endName: String {
        switch span.length {
        case .week: String(localized: Strings.Home.weekEnd)
        case .month: String(localized: Strings.Home.monthEnd)
        case .quarter: String(localized: Strings.Home.quarterEnd)
        case .year: String(localized: Strings.Home.yearEnd)
        }
    }

    /// The most Occurrences the popup lists on any one day of the period, which the chart keeps room above its plot for.
    var mostScheduledOnADay: Int { projection?.mostOnADay ?? 0 }

    /// Where the end of `day` sits across the period, as the line's points do.
    func position(of day: CalendarDay) -> Double {
        Double(span.number(of: day)) / Double(span.dayCount)
    }

    /// The day of the period whose end sits nearest `position`, where the marker snaps to as the user drags across the
    /// chart: a day the line doesn't reach yet too, and the first or last day past either edge.
    func day(nearest position: Double) -> CalendarDay {
        let number = min(max(1, (position * Double(span.dayCount)).rounded()), Double(span.dayCount))
        return span.day(Int(number))
    }

    /// What the popup says about `day`.
    func popup(on day: CalendarDay) -> Popup {
        let total = dailyTotals.total(on: day)
        let comparison = dailyComparisons?.total(on: day)
        let difference = total.flatMap { total in
            comparison.flatMap { comparison -> Difference? in
                let cents = total.cents - comparison.cents
                return side.verdict(differenceCents: Double(cents)).map {
                    Difference(amount: Money(cents: cents, currencyCode: currencyCode), verdict: $0)
                }
            }
        }
        return Popup(
            day: day,
            total: total,
            comparison: comparison,
            difference: difference,
            scheduled: projection?.occurrences(on: day) ?? [],
            expected: projection?.expectedTotal(through: day)
        )
    }

    /// Zero at the start of the first day, then each of `daily`'s totals at the end of its day.
    private func points(_ daily: [DailyTotal]) -> [Point] {
        [Point(position: 0, total: Money(cents: 0, currencyCode: currencyCode))]
            + daily.map { Point(position: position(of: $0.day), total: $0.total) }
    }
}

/// A Month graph tab's running total through the end of a day.
struct DailyTotal {
    let day: CalendarDay
    let total: Money
}

extension Array where Element == DailyTotal {
    /// The running total through the end of `day`, or `nil` for a day these don't reach.
    func total(on day: CalendarDay) -> Money? {
        first { $0.day == day }?.total
    }
}

extension Sequence where Element == CountedAmount {
    /// The earliest day anything counts on the Month graph, on either tab, or `nil` when nothing does: the day of the
    /// first transaction that counts, which the strip and the Average count periods from.
    var firstDay: CalendarDay? {
        map(\.day).min()
    }

    /// The running total of what counts toward `side` in `span`, through the end of each of its days up to `lastDay`, the
    /// first day first, in `currencyCode`.
    func dailyTotals(
        _ side: SpentOrIncome, in span: GraphSpan, through lastDay: CalendarDay, currencyCode: String
    ) -> [DailyTotal] {
        var centsByDay: [CalendarDay: Int] = [:]
        for counted in self where counted.side == side && span.contains(counted.day) {
            centsByDay[counted.day, default: 0] += counted.amount.cents
        }
        var running = 0
        var dailyTotals: [DailyTotal] = []
        for number in 1...span.dayCount {
            let day = span.day(number)
            guard day <= lastDay else { break }
            running += centsByDay[day, default: 0]
            dailyTotals.append(DailyTotal(day: day, total: Money(cents: running, currencyCode: currencyCode)))
        }
        return dailyTotals
    }
}
