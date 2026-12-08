import SwiftData
import Testing
@testable import Grosh

/// The search index: how each transaction is found (as typed, a short name, a typo, a related word), what it keeps
/// after a change, and that it never reads a typo into a word that is really there.
@MainActor
@Suite(.namedInTheLog)
struct SearchIndexTests {
    private let fixture: TestStore
    private var context: ModelContext { fixture.context }

    init() throws {
        fixture = try TestStore()
    }

    /// Related words of its own, so the tests don't hang on the language model.
    private struct Related: RelatedWords {
        let words: [String: [String]]

        func related(to word: String) -> [(word: String, distance: Double)] {
            (words[word] ?? []).map { ($0, 0.3) }
        }
    }

    private func record(_ note: String, _ cents: Int = -10_00, day: Int = 1) -> Transaction {
        context.record(cents, on: CalendarDay(year: 2026, month: 10, day: day), in: fixture.checking, note: note)
    }

    /// What Top Matches lists for `text` among `all`, by note.
    private func topMatches(_ text: String, among all: [Transaction], related: [String: [String]] = [:]) -> [String] {
        let found = SearchIndex(SearchDocument.of(all)).hits(for: text, related: Related(words: related))
        return TransactionListing.search(all, filter: TransactionFilter(searchText: text), found: found)
            .topMatches.map(\.note)
    }

    private func found(
        _ text: String, in index: SearchIndex, among transactions: [Transaction],
        related: [String: [String]] = [:]
    ) -> [String: SearchMatch] {
        let notes = Dictionary(uniqueKeysWithValues: transactions.map { ($0.persistentModelID, $0.note) })
        let hits = index.hits(for: text, related: Related(words: related))
        return Dictionary(uniqueKeysWithValues: hits.compactMap { hit in notes[hit.id].map { ($0, hit.match) } })
    }

    @Test func tellsHowEachTransactionWasFound() throws {
        let all = [record("headphones"), record("Bank of America fee"), record("earbuds"), record("groceries")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("headphones", in: index, among: all) == ["headphones": .exact])
        #expect(found("headphnes", in: index, among: all) == ["headphones": .typo])
        #expect(found("bofa", in: index, among: all) == ["Bank of America fee": .shortName])
        #expect(
            found("headphones", in: index, among: all, related: ["headphones": ["earbud"]])
                == ["headphones": .exact, "earbuds": .related]
        )
    }

    @Test func ranksWhatWasTypedAboveWhatWasLooselyFound() throws {
        let all = [record("earbuds"), record("headphones")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))
        let notes = Dictionary(uniqueKeysWithValues: all.map { ($0.persistentModelID, $0.note) })

        let ranked = index.hits(for: "headphones", related: Related(words: ["headphones": ["earbud"]]))

        #expect(ranked.map { notes[$0.id] } == ["headphones", "earbuds"])
    }

    @Test func findsABanksShortNameAsWholeWordsInANote() throws {
        let all = [record("Chase card payment"), record("online purchase")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("jpm", in: index, among: all) == ["Chase card payment": .shortName])
    }

    @Test func neverReadsATypoIntoAWordThatIsThere() throws {
        // "cafe" starts "cafeteria", so it is not a typo of "cake".
        let all = [record("cafeteria"), record("cake")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("cafe", in: index, among: all) == ["cafeteria": .exact])
    }

    @Test func everyWordTypedHasToBeFound() throws {
        let all = [record("coffee with Sam"), record("coffee"), record("lunch with Sam")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("coffee sam", in: index, among: all) == ["coffee with Sam": .exact])
    }

    @Test func findsTheAmount() throws {
        let all = [record("parking", -12_50), record("snacks", -3_00)]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("12.50", in: index, among: all) == ["parking": .exact])
    }

    @Test func topMatchesPutWhatWasTypedAboveANewerLooserFind() throws {
        // Newest first, as the list is.
        let all = [record("earbuds", day: 2), record("headphones", day: 1)]
        try context.save()

        #expect(topMatches("headphones", among: all, related: ["headphones": ["earbud"]]) == ["headphones", "earbuds"])
    }

    @Test func topMatchesStayHiddenWhenTheyWouldRepeatTheListsStart() throws {
        // Newest first, as the list is.
        let all = [record("parking", day: 3), record("lunch", day: 2), record("lunch", day: 1)]
        try context.save()

        // Every one found as typed.
        #expect(topMatches("lunch", among: all).isEmpty)
        // Every one found by the same typo: the best are the newest, as the list by day already shows them.
        #expect(topMatches("lunhc", among: all).isEmpty)
    }

    @Test func keepsInStepWithChangesAndRemovals() throws {
        let tea = record("tea")
        let taxi = record("taxi")
        try context.save()
        let index = SearchIndex(SearchDocument.of([tea, taxi]))

        tea.note = "green tea"
        let updated = index.updating(SearchDocument.of([tea]), removing: [taxi.persistentModelID])

        #expect(found("green", in: updated, among: [tea, taxi]) == ["green tea": .exact])
        #expect(found("taxi", in: updated, among: [tea, taxi]).isEmpty)
        #expect(updated.documents.count == 1)
    }

    @Test func findsAfterChangesWhatIndexingAllAgainWouldFind() throws {
        let all = ["tea", "taxi", "green tea", "Bank of America fee", "lunch with Sam", "parking"].map { record($0) }
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        all[1].note = "taxi to the airport"
        let added = record("airport coffee")
        try context.save()
        let kept = [all[0], all[1], all[3], all[4], all[5], added]
        let updated = index.updating(
            SearchDocument.of([all[1], added]), removing: [all[2].persistentModelID]
        )
        let fresh = SearchIndex(SearchDocument.of(kept))

        for text in ["tea", "airport", "green", "bofa", "sam", "parkng", "lunch", "coffee", "a"] {
            #expect(
                Set(updated.hits(for: text).map(\.id)) == Set(fresh.hits(for: text).map(\.id)), "searching \(text)"
            )
        }
    }
}
