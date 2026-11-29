import Foundation

/// Who a catalog card is for: a person, or a business.
nonisolated enum CardAudience: Hashable, Sendable {
    case personal, business
}

/// What a catalog card's annual fee is, when the catalog knows it.
nonisolated enum CatalogAnnualFee: Equatable, Sendable {
    /// The bank says it has none.
    case noFee
    /// In dollars a year.
    case dollars(Double)
}

/// What choosing a catalog card narrows the list to, besides the search: a bank, a reward kind, no annual fee, and
/// personal or business cards. Every choice made must hold (AND). It starts empty each time the picker opens.
nonisolated struct CatalogFilter: Equatable, Sendable {
    var bank: String?
    var rewardKind: RewardKind?
    var noAnnualFee = false
    /// Personal or business cards only, or `nil` for both.
    var audience: CardAudience?

    /// Whether nothing is chosen, so every card shows.
    var isEmpty: Bool { self == CatalogFilter() }

    func matches(_ card: CatalogCard) -> Bool {
        (bank == nil || card.issuer == bank)
            && (rewardKind == nil || card.rewardKind == rewardKind)
            && (!noAnnualFee || card.hasNoAnnualFee)
            && (audience == nil || card.audience == audience)
    }
}

nonisolated extension CatalogCard {
    /// Its annual fee, or `nil` when the catalog doesn't know it: the one rule for what its badge and its details say.
    var knownAnnualFee: CatalogAnnualFee? {
        annualFee.map { $0 > 0 ? .dollars($0) : .noFee }
    }

    /// Whether the bank says it has no annual fee. A card whose fee the catalog doesn't know isn't counted as free.
    var hasNoAnnualFee: Bool { knownAnnualFee == .noFee }

    var audience: CardAudience { isBusiness ? .business : .personal }
}

/// The choices a ``CatalogFilter`` offers for a catalog: each one the catalog has cards for, so a catalog with no miles
/// cards offers no Miles, and one with only personal cards offers Personal but not Business.
nonisolated struct CatalogFilterChoices: Equatable, Sendable {
    /// The banks that have cards, by name.
    var banks: [String]
    var rewardKinds: [RewardKind]
    var offersNoAnnualFee: Bool
    var audiences: [CardAudience]

    init(_ cards: [CatalogCard]) {
        banks = Set(cards.map(\.issuer)).sorted()
        rewardKinds = [RewardKind.cashback, .points, .miles].filter { kind in cards.contains { $0.rewardKind == kind } }
        offersNoAnnualFee = cards.contains(where: \.hasNoAnnualFee)
        audiences = [CardAudience.personal, .business].filter { audience in cards.contains { $0.audience == audience } }
    }

    /// Whether there is any choice at all to offer: none for a catalog without cards.
    var isEmpty: Bool { banks.isEmpty && rewardKinds.isEmpty && !offersNoAnnualFee && audiences.isEmpty }
}

/// A catalog card as the picker lists it, with its Catalog color (``RewardsCatalog/catalogColor(of:)``) worked out
/// once for the list.
nonisolated struct CatalogCardChoice: Identifiable, Hashable, Sendable {
    var card: CatalogCard
    var color: RGBColor?

    var id: String { card.id }
}

/// One bank's cards in the list of catalog cards, in name order, with the bank's Bank color.
nonisolated struct CatalogBankSection: Identifiable, Sendable {
    var bank: String
    var color: RGBColor?
    var cards: [CatalogCardChoice]

    var id: String { bank }
}

nonisolated extension RewardsCatalog {
    /// The cards `text` finds (``search(_:)``) that `filter` lets through, a section per bank, banks in name order.
    func sections(matching text: String, filter: CatalogFilter) -> [CatalogBankSection] {
        var sections: [CatalogBankSection] = []
        for card in search(text) where filter.matches(card) {
            if sections.last?.bank != card.issuer {
                sections.append(CatalogBankSection(bank: card.issuer, color: bankColor(card.issuer), cards: []))
            }
            sections[sections.count - 1].cards.append(CatalogCardChoice(card: card, color: catalogColor(of: card)))
        }
        return sections
    }
}
