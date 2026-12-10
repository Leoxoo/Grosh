import Foundation
import NaturalLanguage
import SwiftData
import Testing
@testable import Grosh

/// How well search answers the golden set's questions (``SearchGoldenSet``): it finds every transaction someone is
/// looking for, ranks the best ones first (NDCG at 10), keeps what answers nothing out (precision), and never finds
/// less than searching each transaction's texts as typed did, even with Show non-exact matches off.
@MainActor
@Suite(.namedInTheLog)
struct SearchQualityTests {
    /// The mean NDCG@10 over the questions that search has to keep reaching. Raise it as search gets better.
    static let leastMeanNDCG = 0.95
    /// The least mean share of the first results that answer the question, as many as it has answers. Raise it as
    /// search gets better.
    static let leastMeanPrecisionAtAnswers = 0.97
    /// The least mean share of all a question's results that answer it. Raise it as search gets better.
    static let leastMeanPrecision = 0.95

    private let golden: SearchGoldenSet
    private let index: SearchIndex

    init() throws {
        golden = try SearchGoldenSet()
        index = SearchIndex(SearchDocument.of(golden.transactions))
    }

    private func keys(_ text: String) -> [String] {
        index.hits(for: text, related: EmbeddingRelatedWords.of(.english)).compactMap { golden.keys[$0.id] }
    }

    /// What `text` finds as typed: what Show non-exact matches turned off lists.
    private func keysAsTyped(_ text: String) -> Set<String> {
        Set(index.hits(for: text, related: EmbeddingRelatedWords.of(.english)).filter { $0.match == .exact }
            .compactMap { golden.keys[$0.id] })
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

    @Test func keepsWhatAnswersNothingOut() {
        var atAnswers: [Double] = []
        var overall: [Double] = []
        var report = ""
        for question in SearchGoldenSet.questions {
            let found = keys(question.text)
            let answering = { (keys: ArraySlice<String>) in
                keys.isEmpty ? 1 : Double(keys.filter { question.answers[$0] != nil }.count) / Double(keys.count)
            }
            atAnswers.append(answering(found.prefix(question.answers.count)))
            overall.append(answering(found[...]))
            let unrelated = found.filter { question.answers[$0] == nil }
            if !unrelated.isEmpty { report += "  \"\(question.text)\" also finds \(unrelated.prefix(6))\n" }
        }
        let meanAtAnswers = atAnswers.reduce(0, +) / Double(atAnswers.count)
        let mean = overall.reduce(0, +) / Double(overall.count)
        report = String(format: "SEARCH precision at answers %.3f, overall %.3f\n", meanAtAnswers, mean) + report
        print(report)
        #expect(meanAtAnswers >= Self.leastMeanPrecisionAtAnswers, "\(report)")
        #expect(mean >= Self.leastMeanPrecision, "\(report)")
    }

    /// What searching each transaction's note, Event and category as typed (case and accents aside), or its
    /// amount, found before the index, text shorter than ``SearchIndex/shortestReadLoosely`` only at the start of a
    /// word: the index finds all of it and maybe more.
    private func foundAsTyped(_ text: String) -> Set<String> {
        let query = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let term = SearchText.folded(query)
        let amount = AmountQuery(query)
        func holds(_ text: String?) -> Bool {
            guard let text, text.localizedStandardContains(query) else { return false }
            return term.count >= SearchIndex.shortestReadLoosely
                || SearchText.placement(of: term, in: SearchText.folded(text)) >= SearchText.wordStart
        }
        return Set(golden.transactions.filter { transaction in
            holds(transaction.note) || holds(transaction.eventName) || holds(transaction.category?.name)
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
            let hidden = foundAsTyped(text).subtracting(keysAsTyped(text))
            #expect(hidden.isEmpty, "\"\(text)\" with Show non-exact matches off no longer lists \(hidden.sorted())")
        }
    }
}
