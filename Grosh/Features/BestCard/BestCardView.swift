import SwiftData
import SwiftUI

/// The Best Card tab: the Reward categories the user chose, in their order, as tiles, each with its Go-to card or else
/// the unarchived Card that earns the most on it (``BestCardTileView``). Search finds any Reward category, shown or not,
/// by its name or by the name of one of the user's categories counting as it, from a Search button beside Customize, as
/// on Transactions, so the title stays in the bar (ADR-0009). Customize is a menu: Layout picks one, two or three
/// columns, Add Categories chooses which tiles show, and Reorder Categories orders the ones that do.
/// Location, beside Category at the top, is still to come.
struct BestCardView: View {
    private enum Showing: Hashable {
        case category, location
    }

    /// The sheet a Customize menu item opens.
    private enum Customizing: String, Identifiable {
        case add, reorder
        var id: Self { self }
    }

    @State private var showing = Showing.category
    @State private var query = ""
    @State private var isSearching = false
    @State private var customizing: Customizing?
    @AppStorage(AppSettings.bestCardLayout) private var storedLayout
    @AppStorage(AppSettings.bestCardColumns) private var columns
    @CurrentBestCard private var bestCard
    @Query private var categories: [Category]

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Picker(selection: $showing) {
                        Text(Strings.BestCard.category).tag(Showing.category)
                        Text(Strings.BestCard.location).tag(Showing.location)
                    } label: {
                        EmptyView()
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()

                    switch showing {
                    case .category: tiles
                    case .location: location
                    }
                }
                .padding(.horizontal)
                .padding(.bottom)
            }
            .navigationTitle(Strings.BestCard.title)
            .tabRootTitle(Strings.BestCard.title)
            .searchBehindButton(text: $query, isOpen: $isSearching, prompt: Strings.BestCard.searchPrompt)
            .toolbar {
                if showing == .category {
                    SearchButton(isOpen: $isSearching)
                    ToolbarItem(placement: .primaryAction) { customizeMenu }
                }
            }
            .sheet(item: $customizing) { sheet in
                switch sheet {
                case .add:
                    BestCardAddCategoriesSheet(stored: $storedLayout, listed: $bestCard, categoryNames: categoryNames)
                case .reorder:
                    BestCardReorderSheet(stored: $storedLayout, listed: $bestCard)
                }
            }
            .navigationDestination(for: RewardCategory.self) { reward in
                BestCardRewardView(reward: reward)
            }
        }
    }

    @ViewBuilder private var tiles: some View {
        let shown = rewards
        if shown.isEmpty {
            ContentUnavailableView.search(text: query)
        } else {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 10), count: columns.count), spacing: 10) {
                ForEach(shown) { reward in
                    NavigationLink(value: reward) {
                        BestCardTileView(tile: bestCard.tile(for: reward), isRow: columns == .one)
                    }
                    .buttonStyle(.plain)
                    // Its label changes with the Card shown, so the UI tests find it by the Reward category.
                    .accessibilityIdentifier("BestCard.tile.\(reward.id)")
                }
            }
        }
    }

    private var customizeMenu: some View {
        Menu(Strings.BestCard.customize, systemImage: "slider.horizontal.3") {
            // Toggles rather than an inline Picker, which would drop the section's header.
            Section(Strings.BestCard.layout) {
                ForEach(BestCardColumns.allCases, id: \.self) { choice in
                    Toggle(isOn: Binding(get: { columns == choice }, set: { if $0 { columns = choice } })) {
                        Label(choice.title, systemImage: choice.systemImage)
                    }
                }
            }
            Section(Strings.BestCard.categories) {
                Button(Strings.BestCard.addCategories, systemImage: "plus.circle") { customizing = .add }
                Button(Strings.BestCard.reorderCategories, systemImage: "arrow.up.arrow.down") { customizing = .reorder }
            }
        }
    }

    private var location: some View {
        let placeholder = ComingSoon.location
        return ContentUnavailableView {
            Label(Strings.Common.comingSoon, systemImage: placeholder.systemImage)
        } description: {
            Text(placeholder.message)
        }
        .padding(.top, 40)
    }

    /// The tiles shown: the user's chosen ones, or while searching, every Reward category the search finds, in the
    /// user's order.
    private var rewards: [RewardCategory] {
        let listed = $bestCard
        let layout = BestCardLayout.read(storedLayout, listed: listed)
        let text = query.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return layout.shown(listed) }
        return BestCardSearch.matches(text, in: layout.arranged(listed).map(\.reward), categoryNames: categoryNames)
    }

    /// The names of the user's categories counting as each Reward category, by its id, which search also finds.
    private var categoryNames: [String: [String]] {
        let own = $bestCard.filter(\.isOwn)
        return Dictionary(
            RewardCategories.map(of: categories, own: own).map { ($0.reward.id, $0.categories.map(\.name)) },
            uniquingKeysWith: { first, _ in first }
        )
    }
}

private extension BestCardColumns {
    var title: LocalizedStringResource {
        switch self {
        case .one: Strings.BestCard.oneColumn
        case .two: Strings.BestCard.twoColumns
        case .three: Strings.BestCard.threeColumns
        }
    }

    var systemImage: String {
        switch self {
        case .one: "list.bullet"
        case .two: "square.grid.2x2"
        case .three: "square.grid.3x3"
        }
    }
}

#Preview {
    BestCardView()
        .modelContainer(try! StoreOpening.open(inMemory: true))
}
