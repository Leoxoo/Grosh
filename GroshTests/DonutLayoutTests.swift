import CoreGraphics
import Foundation
import Testing
@testable import Grosh

/// The category donut's layout: icons float like balloons above their slices, push each other apart evenly when they
/// collide, and each leg lands on the middle of its own slice. The donut gives as many categories a slice of their own as
/// it has room for, and a slice too thin for its leg joins Everything else.
@Suite(.namedInTheLog)
struct DonutLayoutTests {
    /// A donut whose icons sit 50 points out and its ring 30, so an icon may drift about 53° from its slice; its edge is
    /// about 188 points round, and its legs 1.5 thick.
    private let radii = DonutLayout.Radii(icons: 50, ring: 30, band: 13, icon: 10, spacing: 3, leg: 1.5)
    private let center = CGPoint(x: 100, y: 100)

    /// The angle of `point` about the centre, clockwise from the top, in 0…2π.
    private func angle(of point: CGPoint) -> Double {
        let angle = atan2(Double(point.x - center.x), Double(center.y - point.y))
        return angle < 0 ? angle + 2 * .pi : angle
    }

    private func distance(of point: CGPoint) -> CGFloat {
        hypot(point.x - center.x, point.y - center.y)
    }

    private func same(_ lhs: Double, _ rhs: Double) -> Bool {
        let turn = 2 * Double.pi
        let difference = (lhs - rhs).truncatingRemainder(dividingBy: turn)
        return min(abs(difference), turn - abs(difference)) < 1e-6
    }

    // MARK: Balloons

    @Test func balloonsThatDontCollideStayOverTheirSlices() throws {
        let placement = try #require(DonutLayout.place([0.5, 2, 4], minimumGap: 0.5))
        #expect(placement.angles == [0.5, 2, 4])
        #expect(placement.groups == [[0], [1], [2]])
    }

    /// Two balloons that would collide pull toward their slices equally, so they settle centred on their average.
    @Test func collidingBalloonsCentreOnTheirAverage() throws {
        let placement = try #require(DonutLayout.place([1.0, 1.1, 4], minimumGap: 0.5))
        #expect(same(placement.angles[0], 0.8))
        #expect(same(placement.angles[1], 1.3))
        #expect(placement.angles[2] == 4)
        #expect(placement.groups.contains([0, 1]))
    }

    /// A group pushed into its neighbour joins it, and the bigger group centres on the average of all three.
    @Test func aGroupThatReachesItsNeighbourJoinsIt() throws {
        let placement = try #require(DonutLayout.place([1.0, 1.1, 1.6], minimumGap: 0.5))
        #expect(same(placement.angles[0], 1.2333333333 - 0.5))
        #expect(same(placement.angles[1], 1.2333333333))
        #expect(same(placement.angles[2], 1.2333333333 + 0.5))
        #expect(placement.groups.contains([0, 1, 2]))
    }

    /// The last slice and the first meet at the top, and a group there spreads to both sides of it.
    @Test func aGroupAcrossTheTopSpreadsBothWays() throws {
        let last = 2 * Double.pi - 0.05
        let placement = try #require(DonutLayout.place([0.05, 3, last], minimumGap: 0.5))
        #expect(same(placement.angles[2], -0.25))
        #expect(same(placement.angles[0], 0.25))
        #expect(same(placement.angles[1], 3))
    }

    @Test func tooManyBalloonsForTheCircleDontFit() {
        let middles = (0..<13).map { Double($0) * 0.4 }
        #expect(DonutLayout.place(middles, minimumGap: 0.5) == nil)
    }

    // MARK: Legs

    /// A balloon on its own floats straight out from its slice, and its leg comes straight in.
    @Test func aLoneBalloonsLegComesStraightIn() {
        let layout = DonutLayout(fractions: [0.5, 0.5], withBalloons: [0, 1], center: center, radii: radii)
        for balloon in layout.balloons {
            #expect(same(balloon.angle, balloon.middle))
            #expect(abs(balloon.slant) < 1e-9)
        }
    }

    /// However far a balloon has been pushed, its leg lands on the middle of its own slice, on the ring's outer edge.
    @Test func everyLegLandsOnTheMiddleOfItsOwnSlice() {
        let layout = DonutLayout(
            fractions: [0.88, 0.03, 0.03, 0.03, 0.03], withBalloons: [0, 1, 2, 3, 4], center: center, radii: radii
        )
        #expect(!same(layout.balloons[1].angle, layout.balloons[1].middle))
        #expect(layout.balloons[1].slant > 0)
        for balloon in layout.balloons {
            #expect(same(angle(of: balloon.landing), balloon.middle))
            #expect(abs(distance(of: balloon.landing) - radii.ring) < 1e-6)
        }
    }

