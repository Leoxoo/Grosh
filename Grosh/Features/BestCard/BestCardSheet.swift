import SwiftUI

/// A sheet Best Card's Customize opens (``BestCardChooseSheet``, ``BestCardReorderSheet``): `content` under an inline
/// `title`, closed with Done.
struct BestCardSheet<Content: View>: View {
    let title: LocalizedStringResource
    @ViewBuilder let content: Content

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            content
                .navigationTitle(title)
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

/// A Reward category as Customize's sheets list it: its symbol and its name.
struct BestCardRewardLabel: View {
    let reward: RewardCategory

    var body: some View {
        HStack(spacing: 12) {
            SymbolCircle(symbolName: reward.symbolName, color: reward.color, size: 28)
            Text(reward.name)
                .foregroundStyle(.primary)
        }
    }
}
