import SwiftData
import SwiftUI

/// The top of a Card's page: what a purchase in each Reward category earns with the Card, every bonus that covers it
/// counted and added up when the card's Bonuses add up, best first and Everything else last; its rates on Your choice or
/// the top category; and the rates it earns only when paid a certain way or at certain merchants. Then the current
/// rotating quarter, its dates and days left first, and the next one. A points or miles Card shows each rate's
/// Multiplier beside the category. The Effective rate sits in a green Liquid Glass capsule, and an Edited rate says
/// so. A row opens its details.
/// A Card that isn't linked offers Choose Catalog Card, which links it to the catalog; the pencil opens the rate
/// editor. Use inside a `List`, with the screen presenting ``CardRewardsAction/sheet(for:errorMessage:)`` for what
/// `action` opens.
struct CardRewardsSection: View {
    let card: Card
    let today: CalendarDay
    @Binding var action: CardRewardsAction?

    @Environment(\.rewardsCatalog) private var catalog
    @Query(RewardCategories.ownInOrder) private var ownRewardCategories: [OwnRewardCategory]

    var body: some View {
        let rewards = CardRewards(of: card, in: catalog)
        let own = ownRewardCategories.map(RewardCategory.init)
        let page = rewards.page(on: today, own: own)
        let currencyCode = card.payingWallet.currencyCodeOrDefault
        Group {
            Section {
                if rewards.entry == nil {
                    Button {
                        action = .link
                    } label: {
                        HStack {
                            Text(Strings.Rewards.chooseCatalogCard)
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                    }
                    .tint(.primary)
                }
                if let entry = rewards.entry, page.earned.isEmpty || rewards.isNoLongerInCatalog {
                    CatalogCardLabel(card: entry, isNoLongerInCatalog: rewards.isNoLongerInCatalog)
                }
                EarnedRateRows(page: page, rewards: rewards, currencyCode: currencyCode)
                ForEach(page.choices) { choice in
                    if choice.isTopSpend && choice.chosen.isEmpty {
                        // Only a top-spend rate with no Your choice reads the Card's spending this period.
                        TopSpendRow(card: card, choiceKey: choice.key, today: today, own: own)
                    } else {
                        NavigationLink {
                            YourChoiceView(card: card, choice: choice)
                        } label: {
                            ChoiceRow(choice: choice)
                        }
                    }
                }
                ConditionalRateRows(page: page, rewards: rewards, currencyCode: currencyCode)
            } header: {
                HStack {
                    Text(Strings.Rewards.rewards)
                    Spacer()
                    Button {
                        action = .editRates
                    } label: {
                        Image(systemName: "pencil")
                            .accessibilityLabel(Strings.Rewards.editRates)
                    }
                }
            } footer: {
                if rewards.isNoLongerInCatalog {
                    Text(Strings.Rewards.noLongerInCatalogFooter)
                }
            }

            if !page.quarters.isEmpty {
                QuartersSection(quarters: page.quarters, today: today)
            }
        }
    }
}

/// What a card earns in each Reward category, a row each opening its details: on a Card's page and in a catalog card's
/// preview alike.
struct EarnedRateRows: View {
    let page: CardRewardsPage
    let rewards: CardRewards
    let currencyCode: String

    var body: some View {
        ForEach(page.earned) { earning in
            NavigationLink {
                EarnedRateDetailView(earning: earning, rewards: rewards, currencyCode: currencyCode)
            } label: {
                EarnedRateRow(earning: earning)
            }
        }
    }
}

/// What a card earns only on rotating categories with no quarter yet, or when paid a certain way or at certain
/// merchants, each opening its details: on a Card's page and in a catalog card's preview alike.
struct ConditionalRateRows: View {
    let page: CardRewardsPage
    let rewards: CardRewards
    let currencyCode: String

