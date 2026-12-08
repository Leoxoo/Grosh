import Foundation
import SwiftData

/// How search found a transaction, from the surest to the loosest.
nonisolated enum SearchMatch: Int, Comparable, Sendable {
    /// Through a word close in meaning to what was typed: "earbuds" for "headphones".
    case related
    /// Through a word a letter or two from what was typed: "hedphones" for "headphones".
    case typo
    /// Through a short name for a bank or a name: "BofA" or "boa" for "Bank of America".
    case shortName
    /// The text typed, as typed (case and accents aside), or the amount.
    case exact

    static func < (lhs: SearchMatch, rhs: SearchMatch) -> Bool { lhs.rawValue < rhs.rawValue }
}

/// One transaction a search found: how well it matches, for ranking, and how.
nonisolated struct SearchHit: Sendable, Equatable {
    let id: PersistentIdentifier
    /// Higher is better: 1 for the typed text at the start of a word in the note, less for looser finds.
    let score: Double
    /// The loosest way any of the typed words was found.
    let match: SearchMatch
}

/// Every transaction's ``SearchDocument``, and the words in them, ready to search.
///
/// A search finds every transaction whose texts hold what was typed, scanning all of them, as searching the
/// transactions one by one does, so nothing a plain search would find is missed. Typos, short names and related words
/// only find more. Each space-separated part of what was typed has to be found, in any of the texts; the whole of it
/// read as an amount finds amounts too.
nonisolated struct SearchIndex: Sendable {
    private(set) var documents: [SearchDocument]
    /// Each document's texts joined, to rule out most documents with one look.
    private var joined: [String]
    /// Each word in the documents, and which documents have it.
    private var words: [String: [Int]]
    /// The initials of each name of two or more words (not notes), and which documents have that name.
    private var initials: [String: [Int]]
    /// The words, as arrays of letters, for comparing letter by letter.
    private var wordLetters: [(word: String, letters: [Character])]

    /// Where each document is in `documents`.
    private var positions: [PersistentIdentifier: Int]

    init(_ documents: [SearchDocument]) {
        self.documents = documents
        joined = documents.map(Self.joined)
        positions = Dictionary(documents.enumerated().map { ($1.id, $0) }) { _, last in last }
        words = [:]
        initials = [:]
        for (position, document) in documents.enumerated() {
            let keys = Self.keys(of: document)
            for word in keys.words { words[word, default: []].append(position) }
            for key in keys.initials { initials[key, default: []].append(position) }
        }
        wordLetters = words.keys.map { ($0, Array($0)) }
    }

    /// The index with `changed` documents put in place of the ones with their ids, or added, and `removed` dropped.
    /// Only those documents are looked at again, so a save costs the same however many transactions there are.
    func updating(_ changed: [SearchDocument], removing removed: Set<PersistentIdentifier>) -> SearchIndex {
        var index = self
        var vocabularyChanged = false
        for id in removed {
            if let position = index.positions[id] { index.remove(at: position, vocabularyChanged: &vocabularyChanged) }
        }
        for document in changed {
            if let position = index.positions[document.id] {
                index.unindex(position, vocabularyChanged: &vocabularyChanged)
                index.documents[position] = document
                index.index(position, vocabularyChanged: &vocabularyChanged)
            } else {
                index.documents.append(document)
                index.joined.append("")
                index.positions[document.id] = index.documents.count - 1
                index.index(index.documents.count - 1, vocabularyChanged: &vocabularyChanged)
            }
        }
        if vocabularyChanged { index.wordLetters = index.words.keys.map { ($0, Array($0)) } }
        return index
    }

    private static func joined(_ document: SearchDocument) -> String {
        document.fields.map(\.text).joined(separator: "\n")
    }

    /// The words of a document's texts, and the initials of each of its names of two or more words (not notes).
    private static func keys(of document: SearchDocument) -> (words: Set<String>, initials: Set<String>) {
        var words: Set<String> = []
        var initials: Set<String> = []
        for field in document.fields {
            for word in SearchText.words(in: field.text) { words.insert(String(word)) }
            guard field.kind != .note else { continue }
            for name in field.text.split(separator: ",") {
                initials.formUnion(ShortNames.initials(of: SearchText.words(in: String(name))))
            }
        }
        return (words, initials)
    }

    private mutating func index(_ position: Int, vocabularyChanged: inout Bool) {
        joined[position] = Self.joined(documents[position])
        let keys = Self.keys(of: documents[position])
        for word in keys.words {
            if words[word] == nil { vocabularyChanged = true }
            words[word, default: []].append(position)
        }
        for key in keys.initials { initials[key, default: []].append(position) }
    }

    private mutating func unindex(_ position: Int, vocabularyChanged: inout Bool) {
        let keys = Self.keys(of: documents[position])
        for word in keys.words {
            words[word]?.removeAll { $0 == position }
            if words[word]?.isEmpty == true {
                words[word] = nil
                vocabularyChanged = true
            }
        }
        for key in keys.initials {
            initials[key]?.removeAll { $0 == position }
            if initials[key]?.isEmpty == true { initials[key] = nil }
        }
    }

    /// Drops the document at `position`, moving the last one into its place.
    private mutating func remove(at position: Int, vocabularyChanged: inout Bool) {
        unindex(position, vocabularyChanged: &vocabularyChanged)
        positions[documents[position].id] = nil
        let last = documents.count - 1
        if position != last {
            let keys = Self.keys(of: documents[last])
            for word in keys.words {
                if let found = words[word]?.firstIndex(of: last) { words[word]?[found] = position }
            }
            for key in keys.initials {
                if let found = initials[key]?.firstIndex(of: last) { initials[key]?[found] = position }
            }
            documents[position] = documents[last]
            joined[position] = joined[last]
            positions[documents[position].id] = position
        }
        documents.removeLast()
        joined.removeLast()
    }

    /// What one typed part found in one document: how well, and how.
    private struct Found {
        var strength: Double
        var match: SearchMatch

        mutating func keep(_ other: Found) {
            if other.strength > strength { self = other }
        }
    }

    /// The transactions `text` finds, best first; among equally good ones, the latest first.
    func hits(for text: String, related: (any RelatedWords)? = nil) -> [SearchHit] {
        let typed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let query = SearchText.folded(typed)
        guard !query.isEmpty, !documents.isEmpty else { return [] }

        // The whole of what was typed read as an amount, or as a short name of more than one word.
        let amount = AmountQuery(typed)
        var whole: [Int: Found] = [:]
        if let amount {
            for (position, document) in documents.enumerated() where amount.matches(cents: document.amountCents) {
                whole[position] = Found(strength: 1, match: .exact)
            }
        }
        if query.contains(where: \.isWhitespace), let names = ShortNames.expansions[query] {
            for name in names { find(phrase: name, strength: 0.8, match: .shortName, into: &whole) }
        }

        let terms = SearchText.terms(in: query)
        var found: [Int: [Found]] = [:]
        var first = true
        for term in terms {
            let termFinds = finds(of: term, related: related)
            if first {
                found = termFinds.mapValues { [$0] }
                first = false
            } else {
                found = found.filter { termFinds[$0.key] != nil }
                for (position, find) in termFinds where found[position] != nil { found[position]!.append(find) }
            }
        }

        var scored: [Int: (score: Double, match: SearchMatch)] = [:]
        for (position, finds) in found {
            let strength = finds.map(\.strength).reduce(0, +) / Double(finds.count)
            let phrase = terms.count > 1 && joined[position].contains(query) ? 0.25 : 0
            scored[position] = (strength + phrase, finds.map(\.match).min() ?? .exact)
        }
        for (position, find) in whole where (scored[position]?.score ?? 0) < find.strength {
            scored[position] = (find.strength, find.match)
        }

        return scored
            .sorted { lhs, rhs in
                if lhs.value.score != rhs.value.score { return lhs.value.score > rhs.value.score }
                let (left, right) = (documents[lhs.key].dayRaw, documents[rhs.key].dayRaw)
                return left != right ? left > right : lhs.key < rhs.key
            }
            .map { SearchHit(id: documents[$0.key].id, score: $0.value.score, match: $0.value.match) }
    }

    /// The documents one typed part finds, and how well each.
    private func finds(of term: String, related: (any RelatedWords)?) -> [Int: Found] {
        var found: [Int: Found] = [:]

        // As typed: in the texts, or as an amount.
        for position in joined.indices where joined[position].contains(term) {
            for field in documents[position].fields where field.text.contains(term) {
                let placement = SearchText.placement(of: term, in: field.text)
                found[position, default: Found(strength: 0, match: .exact)]
                    .keep(Found(strength: placement * field.kind.weight, match: .exact))
            }
        }
        if let amount = AmountQuery(term) {
            for (position, document) in documents.enumerated() where amount.matches(cents: document.amountCents) {
                found[position, default: Found(strength: 0, match: .exact)].keep(Found(strength: 1, match: .exact))
            }
        }

        // Looser finds only for letters that start no word in the transactions: those are read as meant.
        let letters = term.allSatisfy(\.isLetter)
        let startsAWord = letters && words.keys.contains { $0.hasPrefix(term) }
        if letters && !startsAWord {
            for name in ShortNames.expansions[term] ?? [] {
                find(phrase: name, strength: 0.8, match: .shortName, into: &found)
            }
            if term.count >= 2 {
                for position in initials[term] ?? [] {
                    found[position, default: Found(strength: 0, match: .shortName)]
                        .keep(Found(strength: 0.75, match: .shortName))
                }
            }
            if term.count >= 4 {
                let typed = Array(term)
                let limit = term.count >= 8 ? 2 : 1
                for (word, wordLetters) in wordLetters {
                    let whole = SearchText.editDistance(typed, wordLetters, limit: limit)
                    let start = wordLetters.count > typed.count
                        ? SearchText.editDistance(typed, Array(wordLetters.prefix(typed.count)), limit: limit) : nil
                    guard let distance = [whole, start].compactMap({ $0 }).min() else { continue }
                    let strength = distance == 1 ? 0.7 : 0.55
                    find(word: word, strength: strength, match: .typo, into: &found)
                }
            }
        }

        // Close in meaning: a shorter form of the word typed ("electric" for "electricity"), and words the system
        // knows to be close, against whole words in the transactions.
        if letters, term.count >= 6 {
            for (word, _) in wordLetters where word.count >= 5 && word.count < term.count
                && Double(word.count) >= Double(term.count) * 0.7 && term.hasPrefix(word) {
                find(word: word, strength: 0.5, match: .related, into: &found)
            }
        }
        if letters, term.count >= 3, let related {
            for (word, distance) in related.related(to: term) {
                let strength = 0.6 * (1 - distance / 2)
                for form in [word, word + "s", word + "es"] where words[form] != nil {
                    find(word: form, strength: strength, match: .related, into: &found)
                }
            }
        }
        return found
    }

    /// Adds the documents that have `word` as a word, at `strength` weighted by the best text it is in.
    private func find(word: String, strength: Double, match: SearchMatch, into found: inout [Int: Found]) {
        for position in words[word] ?? [] {
            let weight = documents[position].fields
                .filter { SearchText.words(in: $0.text).contains { $0 == word } }
                .map(\.kind.weight).max() ?? 0.6
            found[position, default: Found(strength: 0, match: match)]
                .keep(Found(strength: strength * weight, match: match))
        }
    }

    /// Adds the documents that have `phrase` in a name, or as whole words in a note (so "chase" is not found in
    /// "purchase"), at `strength` weighted by that text.
    private func find(phrase: String, strength: Double, match: SearchMatch, into found: inout [Int: Found]) {
        for position in joined.indices where joined[position].contains(phrase) {
            for field in documents[position].fields where field.text.contains(phrase)
                && (field.kind != .note || SearchText.placement(of: phrase, in: field.text) == 1) {
                found[position, default: Found(strength: 0, match: match)]
                    .keep(Found(strength: strength * field.kind.weight, match: match))
            }
        }
    }
}
