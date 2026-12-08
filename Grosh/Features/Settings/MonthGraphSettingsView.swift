import SwiftUI

/// Settings → Month graph: a preview of the Month graph's card on a made-up month (``MonthGraphSample``), with its own
/// Spent and Income tabs, then the switches for what the Month graph draws. The preview follows the switches as soon as
/// one is flipped, and so do Home's Month graph and the Income and Spent details' comparison card
/// (``MonthGraphDisplay``). "vs last year" stays on the card, so it isn't here.
struct MonthGraphSettingsView: View {
    private let switches = MonthGraphSwitches()
    @AppStorage(AppSettings.currencyCode) private var currencyCode
    @Environment(\.today) private var today

    /// The preview's tab, its own rather than Home's.
    @State private var side = SpentOrIncome.spent
    /// The made-up month, made once for the month it is and the user's currency rather than on every draw, such as each
    /// flip of a switch or move of the marker.
    @State private var keptSample = DrawingCache<SampleKey, MonthGraphSample>()

    var body: some View {
        let sample = self.sample
        Form {
            Section {
                MonthGraphCard(spent: sample.spent, income: sample.income, side: $side, comparesWithLastYear: nil)
                    .environment(\.monthGraphDisplay, switches.display)
            } footer: {
                Text(Strings.MonthGraphSettings.previewFooter)
            }

            Section {
                Toggle(Strings.MonthGraphSettings.shadeTheDifference, isOn: switches.$showsDifferenceShading)
                Toggle(Strings.MonthGraphSettings.differenceInThePopup, isOn: switches.$showsDifferenceInPopup)
                if switches.showsDifferenceInPopup {
                    Picker(Strings.MonthGraphSettings.differenceStyle, selection: switches.$differencePlacement) {
                        ForEach(DifferencePlacement.allCases, id: \.self) { placement in
                            Text(placement.title).tag(placement)
                        }
                    }
                }
                Toggle(Strings.MonthGraphSettings.scheduledPaymentsLine, isOn: switches.$showsScheduledLine)
            }
        }
        .formStyle(.grouped)
        .navigationTitle(Strings.MonthGraphSettings.monthGraph)
    }

    /// The made-up month for this month and the user's currency.
    private var sample: MonthGraphSample {
        let key = SampleKey(month: CalendarMonth(today), currencyCode: currencyCode)
        return keptSample.value(for: key) {
            MonthGraphSample(month: key.month, currencyCode: key.currencyCode)
        }
    }

    /// What the made-up month is made from.
    private struct SampleKey: Equatable {
        let month: CalendarMonth
        let currencyCode: String
    }
}

extension DifferencePlacement {
    /// The option's name in Settings → Month graph → Difference style.
    var title: LocalizedStringResource {
        switch self {
        case .onGrayLinesRow: Strings.MonthGraphSettings.besideTheAverage
        case .ownRow: Strings.MonthGraphSettings.onItsOwnLine
        }
    }
}

#Preview {
    NavigationStack {
        MonthGraphSettingsView()
    }
}
