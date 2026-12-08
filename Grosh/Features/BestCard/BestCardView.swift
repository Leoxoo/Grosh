import SwiftData
import SwiftUI

/// The Best Card tab: the Reward categories the user chose, in their order, as tiles, each with its Go-to card or else
/// the unarchived Card that earns the most on it (``BestCardTileView``). Search finds any Reward category, shown or not,
/// by its name or by the name of one of the user's categories counting as it, from a Search button beside Customize, as
/// on Transactions, so the title stays in the bar (ADR-0009). Customize is a menu: Layout picks one, two or three
/// columns, Choose Reward Categories chooses which tiles show, and Reorder Reward Categories orders the ones that do.
/// On a wide screen, such as iPad's, each choice fits as many columns as tiles of about its width on an iPhone.
/// Location, beside Category at the top, is still to come.
struct BestCardView: View {
    private enum Showing: Hashable {
        case category, location
    }

    /// The sheet a Customize menu item opens.
    private enum Customizing: String, Identifiable {
        case choose, reorder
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
    @Environment(\.horizontalSizeClass) private var sizeClass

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
                BestCardCustomizing(layout: layout) { layout in
                    switch sheet {
                    case .choose:
                        BestCardChooseSheet(layout: layout, listed: $bestCard, categoryNames: categoryNames)
                    case .reorder:
                        BestCardReorderSheet(layout: layout, listed: $bestCard)
                    }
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
            // One glass for all the rate badges. As a sheet starts to close, iOS updates each glass behind it twice in
            // a frame and logs "glassEffect() tried to update multiple times per frame" for each: apart, a Done tapped
            // soon after a Customize sheet opened or changed logged it once per badge.
            GlassEffectContainer {
                LazyVGrid(columns: gridColumns, spacing: 10) {
                    ForEach(shown) { reward in
                        NavigationLink(value: reward) {
                            BestCardTileView(tile: bestCard.tile(for: reward), columns: columns)
                        }
                        .buttonStyle(.plain)
                        // Its label changes with the Card shown, so the UI tests find it by the Reward category.
                        .accessibilityIdentifier("BestCard.tile.\(reward.id)")
                    }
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
                        choice.label
                    }
                }
            }
            Section(Strings.BestCard.rewardCategories) {
                Button(Strings.BestCard.chooseRewardCategories, systemImage: "checklist") { customizing = .choose }
                Button(Strings.BestCard.reorderRewardCategories, systemImage: "arrow.up.arrow.down") {
                    customizing = .reorder
                }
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

    /// The layout as the app keeps it in `UserDefaults` (``BestCardLayout/stored``).
    private var layout: BestCardLayout {
        BestCardLayout.read(storedLayout, listed: $bestCard)
    }

    /// The tiles shown: the user's chosen ones, or while searching, every Reward category the search finds, in the
    /// user's order.
    private var rewards: [RewardCategory] {
        let listed = $bestCard
        let layout = layout
        let text = query.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return layout.shown(listed) }
        return BestCardSearch.matches(text, in: layout.arranged(listed).map(\.reward), categoryNames: categoryNames)
    }

    /// The grid's columns: as many as the user chose on an iPhone's width; on a wider screen, as many as fit tiles of
    /// about the width that choice gives them on an iPhone, so they don't stretch across it.
    private var gridColumns: [GridItem] {
        guard sizeClass == .regular else {
            return Array(repeating: GridItem(.flexible(), spacing: 10), count: columns.count)
        }
        let width = 320 / Double(columns.count)
        return [GridItem(.adaptive(minimum: width, maximum: width * 2), spacing: 10)]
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

/// The layout a Customize sheet changes as `content` (``BestCardChooseSheet``, ``BestCardReorderSheet``), kept once
/// the sheet has gone, so the tiles change then. It is the sheet's own state, not ``BestCardView``'s, so a tap in the
/// sheet doesn't redraw every tile behind it.
private struct BestCardCustomizing<Content: View>: View {
    @ViewBuilder let content: (Binding<BestCardLayout>) -> Content

    @State private var layout: BestCardLayout
    /// The layout as the sheet opened, kept again only if the sheet changed it.
    private let opened: BestCardLayout
    @AppStorage(AppSettings.bestCardLayout) private var storedLayout

    init(layout: BestCardLayout, @ViewBuilder content: @escaping (Binding<BestCardLayout>) -> Content) {
        self.content = content
        _layout = State(initialValue: layout)
        opened = layout
    }

    var body: some View {
        content($layout)
            .onDisappear {
                if layout != opened { storedLayout = layout.stored }
            }
    }
}

private extension BestCardColumns {
    /// Its name and symbol in Customize → Layout.
    var label: Label<Text, Image> {
        switch self {
        case .one: Label(Strings.BestCard.oneColumn, systemImage: "list.bullet")
        case .two: Label(Strings.BestCard.twoColumns, systemImage: "square.grid.2x2")
        case .three: Label(Strings.BestCard.threeColumns, systemImage: "square.grid.3x3")
        }
    }
}

#Preview {
    BestCardView()
        .modelContainer(try! StoreOpening.open(inMemory: true))
}
