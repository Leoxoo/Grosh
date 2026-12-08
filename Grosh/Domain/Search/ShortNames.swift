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

    /// The first letters of the words of a name, as people shorten it: "Bank of America" gives "boa" and "ba".
    static func initials(of words: [Substring]) -> [String] {
        guard words.count > 1 else { return [] }
        let all = String(words.compactMap(\.first))
        let skipped = String(words.filter { !["of", "the", "and", "&"].contains($0) }.compactMap(\.first))
        return all == skipped ? [all] : [all, skipped]
    }
}
