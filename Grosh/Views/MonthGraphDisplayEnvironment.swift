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

/// Settings → Month graph's switches as the app's settings keep them, which a view holding them redraws with whenever
/// one is flipped. The settings page flips them; ``display`` is what they have the Month graph draw.
struct MonthGraphSwitches: DynamicProperty {
    @AppStorage(AppSettings.showsDifferenceShading) var showsDifferenceShading
    @AppStorage(AppSettings.showsDifferenceInPopup) var showsDifferenceInPopup
    @AppStorage(AppSettings.differencePlacement) var differencePlacement
    @AppStorage(AppSettings.showsScheduledLine) var showsScheduledLine

    /// What the switches have the Month graph draw.
    var display: MonthGraphDisplay {
        MonthGraphDisplay(
            showsDifferenceShading: showsDifferenceShading, showsDifferenceInPopup: showsDifferenceInPopup,
            differencePlacement: differencePlacement, showsScheduledLine: showsScheduledLine
        )
    }
}

/// Reads Settings → Month graph's switches into ``SwiftUI/EnvironmentValues/monthGraphDisplay``.
private struct MonthGraphDisplayFromSettings: ViewModifier {
    private let switches = MonthGraphSwitches()

    func body(content: Content) -> some View {
        content.environment(\.monthGraphDisplay, switches.display)
    }
}
