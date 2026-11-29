import SwiftUI

/// A wallet's mark at the start of a compact form row, in place of the field's icon once it is chosen: its symbol on its
/// colored circle, the size of the row's mark. VoiceOver reads the field's `title`. The Add Transaction form and a
/// transaction's details draw the wallet the same way.
struct WalletFieldMark: View {
    let wallet: Wallet
    let title: LocalizedStringResource

    var body: some View {
        SymbolCircle(symbolName: wallet.symbolName, color: wallet.color, size: CompactFormLayout.markSide)
            .accessibilityLabel(Text(title))
    }
}

/// A Card's mark at the start of a compact form row, in place of the field's icon once it is chosen: its image as a small
/// card 16 points tall, shrunk once for the screen, or its coloured symbol when it has none. VoiceOver reads the field's
/// `title`. The Add Transaction form and a transaction's details draw the Card the same way.
struct CardFieldMark: View {
    let card: Card
    let title: LocalizedStringResource

    @Environment(\.displayScale) private var displayScale

    var body: some View {
        CardMark(card: card, height: 16, shrunkForScale: displayScale)
            .accessibilityLabel(Text(title))
    }
}
