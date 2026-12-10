import SwiftData
import Testing
@testable import Grosh

/// The month strip above Home's Spent and Income cards, and an earlier month picked in it: complete, compared with the
/// three complete months before it, and selected on its last day to start with.
@MainActor
@Suite(.namedInTheLog)
struct MonthGraphEarlierMonthTests {
    private let store: MonthGraphFixture
    private var context: ModelContext { store.context }
    private var today: CalendarDay { store.today }

    init() throws {
        store = try MonthGraphFixture()
    }

    private func month(_ year: Int, _ month: Int) -> CalendarMonth {
        CalendarMonth(year: year, month: month)
    }

    // MARK: The month strip

    @Test func withNoTransactionsTheStripHoldsOnlyThisMonth() throws {
        #expect(try store.strip() == [.month(month(2026, 10))])
    }

    /// The Starting balance, the excluded transaction and the one in Recently Deleted count on neither card, so the
    /// strip starts in August; the transaction dated next month doesn't take it past this month, and it never holds
    /// Future.
    @Test func theStripRunsFromTheMonthOfTheFirstTransactionThatCountsThroughThisMonth() throws {
        try Wallet.create(name: "Cash", startingBalance: Money(cents: 300_00), on: day(2026, 5, 1), in: context)
        let deleted = try store.record(-15_00, "Café", on: day(2026, 6, 4))
        try [deleted].delete(.onlySelected)
        let excluded = try store.record(-40_00, "Café", on: day(2026, 7, 3))
        excluded.isExcludedFromReport = true
        try store.record(1_500_00, "Salary", .income, on: day(2026, 8, 20))
        try store.record(-25_00, "Café", on: day(2026, 9, 5))
        try store.record(-100_00, "Rentals", on: day(2026, 11, 3))

        let strip = try store.strip()

        #expect(strip == [.month(month(2026, 8)), .month(month(2026, 9)), .month(month(2026, 10))])
        #expect(strip.map { $0.title(today: today) } == ["08/2026", "Last month", "This month"])
    }

    /// August's Expense, paid back in full, counts nothing, so the strip starts in September, the first month anything
    /// counts, rather than holding this month alone.
    @Test func anExpensePaidBackInFullDoesntStartTheStrip() throws {
        let dinner = try store.record(-60_00, "Restaurants", on: day(2026, 8, 3))
        try Reimbursement.add(ReimbursementDraft(amount: Money(cents: 60_00), day: day(2026, 8, 5)), to: dinner, in: context)
        try store.record(-25_00, "Café", on: day(2026, 9, 5))

        #expect(try store.strip() == [.month(month(2026, 9)), .month(month(2026, 10))])
    }

    /// August's Expense is paid back in full into Cash, another wallet of the Total: in the Total it counts nothing, and
    /// nor does the payback, so the strip starts in September.
    @Test func anExpensePaidBackInFullIntoAnotherWalletDoesntStartTheStrip() throws {
        let cash = context.addWallet("Cash")
        let dinner = try store.record(-60_00, "Restaurants", on: day(2026, 8, 3))
        try context.payBack(60_00, on: day(2026, 8, 5), to: dinner, into: cash)
        try store.record(-25_00, "Café", on: day(2026, 9, 5))

        #expect(try store.strip() == [.month(month(2026, 9)), .month(month(2026, 10))])
    }

    /// The earliest transaction is a payback into Cash, which the Total leaves out since its Expense counts it; the
    /// Expense, which still counts what wasn't paid back, starts the strip in August.
    @Test func aPaybackTheTotalLeavesOutDoesntHideTheMonthsAfterIt() throws {
        let cash = context.addWallet("Cash")
        let dinner = try store.record(-60_00, "Restaurants", on: day(2026, 8, 10))
        try context.payBack(20_00, on: day(2026, 7, 28), to: dinner, into: cash)

        #expect(try store.strip() == [.month(month(2026, 8)), .month(month(2026, 9)), .month(month(2026, 10))])
    }

    /// The earliest transaction is a payback into Cash of an Expense from a wallet the Total leaves out, archived or
    /// kept out of it: the Total counts the payback, so it starts the strip in July. The store reads the Expense's
    /// wallet for this, which iOS 26.4's can do only one `?.` at a time.
    @Test(arguments: [true, false])
    func aPaybackOfAnExpenseFromAWalletLeftOutOfTheTotalStartsTheStrip(archived: Bool) throws {
        let cash = context.addWallet("Cash")
        let leftOut = context.addWallet("Brokerage", includeInTotal: archived)
        let dinner = try store.record(-60_00, "Restaurants", on: day(2026, 8, 10), in: leftOut)
        try context.payBack(20_00, on: day(2026, 7, 28), to: dinner, into: cash)
        leftOut.isArchived = archived

        #expect(try store.strip() == [7, 8, 9, 10].map { .month(month(2026, $0)) })
    }

