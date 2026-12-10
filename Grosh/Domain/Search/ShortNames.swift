/// The short names people type for banks and card brands, each with the names they stand for, folded as search
/// compares them. A Card's bank, a wallet or a payee named either way is found by both.
nonisolated enum ShortNames {
    /// What each short name stands for.
    static let expansions: [String: [String]] = {
        let groups: [[String]] = [
            ["american express", "amex", "am ex"],
            ["bank of america", "bofa", "boa", "b of a", "bac"],
            ["chase", "jpmorgan chase", "jp morgan", "jpm", "jpmorgan"],
            ["citi", "citibank", "citigroup", "citicorp"],
            ["capital one", "cap one", "capone", "cap1", "c1"],
            ["wells fargo", "wf", "wells"],
            ["navy federal", "navy federal credit union", "nfcu", "navy fed"],
            ["goldman sachs", "goldman", "gs", "marcus"],
            ["us bank", "u.s. bank", "usbank", "usb"],
            ["discover"],
            ["synchrony", "syf"],
            ["usaa"],
            ["pnc", "pnc bank"],
            ["td bank", "td"],
            ["charles schwab", "schwab"],
            ["credit union", "cu"],
        ]
        var expansions: [String: [String]] = [:]
        for group in groups {
            for name in group {
                expansions[name, default: []].append(contentsOf: group.filter { $0 != name })
            }
        }
        return expansions
    }()

    /// The fewest letters a name's initials need to count. Two letters ("ba", "eo") would find many names no one
    /// meant; the banks people do shorten to two ("wf", "td") are in ``expansions``.
    static let shortestInitials = 3

    /// The initials people shorten folded `name` to, of ``shortestInitials`` letters or more: "Blue Cash Preferred"
    /// gives "bcp", and "Bank of America" both "boa" and, leaving out "of", "ba" (too short to count). With `bank`,
    /// the bank's name before it counts too, whole or by its first word: "csp" for Chase's Sapphire Preferred. Search
    /// and the catalog's card search both read initials here.
    static func initials(of name: String, bank: String = "") -> Set<String> {
        let nameWords = SearchText.words(in: name)
        var found = Set(initials(of: nameWords))
        let bankWords = SearchText.words(in: bank)
        if !bankWords.isEmpty {
            found.formUnion(initials(of: bankWords + nameWords))
            found.formUnion(initials(of: Array(bankWords.prefix(1)) + nameWords))
        }
        return found
    }

    private static func initials(of words: [Substring]) -> [String] {
        guard words.count > 1 else { return [] }
        let all = String(words.compactMap(\.first))
        let skipped = String(words.filter { !["of", "the", "and", "&"].contains($0) }.compactMap(\.first))
        return Set([all, skipped]).filter { $0.count >= shortestInitials }.sorted()
    }
}
