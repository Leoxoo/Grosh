import SwiftUI

/// A form row for a transaction's date: a date picker between ‹ and › buttons that step one day back or forward. Each
/// day the user steps to or picks gives a light selection tick, on a device that gets haptics while the Haptics switch
/// is on.
struct DayStepper: View {
    let title: LocalizedStringResource
    @Binding var day: CalendarDay

    @AppStorage(AppSettings.haptics) private var hapticsOn
    /// How many times the user has changed the day here, so only their changes tick, not a day set by the form.
    @State private var changes = 0

    var body: some View {
        LabeledContent(title) {
            HStack(spacing: 4) {
                Button {
                    change(to: day.adding(days: -1))
                } label: {
                    Image(systemName: "chevron.left")
                        .frame(minWidth: 28, minHeight: 28)
                }
                .accessibilityLabel(Strings.Common.previousDay)

                DayPicker(title: title, day: Binding(get: { day }, set: { change(to: $0) }))
                    .labelsHidden()

                Button {
                    change(to: day.adding(days: 1))
                } label: {
                    Image(systemName: "chevron.right")
                        .frame(minWidth: 28, minHeight: 28)
                }
                .accessibilityLabel(Strings.Common.nextDay)
            }
            .buttonStyle(.borderless)
        }
        .sensoryFeedback(trigger: changes) { _, _ in
            SoundsAndHaptics.plays(on: .current, isOn: hapticsOn) ? .selection : nil
        }
    }

    private func change(to newDay: CalendarDay) {
        guard newDay != day else { return }
        day = newDay
        changes += 1
    }
}
