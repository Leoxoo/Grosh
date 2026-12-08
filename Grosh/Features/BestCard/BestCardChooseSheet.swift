import SwiftUI

/// Best Card's Customize → Choose Reward Categories: every Reward category, the checked ones, whose tiles show, on top
/// in the tiles' order and the rest by name (``BestCardLayout/choices(_:)``), with a search field so a long list
/// needn't be scrolled. Search finds one by its name or by the name of one of the user's categories counting as it, as
/// Best Card's own search does. Tapping one checks it, to show its tile after the others, or unchecks it, to hide it,
/// once the sheet has closed (``BestCardView``); its row stays where it was until the sheet opens again, so a row
/// tapped by mistake is still under the finger to tap back. The tiles' order is Reorder Reward Categories'
/// (``BestCardReorderSheet``).
struct BestCardChooseSheet: View {
    @Binding var layout: BestCardLayout
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]
    /// The names of the user's categories counting as each Reward category, by its id, which search also finds.
    let categoryNames: [String: [String]]

    @State private var query = ""
    /// The rows' order as the sheet opened, by Reward category id, which it keeps while it is open.
    @State private var opened: [String]

    init(layout: Binding<BestCardLayout>, listed: [RewardCategory], categoryNames: [String: [String]]) {
        _layout = layout
        self.listed = listed
        self.categoryNames = categoryNames
        _opened = State(initialValue: layout.wrappedValue.choices(listed).map(\.reward.id))
    }

    var body: some View {
        let choices = layout.choices(listed, inOrderOf: opened)
        let found = Set(BestCardSearch.matches(query, in: choices.map(\.reward), categoryNames: categoryNames).map(\.id))
        let rewards = choices.filter { found.contains($0.reward.id) }
        BestCardSheet(title: Strings.BestCard.chooseRewardCategories) {
            List {
                Section {
                    ForEach(rewards, id: \.reward.id) { reward, isShown in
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
