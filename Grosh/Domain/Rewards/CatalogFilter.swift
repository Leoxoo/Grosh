import Foundation

/// What choosing a catalog card narrows the list to, besides the search: a bank, a reward kind, no annual fee, and
/// personal or business cards. Every choice made must hold (AND). It starts empty each time the picker opens.
nonisolated struct CatalogFilter: Equatable, Sendable {
    var bank: String?
    var rewardKind: RewardKind?
    var noAnnualFee = false
    /// `true` for business cards only, `false` for personal cards only, `nil` for both.
    var isBusiness: Bool?

    /// Whether nothing is chosen, so every card shows.
    var isEmpty: Bool { self == CatalogFilter() }

    func matches(_ card: CatalogCard) -> Bool {
        (bank == nil || card.issuer == bank)
            && (rewardKind == nil || card.rewardKind == rewardKind)
            && (!noAnnualFee || card.hasNoAnnualFee)
            && (isBusiness == nil || card.isBusiness == isBusiness)
    }
}

nonisolated extension CatalogCard {
    /// Whether the bank says it has no annual fee. A card whose fee the catalog doesn't know isn't counted as free.
    var hasNoAnnualFee: Bool { annualFee == 0 }
}

/// The choices a ``CatalogFilter`` offers for a catalog: only those that would narrow it, each matching some cards but
/// not all, so a catalog with no miles cards offers no Miles and one with only personal cards offers neither Personal
/// nor Business.
nonisolated struct CatalogFilterChoices: Equatable, Sendable {
    /// The banks that have cards, by name. Offered once there are two.
    var banks: [String]
    var rewardKinds: [RewardKind]
    var offersNoAnnualFee: Bool
    var offersPersonalOrBusiness: Bool

    init(_ cards: [CatalogCard]) {
        func narrows(_ matches: (CatalogCard) -> Bool) -> Bool {
            cards.contains(where: matches) && !cards.allSatisfy(matches)
        }
        let banks = Set(cards.map(\.issuer)).sorted()
        self.banks = banks.count > 1 ? banks : []
        rewardKinds = [RewardKind.cashback, .points, .miles].filter { kind in narrows { $0.rewardKind == kind } }
        offersNoAnnualFee = narrows(\.hasNoAnnualFee)
        offersPersonalOrBusiness = narrows(\.isBusiness)
    }

    /// Whether there is any choice at all to offer.
    var isEmpty: Bool { banks.isEmpty && rewardKinds.isEmpty && !offersNoAnnualFee && !offersPersonalOrBusiness }
}

/// One bank's cards in the list of catalog cards, in name order.
nonisolated struct CatalogBankSection: Identifiable, Sendable {
    var bank: String
    var cards: [CatalogCard]

    var id: String { bank }
}

nonisolated extension RewardsCatalog {
    /// The cards `text` finds (``search(_:)``) that `filter` lets through, a section per bank, banks in name order.
    func sections(matching text: String, filter: CatalogFilter) -> [CatalogBankSection] {
        var sections: [CatalogBankSection] = []
        for card in search(text) where filter.matches(card) {
            if sections.last?.bank == card.issuer {
                sections[sections.count - 1].cards.append(card)
            } else {
                sections.append(CatalogBankSection(bank: card.issuer, cards: [card]))
            }
        }
        return sections
    }
}
