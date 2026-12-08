import Foundation
import NaturalLanguage

/// Words that mean something close to a word: "earbuds" and "headset" for "headphones". Search uses them to find
/// transactions worded differently from what was typed.
nonisolated protocol RelatedWords: Sendable {
    /// The words close in meaning to folded `word`, each with how far it is, from 0 (the same) up: closest first.
    func related(to word: String) -> [(word: String, distance: Double)]
}

/// Related English words from the meanings built into the system, on the device and without a network. It reads
/// them once, the first time a search asks, and remembers each word's answer.
nonisolated final class EnglishRelatedWords: RelatedWords, @unchecked Sendable {
    static let shared = EnglishRelatedWords()

    /// How far a word may be and still count as related: "earbud" is 0.65 from "headphones", "pizza" 1.33.
    static let farthest = 0.85

    private let lock = NSLock()
    private var embedding: NLEmbedding??
    private var answers: [String: [(word: String, distance: Double)]] = [:]

    func related(to word: String) -> [(word: String, distance: Double)] {
        lock.lock()
        defer { lock.unlock() }
        if let known = answers[word] { return known }
        if embedding == nil { embedding = .some(NLEmbedding.wordEmbedding(for: .english)) }
        let found = (embedding ?? nil)?
            .neighbors(for: word, maximumCount: 30, distanceType: .cosine)
            .filter { $0.1 <= Self.farthest }
            .map { (word: SearchText.folded($0.0), distance: $0.1) } ?? []
        answers[word] = found
        return found
    }
}
