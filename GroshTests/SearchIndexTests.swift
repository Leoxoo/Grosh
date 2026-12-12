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

    @Test func listsOnlyWhatWasTypedWithNonExactMatchesOff() throws {
        let all = [record("earbuds", day: 2), record("headphones", day: 1)]
        try context.save()
        let related = Related(words: ["headphones": ["earbud"]])
        let found = SearchIndex(SearchDocument.of(all)).hits(for: "headphones", related: related)
        let filter = TransactionFilter(searchText: "headphones")

        let typed = TransactionListing.search(all, filter: filter, found: found, showsNonExact: false)
        let everything = TransactionListing.search(all, filter: filter, found: found)

        #expect(typed.transactions.map(\.note) == ["headphones"])
        #expect(typed.nonExactMatches == 1)
        #expect(everything.transactions.map(\.note) == ["earbuds", "headphones"])
        #expect(everything.nonExactMatches == 1)
    }

    @Test func offersNonExactMatchesWhenNothingHoldsWhatWasTyped() throws {
        let all = [record("headphones")]
        try context.save()
        let found = SearchIndex(SearchDocument.of(all)).hits(for: "headphnes")
        let filter = TransactionFilter(searchText: "headphnes")

        let typed = TransactionListing.search(all, filter: filter, found: found, showsNonExact: false)
        let everything = TransactionListing.search(all, filter: filter, found: found)

        #expect(typed.transactions.isEmpty)
        #expect(typed.nonExactMatches == 1)
        #expect(everything.transactions.map(\.note) == ["headphones"])
        #expect(everything.nonExactMatches == 1)
    }

    @Test func staysFoundAsTypedWhenALooserFindIsStronger() throws {
        // "heck" is partway into the Event's name, and a letter from "hack", a stronger find. As typed, it is still
        // there with Show non-exact matches off.
        let hack = record("hack")
        hack.eventName = "Checkmate"
        try context.save()
        let found = SearchIndex(SearchDocument.of([hack])).hits(for: "heck")
        let filter = TransactionFilter(searchText: "heck")

        #expect(found.map(\.match) == [.exact])
        #expect(TransactionListing.search([hack], filter: filter, found: found, showsNonExact: false).transactions == [hack])
    }

    @Test func neverReadsATypoIntoAWordWithAnotherFirstLetter() throws {
        let all = [record("tent"), record("cent"), record("headphones")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("rent", in: index, among: all).isEmpty)
        // The first two letters swapped is still a typo.
        #expect(found("ehadphones", in: index, among: all) == ["headphones": .typo])
    }

    @Test func findsANameByThreeInitialsOrMoreButNotTwo() throws {
        let museum = record("museum")
        museum.eventName = "Every Other Outing"
        let all = [museum]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("eoo", in: index, among: all) == ["museum": .shortName])
        #expect(found("eo", in: index, among: all).isEmpty)
    }

    @Test func findsAShortNameWithDigits() throws {
        let all = [record("Capital One interest", 5_00)]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("c1", in: index, among: all) == ["Capital One interest": .shortName])
        #expect(found("cap1", in: index, among: all) == ["Capital One interest": .shortName])
    }

    @Test func findsFewerThanThreeLettersOnlyAtTheStartOfAWord() throws {
        let all = [record("gift"), record("shopping"), record("lunch")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("g", in: index, among: all) == ["gift": .exact])
        #expect(found("ng", in: index, among: all).isEmpty)
        #expect(found("ing", in: index, among: all) == ["shopping": .exact])
    }

    @Test func leavesTheWalletCardAndPeopleToTheFilters() throws {
        let savings = context.addWallet("Savings")
        let card = Card(name: "Sapphire", kind: .credit, payingWallet: savings)
        context.insert(card)
        let lunch = context.record(-10_00, on: CalendarDay(year: 2026, month: 10, day: 1), in: savings, card: card, note: "lunch")
        lunch.setPeople([try context.person("Anna")])
        let all = [lunch]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))

        #expect(found("savings", in: index, among: all).isEmpty)
        #expect(found("sapphire", in: index, among: all).isEmpty)
        #expect(found("anna", in: index, among: all).isEmpty)
        #expect(found("lunch", in: index, among: all) == ["lunch": .exact])
    }

    @Test func saysWhenWhatWasTypedWasFoundOnlyInTheEvent() throws {
        let all = [record("lunch"), record("paris museum"), record("taxi", -12_34)]
        all[0].eventName = "Paris trip"
        all[2].eventName = "Paris trip"
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))
        let notes = Dictionary(uniqueKeysWithValues: all.map { ($0.persistentModelID, $0.note) })
        func foundIn(_ text: String) -> [String: SearchField?] {
            Dictionary(uniqueKeysWithValues: index.hits(for: text).compactMap { hit in
                notes[hit.id].map { ($0, hit.foundIn) }
            })
        }

        #expect(foundIn("paris") == ["lunch": .event, "paris museum": nil, "taxi": .event])
        #expect(foundIn("paris lunch") == ["lunch": .event])
        #expect(foundIn("12.34") == ["taxi": nil])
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