    var body: some View {
        if let rotating = page.rotatingWithoutQuarter {
            let title = String(localized: Strings.Rewards.rotatingCategories)
            NavigationLink {
                CardRateDetailView(rate: rotating, rewards: rewards, currencyCode: currencyCode, title: title)
            } label: {
                RateRow(title: title, detail: nil, rate: rotating)
            }
        }
        ForEach(Array(page.conditional.enumerated()), id: \.offset) { _, rate in
            NavigationLink {
                CardRateDetailView(rate: rate, rewards: rewards, currencyCode: currencyCode)
            } label: {
                let text = CardRateText.condition(of: rate)
                RateRow(title: text.title, detail: text.detail, rate: rate)
            }
        }
    }
}

/// What the Rewards section of a Card's page opens: the catalog search that links the Card, or the rate editor.
enum CardRewardsAction: Identifiable {
    case link, editRates

    var id: Self { self }

    /// The sheet this opens for `card`; a link that fails says so in `errorMessage`. Present it from the screen, outside
    /// its `List`: a sheet on the section's content is attached to each of its parts, so one tap presented it twice and
    /// the second presentation closed the first.
    @ViewBuilder
    func sheet(for card: Card, errorMessage: Binding<String?>) -> some View {
        switch self {
        case .link:
            CatalogCardSearchSheet { entry in
                Log.store.perform("Linking a Card to the rewards catalog", errorMessage: &errorMessage.wrappedValue) {
                    try card.link(to: entry)
                }
            }
        case .editRates:
            CardRatesEditor(card: card)
        }
    }
}

/// What a purchase in one Reward category earns: the Multiplier for a points or miles Card, the category, Edited when
/// the user changed a rate in it, and the Effective rate on the right in a green Liquid Glass capsule. A cap or a
/// single quarter is noted under the category. How several rates add up is on the row's own screen.
struct EarnedRateRow: View {
    let earning: PurchaseEarning

    var body: some View {
        HStack(spacing: 8) {
            if let multiplier = earning.multiplier {
                Text(Strings.Rewards.multiplier(CardRateText.number(multiplier)))
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(earning.reward.name)
                    if earning.isEdited {
                        Text(Strings.Rewards.edited)
                            .capsuleBadge(.secondary, on: .secondary)
                    }
                }
                if let detail = CardRateText.breakdown(of: earning) {
                    Text(detail)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer()
            EffectiveRateBadge(rate: CardRateText.percent(earning.effectiveRate))
        }
        .accessibilityElement(children: .combine)
    }
}

/// What a purchase in one Reward category earns, on one screen: the Effective rate, then for one rate its details and
/// the bank's own sentence with its page, or for rates that add up, how they add up, each opening its details.
struct EarnedRateDetailView: View {
    let earning: PurchaseEarning
    let rewards: CardRewards
    let currencyCode: String

    var body: some View {
        let single = earning.isAddedUp ? nil : earning.parts.first
        List {
            Section {
                LabeledContent(Strings.Rewards.effectiveRate) {
                    Text(CardRateText.percent(earning.effectiveRate))
                        .monospacedDigit()
                        .fontWeight(.semibold)
                }
                if let single {
                    let name = CardRateText.partName(single, isFirst: true, of: earning)
                    if name != earning.reward.name {
                        LabeledContent(Strings.Rewards.rate, value: name)
                    }
                    CardRateFacts(rate: single.rate, rewards: rewards, currencyCode: currencyCode)
                }
            } footer: {
                if earning.isAddedUp {
                    Text(Strings.Rewards.addsUpFooter)
                } else if earning.isEdited {
                    Text(Strings.Rewards.editedFooter)
                }
            }
            if earning.isAddedUp {
                Section(Strings.Rewards.howItAddsUp) {
                    ForEach(Array(earning.parts.enumerated()), id: \.offset) { index, part in
                        NavigationLink {
                            CardRateDetailView(rate: part.rate, rewards: rewards, currencyCode: currencyCode)
                        } label: {
                            LabeledContent(CardRateText.partName(part, isFirst: index == 0, of: earning)) {
                                Text(index == 0 ? CardRateText.percent(part.adds) : "+" + CardRateText.percent(part.adds))
                                    .monospacedDigit()
                            }
                        }
                    }
                }
            }
            if let rule = single?.rate.rule {
                BankWordsSection(rule: rule)
            }
        }
        .navigationTitle(earning.reward.name)
    }
}

/// The rotating quarters in one row that scrolls sideways: the current one first, the coming ones to its right.
struct QuartersSection: View {
    let quarters: [QuarterRate]
    let today: CalendarDay

