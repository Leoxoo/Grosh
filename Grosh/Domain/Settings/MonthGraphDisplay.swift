/// What Settings → Month graph's switches have the Month graph draw, which Home's Month graph, the Income and Spent
/// details' comparison card and the settings page's own preview all follow. Everything is shown until the user turns it
/// off. "vs last year" isn't here: it stays on the card.
nonisolated struct MonthGraphDisplay: Equatable, Sendable {
    /// Whether the Difference shading is drawn (``AppSettings/showsDifferenceShading``).
    var showsDifferenceShading = AppSettings.showsDifferenceShading.defaultValue
    /// Whether the popup names the Difference on the gray line's row (``AppSettings/showsDifferenceInPopup``).
    var showsDifferenceInPopup = AppSettings.showsDifferenceInPopup.defaultValue
    /// Whether the dotted line of what is still scheduled is drawn, with its legend row and what the popup says is
    /// scheduled or expected on a day still to come (``AppSettings/showsScheduledLine``).
    var showsScheduledLine = AppSettings.showsScheduledLine.defaultValue
}
