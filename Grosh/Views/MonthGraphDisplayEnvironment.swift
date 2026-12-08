import SwiftUI

extension EnvironmentValues {
    /// What the Month graph draws, as Settings → Month graph's switches have it. The app sets it once, at its root
    /// (``SwiftUI/View/monthGraphDisplayFromSettings()``), so Home's Month graph and the Income and Spent details'
    /// comparison card follow the switches; Settings' preview sets its own from the same switches. Everything is shown
    /// until something sets it.
    @Entry var monthGraphDisplay = MonthGraphDisplay()
}

extension View {
    /// Sets ``SwiftUI/EnvironmentValues/monthGraphDisplay`` from Settings → Month graph's switches, and again whenever
    /// one is flipped.
    func monthGraphDisplayFromSettings() -> some View {
        modifier(MonthGraphDisplayFromSettings())
    }
}

/// Reads Settings → Month graph's switches into ``SwiftUI/EnvironmentValues/monthGraphDisplay``.
private struct MonthGraphDisplayFromSettings: ViewModifier {
    @AppStorage(AppSettings.showsDifferenceShading) private var showsDifferenceShading
    @AppStorage(AppSettings.showsDifferenceInPopup) private var showsDifferenceInPopup
    @AppStorage(AppSettings.showsScheduledLine) private var showsScheduledLine

    func body(content: Content) -> some View {
        content.environment(
            \.monthGraphDisplay,
            MonthGraphDisplay(
                showsDifferenceShading: showsDifferenceShading, showsDifferenceInPopup: showsDifferenceInPopup,
                showsScheduledLine: showsScheduledLine
            )
        )
    }
}
