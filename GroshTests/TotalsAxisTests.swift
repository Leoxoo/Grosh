import Testing
@testable import Grosh

/// The amounts named up the side of a Month graph tab, in cents: the values Swift Charts' own axis picks for four or
/// so marks, so the numbers stay where they were. The expected values were read off Swift Charts on the same domains.
@Suite(.namedInTheLog)
struct TotalsAxisTests {
    @Test(arguments: [
        (0.0...104, [0.0, 25, 50, 75, 100]),
        (0.0...129, [0.0, 50, 100]),
        (0.0...495, [0.0, 100, 200, 300, 400]),
        (0.0...513, [0.0, 200, 400]),
        (0.0...793, [0.0, 200, 400, 600]),
        (0.0...823, [0.0, 250, 500, 750]),
        (0.0...263_000, [0.0, 100_000, 200_000]),
        (0.0...300_000, [0.0, 100_000, 200_000, 300_000]),
        (0.0...8_114, [0.0, 2_500, 5_000, 7_500]),
    ])
    func marksRoundAmountsFromZero(domain: ClosedRange<Double>, expected: [Double]) {
        #expect(TotalsAxis.values(in: domain) == expected)
    }

    /// Refunds take Spent under zero: the marks are the round amounts that fall in the domain, below zero too.
    @Test func marksBelowZeroToo() {
        #expect(TotalsAxis.values(in: -1_234...100) == [-1_000, -750, -500, -250, 0])
        #expect(TotalsAxis.values(in: -180_000...395_874) == [-100_000, 0, 100_000, 200_000, 300_000])
        #expect(TotalsAxis.values(in: -180_000...410_521) == [0, 200_000, 400_000])
    }

    /// While the axis moves, the marks of both ends are named: those they share in full, the new ones fading in and
    /// the old ones fading out as it goes.
    @Test func movingNamesTheMarksOfBothEnds() {
        let spent = 0.0...2_600, income = 0.0...3_000
        #expect(TotalsAxis.marks(from: spent, to: income, at: spent).map(\.opacity) == [1, 1, 1, 0])
        #expect(TotalsAxis.marks(from: spent, to: income, at: 0...2_800) == [
            .init(cents: 0, opacity: 1), .init(cents: 1_000, opacity: 1), .init(cents: 2_000, opacity: 1),
            .init(cents: 3_000, opacity: 0.5),
        ])
        #expect(TotalsAxis.marks(from: income, to: spent, at: spent).map(\.opacity) == [1, 1, 1, 0])
        #expect(TotalsAxis.marks(from: income, to: income, at: income).map(\.opacity) == [1, 1, 1, 1])
    }

    /// A move led by the bottom of the axis, as when refunds take Spent under zero, fades by how far the bottom went.
    @Test func movingByTheBottom() {
        let marks = TotalsAxis.marks(from: 0...100, to: -1_234...100, at: -617...100)
        #expect(marks.map(\.cents) == [-1_000, -750, -500, -250, 0, 25, 50, 75, 100])
        #expect(marks.map(\.opacity) == [0.5, 0.5, 0.5, 0.5, 1, 0.5, 0.5, 0.5, 0.5])
    }
}
