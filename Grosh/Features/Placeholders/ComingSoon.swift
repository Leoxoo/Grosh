import Foundation

/// The parts of the app that are intentionally empty in v1, and what each one says while it waits.
enum ComingSoon: CaseIterable {
    case budgets
    /// Best Card's Location view, beside Category.
    case location

    var title: String {
        switch self {
        case .budgets: String(localized: Strings.Screens.budgets)
        case .location: String(localized: Strings.BestCard.location)
        }
    }

    /// An SF Symbol name.
    var systemImage: String {
        switch self {
        case .budgets: "chart.pie"
        case .location: "location"
        }
    }

    /// One or two sentences on what the feature will do.
    var message: String {
        switch self {
        case .budgets:
            String(localized: Strings.Settings.budgetsMessage)
        case .location:
            String(localized: Strings.BestCard.locationMessage)
        }
    }
}
