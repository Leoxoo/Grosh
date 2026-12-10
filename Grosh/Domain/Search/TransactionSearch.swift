import Foundation
import NaturalLanguage
import Observation
import SwiftData

/// Search across every transaction outside Recently Deleted of one model context, run away from the screen so typing
/// never waits for it. Search (``TransactionSearchView``), opened from Home and from the Transactions tab, reads it.
///
/// Its ``SearchIndex`` is read from the store in the background the first time a search asks, then kept in step with
/// each save of the context: a transaction saved, moved to Recently Deleted or removed has its own entry changed, and
/// a rename of a category that transactions are found by reads them all again, in the background too. A search field
/// binds to it through ``searching(_:)``.
///
/// Words close in meaning are read in the device's languages and those the notes are written in (``SearchLanguages``).
/// With Search with Apple Intelligence on, each search lists what it finds at once, then asks Apple Intelligence for
/// words for what was typed and lists what those find too (``SearchSuggester``, ADR-0018), while ``results(for:)``
/// says it is still asking.
@Observable
final class TransactionSearch {
    /// What the last finished search found, and for which text.
    private(set) var found: (text: String, hits: [SearchHit])?
    /// The text Apple Intelligence is being asked about, while it is.
    private(set) var asking: String?
    /// How many times what Apple Intelligence's words found has been listed. A list animates as it changes, so what
    /// they add comes in rather than appears.
    private(set) var answers = 0

    /// The index, or the work that reads or updates it, each update waiting for the one before.
    @ObservationIgnored private var index: Task<Indexed, Never>?
    /// The text searched last, searched again when the index changes.
    @ObservationIgnored private var text = ""
    /// The search running for the last text typed.
    @ObservationIgnored private var searching: Task<Void, Never>?
    @ObservationIgnored private weak var context: ModelContext?
    @ObservationIgnored private let container: ModelContainer
    /// How long typing pauses before what was typed is searched. Letters typed quickly come closer together than this,
    /// so only the text typed before a pause is searched, not each letter on the way to it.
    @ObservationIgnored private let pause: Duration
    /// Who to ask for words for what was typed, asked each search so the setting is read as it stands.
    @ObservationIgnored private let suggester: @MainActor () -> (any SearchSuggester)?
    /// What the suggester gave for each text, folded, so a text searched again doesn't ask again.
    @ObservationIgnored private var suggestions: [String: [String]] = [:]
    @ObservationIgnored nonisolated(unsafe) private var saves: (any NSObjectProtocol)?

    /// The index, the names it found transactions by, to tell when a rename needs it read again, and the languages
    /// to read words close in meaning in.
    nonisolated struct Indexed: Sendable {
        var index: SearchIndex
        var names: [PersistentIdentifier: String]
        var languages: [NLLanguage]
    }

    /// The context's search, made the first time a screen asks for it.
    static func of(_ context: ModelContext) -> TransactionSearch {
        if let search = searches[ObjectIdentifier(context)], search.context === context { return search }
        // A search whose context is gone is dropped, and so is one left by a context whose memory is used again.
        searches = searches.filter { $0.value.context != nil }
        let search = TransactionSearch(context)
        searches[ObjectIdentifier(context)] = search
        return search
    }

    private static var searches: [ObjectIdentifier: TransactionSearch] = [:]

