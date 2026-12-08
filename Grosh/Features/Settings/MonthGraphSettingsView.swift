import SwiftUI

/// Settings → Month graph: a preview of the Month graph's card on a made-up month (``MonthGraphSample``), with its own
/// Spent and Income tabs, then the switches for what the Month graph draws. The preview follows the switches as soon as
/// one is flipped, and so do Home's Month graph and the Income and Spent details' comparison card
/// (``MonthGraphDisplay``). "vs last year" stays on the card, so it isn't here.
struct MonthGraphSettingsView: View {
    @AppStorage(AppSettings.showsDifferenceShading) private var showsDifferenceShading
    @AppStorage(AppSettings.showsDifferenceInPopup) private var showsDifferenceInPopup
    @AppStorage(AppSettings.showsScheduledLine) private var showsScheduledLine
    @AppStorage(AppSettings.currencyCode) private var currencyCode
    @Environment(\.today) private var today

    /// The preview's tab, its own rather than Home's.
    @State private var side = SpentOrIncome.spent

    var body: some View {
        let sample = MonthGraphSample(month: CalendarMonth(today), currencyCode: currencyCode)
        Form {
            Section {
                MonthGraphCard(spent: sample.spent, income: sample.income, side: $side, comparesWithLastYear: nil)
                    .environment(\.monthGraphDisplay, display)
            } footer: {
                Text(Strings.MonthGraphSettings.previewFooter)
            }

            Section {
                Toggle(Strings.MonthGraphSettings.shadeTheDifference, isOn: $showsDifferenceShading)
                Toggle(Strings.MonthGraphSettings.differenceInThePopup, isOn: $showsDifferenceInPopup)
                Toggle(Strings.MonthGraphSettings.scheduledPaymentsLine, isOn: $showsScheduledLine)
            }
        }
        .formStyle(.grouped)
        .navigationTitle(Strings.MonthGraphSettings.monthGraph)
    }

    /// What the switches have the Month graph draw, which the preview shows.
    private var display: MonthGraphDisplay {
        MonthGraphDisplay(
            showsDifferenceShading: showsDifferenceShading, showsDifferenceInPopup: showsDifferenceInPopup,
            showsScheduledLine: showsScheduledLine
        )
    }
}

#Preview {
    NavigationStack {
        MonthGraphSettingsView()
    }
}