    /// Only the slices asked for get a balloon.
    @Test func aSliceWithoutABalloonHasNoLeg() {
        let layout = DonutLayout(fractions: [0.9, 0.1], withBalloons: [0], center: center, radii: radii)
        #expect(layout.balloons.map(\.slice) == [0])
    }

    // MARK: Room for a leg

    /// A slice needs at least twice its leg's footprint on the ring's edge, less the gaps at its ends. A slanted leg
    /// covers more of the edge than a straight one.
    @Test func aSliceNeedsTwiceItsLegsFootprint() {
        // 1% of 188 points is under 2, less the gaps about 1.4: thinner than the leg itself.
        #expect(!radii.hasRoomForLeg(fraction: 0.01, slant: 0))
        // 3% is about 5.1 points: room for a straight leg's 3, not for one slanted 60°, which covers 3 and needs 6.
        #expect(radii.hasRoomForLeg(fraction: 0.03, slant: 0))
        #expect(!radii.hasRoomForLeg(fraction: 0.03, slant: .pi / 3))
    }

    // MARK: How many slices

    @Test func everyCategoryGetsASliceWhenThereIsRoom() {
        #expect(DonutLayout.fit(shares: [0.5, 0.3, 0.2], radii: radii) == .init(ownCount: 3, everythingElseHasBalloon: false))
    }

    /// The 1% categories are too thin for their legs, so they share Everything else, which is wide enough for a balloon.
    @Test func aSliceTooThinForItsLegJoinsEverythingElse() {
        let fit = DonutLayout.fit(shares: [0.6, 0.3, 0.07, 0.01, 0.01, 0.01], radii: radii)
        #expect(fit == .init(ownCount: 3, everythingElseHasBalloon: true))
    }

    /// Everything else needs room for its leg too, so while the rest is too thin, the next smallest category joins it.
    @Test func aTooThinEverythingElseTakesInTheNextCategory() {
        // The two 0.3% make 0.6%, too thin, so the 9.4% joins them.
        #expect(
            DonutLayout.fit(shares: [0.6, 0.3, 0.094, 0.003, 0.003], radii: radii)
                == .init(ownCount: 2, everythingElseHasBalloon: true)
        )
        #expect(DonutLayout.fit(shares: [0.97, 0.027, 0.003], radii: radii) == .init(ownCount: 1, everythingElseHasBalloon: true))
    }

    /// The largest category never joins Everything else: when all the rest is still too thin for a leg, the largest keeps
    /// its balloon and the rest is a sliver with none.
    @Test func theLargestAlwaysKeepsItsBalloon() {
        #expect(DonutLayout.fit(shares: [0.997, 0.003], radii: radii) == .init(ownCount: 1, everythingElseHasBalloon: false))
        #expect(
            DonutLayout.fit(shares: [0.996, 0.002, 0.002], radii: radii)
                == .init(ownCount: 1, everythingElseHasBalloon: false)
        )
    }

    /// Twenty small categories can't all float near their slices, so the smallest share Everything else.
    @Test func aCrowdedDonutFoldsTheSmallestIntoEverythingElse() {
        let shares = [0.6] + Array(repeating: 0.02, count: 20)
        let fit = DonutLayout.fit(shares: shares, radii: radii)
        #expect(fit.ownCount > 0)
        #expect(fit.ownCount < shares.count)
        #expect(fit.everythingElseHasBalloon)
    }

    /// On a bigger donut the same categories get more slices of their own.
    @Test func aBiggerDonutShowsMoreCategories() {
        let shares = [0.6] + Array(repeating: 0.02, count: 20)
        let bigger = DonutLayout.Radii(icons: 130, ring: 78, band: 35, icon: 11, spacing: 3, leg: 1.5)
        #expect(DonutLayout.fit(shares: shares, radii: bigger).ownCount > DonutLayout.fit(shares: shares, radii: radii).ownCount)
    }

    @Test func aLoneCategoryGetsItsOwnSlice() {
        #expect(DonutLayout.fit(shares: [1], radii: radii) == .init(ownCount: 1, everythingElseHasBalloon: false))
        #expect(DonutLayout.fit(shares: [], radii: radii) == .init(ownCount: 0, everythingElseHasBalloon: false))
    }
}
