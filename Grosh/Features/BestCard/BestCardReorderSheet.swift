import SwiftUI

/// Best Card's Customize → Reorder Categories: the Reward categories whose tiles show, in the user's order, to drag
/// into a new one. Hidden ones aren't listed; Add Categories (``BestCardAddCategoriesSheet``) shows them.
struct BestCardReorderSheet: View {
    /// The layout as the app keeps it (``BestCardLayout/stored``).
    @Binding var stored: String
    /// Every Reward category in list order, the user's own included.
    let listed: [RewardCategory]

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let layout = BestCardLayout.read(stored, listed: listed)
        NavigationStack {
            List {
                Section {
                    ForEach(layout.shown(listed)) { reward in
                        HStack(spacing: 12) {
                            SymbolCircle(symbolName: reward.symbolName, color: reward.color, size: 28)
                            Text(reward.name)
                        }
                        .accessibilityIdentifier("BestCard.reorder.\(reward.id)")
                    }
                    .onMove { source, destination in
                        stored = layout.moved(from: source, to: destination, in: listed).stored
                    }
                } footer: {
                    Text(Strings.BestCard.reorderFooter)
                }
            }
            #if os(iOS)
            .environment(\.editMode, .constant(.active))
            #endif
            .navigationTitle(Strings.BestCard.reorderCategories)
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
}
