import SwiftUI

/// A searchable list of the rewards catalog's cards, matching name and bank, a section per bank with its Bank color,
/// with filter chips above it and Custom card first when it is offered. Each card shows in its Catalog color
/// (ADR-0017) and opens its preview, whose Select picks it. Add Card opens on it, and so does linking a Card that has
/// no rewards yet. Use inside a `NavigationStack`.
struct CatalogCardSearch: View {
    /// Whether Custom card is the first choice, as when adding a Card.
    var offersCustomCard = false
    /// What was picked: a catalog card, or `nil` for Custom card.
    let pick: (CatalogCard?) -> Void

    @Environment(\.rewardsCatalog) private var catalog
    @State private var searchText = ""
    /// Starts empty each time the picker opens.
    @State private var filter = CatalogFilter()

    var body: some View {
        let sections = catalog.sections(matching: searchText, filter: filter)
        let isSearching = !searchText.trimmingCharacters(in: .whitespaces).isEmpty
        List {
            if offersCustomCard {
                Section {
                    Button {
                        pick(nil)
                    } label: {
                        HStack(spacing: 12) {
                            CustomCardSwatch()
                            VStack(alignment: .leading, spacing: 2) {
                                Text(Strings.Rewards.customCard)
                                    .fontWeight(.semibold)
                                Text(Strings.Rewards.customCardDescription)
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                }
            }
            ForEach(sections) { section in
                Section {
                    ForEach(section.cards) { choice in
                        NavigationLink {
                            CatalogCardPreview(choice: choice) { pick(choice.card) }
                        } label: {
                            CatalogCardRow(choice: choice)
                        }
                    }
                } header: {
                    CatalogBankHeader(bank: section.bank, color: section.color)
                } footer: {
                    if section.id == sections.last?.id {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(Strings.Rewards.catalogFooter)
                            if let version = catalog.catalogVersion, let day = catalog.publishedDay {
                                Text(Strings.Rewards.catalogVersionUpdated(version.text, CardRateText.day(day)))
                            }
                        }
                    }
                }
            }
        }
        .tint(.primary)
        .safeAreaBar(edge: .top, spacing: 0) {
            CatalogFilterBar(filter: $filter, choices: catalog.filterChoices)
        }
        .overlay {
            if sections.isEmpty && !catalog.cards.isEmpty {
                if !filter.isEmpty {
                    ContentUnavailableView {
                        Label(Strings.Rewards.noCardsMatch, systemImage: "line.3.horizontal.decrease.circle")
                    } description: {
                        Text(Strings.Rewards.noCardsMatchDescription)
                    } actions: {
                        Button(Strings.Search.clearFilters) { filter = CatalogFilter() }
                    }
                } else if isSearching {
                    ContentUnavailableView.search(text: searchText)
                }
            }
        }
        .searchable(text: $searchText, prompt: Strings.Rewards.searchCatalog)
    }
}

/// The chips that narrow the catalog cards: a Bank menu, Cash back · Points · Miles, No annual fee and Personal ·
/// Business, each only when the catalog has cards for it (``CatalogFilterChoices``).
private struct CatalogFilterBar: View {
    @Binding var filter: CatalogFilter
    let choices: CatalogFilterChoices

    var body: some View {
        if !choices.isEmpty {
            ScrollView(.horizontal) {
                HStack(spacing: 8) {
                    if !choices.banks.isEmpty {
                        Menu {
                            Picker(Strings.Rewards.bank, selection: $filter.bank) {
                                Text(Strings.Rewards.allBanks).tag(String?.none)
                                ForEach(choices.banks, id: \.self) { bank in
                                    Text(bank).tag(Optional(bank))
                                }
                            }
                        } label: {
                            Label(filter.bank ?? String(localized: Strings.Rewards.bank), systemImage: "chevron.down")
                                .labelStyle(TrailingIconLabelStyle())
                        }
                        .filterChip(isOn: filter.bank != nil)
                    }
                    ForEach(choices.rewardKinds, id: \.self) { kind in
                        toggle(kind.filterTitle, isOn: filter.rewardKind == kind) {
                            filter.rewardKind = filter.rewardKind == kind ? nil : kind
                        }
                    }
                    if choices.offersNoAnnualFee {
                        toggle(Strings.Rewards.noAnnualFee, isOn: filter.noAnnualFee) { filter.noAnnualFee.toggle() }
                    }
                    ForEach(choices.audiences, id: \.self) { audience in
                        toggle(audience.filterTitle, isOn: filter.audience == audience) {
                            filter.audience = filter.audience == audience ? nil : audience
                        }
                    }
                }
                .padding(.horizontal)
                .padding(.vertical, 8)
            }
            .scrollIndicators(.hidden)
        }
    }

    private func toggle(_ title: LocalizedStringResource, isOn: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) { Text(title) }
            .filterChip(isOn: isOn)
            .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

private extension View {
    /// A filter chip: a small capsule, filled with the accent color while its filter is on.
    @ViewBuilder func filterChip(isOn: Bool) -> some View {
        if isOn {
            buttonStyle(.borderedProminent).buttonBorderShape(.capsule).controlSize(.small).tint(.accentColor)
        } else {
            buttonStyle(.bordered).buttonBorderShape(.capsule).controlSize(.small).tint(.secondary)
        }
    }
}

/// A label with its icon after its title, as a menu chip shows its chevron.
private struct TrailingIconLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 4) {
            configuration.title
            configuration.icon.imageScale(.small)
        }
    }
}

