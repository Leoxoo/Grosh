import SwiftData
import SwiftUI

/// Search across all time and every wallet, archived ones included: note, Event, category name or amount, narrowed
/// by the filters, which hold the wallet, Card and the people With. Home's and the Transactions tab's Search buttons
/// both open it. Each result opens its detail. Use inside a `NavigationStack`.
struct TransactionSearchView: View {
    @NotDeletedTransactions private var transactions: [Transaction]
    @Environment(\.modelContext) private var context
    @State private var filter = TransactionFilter()
    /// Whether the search field is up, with the keyboard: turned on once the screen is shown, since presenting it as
    /// the screen is pushed presents it from a screen not yet in place.
    @State private var isSearchPresented = false
    @State private var showsNonExact = true

    var body: some View {
        let search = TransactionSearch.of(context)
        let (found, isFinding, isAsking) = search.results(for: filter)
        let listing = TransactionListing.search(
            transactions, filter: filter, found: found, showsNonExact: showsNonExact
        )
        let results = listing.transactions

        List {
            NonExactMatchesSection(listing: listing, isAsking: isAsking, showsNonExact: $showsNonExact)
            TransactionDaySections(transactions: results, listed: listing.listed) { transaction in
                NavigationLink {
                    TransactionDetailView(transaction: transaction)
                } label: {
                    TransactionRow(
                        transaction: transaction, showsWalletIcon: listing.mixesWallets, listed: listing.listed,
                        foundIn: listing.foundIn[transaction.persistentModelID]
                    )
                }
            }
        }
        // What Apple Intelligence's words find comes in, rather than appearing.
        .animation(.default, value: search.answers)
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
        .onAppear {
            search.prepare()
            isSearchPresented = true
        }
        .searchable(
            text: search.searching($filter.searchText), isPresented: $isSearchPresented,
            prompt: Strings.Common.searchPrompt
        )
        // Back and Filters stay in the bar while typing, rather than the field taking the bar's place.
        .searchPresentationToolbarBehavior(.avoidHidingContent)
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
