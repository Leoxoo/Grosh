import SwiftData
import SwiftUI

/// Search across all time and every wallet, archived ones included: note text, category name or amount, narrowed
/// by the filters. Each result opens its detail. Use inside a `NavigationStack`.
struct TransactionSearchView: View {
    @NotDeletedTransactions private var transactions: [Transaction]
    @Environment(\.modelContext) private var context
    @State private var filter = TransactionFilter()
    @State private var isSearchPresented = true
    @State private var showsNonExact = true

    var body: some View {
        let search = TransactionSearch.of(context)
        let listing = TransactionListing.search(
            transactions, filter: filter, found: filter.isSearching ? search.hits(for: filter.searchText) ?? [] : nil,
            showsNonExact: showsNonExact
        )
        let results = listing.transactions
        let isFinding = filter.isSearching && !search.hasFinished(filter.searchText)

        List {
            NonExactMatchesSection(listing: listing, showsNonExact: $showsNonExact)
            TransactionTopMatchesSection(transactions: listing.topMatches) { transaction in
                NavigationLink {
                    TransactionDetailView(transaction: transaction)
                } label: {
                    TransactionRow(
                        transaction: transaction, showsDay: true, showsWalletIcon: listing.mixesWallets,
                        listed: listing.listed
                    )
                }
            }
            TransactionDaySections(transactions: results, listed: listing.listed) { transaction in
                NavigationLink {
                    TransactionDetailView(transaction: transaction)
                } label: {
                    TransactionRow(transaction: transaction, showsWalletIcon: listing.mixesWallets, listed: listing.listed)
                }
            }
        }
        .roundedSectionsListStyle()
        // A bar rather than an inset, so the results scrolling under it fade as they do under the system bar.
        .safeAreaBar(edge: .top, spacing: 0) {
            if !results.isEmpty {
                FilterSummary(filter: $filter, listing: listing)
                    .padding(.vertical, 8)
            }
        }
        .overlay {
            if !filter.isOn {
                ContentUnavailableView(
                    Strings.Search.searchTransactions,
                    systemImage: "magnifyingglass",
                    description: Text(Strings.Search.searchDescription)
                )
            } else if results.isEmpty && !isFinding {
                NoMatchingTransactionsView(filter: filter)
            }
        }
        .onAppear { search.prepare() }
        .searchable(
            text: search.searching($filter.searchText), isPresented: $isSearchPresented,
            prompt: Strings.Common.searchPrompt
        )
        .navigationTitle(Strings.Screens.search)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                TransactionFilterButton(filter: $filter)
            }
        }
    }
}

#Preview {
    NavigationStack {
        TransactionSearchView()
    }
    .modelContainer(try! StoreOpening.open(inMemory: true))
}
