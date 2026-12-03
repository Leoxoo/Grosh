import SwiftUI

/// Best Card's Customize → Choose Reward Categories: every Reward category by name (``BestCardLayout/byName(_:)``),
/// checked when its tile shows, with a search field so a long list needn't be scrolled. Search finds one by its name or
/// by the name of one of the user's categories counting as it, as Best Card's own search does. Tapping one shows its
/// tile, after the others, or hides it. The order is Reorder Reward Categories' (``BestCardReorderSheet``).
struct BestCardChooseSheet: View {
    @Binding var layout: BestCardLayout
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]
    /// The names of the user's categories counting as each Reward category, by its id, which search also finds.
    let categoryNames: [String: [String]]

    @State private var query = ""

    var body: some View {
        let shown = Set(layout.shown(listed).map(\.id))
        let rewards = BestCardSearch.matches(query, in: BestCardLayout.byName(listed), categoryNames: categoryNames)
        BestCardSheet(title: Strings.BestCard.chooseRewardCategories) {
            List {
                Section {
                    ForEach(rewards) { reward in
                        let isShown = shown.contains(reward.id)
                        Button {
                            layout = layout.toggled(reward.id, in: listed)
                        } label: {
                            HStack(spacing: 12) {
                                BestCardRewardLabel(reward: reward)
                                Spacer()
                                Image(systemName: isShown ? "checkmark.circle.fill" : "circle")
                                    .font(.title3)
                                    .foregroundStyle(isShown ? AnyShapeStyle(.tint) : AnyShapeStyle(.tertiary))
                            }
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(isShown ? .isSelected : [])
                        .accessibilityIdentifier("BestCard.choose.\(reward.id)")
                    }
                } footer: {
                    if query.isEmpty { Text(Strings.BestCard.chooseRewardCategoriesFooter) }
                }
            }
            .overlay {
                if rewards.isEmpty { ContentUnavailableView.search(text: query) }
            }
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: Strings.BestCard.searchPrompt)
        }
    }
}
