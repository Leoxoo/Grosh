import Foundation
import SwiftData

/// Where in a transaction search found what was typed. A find in the note or the With counts for more than one in the
/// wallet's name, which many transactions share.
nonisolated enum SearchField: Int, CaseIterable, Sendable {
    case note, with, people, event, category, card, bank, wallet

    var weight: Double {
        switch self {
        case .note, .with: 1
        case .people, .event: 0.9
        case .category: 0.8
        case .card, .bank: 0.7
        case .wallet: 0.6
        }
    }
}

/// What search reads of one transaction, copied once so a search can run away from the screen without touching the
/// store: its note, With, people, Event, category, Card, the Card's bank and wallet, folded (``SearchText``), and its
/// amount and day.
nonisolated struct SearchDocument: Sendable, Equatable {
    let id: PersistentIdentifier
    let dayRaw: Int
    let amountCents: Int
    /// The texts it has, in ``SearchField`` order, folded.
    let fields: [Field]

    struct Field: Sendable, Equatable {
        let kind: SearchField
        let text: String
    }

    init(id: PersistentIdentifier, dayRaw: Int, amountCents: Int, texts: [(SearchField, String)]) {
        self.id = id
        self.dayRaw = dayRaw
        self.amountCents = amountCents
        fields = texts.compactMap { kind, text in
            let folded = SearchText.folded(text.trimmingCharacters(in: .whitespacesAndNewlines))
            return folded.isEmpty ? nil : Field(kind: kind, text: folded)
        }
    }

    /// The document of `transaction`. `banks` remembers each Card's bank, read from its catalog entry once.
    init(_ transaction: Transaction, banks: inout [PersistentIdentifier: String]) {
        var texts: [(SearchField, String)] = [
            (.note, transaction.note),
            (.with, transaction.withName),
            (.people, (transaction.people ?? []).map(\.name).joined(separator: ", ")),
            (.event, transaction.eventName),
            (.category, transaction.category?.name ?? ""),
        ]
        if let card = transaction.card {
            texts.append((.card, card.name))
            let id = card.persistentModelID
            if banks[id] == nil { banks[id] = card.lastCatalogEntry?.issuer ?? "" }
            texts.append((.bank, banks[id] ?? ""))
        }
        texts.append((.wallet, transaction.wallet?.name ?? ""))
        self.init(
            id: transaction.persistentModelID, dayRaw: transaction.dayRaw, amountCents: transaction.amountCents,
            texts: texts
        )
    }

    /// The documents of `transactions`.
    static func of(_ transactions: some Sequence<Transaction>) -> [SearchDocument] {
        var banks: [PersistentIdentifier: String] = [:]
        return transactions.map { SearchDocument($0, banks: &banks) }
    }
}
