import Foundation
import SwiftData

/// Where in a transaction search found what was typed: the texts a person writes about it. Its wallet, Card and the
/// people With it are for the filters to narrow by, not for search. A find in the note counts for more than one in the
/// category's name, which many transactions share.
nonisolated enum SearchField: Int, CaseIterable, Sendable {
    case note, event, category

    var weight: Double {
        switch self {
        case .note: 1
        case .event: 0.9
        case .category: 0.8
        }
    }

    /// Whether every list's row shows this text of a transaction: its note and category do; the Event doesn't, so a
    /// find there needs saying (``SearchHit/foundIn``).
    var isListed: Bool { self != .event }

    /// This text of `transaction`, as typed.
    func text(in transaction: Transaction) -> String {
        switch self {
        case .note: transaction.note
        case .event: transaction.eventName
        case .category: transaction.category?.name ?? ""
        }
    }
}

/// What search reads of one transaction, copied once so a search can run away from the screen without touching the
/// store: its note, Event and category, folded (``SearchText``), and its amount and day.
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

    /// The document of `transaction`.
    init(_ transaction: Transaction) {
        self.init(
            id: transaction.persistentModelID, dayRaw: transaction.dayRaw, amountCents: transaction.amountCents,
            texts: SearchField.allCases.map { ($0, $0.text(in: transaction)) }
        )
    }

    /// The documents of `transactions`.
    static func of(_ transactions: some Sequence<Transaction>) -> [SearchDocument] {
        transactions.map(SearchDocument.init)
    }
}

extension Transaction {
    /// Every transaction outside Recently Deleted (``notDeleted``), with the category search reads from each fetched
    /// with them, rather than one at a time as each document is made.
    static var searched: FetchDescriptor<Transaction> {
        var descriptor = notDeleted
        descriptor.relationshipKeyPathsForPrefetching = [\.category]
        return descriptor
    }
}
