import Foundation

/// A color the rewards catalog gives as `#RRGGBB`: a card's Catalog color or a bank's Bank color (ADR-0017). Its
/// channels run from 0 to 1.
nonisolated struct RGBColor: Hashable, Sendable {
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

    /// The palette color nearest it, which a Card added from a Catalog card starts with.
    var nearestPaletteColor: PaletteColor {
        PaletteColor.nearest(red: red, green: green, blue: blue)
    }
}

nonisolated extension RewardsCatalog {
    /// `bank`'s Bank color, or `nil` when the catalog keeps none for it (shown gray).
    func bankColor(_ bank: String) -> RGBColor? {
        bankColors?[bank].flatMap(RGBColor.init(hex:))
    }

    /// `card`'s Catalog color: the color of its card art a person accepted, or else its bank's Bank color, or `nil`
    /// when it has neither (shown gray).
    func catalogColor(of card: CatalogCard) -> RGBColor? {
        card.color.flatMap(RGBColor.init(hex:)) ?? bankColor(card.issuer)
    }
}
