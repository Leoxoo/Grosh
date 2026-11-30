import SwiftUI

/// A list section's header with a link to the rest on the right, as on Home: "My Wallets · See all", "Reports · See
/// reports". The link keeps its own case and reads a size down from a row.
struct LinkedSectionHeader<Trailing: View>: View {
    let title: LocalizedStringResource
    @ViewBuilder let link: () -> Trailing

    init(_ title: LocalizedStringResource, @ViewBuilder link: @escaping () -> Trailing) {
        self.title = title
        self.link = link
    }

    var body: some View {
        HStack {
            Text(title)
            Spacer()
            link()
                .font(.subheadline)
                .textCase(nil)
        }
    }
}
