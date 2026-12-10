import SwiftData
import Testing
@testable import Grosh

/// Searching every transaction away from the screen (``TransactionSearch``) keeps in step with each save of its
/// context: a transaction saved after the first search is found, one moved to Recently Deleted no longer is, and a
/// category renamed finds its transactions by its new name only.
@MainActor
@Suite(.namedInTheLog)
struct TransactionSearchSavesTests {
    private let fixture: TestStore
    private var context: ModelContext { fixture.context }
    private let search: TransactionSearch

    init() throws {
        fixture = try TestStore()
        search = TransactionSearch(fixture.context, pause: .zero, suggester: { nil })
    }

    @discardableResult
    private func record(_ note: String, under category: Grosh.Category? = nil) -> Transaction {
        context.record(
            -10_00, on: CalendarDay(year: 2026, month: 10, day: 1), in: fixture.checking, under: category, note: note
        )
    }

    /// The notes of what `text` finds as typed, once its search has finished.
    private func notes(_ text: String) async throws -> Set<String> {
        await search.search(text)
        let (found, isFinding, _) = search.results(for: TransactionFilter(searchText: text))
        #expect(!isFinding, "searching \(text)")
        let ids = Set(found.filter { $0.match == .exact }.map(\.id))
        // Every transaction, Recently Deleted's too, so one the index wrongly kept would show.
        let all = try context.fetch(FetchDescriptor<Transaction>())
        return Set(all.filter { ids.contains($0.persistentModelID) }.map(\.note))
    }

    @Test func findsATransactionSavedAfterTheFirstSearch() async throws {
        record("zebra")
        try context.save()
        #expect(try await notes("zebra") == ["zebra"])

        record("zebra crossing")
        try context.save()

        #expect(try await notes("zebra") == ["zebra", "zebra crossing"])
    }

    @Test func leavesOutOneMovedToRecentlyDeleted() async throws {
        let quokka = record("quokka")
        try context.save()
        #expect(try await notes("quokka") == ["quokka"])

        try quokka.delete(.onlySelected)

        #expect(try await notes("quokka").isEmpty)
    }

    @Test func findsByACategoryRenamed() async throws {
        let zorbing = context.addCategory("Zorbing")
        record("ride", under: zorbing)
        try context.save()
        #expect(try await notes("zorbing") == ["ride"])

        zorbing.name = "Paragliding"
        try context.save()

        #expect(try await notes("paragliding") == ["ride"])
        #expect(try await notes("zorbing").isEmpty)
    }
}
