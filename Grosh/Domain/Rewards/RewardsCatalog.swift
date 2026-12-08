import Foundation

/// Why the rewards catalog couldn't be read.
nonisolated enum RewardsCatalogError: GroshError, Equatable {
    /// The file is of a format this version of the app can't read: a newer pipeline renamed or retyped a field.
    case unknownFormat(Int)
}

/// The file of known credit cards and what each earns, built outside the app from issuers' pages by the rewards
/// pipeline (`tools/rewards-catalog/pipeline/publish.py`) and shipped with it as `Grosh/Resources/rewards-catalog.json`,
/// a copy of the file publish writes. Until rules are reviewed and published, the shipped file has no cards. Nothing is
/// fetched while the app runs (ADR-0014). Fields the app doesn't know are ignored, so a newer pipeline can add some
/// without a new ``formatVersion``.
nonisolated struct RewardsCatalog: Codable, Sendable {
    /// The format this app reads. The pipeline raises it when a field is renamed or retyped.
    static let formatVersion = 1

    var formatVersion: Int
    /// The day the catalog last changed, as `yyyy-MM-dd`.
    var publishedAt: String?
    /// Which catalog this is, shown as 1.01, 1.02 … (``CatalogVersion``); `nil` in a catalog published before it had
    /// one.
    var catalogVersion: CatalogVersion?
    /// Each bank's Bank color, written `#RRGGBB` in the file, by the bank's name as its cards give their issuer
    /// (ADR-0017).
    var bankColors: [String: RGBColor]?
    let cards: [CatalogCard]
    /// The filters choosing a catalog card offers for these cards, worked out once as the catalog is read rather than
    /// on each draw of the picker.
    private(set) var filterChoices: CatalogFilterChoices

    private enum CodingKeys: String, CodingKey {
        case formatVersion, publishedAt, catalogVersion, bankColors, cards
    }

    /// Reads the file's fields, each Bank color leniently: one that isn't written `#RRGGBB` is left out, so that bank
    /// shows gray instead of the whole catalog failing to read (``readColor(_:)``).
    init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        formatVersion = try container.decode(Int.self, forKey: .formatVersion)
        publishedAt = try container.decodeIfPresent(String.self, forKey: .publishedAt)
        catalogVersion = try container.decodeIfPresent(CatalogVersion.self, forKey: .catalogVersion)
        bankColors = try container.decodeIfPresent([String: String].self, forKey: .bankColors)?
            .compactMapValues(Self.readColor)
        cards = try container.decode([CatalogCard].self, forKey: .cards)
        filterChoices = CatalogFilterChoices(cards)
    }

    static let empty = RewardsCatalog(formatVersion: formatVersion, publishedAt: nil, cards: [])

    private init(formatVersion: Int, publishedAt: String?, cards: [CatalogCard]) {
        self.formatVersion = formatVersion
        self.publishedAt = publishedAt
        self.catalogVersion = nil
        self.bankColors = nil
        self.cards = cards
        filterChoices = CatalogFilterChoices(cards)
    }

    /// Reads a catalog file. Throws ``RewardsCatalogError/unknownFormat(_:)`` for a format this app can't read.
    init(data: Data) throws {
        struct Format: Decodable { var formatVersion: Int }
        let format = try JSONDecoder().decode(Format.self, from: data).formatVersion
        guard format == Self.formatVersion else { throw RewardsCatalogError.unknownFormat(format) }
        self = try JSONDecoder().decode(Self.self, from: data)
    }

    /// The catalog in the app's bundle.
    static func bundled(from bundle: Bundle = .main) throws -> RewardsCatalog {
        guard let url = bundle.url(forResource: "rewards-catalog", withExtension: "json") else {
            throw CocoaError(.fileNoSuchFile)
        }
        return try RewardsCatalog(data: Data(contentsOf: url))
    }

    /// The catalog the app ships, read once. When it can't be read, which a build should never ship, it is empty:
    /// linked Cards then show the rates their entry last had.
    static let shipped: RewardsCatalog = Log.store.attempt("Reading the rewards catalog") { try bundled() } ?? .empty

    /// The entry with `id`, or `nil` when this catalog doesn't have it.
    func card(_ id: String) -> CatalogCard? {
        cards.first { $0.id == id }
    }

    /// The entries whose name or issuer has every word of `text`, ignoring case and accents, by issuer then name.
    /// Every entry for blank text. A word may also be a bank's short name ("amex", "bofa", or "cap one" as the whole
    /// text), which finds that bank's cards, or a card's initials, with or without its bank's ("bcp" for Blue Cash
    /// Preferred, "csp" for Chase Sapphire Preferred).
    func search(_ text: String) -> [CatalogCard] {
        let folded = SearchText.folded(text).trimmingCharacters(in: .whitespaces)
        let words = ShortNames.expansions[folded] != nil
            ? [folded] : folded.split(whereSeparator: \.isWhitespace).map(String.init)
        return cards
            .filter { card in words.allSatisfy { Self.finds($0, in: card) } }
            .sorted { ($0.issuer, $0.name) < ($1.issuer, $1.name) }
    }

    /// Whether folded `word` is in `card`'s issuer or name, names its issuer short, or is its initials.
    private static func finds(_ word: String, in card: CatalogCard) -> Bool {
        let issuer = SearchText.folded(card.issuer)
        let name = SearchText.folded(card.name)
        if "\(issuer) \(name)".contains(word) { return true }
        if let names = ShortNames.expansions[word], names.contains(where: { SearchText.placement(of: $0, in: issuer) == 1 }) {
            return true
        }
        guard word.count >= 2, word.allSatisfy(\.isLetter) else { return false }
        let nameWords = SearchText.words(in: name)
        return ShortNames.initials(of: nameWords).contains(word)
            || ShortNames.initials(of: SearchText.words(in: issuer) + nameWords).contains(word)
            || ShortNames.initials(of: Array(SearchText.words(in: issuer).prefix(1)) + nameWords).contains(word)
    }
}

