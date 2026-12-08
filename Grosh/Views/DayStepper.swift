import SwiftUI

/// A form row for a transaction's date: a date picker between ‹ and › buttons that step one day back or forward.
/// `showsWeekday` writes the day of the week with the date, such as "Friday, Nov 13, 2026". Each day the user steps to
/// or picks gives a light selection tick while the Haptics switch is on; a day the form sets itself doesn't.
struct DayStepper: View {
    let title: LocalizedStringResource
    @Binding var day: CalendarDay
    var systemImage: String?
    var showsWeekday = false

    @AppStorage(AppSettings.haptics) private var hapticsOn
    /// How many times the user has changed the day here, so only their changes tick.
    @State private var changes = 0

    var body: some View {
        FormFieldRow(title: title, systemImage: systemImage) {
            HStack(spacing: 4) {
                Button {
                    change(to: day.adding(days: -1))
                } label: {
                    Image(systemName: "chevron.left")
                        .frame(minWidth: 28, minHeight: 28)
                }
                .accessibilityLabel(Strings.Common.previousDay)

                dateControl
                    .frame(maxWidth: spansRow ? .infinity : nil)

                Button {
                    change(to: day.adding(days: 1))
                } label: {
                    Image(systemName: "chevron.right")
                        .frame(minWidth: 28, minHeight: 28)
                }
                .accessibilityLabel(Strings.Common.nextDay)
            }
            .frame(maxWidth: spansRow ? .infinity : nil)
            .buttonStyle(.borderless)
        }
        .selectionTick(changes: changes, plays: SoundsAndHaptics.plays(on: .current, isOn: hapticsOn))
    }

    private func change(to newDay: CalendarDay) {
        guard newDay != day else { return }
        day = newDay
        changes += 1
    }

    /// The day as the date picker sets it, so a day picked from the calendar ticks like a step.
    private var pickedDay: Binding<CalendarDay> {
        Binding(get: { day }, set: { change(to: $0) })
    }

    /// The compact row (with an icon) spans the date across it; elsewhere the stepper sits at the trailing edge.
    private var spansRow: Bool { systemImage != nil }

    @ViewBuilder
    private var dateControl: some View {
        if showsWeekday {
            let weekday = day.date().formatted(.dateTime.weekday(.wide).month(.abbreviated).day().year())
            ZStack {
                DayPicker(title: title, day: pickedDay)
                    .labelsHidden()
                    .opacity(0.011)
                    .accessibilityHidden(true)
                Text(weekday)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .frame(maxWidth: .infinity)
                    .multilineTextAlignment(.center)
                    .allowsHitTesting(false)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(weekday)
            .accessibilityAddTraits(.isButton)
        } else {
            DayPicker(title: title, day: pickedDay)
                .labelsHidden()
        }
    }
}

private extension View {
    /// Gives a selection tick each time `changes` goes up, while `plays`.
    @ViewBuilder
    func selectionTick(changes: Int, plays: Bool) -> some View {
        #if os(iOS)
        background(SelectionTick(changes: changes, plays: plays))
        #else
        sensoryFeedback(trigger: changes) { _, _ in plays ? .selection : nil }
        #endif
    }
}

#if os(iOS)
/// The selection tick on iPhone and iPad, played by a UIKit generator attached to a view in the row, as the Keypad's
/// error tick is: SwiftUI's `sensoryFeedback` in the Add Transaction form stopped playing once the form had shown more
/// details (Keypad.swift, `RefusalTick`).
private struct SelectionTick: UIViewRepresentable {
    let changes: Int
    let plays: Bool

    func makeCoordinator() -> Coordinator {
        Coordinator(changes: changes)
    }

    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        view.isUserInteractionEnabled = false
        view.isAccessibilityElement = false
        context.coordinator.generator = UISelectionFeedbackGenerator(view: view)
        return view
    }

    func updateUIView(_ view: UIView, context: Context) {
        let coordinator = context.coordinator
        if changes > coordinator.changes, plays {
            coordinator.generator?.selectionChanged()
        }
        coordinator.changes = changes
    }

    final class Coordinator {
        /// The count last seen, so only a new change ticks.
        var changes: Int
        var generator: UISelectionFeedbackGenerator?

        init(changes: Int) {
            self.changes = changes
        }
    }
}
#endif
