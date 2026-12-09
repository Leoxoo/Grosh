import Foundation
import Observation
import SwiftData
import SwiftUI

/// Search across every transaction outside Recently Deleted of one model context, run away from the screen so typing
/// never waits for it. The Transactions tab's search and Search share it.
///
/// Its ``SearchIndex`` is read from the store in the background the first time a search asks, then kept in step with
/// each save of the context: a transaction saved, moved to Recently Deleted or removed has its own entry changed, and
/// a rename of a category, Card, wallet or person that transactions are found by reads them all again, in the
/// background too.
@Observable
final class TransactionSearch {
    /// What the last finished search found, and for which text.
    private(set) var found: (text: String, hits: [SearchHit])?

    /// The index, or the work that reads or updates it, each update waiting for the one before.
    @ObservationIgnored private var index: Task<Indexed, Never>?
    /// The text searched last, searched again when the index changes.
    @ObservationIgnored private var text = ""
    /// The search running for the last text typed.
    @ObservationIgnored private var searching: Task<Void, Never>?
    @ObservationIgnored private weak var context: ModelContext?
    @ObservationIgnored private let container: ModelContainer
    @ObservationIgnored nonisolated(unsafe) private var saves: (any NSObjectProtocol)?

    /// The index and the names it found transactions by, to tell when a rename needs it read again.
    nonisolated struct Indexed: Sendable {
        var index: SearchIndex
        var names: [PersistentIdentifier: String]
    }

    /// The context's search, made the first time a screen asks for it.
    static func of(_ context: ModelContext) -> TransactionSearch {
        searches = searches.filter { $0.value.context != nil }
        if let search = searches[ObjectIdentifier(context)], search.context === context { return search }
        let search = TransactionSearch(context)
        searches[ObjectIdentifier(context)] = search
        return search
    }

    private static var searches: [ObjectIdentifier: TransactionSearch] = [:]

    private init(_ context: ModelContext) {
        self.context = context
        container = context.container
        saves = NotificationCenter.default.addObserver(
            forName: ModelContext.didSave, object: context, queue: nil
        ) { [weak self] notification in
            let changes = Changes(notification)
            MainActor.assumeIsolated { self?.apply(changes) }
        }
    }

    deinit {
        if let saves { NotificationCenter.default.removeObserver(saves) }
    }

    /// What was found for `text` once its search has finished; until then, what the text searched before found, or
    /// `nil` before any search has finished.
    func hits(for text: String) -> [SearchHit]? { found?.hits }

    /// Whether the search for `text` has finished, so an empty list means nothing matches.
    func hasFinished(_ text: String) -> Bool { found?.text == text }

    /// Starts reading the index, so it is ready by the first search.
    func prepare() {
        _ = indexed()
    }

    /// `text`, searching each change typed into it, the search before it stopping. A search field binds to it, so the
    /// search starts with each change however many come in one frame, with nothing watching the text.
    func searching(_ text: Binding<String>) -> Binding<String> {
        Binding {
            text.wrappedValue
        } set: { [self] newValue in
            text.wrappedValue = newValue
            searching?.cancel()
            searching = Task { await search(newValue) }
        }
    }

    /// How long typing pauses before what was typed is searched. Letters typed quickly come closer together than this, so
    /// only the text typed before a pause is searched, not each letter on the way to it.
    static let pause = Duration.milliseconds(250)

    /// Searches every transaction for `text` away from the screen, after a ``pause`` in case more is typed, unless the
    /// task it runs in is cancelled first.
    func search(_ text: String) async {
        self.text = text
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        try? await Task.sleep(for: Self.pause)
        guard !Task.isCancelled else { return }
        let indexed = await indexed().value
        let hits = await Self.hits(in: indexed.index, for: text)
        guard !Task.isCancelled, self.text == text else { return }
        found = (text, hits)
    }

    @concurrent
    nonisolated private static func hits(in index: SearchIndex, for text: String) async -> [SearchHit] {
        index.hits(for: text, related: EnglishRelatedWords.shared)
    }

    private func indexed() -> Task<Indexed, Never> {
        if let index { return index }
        let container = self.container
        let reading = Task { await Self.read(container) }
        index = reading
        return reading
    }

