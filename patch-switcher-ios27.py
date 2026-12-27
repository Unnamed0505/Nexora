#!/usr/bin/env python3
"""Tune the Strata deck to follow the continuous, velocity-driven motion of the iOS app switcher."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-switcher-ios27.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
source = dock.read_text()


def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count}")
    source = source.replace(old, new, 1)
    print(f"Patched {label}")


# A near-critically-damped spring avoids the elastic overshoot of the previous
# generic SwiftUI spring while retaining continuous, finger-velocity-driven settling.
replace_once(
    "@available(iOS 16.0, *)\nprivate struct MultitaskAppSwitcherView: View {",
    """private enum SwitcherMotion {
    static let entrance = Animation.interpolatingSpring(
        mass: 0.92, stiffness: 230, damping: 27, initialVelocity: 0
    )
    static func settle(initialVelocity: CGFloat) -> Animation {
        .interpolatingSpring(
            mass: 1.0, stiffness: 250, damping: 29,
            initialVelocity: initialVelocity
        )
    }
    static let cardDismiss = Animation.interpolatingSpring(
        mass: 0.82, stiffness: 330, damping: 30, initialVelocity: 0
    )
}

@available(iOS 16.0, *)
private struct MultitaskAppSwitcherView: View {""",
    "install a shared, velocity-aware switcher motion profile"
)

replace_once(
    """                        let index = orderedApps.firstIndex(where: { $0.appUUID == app.appUUID }) ?? 0
                        let metrics = cardMetrics(""",
    """                        let index = orderedApps.firstIndex(where: { $0.appUUID == app.appUUID }) ?? 0
                        let cardDelay = min(abs(CGFloat(index) - CGFloat(initialDeckPage)) * 0.028, 0.12)
                        let metrics = cardMetrics(""",
    "stagger cards by their distance from the active app"
)

replace_once(
    """                            activePage: dragOriginPage,
                            dragFollowAmount: dragFollowAmount,
                            bounds: geometry.size""",
    """                            activePage: dragOriginPage,
                            dragFollowAmount: dragFollowAmount,
                            presentationProgress: isPresented ? 1 : 0,
                            bounds: geometry.size""",
    "derive stack geometry from the entrance progress"
)

replace_once(
    ".scaleEffect(isPresented ? 1 : 0.94)\n                        .opacity(isPresented ? 1 : 0)",
    ".scaleEffect(metrics.entryScale)\n                        .opacity(index == initialDeckPage ? 1 : (isPresented ? 1 : 0))\n                        .rotation3DEffect(.degrees(metrics.rotationY), axis: (x: 0, y: 1, z: 0), perspective: 0.72)",
    "animate card depth and perspective during switcher entry"
)

replace_once(
    """                                + (isPresented ? 0 : 24)
                        )""",
    """                                + (isPresented ? 0 : 24)
                                + metrics.verticalOffset
                        )""",
    "animate stacked cards out from their compact entrance position"
)

replace_once(
    """.spring(response: 0.40, dampingFraction: 0.88),
                            value: isPresented""",
    """SwitcherMotion.entrance.delay(cardDelay),
                            value: isPresented""",
    "use the tuned, per-card entrance spring"
)

replace_once(
    "withAnimation(.spring(response: 0.42, dampingFraction: 0.88)) {\n                    isPresented = true\n                }",
    "withAnimation(SwitcherMotion.entrance) {\n                    isPresented = true\n                }",
    "drive the whole stack from one synchronized entrance transaction"
)

replace_once(
    """        dragFollowAmount: CGFloat,
        bounds: CGSize
    ) -> (width: CGFloat, height: CGFloat, offsetX: CGFloat,
          headerOpacity: CGFloat, shadeOpacity: CGFloat) {""",
    """        dragFollowAmount: CGFloat,
        presentationProgress: CGFloat,
        bounds: CGSize
    ) -> (width: CGFloat, height: CGFloat, offsetX: CGFloat,
          headerOpacity: CGFloat, shadeOpacity: CGFloat,
          verticalOffset: CGFloat, rotationY: CGFloat, entryScale: CGFloat) {""",
    "expose per-card depth and vertical entrance geometry"
)

replace_once(
    """        let depth = min(magnitude, 4)
        let baseWidth = bounds.width * 0.685""",
    """        let depth = min(magnitude, 4)
        let progress = min(max(presentationProgress, 0), 1)
        let baseWidth = bounds.width * 0.685""",
    "clamp entrance progress before deriving card geometry"
)

replace_once(
    """        ) * bounds.width
        let side: CGFloat = distance < 0 ? -1 : (distance > 0 ? 1 : 0)
        let sideOffset = side * inset""",
    """        ) * bounds.width * progress
        let side: CGFloat = distance < 0 ? -1 : (distance > 0 ? 1 : 0)
        let sideOffset = side * inset * progress""",
    "fan cards outward from the compact initial stack"
)

replace_once(
    """        let scaleX = 1 - depth * 0.008
        let scaleY = 1 - depth * 0.016

        return (
            width: baseWidth * scaleX,
            height: baseHeight * scaleY,
            offsetX: offsetX,
            headerOpacity: max(0, 1 - magnitude),
            shadeOpacity: min(0.28, magnitude * 0.24)
        )""",
    """        let scaleX = 1 - depth * 0.008 * progress
        let scaleY = 1 - depth * 0.016 * progress
        let entryScale = index == activePage
            ? 1 + (1 - progress) * 0.46
            : 0.88 + progress * 0.12

        return (
            width: baseWidth * scaleX,
            height: baseHeight * scaleY,
            offsetX: offsetX,
            headerOpacity: max(0, 1 - magnitude),
            shadeOpacity: min(0.28, magnitude * 0.24),
            verticalOffset: depth * (1 - progress) * 6,
            rotationY: -side * (1 - progress) * 4.5,
            entryScale: entryScale
        )""",
    "interpolate scale, vertical depth and perspective across the entrance"
)

replace_once(
    """                let projected = min(max(predicted, distance - 1), distance + 1)
                let page = deckPage + Int(projected.rounded())
                settleDeck(on: page, count: orderedApps.count)""",
    """                let projected = min(max(predicted, distance - 1), distance + 1)
                let page = deckPage + Int(projected.rounded())
                let normalizedVelocity = min(max((projected - distance) * 4.0, -6.0), 6.0)
                settleDeck(on: page, count: orderedApps.count, initialVelocity: normalizedVelocity)""",
    "preserve gesture velocity when the card carousel settles"
)

replace_once(
    "private func settleDeck(on page: Int, count: Int) {",
    "private func settleDeck(on page: Int, count: Int, initialVelocity: CGFloat = 0) {",
    "accept release velocity in the deck settling path"
)

replace_once(
    """        withAnimation(.spring(response: 0.34, dampingFraction: 0.90)) {
            deckPage = target""",
    """        withAnimation(SwitcherMotion.settle(initialVelocity: initialVelocity)) {
            deckPage = target""",
    "settle to the selected card using release velocity"
)

# Only normalize other springs inside the Strata deck; leave dock and handle animations intact.
deck_start = source.index("// MARK: - Strata-style stacked app switcher deck")
deck_end = source.index("// MARK: - Persistent right-edge multitasking handle", deck_start)
deck = source[deck_start:deck_end]
for old_spring in (
    "withAnimation(.spring(response: 0.34, dampingFraction: 0.90)) {",
    "withAnimation(.spring(response: 0.34, dampingFraction: 0.88)) {",
):
    deck = deck.replace(old_spring, "withAnimation(SwitcherMotion.settle(initialVelocity: 0)) {")
source = source[:deck_start] + deck + source[deck_end:]

replace_once(
    "withAnimation(.easeOut(duration: 0.22)) {\n            isClosing = true",
    "withAnimation(SwitcherMotion.cardDismiss) {\n            isClosing = true",
    "use a damped upward card-dismissal trajectory"
)

if "withAnimation(.spring(response: 0.40, dampingFraction: 0.88))" in source:
    raise SystemExit("Switcher preflight: legacy generic entrance spring remains.")
if "SwitcherMotion.entrance.delay(cardDelay)" not in source:
    raise SystemExit("Switcher preflight: per-card entrance timing is missing.")
if "initialVelocity: normalizedVelocity" not in source:
    raise SystemExit("Switcher preflight: horizontal release velocity is not forwarded.")
if "let sideOffset = side * inset * progress" not in source:
    raise SystemExit("Switcher preflight: the surrounding cards must fan out from the compact stack.")
if "entryScale: entryScale" not in source or "metrics.entryScale" not in source:
    raise SystemExit("Switcher preflight: full-screen-to-card entrance scale is missing.")
if '.opacity(index == initialDeckPage ? 1 : (isPresented ? 1 : 0))' not in source:
    raise SystemExit("Switcher preflight: focused app must remain visible during zoom-out.")

dock.write_text(source)
print("Installed iOS-style, velocity-aware Strata deck motion.")
