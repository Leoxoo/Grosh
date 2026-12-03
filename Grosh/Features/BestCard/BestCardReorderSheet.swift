import SwiftUI

/// Best Card's Customize → Reorder Reward Categories: the Reward categories whose tiles show, in the user's order, to
/// drag into a new one. Hidden ones aren't listed; Choose Reward Categories (``BestCardChooseSheet``) shows them.
struct BestCardReorderSheet: View {
    @Binding var layout: BestCardLayout
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]

    var body: some View {
        BestCardSheet(title: Strings.BestCard.reorderRewardCategories) {
            List {
                Section {
                    ForEach(layout.shown(listed)) { reward in
                        BestCardRewardLabel(reward: reward)
                            .accessibilityIdentifier("BestCard.reorder.\(reward.id)")
                    }
                    .onMove { source, destination in
                        layout = layout.moved(from: source, to: destination, in: listed)
                    }
                } footer: {
                    Text(Strings.BestCard.reorderFooter)
                }
            }
            #if os(iOS)
            .environment(\.editMode, .constant(.active))
            #endif
        }
    }
}