    var body: some View {
        Section {
            ScrollView(.horizontal) {
                HStack(spacing: 12) {
                    ForEach(quarters) { quarter in
                        QuarterCard(quarter: quarter, today: today)
                            .containerRelativeFrame(.horizontal) { width, _ in quarters.count > 1 ? width * 0.82 : width }
                    }
                }
                .scrollTargetLayout()
            }
            .scrollTargetBehavior(.viewAligned)
            .scrollIndicators(.hidden)
            .listRowInsets(EdgeInsets(top: 12, leading: 16, bottom: 12, trailing: 16))
        } header: {
            Text(Strings.Rewards.quarterlyBonus)
        } footer: {
            if quarters.contains(where: \.needsActivation) {
                Text(Strings.Rewards.activateWithBank)
            }
        }
    }
}

/// One quarter as a card: its dates (in the accent color while current) with the days left or when it starts and its
/// rate, then each Reward category it covers with a check, each merchant with an outlined check, and its spending limit.
private struct QuarterCard: View {
    let quarter: QuarterRate
    let today: CalendarDay

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(CardRateText.dayRange(from: quarter.from, to: quarter.to))
                        .font(.headline)
                        .foregroundStyle(quarter.isCurrent ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                    Text(quarter.isCurrent
                        ? Strings.Rewards.daysLeft(quarter.daysLeft(from: today))
                        : Strings.Rewards.datesFrom(CardRateText.day(quarter.from)))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Text(CardRateText.percent(quarter.rate.effectiveRate))
                    .font(.title3.weight(.semibold))
                    .monospacedDigit()
            }
            .padding(.vertical, 10)
            ForEach(quarter.rewards) { reward in
                Divider()
                row(reward.name, systemImage: "checkmark.circle.fill", style: quarter.isCurrent ? .primary : .secondary)
            }
            ForEach(quarter.merchants, id: \.self) { merchant in
                Divider()
                row(merchant, systemImage: "checkmark.circle", style: .secondary)
            }
            // The limit sits at the bottom of every card, however many categories a shorter one lists.
            Spacer(minLength: 0)
            if let cap = quarter.rate.cap.flatMap({ CardRateText.cap(amountOf: $0, currencyCode: $0.currencyCode ?? "USD") }) {
                Divider()
                LabeledContent(Strings.Rewards.spendingLimit, value: cap)
                    .padding(.vertical, 10)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(.fill.tertiary, in: .rect(cornerRadius: 16))
    }

    private func row(_ title: String, systemImage: String, style: HierarchicalShapeStyle) -> some View {
        Label(title, systemImage: systemImage)
            .foregroundStyle(style)
            .padding(.vertical, 10)
    }
}

/// A rate on Your choice or on the top category, as ``CardRateText/choice(_:)`` reads it, in a ``RateRow``.
struct ChoiceRow: View {
    let choice: ChoiceRate

    var body: some View {
        let text = CardRateText.choice(choice)
        RateRow(title: text.title, detail: text.detail, rate: choice.rate)
    }
}

/// A rate that is more than a Reward category's: on Your choice or the top category, on rotating categories with no
/// quarter yet, or paid a certain way or at certain merchants. The Multiplier for a points or miles Card, what it is on
/// with why under it, and the Effective rate on the right in the green Liquid Glass capsule, as every rate on the page.
struct RateRow: View {
    let title: String
    let detail: String?
    let rate: CardRate

