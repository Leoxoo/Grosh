import SwiftUI

/// Best Card's Customize → Choose Reward Categories: every Reward category, the checked ones, whose tiles show, on top
/// in the tiles' order and the rest by name (``BestCardLayout/choices(_:)``), with a search field so a long list
/// needn't be scrolled. Search finds one by its name or
/// by the name of one of the user's categories counting as it, as Best Card's own search does. Tapping one shows its
/// tile, after the others, or hides it, and its row moves to match. The tiles' order is Reorder Reward Categories'
/// (``BestCardReorderSheet``).
struct BestCardChooseSheet: View {
    @Binding var layout: BestCardLayout
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]
    /// The names of the user's categories counting as each Reward category, by its id, which search also finds.
    let categoryNames: [String: [String]]

    @State private var query = ""

    var body: some View {
        let choices = layout.choices(listed)
        let found = Set(BestCardSearch.matches(query, in: choices.map(\.reward), categoryNames: categoryNames).map(\.id))
        let rewards = choices.filter { found.contains($0.reward.id) }
        BestCardSheet(title: Strings.BestCard.chooseRewardCategories) {
            List {
                Section {
                    ForEach(rewards, id: \.reward.id) { reward, isShown in
                        Button {
                            withAnimation { layout = layout.toggled(reward.id, in: listed) }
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
