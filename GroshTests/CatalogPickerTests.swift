import Foundation
import Testing
@testable import Grosh

/// Choosing a catalog card: its Catalog color and Bank color (ADR-0017), the filters that narrow the list, the sections
/// by bank, and the color a Card added from it starts with.
@Suite(.namedInTheLog)
struct CatalogPickerTests {
    private typealias Fixture = RewardsCatalogFixture

    private static var cards: [[String: Any?]] { [
        Fixture.card("amex-gold", "Gold", issuer: "American Express", kind: "points", network: "American Express",
                     annualFee: 325, color: "#C9A45C"),
        Fixture.card("amex-blue", "Blue Cash", issuer: "American Express", kind: "cashback", network: "American Express"),
        Fixture.card("amex-biz", "Business Plus", issuer: "American Express", kind: "points", isBusiness: true),
        Fixture.card("boa-cash", "Customized Cash", issuer: "Bank of America", kind: "cashback", network: "Visa"),
        Fixture.card("lone-card", "Lone", issuer: "Lone Credit Union", kind: "cashback", annualFee: nil),
    ] }

    private func catalog(bankColors: [String: String] = ["American Express": "#006FCF", "Bank of America": "#DC241F"])
        throws -> RewardsCatalog {
        try RewardsCatalog(data: Fixture.data(cards: Self.cards, extra: ["bankColors": bankColors]))
    }

    // MARK: Colors

    @Test func aHexColorIsReadWithOrWithoutItsHash() throws {
        let gold = try #require(RGBColor(hex: "#C9A45C"))
        #expect(abs(gold.red - 201.0 / 255) < 0.0001)
        #expect(abs(gold.green - 164.0 / 255) < 0.0001)
        #expect(abs(gold.blue - 92.0 / 255) < 0.0001)
        #expect(RGBColor(hex: "c9a45c") == gold)
        #expect(RGBColor(hex: "#C9A45") == nil)
        #expect(RGBColor(hex: "#GGGGGG") == nil)
        #expect(RGBColor(hex: "") == nil)
    }

    @Test func aCardsCatalogColorIsItsOwnThenItsBanksThenNone() throws {
        let catalog = try catalog()
        #expect(catalog.catalogColor(of: try #require(catalog.card("amex-gold"))) == RGBColor(hex: "#C9A45C"))
        #expect(catalog.catalogColor(of: try #require(catalog.card("amex-blue"))) == RGBColor(hex: "#006FCF"))
        #expect(catalog.catalogColor(of: try #require(catalog.card("lone-card"))) == nil)
        #expect(catalog.bankColor("Bank of America") == RGBColor(hex: "#DC241F"))
    }

    @Test func aCatalogWithoutBankColorsHasNoColors() throws {
        let catalog = try RewardsCatalog(data: Fixture.data(cards: Self.cards))
        #expect(catalog.bankColors == nil)
        #expect(catalog.catalogColor(of: try #require(catalog.card("amex-blue"))) == nil)
        #expect(catalog.catalogColor(of: try #require(catalog.card("amex-gold"))) == RGBColor(hex: "#C9A45C"))
    }

    @Test func aCardAddedFromTheCatalogStartsInTheNearestPaletteColor() throws {
        let catalog = try catalog()
        let blue = try #require(catalog.card("amex-blue"))
        #expect(CardDraft.new(from: blue, in: catalog).color == .blue)
        let boa = try #require(catalog.card("boa-cash"))
        #expect(CardDraft.new(from: boa, in: catalog).color == .red)
        let lone = try #require(catalog.card("lone-card"))
        #expect(CardDraft.new(from: lone, in: catalog).color == .blue)
    }