    var body: some View {
        HStack(spacing: 8) {
            if let multiplier = rate.multiplier {
                Text(Strings.Rewards.multiplier(CardRateText.number(multiplier)))
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: title)
                if let detail {
                    Text(verbatim: detail)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer()
            EffectiveRateBadge(rate: CardRateText.percent(rate.effectiveRate))
        }
        .accessibilityElement(children: .combine)
    }
}

/// A top-spend rate with no Your choice: "Dining", "Your top category", the category worked out from the
/// Card's spending this period, which it reads with one query narrowed to the Card and the period (``CardTopSpend``).
private struct TopSpendRow: View {
    let card: Card
    let choiceKey: String
    let own: [RewardCategory]
    let today: CalendarDay

    @Environment(\.rewardsCatalog) private var catalog
    @Query private var paidThisPeriod: [Transaction]

    init(card: Card, choiceKey: String, today: CalendarDay, own: [RewardCategory]) {
        self.card = card
        self.choiceKey = choiceKey
        self.today = today
        self.own = own
        _paidThisPeriod = Query(CardTopSpend.read(of: card, on: today))
    }

    var body: some View {
        let spending = CardTopSpend.spending(of: paidThisPeriod, in: card.period(containing: today))
        let choice = CardRewards(of: card, in: catalog).page(on: today, own: own, spending: spending).choices
            .first { $0.key == choiceKey }
        if let choice {
            NavigationLink {
                YourChoiceView(card: card, choice: choice)
            } label: {
                ChoiceRow(choice: choice)
            }
        }
    }
}

/// Picks Your choice for a rate whose Reward category the cardholder chooses, or in place of the top category.
private struct YourChoiceView: View {
    let card: Card
    let choice: ChoiceRate

    @Environment(\.rewardsCatalog) private var catalog
    @Environment(\.dismiss) private var dismiss
    @State private var errorMessage: String?

    var body: some View {
        List {
            Section {
                if choice.isTopSpend {
                    row(
                        String(localized: choice.picks == 1
                            ? Strings.Rewards.topCategoryAutomatic : Strings.Rewards.topCategoriesAutomatic(choice.picks)),
                        isChosen: choice.chosen.isEmpty
                    ) { set([]) }
                }
                ForEach(choice.options) { option in
                    row(option.name, isChosen: choice.chosen.contains(option)) { set(choice.choosing(option)) }
                }
            } footer: {
                if !choice.isTopSpend {
                    Text(Strings.Rewards.yourChoiceFooter(choice.picks))
                } else if choice.picks == 1 {
                    Text(Strings.Rewards.topCategoryFooter)
                } else {
                    Text(Strings.Rewards.topCategoriesFooter(choice.picks))
                }
            }
            if let cap = choice.rate.cap.flatMap({ CardRateText.cap($0, currencyCode: $0.currencyCode ?? "USD") }) {
                Section {
                    LabeledContent(Strings.Rewards.cap, value: cap)
                }
            }
        }
        .navigationTitle(Strings.Rewards.yourChoice)
        .errorAlert(Strings.Cards.couldntChange, message: $errorMessage)
    }

    private func row(_ title: String, isChosen: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack {
                Text(verbatim: title)
                Spacer()
                if isChosen {
                    Image(systemName: "checkmark")
                        .foregroundStyle(.tint)
                }
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }

    private func set(_ rewards: [String]) {
        let saved = Log.store.perform("Setting Your choice", errorMessage: &errorMessage) {
            try card.setYourChoice(rewards, for: choice.key, in: catalog)
        }
        if saved && choice.picks == 1 {
            dismiss()
        }
    }
}

/// One rate: the Multiplier for a points or miles Card, the Reward category, and the Effective rate on the right in a
/// green Liquid Glass capsule, as on the Card's page.
struct CardRateRow: View {
    let rate: CardRate

