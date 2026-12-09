import SwiftData
import SwiftUI

/// The Transactions tab's list. Its header holds the wallet selector and its balance, the period strip, and either the
/// period's Opening and Ending balances or, while a search or filter is on, the count and total of what matches. The
/// list then holds the transactions by day, newest first, or by category. Future also lists the Scheduled rows of
/// Recurring transactions still to come, by day. The "…" menu picks the time range and the grouping, and selects
/// transactions to delete. The Search button opens a field that narrows what is listed, and so do the filters: grouped,
/// selected and summed are the matching transactions only.
struct TransactionListView: View {
    /// The transaction whose detail is showing.
    @Binding var selectedTransaction: Transaction?

    @Environment(\.today) private var today

    var body: some View {
        TransactionListContent(
            selectedTransaction: $selectedTransaction, startingPeriod: .month(CalendarMonth(today))
        )
    }
}

/// The list behind ``TransactionListView``, holding the period it shows from the moment the tab opens.
private struct TransactionListContent: View {
    @Binding var selectedTransaction: Transaction?

    @NotDeletedTransactions private var transactions: [Transaction]
    @Environment(\.modelContext) private var context
    /// The Wallet selector's balances, from the saved month totals.
    @SavedWalletBalances private var balances
    @Query private var recurringTransactions: [RecurringTransaction]
    /// A save can change a varying Bill's estimate, so Future's Scheduled rows read the schedules' starting amounts
    /// anew after each one, rather than on every draw.
    @StoreSaves private var saves
    @State private var schedules = DrawingCache<AsSaved, RecurringSchedules>()
    @Environment(\.today) private var today
    @State private var walletSelection = WalletSelection.total
    /// How long each period in the strip is, chosen in the "…" menu.
    @State private var timeRange = TimeRange.month
    @State private var period: Period
    /// Whether the period's transactions are grouped by day or by category, chosen in the "…" menu.
    @State private var grouping = TransactionGrouping.day
    /// Search text and filters. Searching looks across all time and every wallet; filters narrow the period.
    @State private var filter = TransactionFilter()
    /// Whether the search field is open, which the toolbar's Search button turns on.
    @State private var isSearchPresented = false
    @State private var showsNonExact = true
    /// How far the list has scrolled from its top, which the title fades with and the header rises with.
    /// Rises far enough that the Total reaches the middle of the bar's row, where the bar shows it in its place.
    @State private var scroll = TabRootScroll(rise: 63, shortensHeader: true)
    /// Whether the list is choosing transactions to delete, and the ones chosen so far.
    @State private var isSelecting = false
    @State private var chosen = Set<Transaction>()

    init(selectedTransaction: Binding<Transaction?>, startingPeriod: Period) {
        _selectedTransaction = selectedTransaction
        _period = State(initialValue: startingPeriod)
    }

    /// The periods the strip offers for `selected`, back to its first day with data.
    private func strip(for selected: [LedgerEntry]) -> [Period] {
        timeRange.periods(from: selected.firstDay, today: today)
    }

    /// The Current period: the period of the time range that holds today.
    private var currentPeriod: Period {
        timeRange.period(containing: today)
    }

