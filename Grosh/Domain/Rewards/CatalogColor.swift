import Foundation
import os

/// A color the rewards catalog gives as `#RRGGBB`: a card's Catalog color or a bank's Bank color (ADR-0017). Its
/// channels run from 0 to 1. It is read from its hex once, as the catalog is decoded, and written back the same way.
nonisolated struct RGBColor: Codable, Hashable, Sendable {
    var red: Double
    var green: Double
    var blue: Double

    /// The color `hex` writes as `#RRGGBB` (the `#` optional, either case), or `nil` for anything else.
    init?(hex: String) {
        var digits = Substring(hex.trimmingCharacters(in: .whitespaces))
        if digits.hasPrefix("#") { digits = digits.dropFirst() }
        guard digits.count == 6, digits.allSatisfy(\.isHexDigit), let value = UInt32(digits, radix: 16) else {
            return nil
        }
        red = Double((value >> 16) & 0xFF) / 255
        green = Double((value >> 8) & 0xFF) / 255
        blue = Double(value & 0xFF) / 255
    }

    /// Reads `#RRGGBB`, and throws for anything else. The catalog doesn't read its colors with this: a card's or a
    /// bank's color that isn't written so reads as none (``RewardsCatalog/readColor(_:)``).
    init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        let hex = try container.decode(String.self)
        guard let color = RGBColor(hex: hex) else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "\(hex) isn't written #RRGGBB")
        }
        self = color
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(hex)
    }

    /// As the catalog writes it: `#RRGGBB` in capitals.
    var hex: String {
        "#" + [red, green, blue].map { String(format: "%02X", Int(($0 * 255).rounded())) }.joined()
    }

    /// The palette color nearest it, which a Card added from a Catalog card starts with.
    var nearestPaletteColor: PaletteColor {
        PaletteColor.nearest(red: red, green: green, blue: blue)
    }
}

nonisolated extension KeyedDecodingContainer {
    /// A catalog card's color, read leniently: one that isn't written `#RRGGBB` reads as none, so the card shows its
    /// Bank color (or gray) instead of the whole catalog failing to read. Publish never writes one (`colors.hex_color`),
    /// and `CatalogPickerTests` checks the shipped file, so this is a safety net, not a format.
    func decodeIfPresent(_ type: RGBColor.Type, forKey key: Key) throws -> RGBColor? {
        try decodeIfPresent(String.self, forKey: key).flatMap(RewardsCatalog.readColor)
    }
}

nonisolated extension RewardsCatalog {
    /// The color `hex` writes, or `nil`, logged, when it isn't written `#RRGGBB`: what shows instead is the fallback,
    /// the Bank color for a card and gray for a bank.
    static func readColor(_ hex: String) -> RGBColor? {
        guard let color = RGBColor(hex: hex) else {
            Log.store.notice("A rewards catalog color isn't written #RRGGBB; its fallback shows instead")
            return nil
        }
        return color
    }

    /// `bank`'s Bank color, or `nil` when the catalog keeps none for it (shown gray).
    func bankColor(_ bank: String) -> RGBColor? {
        bankColors?[bank]
    }

    /// `card`'s Catalog color: the color of its card art a person accepted, or else its bank's Bank color, or `nil`
    /// when it has neither (shown gray).
    func catalogColor(of card: CatalogCard) -> RGBColor? {
        card.color ?? bankColor(card.issuer)
    }
}