extension RewardKind {
    /// How the picker names it: Cash back, Points or Miles.
    var filterTitle: LocalizedStringResource {
        switch self {
        case .cashback: Strings.Rewards.cashBack
        case .points: Strings.Rewards.points
        case .miles: Strings.Rewards.miles
        }
    }
}

extension CardAudience {
    /// How the picker names it: Personal or Business.
    var filterTitle: LocalizedStringResource {
        switch self {
        case .personal: Strings.Rewards.personal
        case .business: Strings.Rewards.business
        }
    }
}

extension CatalogAnnualFee {
    /// How a catalog card's badge and details say it: "$95 annual fee" or No annual fee.
    var title: LocalizedStringResource {
        switch self {
        case .noFee: Strings.Rewards.noAnnualFee
        case .dollars(let fee): Strings.Rewards.annualFee(CardRateText.dollars(fee))
        }
    }
}

/// A bank's section header: its name after a dot in its Bank color.
private struct CatalogBankHeader: View {
    let bank: String
    let color: RGBColor?

    var body: some View {
        HStack(spacing: 6) {
            Circle()
                .fill(color?.color ?? .gray)
                .frame(width: 8, height: 8)
                .accessibilityHidden(true)
            Text(bank)
        }
    }
}

/// One catalog card in the picker: a swatch in its Catalog color, its name, its bank and network (the network only
/// when it isn't the bank's own name), its annual fee or a No annual fee badge, and a Business badge.
private struct CatalogCardRow: View {
    let choice: CatalogCardChoice

    var body: some View {
        HStack(spacing: 12) {
            CatalogCardSwatch(color: choice.color?.color ?? .gray)
            VStack(alignment: .leading, spacing: 3) {
                Text(choice.card.name)
                    .fontWeight(.semibold)
                Text(choice.card.bankAndNetwork)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                CatalogCardBadges(card: choice.card)
            }
        }
    }
}

/// A catalog card's annual fee, or No annual fee in green, then Business for a business card; and, when `showsKind`,
/// Cash back, Points or Miles first.
struct CatalogCardBadges: View {
    let card: CatalogCard
    var showsKind = false

    var body: some View {
        let fee = card.knownAnnualFee
        if showsKind || fee != nil || card.isBusiness {
            HStack(spacing: 6) {
                if showsKind {
                    Text(card.rewardKind.filterTitle)
                        .capsuleBadge(.secondary, on: .secondary)
                }
                switch fee {
                case .noFee?:
                    Text(CatalogAnnualFee.noFee.title)
                        .capsuleBadge(.green, on: .green)
                case let fee?:
                    Text(fee.title)
                        .capsuleBadge(.secondary, on: .secondary)
                case nil:
                    EmptyView()
                }
                if card.isBusiness {
                    Text(Strings.Rewards.business)
                        .capsuleBadge(.indigo, on: .indigo)
                }
            }
        }
    }
}

/// A small card in a credit card's proportions, filled with a Catalog color, with a hairline edge so a white, silver
/// or black card still shows on either background.
struct CatalogCardSwatch: View {
    /// How tall a swatch is in the picker's rows, Custom card's too.
    static let rowHeight: CGFloat = 26

    let color: Color
    var height: CGFloat = rowHeight

    var body: some View {
        let corner = height * 0.15
        RoundedRectangle(cornerRadius: corner)
            .fill(color.gradient)
            .overlay {
                RoundedRectangle(cornerRadius: corner).strokeBorder(.primary.opacity(0.15), lineWidth: 0.5)
            }
            .frame(width: height * CropShape.creditCard.aspect, height: height)
            .accessibilityHidden(true)
    }
}

/// Custom card's swatch: a dashed outline of a card with a plus, lined up with the catalog cards' swatches.
private struct CustomCardSwatch: View {
    var body: some View {
        RoundedRectangle(cornerRadius: 4)
            .strokeBorder(.secondary, style: StrokeStyle(lineWidth: 1, dash: [3, 2]))
            .overlay {
                Image(systemName: "plus")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
            }
            .frame(width: CatalogCardSwatch.rowHeight * CropShape.creditCard.aspect, height: CatalogCardSwatch.rowHeight)
            .accessibilityHidden(true)
    }
}

/// ``CatalogCardSearch`` in a sheet of its own, titled Choose Catalog Card, with Cancel: how a Card that exists is
/// linked or changed to another entry.
struct CatalogCardSearchSheet: View {
    /// What was picked. Picking or cancelling closes the sheet.
    let pick: (CatalogCard) -> Void

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            CatalogCardSearch { entry in
                dismiss()
                if let entry { pick(entry) }
            }
            .navigationTitle(Strings.Rewards.chooseCatalogCard)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(Strings.Common.cancel) { dismiss() }
                }
            }
        }
    }
}

/// A catalog card's name, with its bank, network and annual fee under it, and "No longer in the catalog" for an entry
/// a newer catalog dropped.
struct CatalogCardLabel: View {
    let card: CatalogCard
    var isNoLongerInCatalog = false

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(card.name)
            Text(details)
                .font(.footnote)
                .foregroundStyle(.secondary)
            if isNoLongerInCatalog {
                Text(Strings.Rewards.noLongerInCatalog)
                    .capsuleBadge(.secondary, on: .secondary)
            }
        }
    }

    private var details: String {
        let fee = card.knownAnnualFee.map { String(localized: $0.title) }
        return [card.bankAndNetwork, fee].compactMap(\.self).joined(separator: " · ")
    }
}

extension CatalogCard {
    /// Its bank, then its network when that isn't the bank's own name (American Express is both).
    var bankAndNetwork: String {
        [issuer, network.flatMap { $0 == issuer ? nil : $0 }].compactMap(\.self).joined(separator: " · ")
    }
}
