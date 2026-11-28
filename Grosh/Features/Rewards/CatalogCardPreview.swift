import SwiftUI

/// A catalog card before the user picks it, opened from the catalog search: the card in its Catalog color (ADR-0017)
/// with its name, bank, kind, annual fee and Business; then what it earns, as a Card linked to it shows it (each rate
/// opening its details and the bank's own words), its rotating quarters, what applies to the whole card, and the page it
/// was checked on. Select, at the top right, picks it.
struct CatalogCardPreview: View {
    let card: CatalogCard
    let color: RGBColor?
    let select: () -> Void

    @Environment(\.today) private var today

    var body: some View {
        let rewards = CardRewards(previewing: card)
        let page = rewards.page(on: today)
        List {
            Section {
                VStack(spacing: 12) {
                    CatalogCardSwatch(color: color?.color ?? .gray, height: 120)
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
                ForEach(page.earned) { earning in
                    NavigationLink {
                        EarnedRateDetailView(earning: earning, rewards: rewards, currencyCode: Money.defaultCurrencyCode)
                    } label: {
                        EarnedRateRow(earning: earning)
                    }
                }
                ForEach(page.choices) { choice in
                    ChoiceRow(choice: choice)
                }
                if let rotating = page.rotatingWithoutQuarter {
                    ConditionalRow(text: Strings.Rewards.onRotatingCategories(CardRateText.percent(rotating.effectiveRate)))
                }
                ForEach(Array(page.conditional.enumerated()), id: \.offset) { _, rate in
                    NavigationLink {
                        CardRateDetailView(rate: rate, rewards: rewards, currencyCode: Money.defaultCurrencyCode)
                    } label: {
                        ConditionalRow(text: CardRateText.condition(of: rate))
                    }
                }
                if page.earned.isEmpty && page.choices.isEmpty && page.conditional.isEmpty && page.rotatingWithoutQuarter == nil {
                    Text(Strings.Rewards.noRatesYet)
                        .foregroundStyle(.secondary)
                }
            }

            if !page.quarters.isEmpty {
                QuartersSection(quarters: page.quarters, today: today)
            }

            if !card.cardConditions.isEmpty {
                Section(Strings.Rewards.wholeCard) {
                    ForEach(card.cardConditions, id: \.self) { condition in
                        Text(verbatim: "\u{201C}\(condition)\u{201D}")
                            .font(.footnote)
                            .italic()
                            .textSelection(.enabled)
                    }
                }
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
            ToolbarItem(placement: .confirmationAction) {
                Button(Strings.Rewards.select, action: select)
            }
        }
    }
}
