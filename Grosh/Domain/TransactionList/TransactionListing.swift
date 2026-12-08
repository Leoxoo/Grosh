import SwiftData

/// What a transaction list shows for a wallet selection and a ``TransactionFilter``: the transactions it lists, which
/// amount every row, day and category shows and the total over them adds up (``ListedAmount``), and whether the rows
/// come from more than one wallet. The Transactions tab's list, its search and Search all list through it, so the
/// rows, the day totals and the total of what matches always count the same way.
struct TransactionListing {
    /// The wallet or Total the list shows: the wallet filter's wallet when one is set, otherwise the one selected.
    let selection: WalletSelection
    /// The ledger entries of `selection`'s transactions over all time, before the period and the other filters narrow
    /// them: what the period strip reaches back through and the Opening and Ending balances add up. Search, which has
    /// neither, has none.
    let selected: [LedgerEntry]
    /// What the list shows, in no particular order.
    let transactions: [Transaction]
    /// While searching, the few listed transactions that answer the search best, best first, shown above the rest: only
    /// when a typo, a short name or a related word found some of them, since otherwise every one holds what was typed
    /// and the list by day already shows them all, and only when they are not the first ones by day anyway.
    let topMatches: [Transaction]
    /// While searching, how many more transactions a typo, a short name or a related word found beyond those holding
    /// what was typed: the ones Show non-exact matches lists too. 0 when none holds what was typed, since the
    /// non-exact matches are then all the list has and show anyway.
    let nonExactMatches: Int
    /// What each row, day and category shows and the total adds up: what the Card was charged with a Card filter on,
    /// so the total is the Card's to check against the bank's app; in the Total's period, where the money paid back
    /// into other wallets is left out, each Expense's net less it (ADR-0010); otherwise each one's net.
    let listed: ListedAmount
    /// Whether the rows come from more than one wallet, so each shows its wallet's icon: in the Total, or while
    /// searching, which looks across every wallet, unless the wallet filter keeps them to one.
    let mixesWallets: Bool

    /// What the listed transactions come to, as ``listed``: the total a searched or filtered list shows.
    var total: Money { transactions.total(listed) }

    /// The Transactions tab's list of `selection` on `days`, the period shown, from `all` (every transaction outside
    /// Recently Deleted) and `ledger`, their ledger entries. Searching looks across all time and every wallet,
    /// archived ones included, and finds the money paid back into other wallets too; otherwise the list holds the
    /// matching ones among the selection's transactions in the period, the Total leaving out those paybacks, as each
    /// Expense shows them in its net (ADR-0010).
    init(
        _ all: [Transaction], ledger: [LedgerEntry], showing selection: WalletSelection, on days: DayRange,
        filter: TransactionFilter, found: [SearchHit]? = nil, showsNonExact: Bool = true
    ) {
        let shown = filter.selection(replacing: selection)
        let selected = filter.transactions(in: selection, from: ledger)
        if filter.isSearching {
            self.init(
                searching: all, filter: filter, selection: shown, selected: selected, found: found,
                showsNonExact: showsNonExact
            )
            return
        }
        let inDays = selected.filter { days.contains(CalendarDay(rawValue: $0.dayRaw)) }.map(\.transaction)
        let hidesPaybacks = shown == .total
        self.init(
            selection: shown, selected: selected,
            transactions: (hidesPaybacks ? inDays.filter { !$0.isHiddenInTotal } : inDays).matching(filter),
            topMatches: [], listed: Self.listed(filter, hidesPaybacks: hidesPaybacks), mixesWallets: shown == .total
        )
    }

    /// Search's list from `all`, every transaction outside Recently Deleted: all time and every wallet, archived
    /// ones included, narrowed by the search text and the filters. It lists nothing until one of them is on.
    /// `found` is what searching every transaction found for the search text, worked out away from the screen
    /// (``TransactionSearch``); without it, the search runs here. Without `showsNonExact`, the non-exact matches are
    /// listed only when nothing holds what was typed.
    static func search(
        _ all: [Transaction], filter: TransactionFilter, found: [SearchHit]? = nil, showsNonExact: Bool = true
    ) -> TransactionListing {
        TransactionListing(
            searching: filter.isOn ? all : [], filter: filter, selection: filter.selection(replacing: .total),
            selected: [], found: found, showsNonExact: showsNonExact
        )
    }

    /// A picker's list: the `candidates` that pass `filter`, still in list order. Like Search, it looks across the
    /// candidates' wallets, so the rows show their wallet's icon unless the candidates all come from one wallet or the
    /// wallet filter keeps them to one.
    static func picking(_ candidates: PickerCandidates, filter: TransactionFilter) -> TransactionListing {
        TransactionListing(
            selection: filter.selection(replacing: .total), selected: [],
            transactions: candidates.transactions.matching(filter), topMatches: [],
            listed: listed(filter, hidesPaybacks: false), mixesWallets: candidates.spanWallets && filter.wallet == nil
        )
    }

    private init(
        searching all: [Transaction], filter: TransactionFilter, selection: WalletSelection, selected: [LedgerEntry],
        found: [SearchHit]?, showsNonExact: Bool
    ) {
        var transactions: [Transaction] = []
        var topMatches: [Transaction] = []
        var nonExactMatches = 0
        if !all.isEmpty {
            if filter.isSearching {
                let hits = found ?? Signpost.interval("Search") {
                    SearchIndex(SearchDocument.of(all)).hits(for: filter.searchText, related: EnglishRelatedWords.shared)
                }
                let matching = all.matching(filter, among: hits)
                let exactIDs = Set(hits.lazy.filter { $0.match == .exact }.map(\.id))
                let exact = matching.filter { exactIDs.contains($0.persistentModelID) }
                nonExactMatches = exact.isEmpty ? 0 : matching.count - exact.count
                if showsNonExact || exact.isEmpty {
                    transactions = matching
                    topMatches = Self.topMatches(of: hits, among: transactions)
                } else {
                    transactions = exact
                }
            } else {
                transactions = all.matching(filter)
            }
        }
        self.init(
            selection: selection, selected: selected, transactions: transactions, topMatches: topMatches,
            nonExactMatches: nonExactMatches, listed: Self.listed(filter, hidesPaybacks: false),
            mixesWallets: filter.wallet == nil
        )
    }

    /// The best of `hits` among the `listed`, best first, when a looser find than the text as typed is among them and
    /// they are not simply the first of the list.
    private static func topMatches(of hits: [SearchHit], among listed: [Transaction]) -> [Transaction] {
        guard hits.contains(where: { $0.match != .exact }) else { return [] }
        let byID = Dictionary(listed.map { ($0.persistentModelID, $0) }, uniquingKeysWith: { first, _ in first })
        let best = Array(hits.lazy.compactMap { byID[$0.id] }.prefix(5))
        return best.elementsEqual(listed.prefix(best.count), by: ===) ? [] : best
    }

    private init(
        selection: WalletSelection, selected: [LedgerEntry], transactions: [Transaction], topMatches: [Transaction],
        nonExactMatches: Int = 0, listed: ListedAmount, mixesWallets: Bool
    ) {
        self.selection = selection
        self.selected = selected
        self.transactions = transactions
        self.topMatches = topMatches
        self.nonExactMatches = nonExactMatches
        self.listed = listed
        self.mixesWallets = mixesWallets
    }

    private static func listed(_ filter: TransactionFilter, hidesPaybacks: Bool) -> ListedAmount {
        if filter.card != nil { .charged } else if hidesPaybacks { .netInTotal } else { .net }
    }
}
