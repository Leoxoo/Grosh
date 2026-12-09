import SwiftUI

/// How far a tab's first screen has scrolled from the top of its list: negative while it is pulled down past it. Its own
/// object, so that only what moves with the scroll, the title and Transactions' header, reads it on each frame, and the
/// list isn't drawn again.
@Observable
final class TabRootScroll {
    /// How far the list scrolls while the title fades away, and a header that rises with it moves up.
    let rise: CGFloat
    /// Whether the screen's header gets shorter by as much as it rises (``SwiftUI/View/risingWithTabRootTitle(_:)``).
    let shortensHeader: Bool

    var offset: CGFloat = 0

    /// Whether the header rises with the scroll now. A screen turns it off while something else, such as a search
    /// field, has taken the title's place, so there is no title for the header to rise into.
    var rises = true

    /// Where the bar's leading item, the title and what takes its place once risen, starts on the screen; nil until
    /// the bar has been laid out, and on Mac, where the title isn't in the bar.
    var titleMinX: CGFloat?

    init(rise: CGFloat = 44, shortensHeader: Bool = false) {
        self.rise = rise
        self.shortensHeader = shortensHeader
    }

    /// How much shorter the header is now: what it has risen, up to ``rise``.
    var shortening: CGFloat { shortensHeader && rises ? progress * rise : 0 }

    /// From 0 with the list at its top to 1 once it has scrolled ``rise``.
    var progress: CGFloat { min(1, max(0, offset / rise)) }

    /// Whether the title has gone and a rising header has reached the bar.
    var isRisen: Bool { progress >= 1 }

    /// How far the list is pulled down past its top, or 0.
    var pull: CGFloat { max(0, -offset) }
}

extension View {
    /// Keeps `scroll` up to date with this list's scroll. Apply it to the list itself, so a scroll view inside a row or
    /// a header, such as a period strip, doesn't count.
    func tracksTabRootScroll(_ scroll: TabRootScroll) -> some View {
        onScrollGeometryChange(for: CGFloat.self) { geometry in
            geometry.contentOffset.y + geometry.contentInsets.top
        } action: { _, offset in
            // A header that gets shorter as it rises takes that much off the list's top inset, which the scroll
            // geometry counts; it is added back so the offset is measured from the list's real top.
            scroll.offset = offset + scroll.shortening
        }
    }

    /// Moves a pinned header up into the title's place, a point for each point the list scrolls until the title has
    /// gone, getting as much shorter, so the blur under it rises with it and the rows it uncovers are clear. On a pull
    /// past the list's top it moves down with the title. `scroll` is made with `shortensHeader`.
    func risingWithTabRootTitle(_ scroll: TabRootScroll) -> some View {
        modifier(RisingWithTitle(scroll: scroll))
    }

    /// The title of a tab's first screen, in the large title's style on the row of the bar's buttons, as standard apps
    /// have it (ADR-0009). It fades as the list scrolls up and moves down with a pull. The bar shows no small title,
    /// unless `showsSmallTitle`, as while selecting, when it shows the count. Apply it to the screen's list, inside the
    /// tab's `NavigationStack`; a screen that moves something else with the scroll passes its own `scroll`, kept up to
    /// date with ``tracksTabRootScroll(_:)``.
    func tabRootTitle(
        _ title: LocalizedStringResource, scroll: TabRootScroll? = nil, showsSmallTitle: Bool = false
    ) -> some View {
        tabRootTitle(title, scroll: scroll, showsSmallTitle: showsSmallTitle) { EmptyView() }
    }

    /// ``tabRootTitle(_:scroll:showsSmallTitle:)`` that puts `risen` in the title's place once the list has scrolled
    /// `scroll`'s ``TabRootScroll/rise``: the part of a rising header that has reached the bar, shown there so that taps
    /// reach it, as the bar's row takes the taps on what lies under it.
    func tabRootTitle<Risen: View>(
        _ title: LocalizedStringResource, scroll: TabRootScroll?, showsSmallTitle: Bool = false,
        @ViewBuilder risen: @escaping () -> Risen
    ) -> some View {
        modifier(TabRootTitleModifier(title: title, given: scroll, showsSmallTitle: showsSmallTitle, risen: risen))
    }
}

private struct TabRootTitleModifier<Risen: View>: ViewModifier {
    let title: LocalizedStringResource
    let given: TabRootScroll?
    let showsSmallTitle: Bool
    let risen: () -> Risen
    @State private var own = TabRootScroll()

