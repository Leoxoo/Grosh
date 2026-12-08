import Foundation

/// Whether a Difference is better for a Month graph tab or worse: over the gray line is worse for Spent and better for
/// Income, and under it is the reverse. The shading and the popup draw better green and worse red.
nonisolated enum DifferenceVerdict: Equatable, Sendable {
    case better
    case worse
}

extension MonthGraph {
    /// The Difference on a day, as the popup names it: the line's total less the gray line's, signed, and whether that
    /// is better or worse for the tab. A day where the lines meet has none.
    struct Difference: Equatable {
        let amount: Money
        let verdict: DifferenceVerdict
    }

    /// A stretch of the Difference shading: where the tab's line stays on one side of its gray line, from where it
    /// leaves the gray line, or from the start of the period, to where it meets or crosses it again, or to its last
    /// point. The Difference is better all along a segment, or worse all along it.
    struct DifferenceSegment {
        /// A point of a segment: how far across the period it sits, as the line's points do, and the two lines' totals
        /// there in cents, as the chart plots them. Where the lines cross between two days the totals are taken on a
        /// straight line between those days, so they are the same and need not be whole cents.
        struct Point: Equatable {
            let position: Double
            let lineCents: Double
            let comparisonCents: Double

            /// The Difference here in cents: the line's total less the gray line's.
            var differenceCents: Double { lineCents - comparisonCents }

            /// Where the lines cross on the way from here to `next`, the two having Differences of opposite signs.
            func crossing(toward next: Point) -> Point {
                let fraction = differenceCents / (differenceCents - next.differenceCents)
                let cents = lineCents + fraction * (next.lineCents - lineCents)
                return Point(
                    position: position + fraction * (next.position - position), lineCents: cents,
                    comparisonCents: cents
                )
            }
        }

        /// The segment's points, the earliest first: at least two, with the line on the same side of the gray line at
        /// every one but the first and last, which may be on the gray line.
        let points: [Point]
        /// Whether the Difference is better along the segment, which the shading draws green, or worse, which it draws
        /// red.
        let verdict: DifferenceVerdict
    }

    /// The Difference shading, the earliest segment first: the stretches where the line is over or under the gray line,
    /// split where they cross, through the line's last point, which in the current period is today. Where the lines meet
    /// there is none, and without a gray line there is none at all.
    var differenceShading: [DifferenceSegment] {
        guard let comparisonLine else { return [] }
        var segments: [DifferenceSegment] = []
        // The segment the line is drawing, until it meets or crosses the gray line.
        var current: (points: [DifferenceSegment.Point], verdict: DifferenceVerdict)?
        var previous: DifferenceSegment.Point?
        // The gray line has a point at each of the line's positions, and goes on past today where the line stops.
        for (linePoint, comparisonPoint) in zip(line, comparisonLine) {
            let point = DifferenceSegment.Point(
                position: linePoint.position, lineCents: Double(linePoint.total.cents),
                comparisonCents: Double(comparisonPoint.total.cents)
            )
            let verdict = side.verdict(differenceCents: point.differenceCents)
            defer { previous = point }
            if let drawing = current, let previous {
                if verdict == drawing.verdict {
                    current?.points.append(point)
                } else if let verdict {
                    let crossing = previous.crossing(toward: point)
                    segments.append(DifferenceSegment(points: drawing.points + [crossing], verdict: drawing.verdict))
                    current = ([crossing, point], verdict)
                } else {
                    segments.append(DifferenceSegment(points: drawing.points + [point], verdict: drawing.verdict))
                    current = nil
                }
            } else if let verdict {
                // The point before is on the gray line, where the segment leaves it.
                current = ((previous.map { [$0] } ?? []) + [point], verdict)
            }
        }
        if let current, current.points.count > 1 {
            segments.append(DifferenceSegment(points: current.points, verdict: current.verdict))
        }
        return segments
    }
}

extension SpentOrIncome {
    /// Whether a Difference of `differenceCents`, the line's total less the gray line's, is better for the tab or worse,
    /// or `nil` when there is none. Over the gray line is worse for Spent and better for Income; under it is the reverse.
    func verdict(differenceCents: Double) -> DifferenceVerdict? {
        guard differenceCents != 0 else { return nil }
        return (differenceCents > 0) == (self == .income) ? .better : .worse
    }
}
