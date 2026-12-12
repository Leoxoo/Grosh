import SwiftUI

/// Account → Settings: the app's preferences, one section each. It is shown on every device and Currency is always its
/// first section, so it is never empty; a section only some devices offer, such as Sounds & Haptics, sits below it.
/// Search with Apple Intelligence shows on every device, dimmed with the reason where Apple Intelligence can't answer.
/// The last section names the Catalog version of the rewards catalog the app ships, and when it was updated.
struct SettingsView: View {
    @AppStorage(AppSettings.currencyCode) private var currencyCode
    @AppStorage(AppSettings.sounds) private var soundsOn
    @AppStorage(AppSettings.haptics) private var hapticsOn
    @AppStorage(AppSettings.chime) private var chime
    @AppStorage(AppSettings.searchWithAppleIntelligence) private var searchWithAppleIntelligence
    @Environment(\.rewardsCatalog) private var catalog

    var body: some View {
        Form {
            Section {
                NavigationLink {
                    CurrencyPickerView()
                } label: {
                    LabeledContent {
                        Text(currencyCode)
                    } label: {
                        Label(Strings.Screens.currency, systemImage: "dollarsign.circle")
                    }
                }
            }

            if SoundsAndHaptics.isOffered(on: .current) {
                Section {
                    Toggle(isOn: $soundsOn) {
                        Label(Strings.Settings.sounds, systemImage: "speaker.wave.2")
                    }
                    Toggle(isOn: $hapticsOn) {
                        Label(Strings.Settings.haptics, systemImage: "hand.tap")
                    }
                    Picker(selection: $chime) {
                        ForEach(SuccessCue.Chime.allCases, id: \.self) { chime in
                            Text(chime.title).tag(chime)
                        }
                    } label: {
                        Label(Strings.Settings.chime, systemImage: "music.note")
                    }
                } header: {
                    Text(Strings.Settings.soundsAndHaptics)
                }
            }

            searchSection

            if let version = catalog.catalogVersion {
                Section {
                    LabeledContent(Strings.Rewards.catalogVersion, value: version.text)
                } header: {
                    Text(Strings.Rewards.rewardsCatalog)
                } footer: {
                    if let day = catalog.publishedDay {
                        Text(Strings.Rewards.catalogUpdated(CardRateText.day(day)))
                    }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle(Strings.Screens.settings)
        .onChange(of: preferences) { old, new in
            playSample(changingFrom: old, to: new)
        }
    }

    /// Search with Apple Intelligence: a switch that can be turned on only where Apple Intelligence can answer, and
    /// what it does or why it can't, under it (ADR-0018).
    private var searchSection: some View {
        let availability = AppleIntelligenceSuggester.availability
        return Section {
            Toggle(isOn: $searchWithAppleIntelligence) {
                Label(Strings.Settings.searchWithAppleIntelligence, systemImage: "sparkle.magnifyingglass")
            }
            .disabled(availability != .available)
        } header: {
            Text(Strings.Screens.search)
        } footer: {
            switch availability {
            case .available: Text(Strings.Settings.appleIntelligenceFooter)
            case .deviceNotEligible: Text(Strings.Settings.appleIntelligenceNotEligible)
            case .appleIntelligenceOff: Text(Strings.Settings.appleIntelligenceOff)
            case .notReady: Text(Strings.Settings.appleIntelligenceNotReady)
            }
        }
    }

    /// The Sounds & Haptics preferences as they stand, watched so that changing one can play a sample of the Success
    /// cue. Opening Settings changes none of them, so it plays nothing.
    private var preferences: SoundsAndHaptics.Preferences {
        SoundsAndHaptics.Preferences(soundsOn: soundsOn, hapticsOn: hapticsOn, chime: chime)
    }

    /// Plays the sample of the Success cue that changing the preferences from `old` to `new` calls for, if any. It
    /// returns at once, and a sample that can't play is skipped without a word.
    private func playSample(changingFrom old: SoundsAndHaptics.Preferences, to new: SoundsAndHaptics.Preferences) {
        guard let sample = SuccessCue.Sample(changingFrom: old, to: new, on: .current) else { return }
        SuccessCuePlayer.shared.play(
            sample.chime,
            ending: sample.ending,
            sound: sample.playsSound,
            haptic: sample.playsHaptic
        )
    }
}

private extension SuccessCue.Chime {
    /// The chime's name, as the Chime picker shows it.
    var title: String {
        switch self {
        case .marimba: String(localized: Strings.Settings.marimba)
        case .glassBells: String(localized: Strings.Settings.glassBells)
        case .bubblePops: String(localized: Strings.Settings.bubblePops)
        }
    }
}

#Preview {
    NavigationStack {
        SettingsView()
    }
}
