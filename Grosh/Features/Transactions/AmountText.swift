import SwiftUI

/// An amount in its color: green when it adds to a balance, red when it takes from it. It stays on one line, shrinking
/// rather than breaking in the middle of the number.
struct AmountText: View {
    let amount: Money
    /// Whether to show "+" on amounts that add, as day totals and differences do.
    var showsPlusSign = false
    /// Whether to color the amount. Totals are plain text, and their sign shows which way they go.
    var showsColor = true

    var body: some View {
        Text(showsPlusSign ? amount.signedFormatted() : amount.formatted())
            .monospacedDigit()
            .lineLimit(1)
            .minimumScaleFactor(0.5)
            .foregroundStyle(showsColor ? amount.tint : .primary)
    }
}
