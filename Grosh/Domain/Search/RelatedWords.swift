import Foundation
import NaturalLanguage

/// Words that mean something close to a word: "earbuds" and "headset" for "headphones". Search uses them to find
/// transactions worded differently from what was typed.
nonisolated protocol RelatedWords: Sendable {
    /// The words close in meaning to folded `word`, each with how far it is, from 0 (the same) up: closest first.
    func related(to word: String) -> [(word: String, distance: Double)]
}

/// Related words in one language, from the meanings built into the system, on the device and without a network. It
/// reads them once, the first time a search asks, and remembers each word's answer. A language the system has no
/// meanings for finds none.
nonisolated final class EmbeddingRelatedWords: RelatedWords, @unchecked Sendable {
    /// How far a word may be and still count as related: "earbud" is 0.65 from "headphones", "pizza" 1.33.
    static let farthest = 0.85

    let language: NLLanguage
    private let lock = NSLock()
    private var embedding: NLEmbedding??
    private var answers: [String: [(word: String, distance: Double)]] = [:]

    private init(_ language: NLLanguage) {
        self.language = language
    }

    /// The related words of `language`, one for the app, so each language's meanings are read once.
    static func of(_ language: NLLanguage) -> EmbeddingRelatedWords {
        languagesLock.lock()
        defer { languagesLock.unlock() }
        if let known = languages[language] { return known }
        let made = EmbeddingRelatedWords(language)
        languages[language] = made
        return made
    }

    private static let languagesLock = NSLock()
    nonisolated(unsafe) private static var languages: [NLLanguage: EmbeddingRelatedWords] = [:]

    func related(to word: String) -> [(word: String, distance: Double)] {
        lock.lock()
        defer { lock.unlock() }
        if let known = answers[word] { return known }
        if embedding == nil {
            // Asked first, so a language with no meanings on the system is never loaded.
            let isSupported = !NLEmbedding.supportedRevisions(for: language).isEmpty
            embedding = .some(isSupported ? NLEmbedding.wordEmbedding(for: language) : nil)
        }
        let found = (embedding ?? nil)?
            .neighbors(for: word, maximumCount: 30, distanceType: .cosine)
            .filter { $0.1 <= Self.farthest }
            .map { (word: SearchText.folded($0.0), distance: $0.1) } ?? []
        answers[word] = found
        return found
    }
}

/// Related words in each of several languages, the closest answer for each word kept: what search reads, in the
/// languages the transactions are written in and the person's own (``SearchLanguages``).
nonisolated struct MultilingualRelatedWords: RelatedWords {
    let sources: [any RelatedWords]

    init(_ sources: [any RelatedWords]) {
        self.sources = sources
    }

    /// The system's related words in each of `languages`.
    init(languages: [NLLanguage]) {
        self.init(languages.map(EmbeddingRelatedWords.of))
    }

    func related(to word: String) -> [(word: String, distance: Double)] {
        var closest: [String: Double] = [:]
        for source in sources {
            for (related, distance) in source.related(to: word) where distance < closest[related] ?? .infinity {
                closest[related] = distance
            }
        }
        return closest.map { (word: $0.key, distance: $0.value) }
            .sorted { $0.distance != $1.distance ? $0.distance < $1.distance : $0.word < $1.word }
    }
}

/// The languages search reads related words in: the person's own, as the device lists them, and those their notes
/// are written in, so a Spanish note is found by a Spanish word close in meaning on an English phone.
nonisolated enum SearchLanguages {
    /// How many notes are read together to tell their language: enough words to tell it, few enough that a language
    /// a person writes only some notes in still leads some of the groups.
    static let notesPerSample = 40
    /// The share of the samples a language has to lead to count.
    static let leastShare = 0.05
    /// How sure the system has to be of a sample's language for it to count: a few short notes ("zebra", "taxi")
    /// read as any of several languages.
    static let leastConfidence = 0.8
    /// The most samples read, taken from across all the notes, so a large store is read in about the same time.
    static let mostSamples = 50

    /// The languages of the device, then those `notes` are written in, each once.
    static func of(notes: [String]) -> [NLLanguage] {
        var languages = device
        for language in written(in: notes) where !languages.contains(language) { languages.append(language) }
        return languages
    }

    /// The device's preferred languages, as the system names them, English when none can be read.
    static var device: [NLLanguage] {
        var languages: [NLLanguage] = []
        for identifier in Locale.preferredLanguages {
            guard let code = Locale(identifier: identifier).language.languageCode?.identifier else { continue }
            let language = NLLanguage(rawValue: code)
            if !languages.contains(language) { languages.append(language) }
        }
        return languages.isEmpty ? [.english] : languages
    }

    /// The languages that lead at least ``leastShare`` of the samples of ``notesPerSample`` notes, most first. Of many
    /// notes, an evenly spread share is read, up to ``mostSamples`` samples.
    static func written(in notes: [String]) -> [NLLanguage] {
        let written = notes.filter { !$0.isEmpty }
        let step = max(1, written.count / (mostSamples * notesPerSample))
        let recognizer = NLLanguageRecognizer()
        var leads: [NLLanguage: Int] = [:]
        var samples = 0
        var sample: [String] = []
        func read() {
            defer { sample.removeAll(keepingCapacity: true) }
            recognizer.reset()
            recognizer.processString(sample.joined(separator: ". "))
            samples += 1
            guard let (language, confidence) = recognizer.languageHypotheses(withMaximum: 1).first,
                  confidence >= leastConfidence else { return }
            leads[language, default: 0] += 1
        }
        for note in stride(from: 0, to: written.count, by: step).lazy.map({ written[$0] }) {
            sample.append(note)
            if sample.count == notesPerSample { read() }
        }
        if !sample.isEmpty { read() }
        return leads.filter { Double($0.value) >= Double(samples) * leastShare }
            .sorted { $0.value != $1.value ? $0.value > $1.value : $0.key.rawValue < $1.key.rawValue }
            .map(\.key)
    }
}
