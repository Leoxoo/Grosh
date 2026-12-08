import SwiftData
import SwiftUI

/// Home's Month graph: one card under a "Reports" header with See reports, the month strip along its top, then a Spent
/// tab and an Income tab. The tab shown draws the running total of the month the strip picks beside the Average of the months before it, or the
/// same month last year while the "vs last year" switch, which both tabs share, is on. A month the strip no longer
/// offers, once the only transaction that counted in it is gone, gives way to this month. Its amounts show even while
/// the Total is hidden, and are in the Total's currency (``WalletSelection/currencyCode(among:)``), as the Report's
/// are. It reads only what the month picked needs from the store (``MonthGraphHistory``). Use inside a `List`.
struct HomeMonthGraph: View {
    let today: CalendarDay
    /// The month the card shows, picked in the strip. Home holds it, since the Report opens on it.
    @Binding var period: Period
    /// Whether the Report is open, which "See reports" turns on. Home presents the Report, outside this list row.
    @Binding var isShowingReport: Bool
    /// The Total's currency (``WalletSelection/currencyCode(among:)``), from the wallets Home already reads for the Total.
    let currencyCode: String

    @State private var side = SpentOrIncome.spent
    @AppStorage(AppSettings.comparesWithLastYear) private var comparesWithLastYear

    var body: some View {
        OtherIncomeReader { otherIncome in
            HomeMonthGraphContent(
                today: today, period: $period, isShowingReport: $isShowingReport,
                currencyCode: currencyCode, otherIncome: otherIncome,
                side: $side, comparesWithLastYear: $comparesWithLastYear
            )
        }
    }
}

/// The strip and the card of ``HomeMonthGraph``, counting in `currencyCode`, the Total's, from its first counted day
/// in that currency.
private struct HomeMonthGraphContent: View {
    let today: CalendarDay
    @Binding var period: Period
    @Binding var isShowingReport: Bool
    let currencyCode: String
    /// What an Expense paid back beyond its amount counts its extra under.
    let otherIncome: Category
    @Binding var side: SpentOrIncome
    @Binding var comparesWithLastYear: Bool

    @Query private var earliest: [Transaction]
    @Query(MonthGraphHistory.forgiven) private var forgiven: [Transaction]

    init(
        today: CalendarDay, period: Binding<Period>, isShowingReport: Binding<Bool>, currencyCode: String,
        otherIncome: Category, side: Binding<SpentOrIncome>, comparesWithLastYear: Binding<Bool>
    ) {
        self.today = today
        _period = period
        _isShowingReport = isShowingReport
        self.currencyCode = currencyCode
        self.otherIncome = otherIncome
        _side = side
        _comparesWithLastYear = comparesWithLastYear
        _earliest = Query(MonthGraphHistory.earliestCounted(currencyCode: currencyCode))
    }

    var body: some View {
        let firstDay = MonthGraphHistory.firstDay(
            earliest: earliest, forgiven: forgiven, currencyCode: currencyCode, otherIncome: otherIncome
        )
        let months = TimeRange.month.pastPeriods(from: firstDay, today: today)
        // One card: the months on top, then the line the list draws between rows, then Spent and Income and the graph.
        Section {
            PeriodStrip(periods: months, selection: $period, current: currentPeriod, today: today)
                // Edge to edge across the card's top; the strip pads its own tabs.
                .padding(.vertical, 6)
                .listRowInsets(EdgeInsets())
                .onChange(of: months) { _, months in
                    period.showCurrentPeriod(currentPeriod, unlessOfferedBy: months)
                }
            HomeMonthGraphCard(
                month: month, firstDay: firstDay, forgiven: forgiven, today: today, currencyCode: currencyCode,
                otherIncome: otherIncome, side: $side, comparesWithLastYear: $comparesWithLastYear
            )
        } header: {
            LinkedSectionHeader(Strings.Home.reports) {
                Button(Strings.Home.seeReports) { isShowingReport = true }
            }
        }
    }

    /// The Current period: this month.
    private var currentPeriod: Period {
        TimeRange.month.period(containing: today)
    }

    /// The month of the period picked in the strip, which offers only months.
    private var month: CalendarMonth {
        guard case .month(let month) = period else { return CalendarMonth(today) }
        return month
    }
}

/// The card of the month picked in Home's strip, made from the transactions of the months its graphs sum, read from the
/// store for that month alone.
private struct HomeMonthGraphCard: View {
    let month: CalendarMonth
    /// The first day anything counts on the Month graph, or `nil` when nothing does.
    let firstDay: CalendarDay?
    /// Every forgiven Loan and Debt, which count on the day they were forgiven, whatever month that is.
    let forgiven: [Transaction]
    let today: CalendarDay
    let currencyCode: String
    let otherIncome: Category
    @Binding var side: SpentOrIncome
    @Binding var comparesWithLastYear: Bool

    @Query private var transactions: [Transaction]
    @Query private var recurringTransactions: [RecurringTransaction]
    /// A save can change a varying Bill's estimate, so the schedules' starting amounts are read anew after each one,
    /// once for both tabs, rather than on every draw.
    @StoreSaves private var saves
    @State private var schedules = DrawingCache<AsSaved, RecurringSchedules>()

