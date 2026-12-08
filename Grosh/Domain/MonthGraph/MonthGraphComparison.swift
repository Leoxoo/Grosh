import Foundation

/// The gray line a Month graph tab compares its period with: the Average, or while the "vs last year" switch is on, Last
/// year, or Last week for a week. Either is the mean of the running totals of other periods, each laid out across the period shown so that
/// periods of different lengths line up.
///
/// The Average takes up to ``averagePeriodCount`` complete periods of the same length before the period shown. Periods count from the
/// period of the first transaction that counts on the Month graph, on either tab: a partial first period counts, a period
/// before it doesn't, and a counted period with nothing for the tab counts as zero. The period shown is never part of its
/// own Average.
///
/// Last year takes the same month, quarter or year a year before the one shown, and Last week the week before a week: an
/// earlier period with nothing for the tab is no comparison, and neither is one before the first transaction that counts.
enum MonthGraphComparison {
    case average
    case lastYear
    case lastWeek

    /// The comparison the "vs last year" switch picks: Last year while it is on, which a week shows as Last week
    /// (``MonthGraph``), otherwise the Average.
    init(comparesWithLastYear: Bool) {
        self = comparesWithLastYear ? .lastYear : .average
    }

    /// The most complete periods the Average is taken over: weeks, months, quarters or years, as the period shown is.
    static let averagePeriodCount = 3

    /// The months the comparisons of `month` read, oldest first: Last year's month, then the Average's months. Home
    /// reads the store for these and `month` alone (``MonthGraphHistory``).
    static func monthsRead(for month: CalendarMonth) -> [CalendarMonth] {
        let averaged = averagedPeriods(before: .month(month)).compactMap { period -> CalendarMonth? in
            guard case .month(let month) = period else { return nil }
            return month
        }
        return [lastYear(of: month)] + averaged.reversed()
    }

    /// The month Last year compares `month` with: the same month a year before.
    private static func lastYear(of month: CalendarMonth) -> CalendarMonth {
        month.adding(months: -12)
    }

    /// The ``averagePeriodCount`` periods of `period`'s length before it, the latest first, whether or not they count.
    /// They are laid out as `period` is, so they line up with it whatever the calendar's first weekday is.
    private static func averagedPeriods(before period: Period) -> [Period] {
        guard let timeRange = period.timeRange, let shownStart = GraphSpan(period)?.first else { return [] }
        var periods: [Period] = []
        var earlier = period
        for _ in 1...averagePeriodCount {
            guard let start = GraphSpan(earlier)?.first else { break }
            earlier = timeRange.period(containing: start.adding(days: -1), firstWeekday: shownStart.weekday)
            periods.append(earlier)
        }
        return periods
    }

    /// What the legend and the popup call the gray line.
    var name: String {
        switch self {
        case .average: String(localized: Strings.Home.average)
        case .lastYear: String(localized: Strings.Periods.lastYear)
        case .lastWeek: String(localized: Strings.Periods.lastWeek)
        }
    }

    /// What the "vs last year" switch shows the period as: Last week for a week, Last year for a month, quarter or year.
    static func earlier(of length: GraphSpan.Length) -> MonthGraphComparison {
        length == .week ? .lastWeek : .lastYear
    }

    /// The period Last year or Last week compares `period` with: the same month, quarter or year a year before, or the
    /// week before; `nil` for the Average, or for a period the comparison doesn't apply to.
    private func earlierPeriod(of period: Period) -> Period? {
        switch (self, period) {
        case (.lastYear, .month(let month)): .month(Self.lastYear(of: month))
        case (.lastYear, .quarter(let year, let quarter)): .quarter(year: year - 1, quarter: quarter)
        case (.lastYear, .year(let year)): .year(year - 1)
        case (.lastWeek, .week(let first)): .week(startingOn: first.adding(days: -7))
        default: nil
        }
    }