    /// The Total is labelled in dollars, Checking's currency, so the older euro wallet's transactions count on neither
    /// card: the strip starts in September, with Checking's first, as the Report's does. There are more of them than the
    /// earliest transactions Home reads, so they would hide September's if the store read them too.
    @Test func theStripStartsWithTheFirstTransactionInTheTotalsCurrency() throws {
        let euros = try Wallet.create(
            name: "Euros", startingBalance: Money(cents: 300_00, currencyCode: "EUR"), on: day(2026, 1, 1), in: context
        )
        for number in 1...MonthGraphHistory.earliestCandidateCount + 2 {
            try store.record(-5_00, "Café", on: day(2026, 1, number), in: euros)
        }
        try store.record(-25_00, "Café", on: day(2026, 9, 5))

        let strip = try store.strip()

        #expect(strip == [.month(month(2026, 9)), .month(month(2026, 10))])
        #expect(try strip == store.history().strip(.month, today: today))
    }

    /// July's only transaction that counts is deleted, so the strip drops July: a card left on July shows this month,
    /// and one on September stays there.
    @Test func aMonthTheStripNoLongerOffersGivesWayToThisMonth() throws {
        let coffee = try store.record(-15_00, "Café", on: day(2026, 7, 4))
        try store.record(-25_00, "Café", on: day(2026, 9, 5))
        var july = Period.month(month(2026, 7))
        var september = Period.month(month(2026, 9))

        try [coffee].delete(.onlySelected)
        let strip = try store.strip()
        july.showCurrentPeriod(.month(month(2026, 10)), unlessOfferedBy: strip)
        september.showCurrentPeriod(.month(month(2026, 10)), unlessOfferedBy: strip)

        #expect(july == .month(month(2026, 10)))
        #expect(september == .month(month(2026, 9)))
    }

    // MARK: An earlier month

    /// March would be a fourth month before July, and August, September and October come after it: only April, May and
    /// June make July's Average. July's line runs to the end of its last day.
    @Test func anEarlierMonthShowsItsFullTotalBesideTheAverageOfTheThreeCompleteMonthsBeforeIt() throws {
        try store.record(-900_00, "Rentals", on: day(2026, 3, 2))
        try store.record(-30_00, "Café", on: day(2026, 4, 2))
        try store.record(-60_00, "Café", on: day(2026, 5, 2))
        try store.record(-90_00, "Café", on: day(2026, 6, 2))
        try store.record(-10_00, "Café", on: day(2026, 7, 1))
        try store.record(-20_00, "Café", on: day(2026, 7, 31))
        try store.record(-500_00, "Rentals", on: day(2026, 8, 2))
        try store.record(-700_00, "Rentals", on: day(2026, 9, 2))
        try store.record(-1_000_00, "Rentals", on: day(2026, 10, 2))

        let july = try store.graph(.spent, in: month(2026, 7))

        #expect(july.headline == Money(cents: 30_00))
        #expect(july.line.count == 32)
        #expect(july.line.last?.position == 1)
        #expect(july.popup(on: day(2026, 7, 30)).total == Money(cents: 10_00))
        #expect(july.popup(on: day(2026, 7, 31)).total == Money(cents: 30_00))
        #expect(july.comparisonLine?.last?.position == 1)
        #expect(july.comparisonLine?.last?.total == Money(cents: 60_00))
    }

    /// June, July and August average $60; September's own $40 is its total.
    @Test func anEarlierMonthStartsOnItsLastDaySoItsFinalTotalAndAverageShow() throws {
        try store.record(-30_00, "Café", on: day(2026, 6, 10))
        try store.record(-60_00, "Café", on: day(2026, 7, 10))
        try store.record(-90_00, "Café", on: day(2026, 8, 10))
        try store.record(-40_00, "Café", on: day(2026, 9, 15))

        let september = try store.graph(.spent, in: month(2026, 9))
        let popup = september.popup(on: september.defaultSelection)

        #expect(september.defaultSelection == day(2026, 9, 30))
        #expect(popup.total == Money(cents: 40_00))
        #expect(popup.comparison == Money(cents: 60_00))
    }

    // MARK: The legend

    @Test func theLegendNamesTheLineAsTheStripNamesTheMonth() throws {
        #expect(try store.graph(.spent, in: month(2026, 10)).lineName == "This month")
        #expect(try store.graph(.income, in: month(2026, 9)).lineName == "Last month")
        #expect(try store.graph(.spent, in: month(2026, 7)).lineName == "07/2026")
    }
}