    /// A search of `context` of its own; screens share the context's (``of(_:)``).
    init(
        _ context: ModelContext, pause: Duration = .milliseconds(250),
        suggester: @escaping @MainActor () -> (any SearchSuggester)? = AppleIntelligenceSuggester.ifTurnedOn
    ) {
        self.context = context
        self.pause = pause
        self.suggester = suggester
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

    /// What a list searching for `filter`'s text shows: what the last finished search found; whether the search
    /// for this very text is still running, so an empty list doesn't yet mean nothing matches; and whether Apple
    /// Intelligence is still being asked about it, so more may come. While a search runs, what the text typed before
    /// found stays listed, so the list doesn't empty with each letter typed. Nothing while `filter` isn't searching.
    func results(for filter: TransactionFilter) -> (found: [SearchHit], isFinding: Bool, isAsking: Bool) {
        guard filter.isSearching else { return ([], false, false) }
        return (found?.hits ?? [], found?.text != filter.searchText, asking == filter.searchText)
    }

    /// Starts reading the index, so it is ready by the first search, and readies Apple Intelligence when it is on.
    func prepare() {
        _ = indexed()
        suggester()?.prewarm()
    }

    /// Searches `text`, just typed, stopping the search for what was typed before.
    func typed(_ text: String) {
        searching?.cancel()
        searching = Task { await search(text) }
    }

    /// Searches every transaction for `text` away from the screen, after a pause in case more is typed, unless the
    /// task it runs in is cancelled first.
    func search(_ text: String) async {
        self.text = text
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        if pause > .zero { try? await Task.sleep(for: pause) }
        guard !Task.isCancelled else { return }
        let indexed = await indexed().value
        let key = Self.key(text)
        let known = suggestions[key]
        let hits = await Self.hits(in: indexed, for: text, suggested: known ?? [])
        guard !Task.isCancelled, self.text == text else { return }
        found = (text, hits)

        // What Apple Intelligence suggests comes after, as it takes longer: the list shows what was found without it
        // meanwhile. Too few letters mean nothing to ask about.
        guard known == nil, key.filter(\.isLetter).count >= SearchIndex.shortestReadLoosely,
              let suggester = suggester() else {
            asking = nil
            return
        }
        asking = text
        let words = await suggester.suggestions(for: text, languages: indexed.languages)
        // A newer search, which cancelled this one, says whether it is asking.
        guard !Task.isCancelled else { return }
        suggestions[key] = words
        guard !words.isEmpty, self.text == text else {
            if self.text == text { asking = nil }
            return
        }
        let more = await Self.hits(in: indexed, for: text, suggested: words)
        guard !Task.isCancelled, self.text == text else { return }
        found = (text, more)
        asking = nil
        answers += 1
    }

    /// `text` as the suggestions for it are remembered by.
    private static func key(_ text: String) -> String {
        SearchText.folded(text.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    @concurrent
    nonisolated private static func hits(in indexed: Indexed, for text: String, suggested: [String]) async -> [SearchHit] {
        Signpost.interval("Search") {
            indexed.index.hits(
                for: text, related: MultilingualRelatedWords(languages: indexed.languages), suggested: suggested
            )
        }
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
            try context.fetch(Transaction.searched)
        } ?? []
        var names: [PersistentIdentifier: String] = [:]
        let documents = transactions.map { transaction in
            names.merge(Self.names(in: transaction)) { _, new in new }
            return SearchDocument(transaction)
        }
        return Indexed(
            index: SearchIndex(documents), names: names, languages: SearchLanguages.of(notes: transactions.map(\.note))
        )
    }

    @concurrent
    nonisolated private static func update(
        _ indexed: Indexed, with changed: [SearchDocument], removing removed: Set<PersistentIdentifier>,
        names: [PersistentIdentifier: String]
    ) async -> Indexed {
        Indexed(
            index: indexed.index.updating(changed, removing: removed),
            names: indexed.names.merging(names) { _, new in new },
            languages: indexed.languages
        )
    }

    /// The names `transaction` is found by, by the identifier of the model each belongs to: its category's.
    nonisolated private static func names(in transaction: Transaction) -> [PersistentIdentifier: String] {
        guard let category = transaction.category else { return [:] }
        return [category.persistentModelID: category.name]
    }

    /// The name of a category as its transactions are found by, or `nil` for any other model.
    nonisolated private static func name(of model: any PersistentModel) -> String? {
        (model as? Category)?.name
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
            var names: [PersistentIdentifier: String] = [:]
            for identifier in changes.changed where identifier.entityName == Self.transactionEntity {
                guard let transaction = context.model(for: identifier) as? Transaction else { continue }
                if transaction.deletedAt != nil {
                    removed.insert(identifier)
                } else {
                    changed.append(SearchDocument(transaction))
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
            let hits = await Self.hits(in: indexed, for: searched, suggested: suggestions[Self.key(searched)] ?? [])
            if searched == text { found = (searched, hits) }
        }
    }
}
