/// What Settings → Month graph's switches have the Month graph draw, which Home's Month graph, the Income and Spent
/// details' comparison card and the settings page's own preview all follow. Everything is shown until the user turns it
/// off. "vs last year" isn't here: it stays on the card.
nonisolated struct MonthGraphDisplay: Equatable, Sendable {
    /// Whether the Difference shading is drawn (``AppSettings/showsDifferenceShading``).
    var showsDifferenceShading = AppSettings.showsDifferenceShading.defaultValue
    /// Whether the popup names the Difference on the gray line's row (``AppSettings/showsDifferenceInPopup``).
    var showsDifferenceInPopup = AppSettings.showsDifferenceInPopup.defaultValue
    /// Where the popup names the Difference while it does (``AppSettings/differencePlacement``).
    var differencePlacement = AppSettings.differencePlacement.defaultValue
    /// Whether the dotted line of what is still scheduled is drawn, with its legend row and what the popup says is
    /// scheduled or expected on a day still to come (``AppSettings/showsScheduledLine``).
    var showsScheduledLine = AppSettings.showsScheduledLine.defaultValue
}

/// Where the Month graph's popup names the Difference: after the gray line's total on its row, "Average $3,764.21
/// +$107.59", or on a row of its own under it, "$107.59 over average". Kept as its raw value, so a renamed case would lose
/// the user's choice.
nonisolated enum DifferencePlacement: String, CaseIterable, Hashable, Sendable {
    case onGrayLinesRow
    case ownRow
}
