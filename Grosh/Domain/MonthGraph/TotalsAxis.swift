import Foundation

/// The amounts named up the side of a Month graph tab, and drawn across it as lines.
///
/// They are the values Swift Charts' own axis picks for about four marks, worked out here so the tab can name them
/// itself: Swift Charts logs "Invalid frame dimension" for a name of its own that appears or goes while the chart
/// moves, as when Spent and Income trade places.
nonisolated enum TotalsAxis {
    /// The marks for `domain`, in cents, lowest first: every multiple of the step that falls in it. The step is the
    /// smallest of 1, 2, 2.5 and 5 times a power of ten that marks the domain at most five times, or four times for 2.
    static func values(in domain: ClosedRange<Double>) -> [Double] {
        let span = domain.upperBound - domain.lowerBound
        guard span > 0 else { return [domain.lowerBound] }
        // No step below a sixth of the span marks it five times or fewer.
        var magnitude = pow(10, (log10(span / 6)).rounded(.down))
        while true {
            for (multiple, most) in [(1.0, 5), (2, 4), (2.5, 5), (5, 5)] {
                let step = multiple * magnitude
                let first = (domain.lowerBound / step).rounded(.up) * step
                let count = Int(((domain.upperBound - first) / step + 1e-9).rounded(.down)) + 1
                if count <= most {
                    return (0..<count).map { first + Double($0) * step }
                }
            }
            magnitude *= 10
        }
    }
}

nonisolated extension TotalsAxis {
    /// An amount named up the side while the axis moves, and how much of it shows, from 0 to 1.
    struct Mark: Equatable {
        let cents: Double
        let opacity: Double
    }

    /// The amounts named while the axis moves from `start` to `end` and has got as far as `now`, lowest first: those
    /// of both in full, those only `end` has fading in and those only `start` has fading out, as the move goes on.
    static func marks(from start: ClosedRange<Double>, to end: ClosedRange<Double>, at now: ClosedRange<Double>) -> [Mark] {
        let progress = progress(from: start, to: end, at: now)
        let starting = Set(values(in: start)), ending = Set(values(in: end))
        return starting.union(ending).sorted().map { cents in
            let opacity = switch (starting.contains(cents), ending.contains(cents)) {
            case (true, true): 1.0
            case (false, true): progress
            default: 1 - progress
            }
            return Mark(cents: cents, opacity: opacity)
        }
    }

    /// How far `now` has got from `start` to `end`, from 0 to 1, by whichever end of the axis moves the more.
    private static func progress(from start: ClosedRange<Double>, to end: ClosedRange<Double>, at now: ClosedRange<Double>) -> Double {
        let upper = end.upperBound - start.upperBound, lower = end.lowerBound - start.lowerBound
        let moved = abs(upper) >= abs(lower)
            ? (upper == 0 ? 1 : (now.upperBound - start.upperBound) / upper)
            : (now.lowerBound - start.lowerBound) / lower
        return min(max(moved, 0), 1)
    }
}
