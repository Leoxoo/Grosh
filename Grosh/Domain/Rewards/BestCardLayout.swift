import Foundation

/// How many columns Best Card's tiles sit in: Customize → Layout. One column shows each as a row.
nonisolated enum BestCardColumns: Int, CaseIterable, Hashable, Sendable {
    case one = 1, two, three

    var count: Int { rawValue }
}

/// Which Reward categories Best Card shows as tiles, and in what order: Customize → Choose Reward Categories and
/// Reorder Reward Categories.
nonisolated struct BestCardLayout: Codable, Equatable, Sendable {
    /// Every Reward category as the user last arranged them, shown or not, by id.
    var order: [String]
    /// The ones whose tile is not shown, by id.
    var hidden: [String]

    /// The Reward categories shown before the user customizes, the ones most purchases count as, in this order.
    static let starter = ["dining", "groceries", "gas", "travel", "online-shopping", "streaming", "drugstores", "transit"]

    /// The layout before the user customizes: the starter tiles, then the user's own Reward categories, then
    /// Everything else; the rest are hidden, in list order after them.
    static func starting(_ listed: [RewardCategory]) -> BestCardLayout {
        let ids = listed.map(\.id)
        let shown = starter.filter(ids.contains) + listed.filter(\.isOwn).map(\.id) + [RewardCategory.everythingElse.id]
        let rest = ids.filter { !shown.contains($0) }
        return BestCardLayout(order: shown + rest, hidden: rest)
    }

    /// The layout kept as `stored` (``stored``), or the starting one when nothing is kept or it can't be read.
    static func read(_ stored: String, listed: [RewardCategory]) -> BestCardLayout {
        guard let data = stored.data(using: .utf8), let layout = try? JSONDecoder().decode(Self.self, from: data) else {
            return starting(listed)
        }
        return layout
    }

    /// The layout as the app keeps it in `UserDefaults`, as JSON.
    var stored: String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return (try? encoder.encode(self)).flatMap { String(data: $0, encoding: .utf8) } ?? ""
    }

    /// Every Reward category in `listed` in the user's order, each with whether its tile is shown. Ones added since the
    /// user arranged them come last, shown; ones that no longer exist are left out.
    func arranged(_ listed: [RewardCategory]) -> [(reward: RewardCategory, isShown: Bool)] {
        let byID = Dictionary(listed.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        let known = Set(order)
        let rewards = order.compactMap { byID[$0] } + listed.filter { !known.contains($0.id) }
        let hidden = Set(hidden)
        return rewards.map { ($0, !hidden.contains($0.id)) }
    }

    /// The Reward categories whose tiles Best Card shows, in the user's order.
    func shown(_ listed: [RewardCategory]) -> [RewardCategory] {
        arranged(listed).filter(\.isShown).map(\.reward)
    }

    /// The layout once the tile of `id` is shown, after the other shown tiles, when it was hidden, or hidden when it
    /// was shown. A tile just hidden goes first among the hidden ones, right after the shown tiles, where search lists
    /// it among the Reward categories whose tiles don't show.
    func toggled(_ id: String, in listed: [RewardCategory]) -> BestCardLayout {
        var (shown, hidden) = split(listed)
        if let index = hidden.firstIndex(of: id) {
            hidden.remove(at: index)
            shown.append(id)
        } else if let index = shown.firstIndex(of: id) {
            shown.remove(at: index)
            hidden.insert(id, at: 0)
        }
        return BestCardLayout(order: shown + hidden, hidden: hidden)
    }

    /// The layout once the shown tiles at `source` in ``shown(_:)`` are moved to before `destination`, as a list's
    /// drag reports it. Hidden ones stay hidden, after them.
    func moved(from source: IndexSet, to destination: Int, in listed: [RewardCategory]) -> BestCardLayout {
        let (shown, hidden) = split(listed)
        let moving = source.map { shown[$0] }
        var kept = shown.enumerated().filter { !source.contains($0.offset) }.map(\.element)
        kept.insert(contentsOf: moving, at: destination - source.count { $0 < destination })
        return BestCardLayout(order: kept + hidden, hidden: hidden)
    }

    /// Every Reward category in `listed` as Choose Reward Categories lists them: the ones whose tiles show first, in the
    /// tiles' order, so one checked goes last among them as its tile does; then the hidden ones by name, so one is
    /// found where it would be looked for, Everything else last, as in every list of them.
    func choices(_ listed: [RewardCategory]) -> [(reward: RewardCategory, isShown: Bool)] {
        let arranged = arranged(listed)
        let everythingElse = RewardCategory.everythingElse.id
        let hidden = arranged.filter { !$0.isShown }.map(\.reward)
        let byName = hidden.filter { $0.id != everythingElse }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
            + hidden.filter { $0.id == everythingElse }
        return arranged.filter(\.isShown) + byName.map { ($0, false) }
    }

    /// ``choices(_:)`` in the order of `opened`, their ids as Choose Reward Categories listed them when it opened, so a
    /// row stays where it was when it is checked or unchecked and moves only when the sheet opens again. Any not in
    /// `opened` come after, in ``choices(_:)`` order.
    func choices(_ listed: [RewardCategory], inOrderOf opened: [String]) -> [(reward: RewardCategory, isShown: Bool)] {
        let choices = choices(listed)
        let byID = Dictionary(choices.map { ($0.reward.id, $0) }, uniquingKeysWith: { first, _ in first })
        let kept = Set(opened)
        return opened.compactMap { byID[$0] } + choices.filter { !kept.contains($0.reward.id) }
    }

    /// The ids of the Reward categories in `listed`, shown and hidden, each in ``arranged(_:)`` order.
    private func split(_ listed: [RewardCategory]) -> (shown: [String], hidden: [String]) {
        let arranged = arranged(listed)
        return (arranged.filter(\.isShown).map(\.reward.id), arranged.filter { !$0.isShown }.map(\.reward.id))
    }
}

/// Best Card's search: the Reward categories a search finds, shown or not.
nonisolated enum BestCardSearch {
    /// The Reward categories among `rewards`, in their order, whose name or the name of one of the user's categories
    /// counting as it (`categoryNames`, by Reward category id) contains `text`, ignoring case and accents. Every one for
    /// blank text.
    static func matches(_ text: String, in rewards: [RewardCategory], categoryNames: [String: [String]]) -> [RewardCategory] {
        let text = text.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return rewards }
        func has(_ name: String) -> Bool { name.range(of: text, options: [.caseInsensitive, .diacriticInsensitive]) != nil }
        return rewards.filter { has($0.name) || (categoryNames[$0.id] ?? []).contains(where: has) }
    }
}
