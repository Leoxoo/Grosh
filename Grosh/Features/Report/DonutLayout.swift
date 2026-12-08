import CoreGraphics
import Foundation

/// Where a category donut's icons and legs go, worked out on rays from the donut's centre. Angles are in radians,
/// clockwise from the top; points are in the donut's own coordinates.
///
/// Each icon is a balloon on a leg above the ring. It floats straight out from the middle of its slice. When two would
/// collide they push each other apart, every balloon pulling back toward its slice as hard as any other, so a group of
/// touching balloons settles centred on the average of where its members want to be. Each leg runs straight from its
/// balloon to the middle of its own slice on the ring's outer edge, and stops there.
///
/// A slice gets a balloon of its own only when it is clearly wider than its leg where the leg lands; a narrower one joins
/// Everything else.
nonisolated struct DonutLayout {
    /// The gap left between two neighbouring slices: a degree, half at each end of a slice.
    static let sliceGap = Double.pi / 180

    /// The donut's sizes, from the outside in.
    struct Radii: Equatable {
        /// The circle the icons' centres sit on.
        let icons: CGFloat
        /// The ring's outer edge.
        let ring: CGFloat
        /// How wide the ring's band is.
        let band: CGFloat
        /// An icon's radius.
        let icon: CGFloat
        /// The room kept between two icons.
        let spacing: CGFloat
        /// How thick a leg is.
        let leg: CGFloat

        /// The ring's outer radius as a share of the icons' circle. What's left between the two is the legs.
        static let ringShare: CGFloat = 0.6

        /// The radii of a donut in a square `side` points wide, with room outside the icons' circle for an icon and, at
        /// three and nine o'clock, a percent `percentWidth` wide beside it, `gap` from the icon.
        init(side: CGFloat, icon: CGFloat, spacing: CGFloat, gap: CGFloat, percentWidth: CGFloat, leg: CGFloat) {
            let icons = max(side / 2 - icon - gap - percentWidth - 1, icon * 2 + 4)
            let ring = icons * Self.ringShare
            self.init(icons: icons, ring: ring, band: max(8, ring * 0.45), icon: icon, spacing: spacing, leg: leg)
        }

        init(icons: CGFloat, ring: CGFloat, band: CGFloat, icon: CGFloat, spacing: CGFloat, leg: CGFloat) {
            self.icons = icons
            self.ring = ring
            self.band = band
            self.icon = icon
            self.spacing = spacing
            self.leg = leg
        }

        /// The least angle between two icons' centres that keeps them `spacing` apart.
        var minimumGap: Double {
            2 * asin(min(1, Double((icon * 2 + spacing) / (icons * 2))))
        }

        /// How far an icon may drift from its slice's middle and still reach it with a straight leg that stays outside the
        /// ring: past this, the leg would have to cut across the ring.
        var maximumDrift: Double {
            acos(Double(ring / icons))
        }

        /// How much of the ring's outer edge a slice of `fraction` shows, less the gaps at its ends.
        func visibleWidth(of fraction: Double) -> CGFloat {
            CGFloat((fraction * 2 * Double.pi - DonutLayout.sliceGap) * Double(ring))
        }

        /// How much of the ring's edge a leg covers where it lands, `slant` from straight in: the slanter, the wider.
        func legFootprint(slant: Double) -> CGFloat {
            leg / CGFloat(max(cos(slant), 0.01))
        }

        /// The angle between a leg and the ring's radius where it lands, for a balloon at `angle` over a slice whose middle
        /// is at `middle`.
        func slant(angle: Double, middle: Double) -> Double {
            let drift = angle - middle
            return atan2(abs(Double(icons) * sin(drift)), Double(icons) * cos(drift) - Double(ring))
        }

        /// Whether a slice of `fraction` is wide enough for its leg, landing `slant` from straight in: at least twice the
        /// leg's footprint, so the leg sits well inside it.
        func hasRoomForLeg(fraction: Double, slant: Double) -> Bool {
            visibleWidth(of: fraction) >= 2 * legFootprint(slant: slant)
        }
    }

    /// One slice's balloon.
    struct Balloon: Equatable {
        /// Which slice it belongs to.
        let slice: Int
        /// The middle of the slice.
        let middle: Double
        /// Where the icon floats.
        let angle: Double
        /// The icon's centre.
        let icon: CGPoint
        /// Where the leg lands: the middle of the slice, on the ring's outer edge.
        let landing: CGPoint
        /// The angle between the leg and the ring's radius where it lands.
        let slant: Double
    }

    /// The balloons spread around the circle, and which of them touch.
    struct Placement: Equatable {
        /// Each balloon's angle, in the slices' order.
        let angles: [Double]
        /// The groups of touching balloons, each its balloons' indices in order round the circle. A lone balloon is a group
        /// of one.
        let groups: [[Int]]
    }

    /// How a side's categories are shown: how many get a slice and balloon of their own, and whether Everything else, the
    /// rest together, is wide enough for a balloon too.
    struct Fit: Equatable {
        let ownCount: Int
        let everythingElseHasBalloon: Bool
    }

    let radii: Radii
    let center: CGPoint
    /// One for each slice that has a balloon, in the slices' order.
    let balloons: [Balloon]

    /// The balloons of the slices `withBalloons`, among slices that take up `fractions` of the way round, clockwise from the
    /// top, in a donut of `radii` about `center`. When they can't all fit round the circle, they are spaced evenly.
    init(fractions: [Double], withBalloons: [Int], center: CGPoint, radii: Radii) {
        self.radii = radii
        self.center = center
        let allMiddles = Self.middles(of: fractions)
        let middles = withBalloons.map { allMiddles[$0] }
        let angles = Self.place(middles, minimumGap: radii.minimumGap)?.angles ?? Self.evenlySpaced(middles)
        balloons = withBalloons.indices.map { index in
            Balloon(
                slice: withBalloons[index], middle: middles[index], angle: angles[index],
                icon: Self.point(from: center, distance: radii.icons, angle: angles[index]),
                landing: Self.point(from: center, distance: radii.ring, angle: middles[index]),
                slant: radii.slant(angle: angles[index], middle: middles[index])
            )
        }
    }

    // MARK: How many slices

    /// How to show categories that are `shares` of the side, largest first: the most that get a slice and balloon of their
    /// own while every balloon floats within ``Radii/maximumDrift`` of its slice and every slice with a balloon has room for
    /// its leg (``Radii/hasRoomForLeg(fraction:slant:)``). The rest share Everything else, which has a balloon too when its
    /// slice has room for a leg coming straight in; when even that is too thin, it is only a sliver of the ring.
    /// Everything else never holds just one category that could have had its own balloon: that one gets it instead, in
    /// the same room.
    static func fit(shares: [Double], radii: Radii) -> Fit {
        let count = shares.count
        guard count > 1 else { return Fit(ownCount: count, everythingElseHasBalloon: false) }
        for own in stride(from: count, through: 1, by: -1) {
            var fractions = Array(shares.prefix(own))
            var withBalloons = Array(fractions.indices)
            var restHasBalloon = false
            if own < count {
                let rest = shares[own...].reduce(0, +)
                fractions.append(rest)
                restHasBalloon = radii.hasRoomForLeg(fraction: rest, slant: 0)
                if restHasBalloon {
                    withBalloons.append(own)
                }
            }
            guard fits(fractions, withBalloons: withBalloons, radii: radii) else { continue }
            if own == count - 1, restHasBalloon {
                return Fit(ownCount: count, everythingElseHasBalloon: false)
            }
            return Fit(ownCount: own, everythingElseHasBalloon: restHasBalloon)
        }
        return Fit(ownCount: 0, everythingElseHasBalloon: true)
    }

    /// Whether the balloons of the slices `withBalloons`, among slices of `fractions`, all fit round the circle, each within
    /// ``Radii/maximumDrift`` of its slice and each slice with room for its leg.
    static func fits(_ fractions: [Double], withBalloons: [Int], radii: Radii) -> Bool {
        let allMiddles = middles(of: fractions)
        let middles = withBalloons.map { allMiddles[$0] }
        guard let placement = place(middles, minimumGap: radii.minimumGap) else { return false }
        let limit = radii.maximumDrift
        return withBalloons.indices.allSatisfy { index in
            let angle = placement.angles[index]
            let middle = middles[index]
            return abs(turned(angle - middle)) <= limit + 1e-9
                && radii.hasRoomForLeg(fraction: fractions[withBalloons[index]], slant: radii.slant(angle: angle, middle: middle))
        }
    }

    // MARK: Balloons

    /// The balloons' angles for slices whose middles are `middles`, in order clockwise from the top, kept at least
    /// `minimumGap` apart; nil when that many can't fit round the circle.
    ///
    /// Every balloon pulls toward its own middle as hard as any other, so the angles are the ones nearest the middles, in
    /// the least squares, that keep the gap and the order. Writing each angle as `φ + index × gap` turns that into
    /// finding the nondecreasing `φ` nearest `middle − index × gap`, which pooling adjacent violators solves: wherever a
    /// balloon would come before the one behind it, the two pool into one group at their average, and so on outward.
    /// Round a circle the first and last balloons meet too, so the pass cuts the circle where that meeting doesn't bind,
    /// trying the widest gap between middles first.
    static func place(_ middles: [Double], minimumGap gap: Double) -> Placement? {
        let count = middles.count
        let turn = 2 * Double.pi
        guard count > 1 else { return Placement(angles: middles, groups: middles.indices.map { [$0] }) }
        guard Double(count) * gap <= turn + 1e-9 else { return nil }
        let gapBefore = { (index: Int) -> Double in
            index == 0 ? middles[0] + turn - middles[count - 1] : middles[index] - middles[index - 1]
        }
        let cuts = (0..<count).sorted { gapBefore($0) > gapBefore($1) }
        for cut in cuts {
            // The middles from `cut` on, unwound past the top so that each lies after the one before.
            let desired = (0..<count).map { step in middles[(cut + step) % count] + (cut + step >= count ? turn : 0) }
            var pools: [(sum: Double, members: [Int])] = []
            for step in 0..<count {
                pools.append((desired[step] - Double(step) * gap, [step]))
                while pools.count > 1 {
                    let last = pools[pools.count - 1]
                    let before = pools[pools.count - 2]
                    // Pooled when the one behind would come at or after the one ahead: touching balloons are one group.
                    guard before.sum / Double(before.members.count) >= last.sum / Double(last.members.count) - 1e-12 else {
                        break
                    }
                    pools.removeLast(2)
                    pools.append((before.sum + last.sum, before.members + last.members))
                }
            }
            var angles = [Double](repeating: 0, count: count)
            for pool in pools {
                let average = pool.sum / Double(pool.members.count)
                for step in pool.members {
                    angles[step] = average + Double(step) * gap
                }
            }
            // The last balloon must still clear the first, a turn on.
            guard angles[0] + turn - angles[count - 1] >= gap - 1e-9 else { continue }
            var result = middles
            for step in 0..<count {
                result[(cut + step) % count] = angles[step]
            }
            let groups = pools.map { pool in pool.members.map { (cut + $0) % count } }
            return Placement(angles: result, groups: groups)
        }
        return nil
    }

    // MARK: Helpers

    /// The middle of each slice of `fractions`, laid end to end clockwise from the top.
    static func middles(of fractions: [Double]) -> [Double] {
        var start = 0.0
        return fractions.map { fraction in
            defer { start += fraction }
            return (start + fraction / 2) * 2 * Double.pi
        }
    }

    /// The fallback when the balloons can't all fit round the circle: evenly spaced, in the slices' order.
    private static func evenlySpaced(_ middles: [Double]) -> [Double] {
        guard middles.count > 1 else { return middles }
        let count = Double(middles.count)
        let step = 2 * Double.pi / count
        let turn = middles.enumerated().map { index, middle in middle - Double(index) * step }.reduce(0, +) / count
        return middles.indices.map { turn + Double($0) * step }
    }

    /// `angle` brought into −π…π.
    private static func turned(_ angle: Double) -> Double {
        let turn = 2 * Double.pi
        var result = angle.truncatingRemainder(dividingBy: turn)
        if result > Double.pi { result -= turn }
        if result < -Double.pi { result += turn }
        return result
    }

    /// A point `distance` from `center` at `angle` radians clockwise from the top.
    static func point(from center: CGPoint, distance: CGFloat, angle: Double) -> CGPoint {
        CGPoint(x: center.x + distance * sin(angle), y: center.y - distance * cos(angle))
    }
}