    /// Every transaction outside Recently Deleted read into an index, in a context of its own away from the screen.
    @concurrent
    nonisolated private static func read(_ container: ModelContainer) async -> Indexed {
        let context = ModelContext(container)
        let transactions = Log.store.attempt("Reading every transaction for search") {
            try context.fetch(FetchDescriptor<Transaction>(predicate: #Predicate { $0.deletedAt == nil }))
        } ?? []
        var names: [PersistentIdentifier: String] = [:]
        var banks: [PersistentIdentifier: String] = [:]
        let documents = transactions.map { transaction in
            names.merge(Self.names(in: transaction)) { _, new in new }
            return SearchDocument(transaction, banks: &banks)
        }
        return Indexed(index: SearchIndex(documents), names: names)
    }

    @concurrent
    nonisolated private static func update(
        _ indexed: Indexed, with changed: [SearchDocument], removing removed: Set<PersistentIdentifier>,
        names: [PersistentIdentifier: String]
    ) async -> Indexed {
        Indexed(
            index: indexed.index.updating(changed, removing: removed),
            names: indexed.names.merging(names) { _, new in new }
        )
    }

    /// The names `transaction` is found by, by the identifier of the model each belongs to.
    nonisolated private static func names(in transaction: Transaction) -> [PersistentIdentifier: String] {
        var names: [PersistentIdentifier: String] = [:]
        var models: [any PersistentModel] = transaction.people ?? []
        if let category = transaction.category { models.append(category) }
        if let card = transaction.card { models.append(card) }
        if let wallet = transaction.wallet { models.append(wallet) }
        for model in models { names[model.persistentModelID] = name(of: model) }
        return names
    }

    /// The name of a category, Card (with its bank), wallet or person as its transactions are found by, or `nil` for
    /// any other model.
    nonisolated private static func name(of model: any PersistentModel) -> String? {
        switch model {
        case let category as Category: category.name
        case let card as Card: card.name + "\n" + (card.lastCatalogEntry?.issuer ?? "")
        case let wallet as Wallet: wallet.name
        case let person as Person: person.name
        default: nil
        }
    }

    /// The models a save inserted, updated and deleted, by their identifiers.
    nonisolated private struct Changes: @unchecked Sendable {
        let changed: [PersistentIdentifier]
        let deleted: Set<PersistentIdentifier>

        init(_ notification: Notification) {
            func identifiers(_ key: ModelContext.NotificationKey) -> [PersistentIdentifier] {
                notification.userInfo?[key.rawValue] as? [PersistentIdentifier] ?? []
            }
            changed = identifiers(.insertedIdentifiers) + identifiers(.updatedIdentifiers)
            deleted = Set(identifiers(.deletedIdentifiers))
        }
    }

    private static let transactionEntity = Schema.entityName(for: Transaction.self)

    /// Takes in what a save changed, once the index is read: the changed transactions' entries are made again from
    /// this context, which has them in memory, and a rename reads every transaction again. Then the last text is
    /// searched again.
    private func apply(_ changes: Changes) {
        guard let previous = index, let context else { return }
        let container = self.container
        let updating = Task { () -> Indexed in
            let indexed = await previous.value
            let renamed = changes.changed.contains { identifier in
                guard identifier.entityName != Self.transactionEntity, let known = indexed.names[identifier] else {
                    return false
                }
                return Self.name(of: context.model(for: identifier)) != known
            }
            if renamed { return await Self.read(container) }
            var changed: [SearchDocument] = []
            var removed = changes.deleted
            var banks: [PersistentIdentifier: String] = [:]
            var names: [PersistentIdentifier: String] = [:]
            for identifier in changes.changed where identifier.entityName == Self.transactionEntity {
                guard let transaction = context.model(for: identifier) as? Transaction else { continue }
                if transaction.deletedAt != nil {
                    removed.insert(identifier)
                } else {
                    changed.append(SearchDocument(transaction, banks: &banks))
                    names.merge(Self.names(in: transaction)) { _, new in new }
                }
            }
            if changed.isEmpty && removed.isEmpty { return indexed }
            return await Self.update(indexed, with: changed, removing: removed, names: names)
        }
        index = updating
        Task {
            let indexed = await updating.value
            guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
            let searched = text
            let hits = await Self.hits(in: indexed.index, for: searched)
            if searched == text { found = (searched, hits) }
        }
    }
}