    var body: some View {
        HStack(spacing: 8) {
            if let multiplier = rate.multiplier {
                Text(Strings.Rewards.multiplier(CardRateText.number(multiplier)))
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
            Text(rate.reward.name)
            if rate.isEdited {
                Text(Strings.Rewards.edited)
                    .capsuleBadge(.secondary, on: .secondary)
            }
            Spacer()
            EffectiveRateBadge(rate: CardRateText.percent(rate.effectiveRate))
        }
        .accessibilityElement(children: .combine)
    }
}

/// One rate's details: what it is worth, its cap, its dates and what it needs, and for a catalog rate the bank's own
/// sentence and the page it is on. The bank's general conditions aren't listed: they are the card's, not the rate's,
/// and read as if they were about it.
struct CardRateDetailView: View {
    let rate: CardRate
    let rewards: CardRewards
    /// The currency of a cap the user entered: the Card's paying wallet's.
    let currencyCode: String
    /// What the screen is called when the rate's Reward category doesn't say what it is on: rotating categories, or a
    /// rate on Your choice or the top category before anything is chosen or spent.
    var title: String?

    var body: some View {
        List {
            Section {
                LabeledContent(Strings.Rewards.effectiveRate) {
                    Text(CardRateText.percent(rate.effectiveRate))
                        .monospacedDigit()
                }
                CardRateFacts(rate: rate, rewards: rewards, currencyCode: currencyCode)
            } footer: {
                if rate.isEdited {
                    Text(Strings.Rewards.editedFooter)
                }
            }
            if let rule = rate.rule {
                BankWordsSection(rule: rule)
            }
        }
        .navigationTitle(title ?? rate.reward.name)
    }
}

/// The rows under a rate's Effective rate: what its points are worth, its cap and what it earns after, its dates, and
/// what it needs.
private struct CardRateFacts: View {
    let rate: CardRate
    let rewards: CardRewards
    /// The currency of a cap the user entered: the Card's paying wallet's.
    let currencyCode: String

    var body: some View {
        if let multiplier = rate.multiplier {
            Text(Strings.Rewards.pointsWorth(CardRateText.number(multiplier), CardRateText.number(rewards.pointValueCents)))
                .foregroundStyle(.secondary)
        }
        if let cap = rate.cap.flatMap({ CardRateText.cap($0, currencyCode: $0.currencyCode ?? currencyCode) }) {
            LabeledContent(Strings.Rewards.cap, value: cap)
        }
        if let after = rate.afterCap {
            LabeledContent(Strings.Rewards.afterTheCap) {
                Text(CardRateText.rate(effective: after.effectiveRate, multiplier: after.multiplier)
                    + (after.multiplier == nil ? "" : " · " + CardRateText.percent(after.effectiveRate)))
                    .monospacedDigit()
            }
        }
        if let dates = CardRateText.dates(from: rate.validFrom, to: rate.validTo) {
            LabeledContent(Strings.Rewards.dates, value: dates)
        }
        if rate.rule?.requires.contains("activation") == true {
            Label(Strings.Rewards.needsActivation, systemImage: "bolt.badge.checkmark")
        }
        if rate.rule?.requires.contains("issuer-booking") == true {
            Label(Strings.Rewards.bookThroughIssuer, systemImage: "building.columns")
        }
    }
}

/// A catalog rate's own sentence from the bank, and the page it is on.
private struct BankWordsSection: View {
    let rule: CatalogRule

    var body: some View {
        Section(Strings.Rewards.fromTheBank) {
            Text(verbatim: "\u{201C}\(rule.evidence.quote)\u{201D}")
                .italic()
                .textSelection(.enabled)
            if let url = URL(string: rule.evidence.url) {
                Link(destination: url) {
                    Label(Strings.Rewards.source, systemImage: "safari")
                }
            }
        }
    }
}
