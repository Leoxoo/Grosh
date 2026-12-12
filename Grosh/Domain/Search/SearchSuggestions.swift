import Foundation
import FoundationModels
import NaturalLanguage
import Synchronization

/// Gives, for what was typed into search, the words a person may have written in a transaction for the same thing:
/// "latte", "espresso" and "Starbucks" for "coffee", in any of the languages their transactions are written in.
nonisolated protocol SearchSuggester: Sendable {
    /// The words or short phrases for `query`, written in `languages`, or none when there are none to give.
    func suggestions(for query: String, languages: [NLLanguage]) async -> [String]
    /// Readies what answers, so the first search's answer comes sooner. Called as search opens.
    func prewarm()
}

nonisolated extension SearchSuggester {
    func prewarm() {}
}

/// Whether search can ask Apple Intelligence, and if not, why not.
nonisolated enum SearchSuggestionsAvailability: Equatable, Sendable {
    case available
    /// This device can't run Apple Intelligence.
    case deviceNotEligible
    /// Apple Intelligence is turned off in the Settings app.
    case appleIntelligenceOff
    /// Apple Intelligence's model is still downloading or getting ready.
    case notReady
}

/// Search with Apple Intelligence: words for what was typed, from the language model on the device, so a transaction
/// worded differently, or written in another language, is found too. Nothing typed leaves the device. Search asks it
/// only while Settings → Search with Apple Intelligence is on and the device can run it (ADR-0018).
nonisolated final class AppleIntelligenceSuggester: SearchSuggester {
    static let shared = AppleIntelligenceSuggester()

    /// The most words one search asks for and takes.
    static let mostSuggestions = 12

    /// Whether this device can answer now, and if not, why not.
    static var availability: SearchSuggestionsAvailability {
        switch SystemLanguageModel.default.availability {
        case .available: .available
        case .unavailable(.deviceNotEligible): .deviceNotEligible
        case .unavailable(.appleIntelligenceNotEnabled): .appleIntelligenceOff
        case .unavailable: .notReady
        }
    }

    /// The suggester search asks: this one while Settings → Search with Apple Intelligence is on and the device can
    /// answer, otherwise none.
    static func ifTurnedOn() -> (any SearchSuggester)? {
        let setting = AppSettings.searchWithAppleIntelligence
        let isOn = UserDefaults.standard.object(forKey: setting.key) as? Bool ?? setting.defaultValue
        return isOn && availability == .available ? shared : nil
    }

    @Generable
    struct Suggestions {
        @Guide(description: "Words or short phrases, lowercase, each on its own, without explanations.")
        let words: [String]
    }

    /// A session readied as search opened, kept for the next question rather than dropped: a readied session let go
    /// unused is cancelled, which the system logs as an error. Each question gets a session of its own, so no answer
    /// leans on an earlier one.
    private let ready = Mutex<LanguageModelSession?>(nil)

    func prewarm() {
        guard Self.availability == .available else { return }
        let session = ready.withLock { ready in
            if ready != nil { return nil as LanguageModelSession? }
            ready = LanguageModelSession(instructions: Self.instructions)
            return ready
        }
        session?.prewarm()
    }

    /// The session readied for the next question, or a new one.
    private func session() -> LanguageModelSession {
        ready.withLock { ready in
            defer { ready = nil }
            return ready ?? LanguageModelSession(instructions: Self.instructions)
        }
    }

    private static let instructions = """
        You help a person search their own list of money transactions: purchases, bills, income and transfers, each \
        with a short note and a category. Given what they typed into \
        search, list up to \(mostSuggestions) words or short phrases they may have written in a transaction for the \
        same thing: other words for it, the things it covers, and well-known shops, brands or services for it. Give \
        each in every language the transactions are written in. Never repeat what was typed, and never explain.
        """

    func suggestions(for query: String, languages: [NLLanguage]) async -> [String] {
        let names = languages.compactMap { Locale(identifier: "en").localizedString(forLanguageCode: $0.rawValue) }
        let prompt = "The transactions are written in: \(names.joined(separator: ", ")).\nSearched for: \(query)"
        do {
            let response = try await session().respond(to: prompt, generating: Suggestions.self)
            return Array(response.content.words.prefix(Self.mostSuggestions))
        } catch {
            // A query the model won't answer (one it can't read the language of, or one its guardrails stop) finds
            // what search finds without it.
            Log.search.failed("Asking Apple Intelligence for search words", error, expected: true)
            return []
        }
    }
}
