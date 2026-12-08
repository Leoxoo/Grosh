import Foundation
import SwiftData
import Testing
@testable import Grosh

/// How well search answers the golden set's questions (``SearchGoldenSet``): it finds every transaction someone is
/// looking for, ranks the best ones first (NDCG at 10), and never finds less than searching each transaction's texts
/// as typed did.
@MainActor
@Suite(.namedInTheLog)
struct SearchQualityTests {
    /// The mean NDCG@10 over the questions that search has to keep reaching. Raise it as search gets better.
    static let leastMeanNDCG = 0.95

    private let golden: SearchGoldenSet
    private let index: SearchIndex

    init() throws {
        golden = try SearchGoldenSet()
        index = SearchIndex(SearchDocument.of(golden.transactions))
    }

    private func keys(_ text: String) -> [String] {
        index.hits(for: text, related: EnglishRelatedWords.shared).compactMap { golden.keys[$0.id] }
    }

    /// Discounted cumulative gain of `grades` in the order given, over the first 10.
    private static func dcg(_ grades: [Int]) -> Double {
        grades.prefix(10).enumerated().reduce(0) { sum, item in
            sum + (pow(2, Double(item.element)) - 1) / log2(Double(item.offset) + 2)
        }
    }

    /// NDCG@10 of `ranked` against `answers`: 1 when the best answers come first in the best order.
    static func ndcg(_ ranked: [String], answers: [String: Int]) -> Double {
        let ideal = dcg(answers.values.sorted(by: >))
        return ideal == 0 ? 1 : dcg(ranked.map { answers[$0] ?? 0 }) / ideal
    }

    @Test func ndcgIsOneForThePerfectOrderAndLessOtherwise() {
        let answers = ["a": 3, "b": 2, "c": 1]
        #expect(Self.ndcg(["a", "b", "c"], answers: answers) == 1)
        #expect(Self.ndcg(["c", "b", "a"], answers: answers) < 1)
        #expect(Self.ndcg(["x", "a", "b", "c"], answers: answers) < 1)
        #expect(Self.ndcg([], answers: answers) == 0)
    }

    @Test func findsEverythingSomeoneIsLookingFor() {
        for question in SearchGoldenSet.questions {
            let found = Set(keys(question.text))
            let missing = question.answers.filter { $0.value == 3 && !found.contains($0.key) }.map(\.key).sorted()
            #expect(missing.isEmpty, "\"\(question.text)\" (\(question.kind)) misses \(missing)")
        }
    }

    @Test func ranksTheBestAnswersFirst() {
        var scores: [(question: SearchGoldenSet.Question, ndcg: Double)] = []
        for question in SearchGoldenSet.questions {
            scores.append((question, Self.ndcg(keys(question.text), answers: question.answers)))
        }
        let mean = scores.map(\.ndcg).reduce(0, +) / Double(scores.count)
        var report = String(format: "SEARCH NDCG@10 mean %.3f over %d questions\n", mean, scores.count)
        for kind in Set(scores.map(\.question.kind)).sorted() {
            let ofKind = scores.filter { $0.question.kind == kind }.map(\.ndcg)
            report += String(format: "  %@: %.3f (%d)\n", kind, ofKind.reduce(0, +) / Double(ofKind.count), ofKind.count)
        }
        for score in scores.sorted(by: { $0.ndcg < $1.ndcg }).prefix(8) {
            report += String(format: "  %.3f  \"%@\"  top: %@\n", score.ndcg, score.question.text,
                             keys(score.question.text).prefix(6).joined(separator: ", "))
        }
        print(report)
        #expect(mean >= Self.leastMeanNDCG, "\(report)")
    }

    /// What searching each transaction's note, With, category and Card name as typed (case and accents aside), or its
    /// amount, found before the index: the index finds all of it and maybe more.
    private func foundAsTyped(_ text: String) -> Set<String> {
        let query = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let amount = AmountQuery(query)
        return Set(golden.transactions.filter { transaction in
            transaction.note.localizedStandardContains(query)
                || transaction.withName.localizedStandardContains(query)
                || transaction.category?.name.localizedStandardContains(query) == true
                || transaction.card?.name.localizedStandardContains(query) == true
                || amount?.matches(cents: transaction.amountCents) == true
        }.compactMap { golden.keys[$0.persistentModelID] })
    }

    @Test func findsAtLeastWhatSearchingAsTypedFinds() {
        let extra = [
            "a", "e", "s", "la", "ca", "Cafe", "CAFÉ", "café", "ß", "brûlée", "Straße", "usb-c", "USB-C cable", "order:",
            "1", "12", "12.", "4.25", "$86.86", "-86.86", "3,200", "with", "for the", "  lunch ", "XM5", "wh-1000",
        ]
        for text in SearchGoldenSet.questions.map(\.text) + extra {
            let missing = foundAsTyped(text).subtracting(keys(text))
            #expect(missing.isEmpty, "\"\(text)\" no longer finds \(missing.sorted())")
        }
    }
}