    init(
        month: CalendarMonth, firstDay: CalendarDay?, forgiven: [Transaction], today: CalendarDay,
        currencyCode: String, otherIncome: Category, side: Binding<SpentOrIncome>, comparesWithLastYear: Binding<Bool>
    ) {
        self.month = month
        self.firstDay = firstDay
        self.forgiven = forgiven
        self.today = today
        self.currencyCode = currencyCode
        self.otherIncome = otherIncome
        _side = side
        _comparesWithLastYear = comparesWithLastYear
        _transactions = Query(MonthGraphHistory.transactions(for: month))
    }

    var body: some View {
        // What counts, and what each schedule starts at, is worked out once for both tabs.
        let history = MonthGraphHistory.history(
            read: transactions, forgiven: forgiven, firstDay: firstDay, currencyCode: currencyCode,
            otherIncome: otherIncome
        )
        let recurring = schedules.value(for: AsSaved(recurringTransactions, saves: saves)) {
            RecurringSchedules(recurringTransactions)
        }
        MonthGraphCard(
            spent: graph(for: .spent, in: history, recurring: recurring),
            income: graph(for: .income, in: history, recurring: recurring),
            side: $side,
            comparesWithLastYear: $comparesWithLastYear
        )
    }

    /// The graph of `side`'s tab for the month, compared as the "vs last year" switch is set.
    private func graph(
        for side: SpentOrIncome, in history: CountedHistory, recurring: RecurringSchedules
    ) -> MonthGraph {
        history.graph(
            side, of: month, recurring: recurring, today: today,
            comparingWith: MonthGraphComparison(comparesWithLastYear: comparesWithLastYear)
        )
    }
}

/// The Month graph's card, the rows of a list section: a Spent tab and an Income tab, each naming its month's total so
/// far, then the chart of the tab shown and the legend under it with the "vs last year" switch, where it has one. It
/// draws the graphs as given, and keeps the day the user left the marker on, whichever tab is shown. Home shows it, and
/// so does Settings → Month graph's preview.
struct MonthGraphCard: View {
    let spent: MonthGraph
    let income: MonthGraph
    @Binding var side: SpentOrIncome
    /// Whether the "vs last year" switch, which both tabs share, is on, or `nil` for a card without the switch: Settings'
    /// preview.
    let comparesWithLastYear: Binding<Bool>?

    /// The day the user last moved the marker to, or `nil` until they move it.
    @State private var scrubbedDay: CalendarDay?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 0) {
                tab(spent)
                tab(income)
            }
            MonthGraphChart(graph: graph, selection: selection)
                // The chart swaps tabs at once while the tab's bar animates: morphing Spent's line into Income's, each on
                // its own scale, logged "Invalid frame dimension (negative or non-finite)" on every switch.
                .transaction { $0.animation = nil }
            MonthGraphLegend(graph: graph, comparesWithLastYear: comparesWithLastYear)
                // Clear of the day numbers under the chart.
                .padding(.top, 8)
        }
        .padding(.vertical, 4)
        // A day of another month isn't on this month's chart.
        .onChange(of: graph.span) { scrubbedDay = nil }
    }

    private var graph: MonthGraph {
        side == .spent ? spent : income
    }

    /// The day the marker and popup are on: where the user left the marker, or the graph's default until they move it.
    private var selection: Binding<CalendarDay> {
        Binding(get: { scrubbedDay ?? graph.defaultSelection }, set: { scrubbedDay = $0 })
    }

    /// The tab of `tabGraph`: its name and the month's total so far in its color, over a bar that takes that color
    /// while the tab is shown.
    private func tab(_ tabGraph: MonthGraph) -> some View {
        let isShown = tabGraph.side == side
        return Button {
            withAnimation { side = tabGraph.side }
        } label: {
            VStack(spacing: 2) {
                Text(tabGraph.side.title)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                Text(tabGraph.headline.formatted())
                    .font(.title3.bold())
                    .monospacedDigit()
                    .foregroundStyle(tabGraph.side.color)
                    .contentTransition(.numericText())
                    .lineLimit(1)
                    .minimumScaleFactor(0.5)
                    // Keeps Spent's and Income's totals apart when they shrink to fit.
                    .padding(.horizontal, 4)
                Capsule()
                    .fill(isShown ? tabGraph.side.color : Color.secondary.opacity(0.3))
                    .frame(height: 3)
                    .padding(.top, 8)
            }
            .frame(maxWidth: .infinity)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isShown ? .isSelected : [])
    }
}

extension SpentOrIncome {
    /// The tab's name on Home.
    var title: String {
        switch self {
        case .spent: String(localized: Strings.Common.spent)
        case .income: String(localized: Strings.Common.income)
        }
    }
}

#Preview {
    HomeMonthGraphPreview()
        .modelContainer(try! StoreOpening.open(inMemory: true))
}

/// Home's Month graph on the month of the day the preview shows.
private struct HomeMonthGraphPreview: View {
    @Environment(\.today) private var today
    @Query(Wallet.unarchived) private var wallets: [Wallet]

    var body: some View {
        List {
            HomeMonthGraph(
                today: today, period: .constant(.month(CalendarMonth(today))), isShowingReport: .constant(false),
                currencyCode: WalletSelection.total.currencyCode(among: wallets)
            )
        }
    }
}
