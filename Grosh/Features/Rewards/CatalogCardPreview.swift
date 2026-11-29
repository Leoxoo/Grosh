import SwiftUI

/// A catalog card before the user picks it, opened from the catalog search: the card in its Catalog color (ADR-0017)
/// with its name, bank, kind, annual fee and Business; then what it earns, as a Card linked to it shows it (each rate
/// opening its details and the bank's own words), its rotating quarters, and the page it was checked on. Select, at the
/// top right, picks it; the Card editor opens it without Select, for the card already chosen.
struct CatalogCardPreview: View {
    let choice: CatalogCardChoice
    /// Picks the card; `nil` where it is already the Card's, as in the Card editor, so there is no Select.
    var select: (() -> Void)?

    @Environment(\.today) private var today

    private var card: CatalogCard { choice.card }

    var body: some View {
        let rewards = CardRewards(previewing: card)
        let page = rewards.page(on: today)
        List {
            Section {
                VStack(spacing: 12) {
                    CatalogCardSwatch(color: choice.color?.color ?? .gray, height: 120)
                        .shadow(color: .black.opacity(0.2), radius: 8, y: 4)
                    VStack(spacing: 4) {
                        Text(card.name)
                            .font(.title2.weight(.bold))
                            .multilineTextAlignment(.center)
                        Text(card.bankAndNetwork)
                            .foregroundStyle(.secondary)
                    }
                    CatalogCardBadges(card: card, showsKind: true)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
                .listRowBackground(Color.clear)
            }

            Section(Strings.Rewards.rewards) {
                EarnedRateRows(page: page, rewards: rewards, currencyCode: Money.defaultCurrencyCode)
                ForEach(page.choices) { choice in
                    // Nothing can be chosen before the card is added, so the row opens the rate's details.
                    NavigationLink {
                        CardRateDetailView(
                            rate: choice.rate, rewards: rewards, currencyCode: Money.defaultCurrencyCode,
                            title: CardRateText.choice(choice).title
                        )
                    } label: {
                        ChoiceRow(choice: choice)
                    }
                }
                ConditionalRateRows(page: page, rewards: rewards, currencyCode: Money.defaultCurrencyCode)
                if page.earned.isEmpty && page.choices.isEmpty && page.conditional.isEmpty
                    && page.rotatingWithoutQuarter == nil {
                    Text(Strings.Rewards.noRatesYet)
                        .foregroundStyle(.secondary)
                }
            }

            if !page.quarters.isEmpty {
                QuartersSection(quarters: page.quarters, today: today)
            }

            if let source = card.sourceUrl.flatMap(URL.init(string:)) {
                Section {
                    Link(destination: source) {
                        Label(Strings.Rewards.source, systemImage: "safari")
                    }
                } footer: {
                    if let checked = card.verifiedAt.flatMap(CalendarDay.init(isoDate:)) {
                        Text(Strings.Rewards.checkedOn(CardRateText.day(checked)))
                    }
                }
            }
        }
        .navigationTitle(card.name)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            if let select {
                ToolbarItem(placement: .confirmationAction) {
                    Button(Strings.Common.select, action: select)
                }
            }
        }
    }
}