/// The Catalog version: a major number a person raises by hand, and a minor number publish raises by one each time the
/// catalog changes (`publish.catalog_version`), starting again at 1 with each major number.
nonisolated struct CatalogVersion: Codable, Hashable, Sendable {
    var major: Int
    var minor: Int

    /// As people read it: the minor number with two digits at least, so 1.01, 1.92, 1.101, 2.01.
    var text: String {
        "\(major)." + (minor < 10 ? "0\(minor)" : "\(minor)")
    }
}

nonisolated extension RewardsCatalog {
    /// The day the catalog last changed, or `nil` when it doesn't say.
    var publishedDay: CalendarDay? {
        publishedAt.flatMap(CalendarDay.init(isoDate:))
    }
}

/// How a catalog card states what it earns.
nonisolated enum RewardKind: String, Codable, Sendable {
    case cashback, points, miles

    /// Whether its rates are points or miles per dollar, worth the Card's Point value each.
    var earnsPoints: Bool { self != .cashback }
}

/// One card in the rewards catalog.
nonisolated struct CatalogCard: Codable, Hashable, Identifiable, Sendable {
    var id: String
    var name: String
    var issuer: String
    var network: String?
    var isBusiness: Bool
    /// In dollars a year.
    var annualFee: Double?
    var rewardKind: RewardKind
    var rewardProgram: String?
    var baseEarnRate: Double?
    var discontinued: Bool
    var sourceUrl: String?
    var verifiedAt: String?
    var cardConditions: [String]
    /// Whether its Bonuses add up: each on top of the Base rate.
    var bonusesStack: Bool
    var rules: [CatalogRule]
    /// The main color of its card art, written `#RRGGBB` in the file, once a person accepted it, or `nil` (ADR-0017).
    /// Its Catalog color is ``RewardsCatalog/catalogColor(of:)``, which falls back to its Bank color.
    var color: RGBColor?
}

/// One rate a catalog card earns and where, with the issuer's sentence that states it.
nonisolated struct CatalogRule: Codable, Hashable, Sendable {
    /// The Reward categories it covers, by ``RewardCategory/id``.
    var categories: [String]
    /// Who decides the categories: `fixed`, `choose`, `top-spend` or `rotating`.
    var selection: String
    var picks: Int?
    var hasOtherChoices: Bool
    var rate: Double
    /// `percent` (cash back) or `per-dollar` (points or miles).
    var unit: String
    var capAmount: Double?
    /// `month`, `quarter`, `year` or `cycle`.
    var capPeriod: String?
    var capUnknown: Bool
    /// What it needs beyond the purchase: `activation`, `issuer-booking`, `preferred-rewards-tier`.
    var requires: [String]
    /// A way of paying it is limited to, such as Apple Pay.
    var paysWith: String?
    /// The first and last days it applies, as `yyyy-MM-dd`.
    var validFrom: String?
    var validTo: String?
    /// It applies only for the first this many months after the account is opened.
    var firstMonths: Int?
    /// The Preferred Rewards tier it is for.
    var tier: String?
    /// What only the cardholder can answer for it to apply, such as when the account was opened.
    var needs: [String]
    var conditions: [String]
    /// The merchants it is limited to.
    var merchants: [String]
    var evidence: Evidence

    /// The issuer's sentence that states the rule, word for word, and the page it is on.
    nonisolated struct Evidence: Codable, Hashable, Sendable {
        var quote: String
        var url: String
    }
}

nonisolated extension CatalogRule {
    /// The pipeline leaves out a field that is null, false or empty (`publish.published_rule`), so each reads as that
    /// when missing. `categories`, `selection`, `rate`, `unit` and `evidence` are always there.
    init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        categories = try values.decode([String].self, forKey: .categories)
        selection = try values.decode(String.self, forKey: .selection)
        picks = try values.decodeIfPresent(Int.self, forKey: .picks)
        hasOtherChoices = try values.decodeIfPresent(Bool.self, forKey: .hasOtherChoices) ?? false
        rate = try values.decode(Double.self, forKey: .rate)
        unit = try values.decode(String.self, forKey: .unit)
        capAmount = try values.decodeIfPresent(Double.self, forKey: .capAmount)
        capPeriod = try values.decodeIfPresent(String.self, forKey: .capPeriod)
        capUnknown = try values.decodeIfPresent(Bool.self, forKey: .capUnknown) ?? false
        requires = try values.decodeIfPresent([String].self, forKey: .requires) ?? []
        paysWith = try values.decodeIfPresent(String.self, forKey: .paysWith)
        validFrom = try values.decodeIfPresent(String.self, forKey: .validFrom)
        validTo = try values.decodeIfPresent(String.self, forKey: .validTo)
        firstMonths = try values.decodeIfPresent(Int.self, forKey: .firstMonths)
        tier = try values.decodeIfPresent(String.self, forKey: .tier)
        needs = try values.decodeIfPresent([String].self, forKey: .needs) ?? []
        conditions = try values.decodeIfPresent([String].self, forKey: .conditions) ?? []
        merchants = try values.decodeIfPresent([String].self, forKey: .merchants) ?? []
        evidence = try values.decode(Evidence.self, forKey: .evidence)
    }
}
