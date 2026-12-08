import Foundation

/// The made-up month Settings → Month graph previews, so every switch on the page shows what it does whatever the user's
/// own month looks like: a Spent tab and an Income tab of `month`, seen on its 18th, compared with the Average of three
/// made-up months before it. Spent starts well over its Average and falls under it before the 18th, so its shading is
/// red, then green; Income starts over its Average and falls under it once the Average's Salary day passes, green, then
/// red. Payments are still scheduled on both tabs after the 18th, so each has a dotted line.
///
/// Nothing is read from or written to the store: its wallet, categories and Recurring transactions are never inserted.
struct MonthGraphSample {
    let spent: MonthGraph
    let income: MonthGraph

    /// The day of the month the sample is seen on, which every month has.
    static let todayNumber = 18

    /// The sample for `month`, every amount in `currencyCode`.
    init(month: CalendarMonth, currencyCode: String) {
        let wallet = Wallet(name: "")
        wallet.currencyCode = currencyCode
        let spending = Category(name: "", type: .expense, symbolName: "cart.fill", color: .orange)
        let earning = Category(name: "", type: .income, symbolName: "banknote.fill", color: .green)

        func amount(_ side: SpentOrIncome, _ cents: Int, on day: CalendarDay) -> CountedAmount {
            CountedAmount(
                side: side, day: day, amount: Money(cents: cents, currencyCode: currencyCode),
                category: side == .spent ? spending : earning
            )
        }

        var counted: [CountedAmount] = []
        // The three months the Average is taken over: $50 spent every day, and a $3,000 Salary on the 15th.
        let averaged = (1...MonthGraphComparison.averagePeriodCount).map { month.adding(months: -$0) }
        for earlier in averaged {
            for number in 1...earlier.dayCount {
                counted.append(amount(.spent, 50_00, on: earlier.firstDay.adding(days: number - 1)))
            }
            counted.append(amount(.income, 3_000_00, on: earlier.firstDay.adding(days: 14)))
        }
        // This month: $110 a day through the 5th, then $8 a day; $600 of other income on the 4th, and no Salary yet.
        for number in 1...Self.todayNumber {
            counted.append(amount(.spent, number <= 5 ? 110_00 : 8_00, on: month.firstDay.adding(days: number - 1)))
        }
        counted.append(amount(.income, 600_00, on: month.firstDay.adding(days: 3)))

        let recurring = RecurringSchedules([
            Self.monthly(String(localized: Strings.MonthGraphSettings.internet), 60_00, under: spending, on: 22, of: month, from: wallet),
            Self.monthly(String(localized: Strings.MonthGraphSettings.gym), 35_00, under: spending, on: 26, of: month, from: wallet),
            Self.monthly(String(localized: Strings.MonthGraphSettings.salary), 3_000_00, under: earning, on: 25, of: month, from: wallet),
        ])
        let today = month.firstDay.adding(days: Self.todayNumber - 1)
        let firstDay = averaged.last?.firstDay
        func graph(_ side: SpentOrIncome) -> MonthGraph {
            MonthGraph(
                side, of: counted, countingFrom: firstDay, recurring: recurring, in: .month(month), today: today,
                currencyCode: currencyCode
            )
        }
        spent = graph(.spent)
        income = graph(.income)
    }

    /// A Recurring transaction called `name` of `cents` under `category`, paid from `wallet` on day `dayNumber` of every
    /// month since the one before `month`.
    private static func monthly(
        _ name: String, _ cents: Int, under category: Category, on dayNumber: Int, of month: CalendarMonth,
        from wallet: Wallet
    ) -> RecurringTransaction {
        let recurring = RecurringTransaction()
        recurring.name = name
        recurring.amountCents = cents
        recurring.category = category
        recurring.wallet = wallet
        recurring.schedule = RepeatSchedule(
            start: month.adding(months: -1).firstDay.adding(days: dayNumber - 1),
            rule: RepeatRule(unit: .month, every: 1), end: .forever, monthlyDay: .sameDay
        )
        return recurring
    }
}