    var body: some View {
        let search = TransactionSearch.of(context)
        let listing = TransactionListing(
            transactions, ledger: $transactions, showing: walletSelection, on: period.days(today: today), filter: filter,
            found: filter.isSearching ? search.hits(for: filter.searchText) ?? [] : nil, showsNonExact: showsNonExact
        )
        let shown = listing.transactions
        // While the first results of a search are on their way, its No Results stays hidden.
        let isFinding = filter.isSearching && !search.hasFinished(filter.searchText)
        let periods = strip(for: listing.selected)
        // Both places the Wallet selector shows, under the title and in the bar once the header has risen, show the
        // balances read here once.
        let walletSelector = WalletSelector(selection: $walletSelection, balances: balances, fillsWidth: false)
        // Future's Scheduled rows are listed by day, and only while nothing is searched, filtered or being selected.
        let scheduled: [ScheduledOccurrence] = period == .future && grouping == .day && !filter.isOn && !isSelecting
            ? schedules.value(for: AsSaved(recurringTransactions, saves: saves)) {
                RecurringSchedules(recurringTransactions)
            }
            .scheduledOccurrences(selection: walletSelection, today: today)
            : []
        let highlighted = isSelecting ? chosen : Set([selectedTransaction].compactMap { $0 })

        list {
            // First, so turned off with nothing holding what was typed, it stays above the empty list to turn back on.
            NonExactMatchesSection(listing: listing, showsNonExact: $showsNonExact)
            if shown.isEmpty && filter.isOn && !isFinding {
                Section {
                    NoMatchingTransactionsView(filter: filter)
                }
            } else if shown.isEmpty && scheduled.isEmpty && !filter.isOn {
                Section {
                    ContentUnavailableView(
                        Strings.Common.noTransactions,
                        systemImage: "tray",
                        description: Text(period == .future
                            ? Strings.Transactions.futureEmpty
                            : Strings.Common.nothingRecordedInPeriod)
                    )
                }
            }

            TransactionTopMatchesSection(transactions: listing.topMatches) { row($0, in: listing, showsDay: true) }
            switch grouping {
            case .day:
                TransactionDaySections(
                    transactions: shown, scheduled: scheduled, isSelected: { highlighted.contains($0) },
                    listed: listing.listed, showsWalletIcon: listing.mixesWallets
                ) { row($0, in: listing) }
            case .category:
                ForEach(TransactionCategoryGroup.groups(of: shown, listed: listing.listed)) { group in
                    Section {
                        GroupedForEach(group.transactions, isSelected: { highlighted.contains($0) }) {
                            row($0, in: listing, showsDay: true)
                        }
                    } header: {
                        TransactionCategoryHeader(group: group)
                    }
                }
            }
        }
        // The matches start at the top, and the period's list again once the search is cleared. Only the list starts
        // over: the header with the period strip, below, keeps its place.
        .id(filter.isSearching)
        .roundedSectionsListStyle()
        .tracksTabRootScroll(scroll)
        // A bar rather than an inset, so the content scrolling under it fades as it does under the system bar.
        .safeAreaBar(edge: .top, spacing: 0) {
            VStack(spacing: 4) {
                VStack(spacing: 4) {
                    walletSelector
                        .linedUpWithTabRootTitle(scroll)
                        .hiddenOnceRisen(scroll)
                    PeriodStrip(periods: periods, selection: $period, current: currentPeriod, today: today)
                }
                .hiddenWhileSearching(filter)
                if filter.isOn {
                    FilterSummary(filter: $filter, listing: listing)
                } else {
                    PeriodSummaryView(
                        summary: PeriodSummary(of: listing.selected, in: period, today: today), period: period
                    )
                }
            }
            .padding(.vertical, 8)
            .risingWithTabRootTitle(scroll)
        }
        // Each change typed is searched away from the screen, after a short pause while more is typed
        // (``TransactionSearch``).
        .searchBehindButton(
            text: search.searching($filter.searchText), isOpen: $isSearchPresented, prompt: Strings.Common.searchPrompt
        )
        .onChange(of: isSearchPresented) {
            if isSearchPresented { search.prepare() }
        }
        .onChange(of: filter.isSearching) {
            // The list starts over at its top (`.id` above), so the header goes back to its place too, and stays there
            // while searching: the search field has taken the title's place, and a header risen under it would hide
            // the results' summary.
            scroll.offset = 0
            scroll.rises = !filter.isSearching
        }
        .onChange(of: listing.selection) {
            // A wallet with a shorter history may not reach back to the period being shown.
            period.showCurrentPeriod(currentPeriod, unlessOfferedBy: periods)
        }
        .onChange(of: timeRange) {
            // Unlike a wallet change, a new time range always starts on the Current period, even from Future.
            period = currentPeriod
        }
        .transactionSelectionMode(
            isSelecting: $isSelecting, chosen: $chosen, title: String(localized: Strings.Common.transactions)
        )
        .tabRootTitle(Strings.Common.transactions, scroll: scroll, showsSmallTitle: isSelecting) {
            walletSelector
        }
        .toolbar {
            if !isSelecting {
                SearchButton(isOpen: $isSearchPresented)
                ToolbarItem(placement: .primaryAction) {
                    TransactionsMenu(
                        walletSelection: walletSelection, timeRange: $timeRange, grouping: $grouping,
                        startSelecting: startSelecting, filter: $filter
                    )
                }
                #if !os(iOS)
                // On iPhone and iPad, Filters is in the "…" menu: beside the tab's title the bar has room for two
                // buttons (ADR-0009).
                ToolbarItem(placement: .primaryAction) {
                    TransactionFilterButton(filter: $filter)
                }
                #endif
            }
        }
        .addTransactionButton()
    }

    /// The list, choosing several transactions while selecting and otherwise opening the one tapped.
    @ViewBuilder
    private func list(@ViewBuilder content: () -> some View) -> some View {
        if isSelecting {
            List(selection: $chosen, content: content)
                #if os(iOS)
                .environment(\.editMode, .constant(.active))
                #endif
        } else {
            List(selection: $selectedTransaction, content: content)
        }
    }

    @ViewBuilder
    private func row(_ transaction: Transaction, in listing: TransactionListing, showsDay: Bool = false) -> some View {
        let row = TransactionRow(
            transaction: transaction, showsDay: showsDay, showsWalletIcon: listing.mixesWallets, listed: listing.listed
        )
        if isSelecting {
            row.tag(transaction)
        } else {
            NavigationLink(value: transaction) { row }
        }
    }

    private func startSelecting() {
        selectedTransaction = nil
        chosen = []
        isSelecting = true
    }
}

/// A category's icon and name, and its total for the period in plain text.
private struct TransactionCategoryHeader: View {
    let group: TransactionCategoryGroup

    var body: some View {
        HStack(spacing: 8) {
            CategoryIcon(category: group.category, size: 20)
            Text(group.category?.name ?? String(localized: Strings.Common.uncategorized))
            Spacer()
            AmountText(amount: group.total, showsPlusSign: true, showsColor: false)
        }
        .textCase(nil)
    }
}