    @Test func aColorIsWrittenBackAsTheCatalogWroteIt() throws {
        let data = try JSONEncoder().encode(try #require(RGBColor(hex: "#c9a45c")))
        #expect(String(decoding: data, as: UTF8.self) == "\"#C9A45C\"")
        #expect(try JSONDecoder().decode(RGBColor.self, from: data) == RGBColor(hex: "#C9A45C"))
    }

    @Test func aColorNotWrittenRRGGBBReadsAsNoneAndItsFallbackShows() throws {
        var cards = Self.cards
        cards[0]["color"] = "gold"
        let catalog = try RewardsCatalog(data: Fixture.data(
            cards: cards, extra: ["bankColors": ["American Express": "#006FCF", "Bank of America": "red"]]
        ))
        #expect(catalog.cards.count == Self.cards.count)
        let gold = try #require(catalog.card("amex-gold"))
        #expect(gold.color == nil)
        #expect(catalog.catalogColor(of: gold) == RGBColor(hex: "#006FCF"))
        #expect(catalog.bankColor("Bank of America") == nil)
    }

    /// The app falls back on a color it can't read, so a typo would only show as gray: this catches it first.
    @Test func everyColorTheAppShipsIsWrittenRRGGBB() throws {
        let url = try #require(Bundle.main.url(forResource: "rewards-catalog", withExtension: "json"))
        let file = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let bankColors = try #require(file["bankColors"] as? [String: String])
        #expect(!bankColors.isEmpty)
        let cardColors = (file["cards"] as? [[String: Any]] ?? []).compactMap { $0["color"] as? String }
        for hex in Array(bankColors.values) + cardColors {
            #expect(RGBColor(hex: hex) != nil, "\(hex)")
        }
    }

    @Test func aPreviewShowsWhatTheCatalogCardEarnsAsALinkedCardWould() throws {
        let catalog = try RewardsCatalogFixture.catalog()
        let voyager = try #require(catalog.card("test-voyager-points"))
        let preview = CardRewards(previewing: voyager)
        #expect(preview.entry == voyager)
        #expect(preview.rewardKind == .points && preview.pointValueCents == 1)
        let rates = preview.rates(on: TestStore.today).map { "\($0.reward.id) \($0.effectiveRate)" }
        #expect(rates == ["dining 3.0", "travel 2.0", "everything-else 1.0"])
    }

    @Test func theCatalogVersionReadsWithTwoDigitsAtLeast() throws {
        let catalog = try RewardsCatalog(data: Fixture.data(extra: ["catalogVersion": ["major": 1, "minor": 1]]))
        #expect(catalog.catalogVersion?.text == "1.01")
        #expect(CatalogVersion(major: 1, minor: 92).text == "1.92")
        #expect(CatalogVersion(major: 1, minor: 101).text == "1.101")
        #expect(CatalogVersion(major: 2, minor: 1).text == "2.01")
        #expect(try RewardsCatalog(data: Fixture.data()).catalogVersion == nil)
    }

    // MARK: Sections and filters

    @Test func cardsAreInASectionPerBankInNameOrder() throws {
        let sections = try catalog().sections(matching: "", filter: CatalogFilter())
        #expect(sections.map(\.bank) == ["American Express", "Bank of America", "Lone Credit Union"])
        #expect(sections[0].cards.map(\.id) == ["amex-blue", "amex-biz", "amex-gold"])
    }

    @Test func filtersCombineWithTheSearchAndEachOther() throws {
        let catalog = try catalog()
        #expect(catalog.sections(matching: "", filter: CatalogFilter(bank: "Bank of America")).flatMap(\.cards).map(\.id)
            == ["boa-cash"])
        #expect(catalog.sections(matching: "", filter: CatalogFilter(rewardKind: .points)).flatMap(\.cards).map(\.id)
            == ["amex-biz", "amex-gold"])
        #expect(catalog.sections(matching: "", filter: CatalogFilter(rewardKind: .points, audience: .personal))
            .flatMap(\.cards).map(\.id) == ["amex-gold"])
        #expect(catalog.sections(matching: "", filter: CatalogFilter(audience: .business)).flatMap(\.cards).map(\.id)
            == ["amex-biz"])
        #expect(catalog.sections(matching: "cash", filter: CatalogFilter(bank: "American Express"))
            .flatMap(\.cards).map(\.id) == ["amex-blue"])
        #expect(catalog.sections(matching: "gold", filter: CatalogFilter(rewardKind: .cashback)).isEmpty)
    }

    @Test func noAnnualFeeLeavesOutCardsWithAFeeOrAnUnknownOne() throws {
        let ids = try catalog().sections(matching: "", filter: CatalogFilter(noAnnualFee: true)).flatMap(\.cards).map(\.id)
        #expect(ids == ["amex-blue", "amex-biz", "boa-cash"])
    }

    @Test func aChoiceIsOfferedOnlyWhenTheCatalogHasCardsForIt() throws {
        let choices = try catalog().filterChoices
        #expect(choices.banks == ["American Express", "Bank of America", "Lone Credit Union"])
        #expect(choices.rewardKinds == [.cashback, .points])
        #expect(choices.offersNoAnnualFee)
        #expect(choices.audiences == [.personal, .business])

        let oneCard = try RewardsCatalog(data: Fixture.data(cards: [Self.cards[1]])).filterChoices
        #expect(oneCard.banks == ["American Express"])
        #expect(oneCard.rewardKinds == [.cashback])
        #expect(oneCard.offersNoAnnualFee)
        #expect(oneCard.audiences == [.personal])

        let feeOnly = try RewardsCatalog(data: Fixture.data(cards: [Self.cards[0]])).filterChoices
        #expect(!feeOnly.offersNoAnnualFee)
        #expect(RewardsCatalog.empty.filterChoices.isEmpty)
    }

    @Test func aCardsAnnualFeeIsAFeeNoFeeOrUnknown() throws {
        let catalog = try catalog()
        #expect(try #require(catalog.card("amex-gold")).knownAnnualFee == .dollars(325))
        #expect(try #require(catalog.card("amex-blue")).knownAnnualFee == .noFee)
        #expect(try #require(catalog.card("lone-card")).knownAnnualFee == nil)
    }

    @Test func eachCardInASectionHasItsCatalogColorAndEachSectionItsBankColor() throws {
        let sections = try catalog().sections(matching: "", filter: CatalogFilter())
        #expect(sections[0].color == RGBColor(hex: "#006FCF"))
        #expect(sections[0].cards.first { $0.id == "amex-gold" }?.color == RGBColor(hex: "#C9A45C"))
        #expect(sections[0].cards.first { $0.id == "amex-blue" }?.color == RGBColor(hex: "#006FCF"))
        #expect(sections[2].color == nil)
    }

    @Test func anEmptyFilterIsEmpty() {
        #expect(CatalogFilter().isEmpty)
        #expect(!CatalogFilter(noAnnualFee: true).isEmpty)
    }
}