    func body(content: Content) -> some View {
        #if os(iOS)
        let scroll = given ?? own
        content
            .modifier(TrackingUnlessGiven(scroll: own, isGiven: given != nil))
            .navigationBarTitleDisplayMode(.inline)
            // A soft edge, fading the content under the bar, rather than the band with a hard bottom edge iOS draws
            // under an inline bar, which reads as a row left for a title that isn't there.
            .scrollEdgeEffectStyle(.soft, for: .top)
            // Removed rather than covered with an empty item, which would hold the bar's middle and leave the large
            // title half the bar.
            .toolbar(removing: showsSmallTitle ? nil : .title)
            .toolbar {
                if !showsSmallTitle {
                    ToolbarItem(placement: .topBarLeading) {
                        TabRootLeadingItem(title: title, scroll: scroll, risen: risen)
                    }
                    .sharedBackgroundVisibility(.hidden)
                }
            }
        #else
        content
        #endif
    }
}

/// Tracks the list's scroll into the modifier's own object, unless the screen passed one it keeps up to date itself.
private struct TrackingUnlessGiven: ViewModifier {
    let scroll: TabRootScroll
    let isGiven: Bool

    func body(content: Content) -> some View {
        if isGiven {
            content
        } else {
            content.tracksTabRootScroll(scroll)
        }
    }
}

/// The bar's leading item: the title in the large title's font, fading out as the list leaves its top and moving down
/// with a pull, and in its place, once the header has risen to the bar, the header's part that has reached it.
private struct TabRootLeadingItem<Risen: View>: View {
    let title: LocalizedStringResource
    let scroll: TabRootScroll
    let risen: () -> Risen

    var body: some View {
        ZStack(alignment: .leading) {
            Text(title)
                .font(.largeTitle.bold())
                .lineLimit(1)
                .fixedSize()
                .opacity(1 - scroll.progress)
                .offset(y: scroll.pull)
                .allowsHitTesting(false)
                .accessibilityAddTraits(.isHeader)
                .accessibilityHidden(scroll.isRisen)
            // Made only once risen, so whatever it reads isn't read the rest of the time.
            if scroll.isRisen {
                risen()
            }
        }
        .onGeometryChange(for: CGFloat.self) { $0.frame(in: .global).minX } action: { scroll.titleMinX = $0 }
    }
}

extension View {
    /// Hides the part of a rising header that ``tabRootTitle(_:scroll:showsSmallTitle:risen:)`` shows in the bar once
    /// it has reached it, so the two are never both there.
    func hiddenOnceRisen(_ scroll: TabRootScroll) -> some View {
        modifier(HiddenOnceRisen(scroll: scroll))
    }

    /// Starts the part of a rising header that the bar shows once risen where the bar starts its leading item, rather
    /// than at the standard margin, which is a few points short of it: so that part is lined up with the title at rest,
    /// and doesn't jump sideways when the bar's copy takes its place. It takes the width of the header.
    func linedUpWithTabRootTitle(_ scroll: TabRootScroll) -> some View {
        modifier(LinedUpWithTitle(scroll: scroll))
    }
}

private struct LinedUpWithTitle: ViewModifier {
    let scroll: TabRootScroll
    /// Where the header's row starts on the screen.
    @State private var rowMinX: CGFloat?

    func body(content: Content) -> some View {
        content
            .padding(.leading, leading)
            .padding(.trailing)
            .frame(maxWidth: .infinity, alignment: .leading)
            .onGeometryChange(for: CGFloat.self) { $0.frame(in: .global).minX } action: { rowMinX = $0 }
    }

    /// The title's distance from the row's start, or the standard margin until both have been laid out.
    private var leading: CGFloat? {
        guard let titleMinX = scroll.titleMinX, let rowMinX else { return nil }
        return max(0, titleMinX - rowMinX)
    }
}

private struct RisingWithTitle: ViewModifier {
    let scroll: TabRootScroll

    func body(content: Content) -> some View {
        content
            .padding(.top, -scroll.shortening)
            .offset(y: scroll.pull)
    }
}

private struct HiddenOnceRisen: ViewModifier {
    let scroll: TabRootScroll

    func body(content: Content) -> some View {
        content
            .opacity(scroll.isRisen ? 0 : 1)
            .allowsHitTesting(!scroll.isRisen)
            .accessibilityHidden(scroll.isRisen)
    }
}
