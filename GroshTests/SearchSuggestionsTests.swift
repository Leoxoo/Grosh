import Foundation
import NaturalLanguage
import SwiftData
import Testing
@testable import Grosh

/// Search with Apple Intelligence (``SearchSuggester``): the words it suggests find transactions worded differently,
/// as non-exact matches listed after what was found without them; each text is asked about once; and with the setting
/// off nothing is asked. A suggester of its own stands in for the model, which the tests can't count on.
@MainActor
@Suite(.namedInTheLog)
struct SearchSuggestionsTests {
    private let fixture: TestStore
    private var context: ModelContext { fixture.context }

    init() throws {
        fixture = try TestStore()
    }

    /// Gives the words it was made with for each query, and remembers what it was asked.
    nonisolated private final class Suggester: SearchSuggester, @unchecked Sendable {
        let words: [String: [String]]
        private let lock = NSLock()
        private var asked: [(query: String, languages: [NLLanguage])] = []

        init(_ words: [String: [String]]) {
            self.words = words
        }

        var questions: [(query: String, languages: [NLLanguage])] {
            lock.withLock { asked }
        }

        func suggestions(for query: String, languages: [NLLanguage]) async -> [String] {
            lock.withLock { asked.append((query, languages)) }
            return words[query] ?? []
        }
    }

    @discardableResult
    private func record(_ note: String) -> Transaction {
        context.record(-5_00, on: CalendarDay(year: 2026, month: 10, day: 1), in: fixture.checking, note: note)
    }

    /// The notes `search` found for `text` once its search has finished, with how each was found.
    private func found(_ text: String, by search: TransactionSearch) async throws -> [String: SearchMatch] {
        await search.search(text)
        let (found, isFinding, _) = search.results(for: TransactionFilter(searchText: text))
        #expect(!isFinding)
        let notes = Dictionary(
            uniqueKeysWithValues: try context.fetch(Transaction.notDeleted).map { ($0.persistentModelID, $0.note) }
        )
        return Dictionary(uniqueKeysWithValues: found.compactMap { hit in notes[hit.id].map { ($0, hit.match) } })
    }

    @Test func suggestedWordsFindTransactionsWordedDifferently() async throws {
        record("coffee beans")
        record("Oat latte")
        record("Café con leche")
        record("bus ticket")
        try context.save()
        let suggester = Suggester(["coffee": ["latte", "cafe con leche"]])
        let search = TransactionSearch(context, pause: .zero, suggester: { suggester })

        let found = try await found("coffee", by: search)

        #expect(found["coffee beans"] == .exact)
        #expect(found["Oat latte"] == .related)
        #expect(found["Café con leche"] == .related)
        #expect(found["bus ticket"] == nil)
    }

    @Test func asksAboutEachTextOnceInTheNotesLanguages() async throws {
        for note in ["Café con leche en el centro", "Pan y leche para la semana", "Cena con amigos en casa"] {
            for _ in 0..<SearchLanguages.notesPerSample { record(note) }
        }
        try context.save()
        let suggester = Suggester([:])
        let search = TransactionSearch(context, pause: .zero, suggester: { suggester })

        await search.search("leche")
        await search.search("leche")

        #expect(suggester.questions.map(\.query) == ["leche"])
        #expect(suggester.questions.first?.languages.contains(.spanish) == true)
    }

    @Test func asksNothingWithTheSettingOff() async throws {
        record("quokka")
        try context.save()
        let suggester = Suggester(["zebra": ["quokka"]])
        let on = TransactionSearch(context, pause: .zero, suggester: { suggester })
        let off = TransactionSearch(context, pause: .zero, suggester: { nil })

        #expect(try await found("zebra", by: on)["quokka"] == .related)
        #expect(try await found("zebra", by: off)["quokka"] == nil)
    }

    @Test func asksNothingAboutFewerThanThreeLetters() async throws {
        record("gold")
        try context.save()
        let suggester = Suggester(["go": ["gold"], "12": ["gold"]])
        let search = TransactionSearch(context, pause: .zero, suggester: { suggester })

        await search.search("go")
        await search.search("12")

        #expect(suggester.questions.isEmpty)
    }

    /// Reads whether the search says it is asking, from inside the suggester, while it is being asked.
    @MainActor private final class Peek {
        weak var search: TransactionSearch?
        var asking: Bool?

        func look(_ text: String) {
            asking = search?.results(for: TransactionFilter(searchText: text)).isAsking
        }
    }

    nonisolated private struct Peeking: SearchSuggester {
        let peek: Peek

        func suggestions(for query: String, languages: [NLLanguage]) async -> [String] {
            await peek.look(query)
            return ["latte"]
        }
    }

    @Test func saysItIsAskingUntilTheAnswerIsListed() async throws {
        record("coffee beans")
        record("Oat latte")
        try context.save()
        let peek = Peek()
        let search = TransactionSearch(context, pause: .zero, suggester: { Peeking(peek: peek) })
        peek.search = search

        await search.search("coffee")

        #expect(peek.asking == true)
        #expect(search.results(for: TransactionFilter(searchText: "coffee")).isAsking == false)
        #expect(search.answers == 1)
        #expect(search.results(for: TransactionFilter(searchText: "coffee")).found.count == 2)
    }

    @Test func aSuggestedWordFindsOnlyWholeWordsAndTheirPlurals() throws {
        let all = [record("latte"), record("lattes"), record("palatte knife")]
        try context.save()
        let index = SearchIndex(SearchDocument.of(all))
        let notes = Dictionary(uniqueKeysWithValues: all.map { ($0.persistentModelID, $0.note) })

        let found = index.hits(for: "coffee", suggested: ["latte"]).compactMap { notes[$0.id] }

        #expect(Set(found) == ["latte", "lattes"])
    }

    @Test func readsTheLanguagesTheNotesAreWrittenIn() {
        let spanish = Array(repeating: "Café con leche y pan en la panadería", count: 200)
        let english = Array(repeating: "Coffee and bread at the bakery", count: 200)

        #expect(SearchLanguages.written(in: spanish + english).contains(.spanish))
        #expect(SearchLanguages.written(in: spanish + english).contains(.english))
        #expect(SearchLanguages.of(notes: english).first == SearchLanguages.device.first)
    }

    @Test func keepsTheClosestAnswerOfEachLanguage() {
        nonisolated struct Fixed: RelatedWords {
            let answers: [(word: String, distance: Double)]
            func related(to word: String) -> [(word: String, distance: Double)] { answers }
        }
        let words = MultilingualRelatedWords([
            Fixed(answers: [("latte", 0.5), ("tea", 0.8)]),
            Fixed(answers: [("cafe", 0.3), ("latte", 0.4)]),
        ])

        #expect(words.related(to: "coffee").map(\.word) == ["cafe", "latte", "tea"])
        #expect(words.related(to: "coffee").first { $0.word == "latte" }?.distance == 0.4)
    }
}
