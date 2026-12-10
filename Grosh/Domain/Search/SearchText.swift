import Foundation

/// Text as search compares it: case, accents and full-width letters set aside, so "Café", "CAFE" and "ｃａｆｅ" read
/// the same.
nonisolated enum SearchText {
    /// `text` folded for comparing.
    static func folded(_ text: String) -> String {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil)
    }

    /// The words of folded `text`: its runs of letters and digits.
    static func words(in text: String) -> [Substring] {
        text.split { !$0.isLetter && !$0.isNumber }
    }

    /// The terms of a folded query: its parts between spaces, each kept whole, so "12.50" stays one amount.
    static func terms(in query: String) -> [String] {
        var seen = Set<String>()
        return query.split(whereSeparator: \.isWhitespace).map(String.init).filter { seen.insert($0).inserted }
    }

    /// The ``placement(of:in:)`` of a whole word.
    static let wholeWord = 1.0
    /// The ``placement(of:in:)`` at the start of a longer word.
    static let wordStart = 0.9
    /// The ``placement(of:in:)`` partway into a word.
    static let insideAWord = 0.75

    /// How squarely `term` sits where it is found in `text`: ``wholeWord``, ``wordStart`` or ``insideAWord``, or 0
    /// when `text` doesn't hold it. The best place counts.
    static func placement(of term: String, in text: String) -> Double {
        var best = 0.0
        var searchStart = text.startIndex
        while best < wholeWord, let found = text.range(of: term, range: searchStart..<text.endIndex) {
            let starts = found.lowerBound == text.startIndex || !isWordCharacter(text[text.index(before: found.lowerBound)])
            let ends = found.upperBound == text.endIndex || !isWordCharacter(text[found.upperBound])
            best = max(best, starts ? (ends ? wholeWord : wordStart) : insideAWord)
            searchStart = text.index(after: found.lowerBound)
        }
        return best
    }

    private static func isWordCharacter(_ character: Character) -> Bool {
        character.isLetter || character.isNumber
    }

    /// Whether `typed` could be a typo of `word`: people rarely get a word's first letter wrong, so a word with
    /// another first letter is not one ("tent" is not read for "rent"), unless the first two letters were swapped
    /// ("ehadphones").
    static func couldBeATypo(of word: [Character], typed: [Character]) -> Bool {
        guard let first = typed.first, let wordFirst = word.first else { return false }
        if first == wordFirst { return true }
        return typed.count > 1 && word.count > 1 && typed[0] == word[1] && typed[1] == word[0]
    }

    /// The fewest single-letter changes, swaps of neighbours included, that turn `a` into `b`, or `nil` once that is
    /// more than `limit`.
    static func editDistance(_ a: [Character], _ b: [Character], limit: Int) -> Int? {
        if abs(a.count - b.count) > limit { return nil }
        if a.isEmpty || b.isEmpty { return max(a.count, b.count) <= limit ? max(a.count, b.count) : nil }
        var beforeLast = [Int](repeating: 0, count: b.count + 1)
        var last = Array(0...b.count)
        var current = [Int](repeating: 0, count: b.count + 1)
        for i in 1...a.count {
            current[0] = i
            var rowBest = current[0]
            for j in 1...b.count {
                let cost = a[i - 1] == b[j - 1] ? 0 : 1
                var value = min(last[j] + 1, current[j - 1] + 1, last[j - 1] + cost)
                if i > 1, j > 1, a[i - 1] == b[j - 2], a[i - 2] == b[j - 1] {
                    value = min(value, beforeLast[j - 2] + 1)
                }
                current[j] = value
                rowBest = min(rowBest, value)
            }
            if rowBest > limit { return nil }
            (beforeLast, last, current) = (last, current, beforeLast)
        }
        return last[b.count] <= limit ? last[b.count] : nil
    }
}
