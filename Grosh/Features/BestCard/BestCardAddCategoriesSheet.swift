import SwiftUI

/// Best Card's Customize → Add Categories: every Reward category by name, checked when its tile shows, with a search
/// field so a long list needn't be scrolled. Tapping one shows its tile, after the others, or hides it. The order is
/// Reorder Categories' (``BestCardReorderSheet``).
struct BestCardAddCategoriesSheet: View {
    /// The layout as the app keeps it (``BestCardLayout/stored``).
    @Binding var stored: String
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]
    /// The names of the user's categories counting as each Reward category, by its id, which search also finds.
    let categoryNames: [String: [String]]

    @State private var query = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let layout = BestCardLayout.read(stored, listed: listed)
        let shown = Set(layout.shown(listed).map(\.id))
        let rewards = BestCardSearch.matches(query, in: byName, categoryNames: categoryNames)
        NavigationStack {
            List {
                Section {
                    ForEach(rewards) { reward in
                        let isShown = shown.contains(reward.id)
                        Button {
                            stored = layout.toggled(reward.id, in: listed).stored
                        } label: {
                            HStack(spacing: 12) {
                                SymbolCircle(symbolName: reward.symbolName, color: reward.color, size: 28)
                                Text(reward.name)
                                    .foregroundStyle(.primary)
                                Spacer()
                                Image(systemName: isShown ? "checkmark.circle.fill" : "circle")
                                    .font(.title3)
                                    .foregroundStyle(isShown ? AnyShapeStyle(.tint) : AnyShapeStyle(.tertiary))
                            }
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(isShown ? .isSelected : [])
                        .accessibilityIdentifier("BestCard.customize.\(reward.id)")
                    }
                } footer: {
                    if query.isEmpty { Text(Strings.BestCard.addCategoriesFooter) }
                }
            }
            .overlay {
                if rewards.isEmpty { ContentUnavailableView.search(text: query) }
            }
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: Strings.BestCard.searchPrompt)
            .navigationTitle(Strings.BestCard.addCategories)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(Strings.Common.done) { dismiss() }
                }
            }
        }
    }

    /// Every Reward category by name, so one is found where it would be looked for; Everything else last, as in the
    /// list.
    private var byName: [RewardCategory] {
        let others = listed.filter { $0.id != RewardCategory.everythingElse.id }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        return others + listed.filter { $0.id == RewardCategory.everythingElse.id }
    }
}