    /// The comparison of `side` through the end of each day of `period`, the first day first, from `counted`, which holds
    /// at least what counts in the periods it compares with; or `nil` when no period counts toward it. `firstDay` is the
    /// first day anything counts on the Month graph, on either tab, or `nil` when nothing does. In `currencyCode`.
    func dailyTotals(
        _ side: SpentOrIncome, of counted: [CountedAmount], countingFrom firstDay: CalendarDay?, for period: Period,
        currencyCode: String
    ) -> [DailyTotal]? {
        guard let span = GraphSpan(period) else { return nil }
        let spans = earlierSpans(side, of: counted, countingFrom: firstDay, for: period)
        guard !spans.isEmpty else { return nil }
        let spansCents = spans.map { earlier in
            counted.dailyTotals(side, in: earlier, through: earlier.last, currencyCode: currencyCode).map(\.total.cents)
        }
        let dayCount = span.dayCount
        return (1...dayCount).map { number in
            let sum = spansCents.reduce(0) { $0 + Self.stretchedCents($1, atEndOfDay: number, of: dayCount) }
            let cents = Int((Double(sum) / Double(spansCents.count * dayCount)).rounded())
            return DailyTotal(day: span.day(number), total: Money(cents: cents, currencyCode: currencyCode))
        }
    }

    /// The earlier periods whose mean the comparison of `side` is for `period`, from `counted`.
    private func earlierSpans(
        _ side: SpentOrIncome, of counted: [CountedAmount], countingFrom firstDay: CalendarDay?, for period: Period
    ) -> [GraphSpan] {
        switch self {
        case .average:
            guard let firstDay, let timeRange = period.timeRange, let shownStart = GraphSpan(period)?.first
            else { return [] }
            let firstCounted = timeRange.period(containing: firstDay, firstWeekday: shownStart.weekday)
            guard let firstCountedStart = GraphSpan(firstCounted)?.first else { return [] }
            // Each earlier period is before the last, so once one is before the first that counts, the rest are too.
            return Array(
                Self.averagedPeriods(before: period).compactMap { GraphSpan($0) }.prefix { $0.first >= firstCountedStart }
            )
        case .lastYear, .lastWeek:
            // The earlier period is there only when it holds something that counts.
            guard let earlier = earlierPeriod(of: period), let span = GraphSpan(earlier),
                  counted.contains(where: { $0.side == side && $0.day >= span.first && $0.day <= span.last })
            else { return [] }
            return [span]
        }
    }

    /// The total at the end of `day` of a `dayCount`-day period, read off another period's running totals in cents,
    /// `dailyCents`, from the end of its first day. That point falls `day × dailyCents.count / dayCount` of the other
    /// period's days in, on the straight line between the ends of the two days around it. It comes in `dayCount`ths of a
    /// cent, so it stays whole until the mean is taken.
    private static func stretchedCents(_ dailyCents: [Int], atEndOfDay day: Int, of dayCount: Int) -> Int {
        let reached = day * dailyCents.count
        let wholeDays = reached / dayCount
        let start = wholeDays == 0 ? 0 : dailyCents[wholeDays - 1]
        let remainder = reached % dayCount
        guard remainder > 0 else { return start * dayCount }
        return start * dayCount + (dailyCents[wholeDays] - start) * remainder
    }
}

extension MonthGraphComparison {
    /// The popup's row of its own for `difference`, the line less the gray line: how far over or under the gray line,
    /// by its name, "$107.59 over average", "$10.50 under last year", "$20.00 over last week"; without cents rounded to whole units.
    func differenceRow(_ difference: Money, showsCents: Bool, locale: Locale = .current) -> String {
        let amount = Money(cents: abs(difference.cents), currencyCode: difference.currencyCode)
            .formatted(showsCents: showsCents, locale: locale)
        let isOver = difference.cents > 0
        return switch self {
        case .average:
            String(localized: isOver ? Strings.Home.overAverage(amount) : Strings.Home.underAverage(amount))
        case .lastYear:
            String(localized: isOver ? Strings.Home.overLastYear(amount) : Strings.Home.underLastYear(amount))
        case .lastWeek:
            String(localized: isOver ? Strings.Home.overLastWeek(amount) : Strings.Home.underLastWeek(amount))
        }
    }
}
