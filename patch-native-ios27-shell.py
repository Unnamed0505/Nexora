#!/usr/bin/env python3
"""Finish the native iOS-style LiveContainer desktop and edge switcher."""

from pathlib import Path
import json
import re
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-native-ios27-shell.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching source block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


def replace_between(path: Path, start_marker: str, end_marker: str, replacement: str, label: str) -> None:
    source = path.read_text()
    if source.count(start_marker) != 1:
        raise SystemExit(f"{label}: expected one start marker in {path}")
    start = source.index(start_marker)
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"{label}: end marker not found in {path}")
    path.write_text(source[:start] + replacement + source[end:])
    print(f"Patched {label}: {path.relative_to(root)}")


app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"

# patch-home-screen.py already moves the install action into the native bottom
# tab bar and removes the top plus, top link, search field and navigation bar.
# Keep that single existing bottom control; do not create a second plus button.
source = app_list.read_text()
for forbidden in (
    'Label("add", systemImage: "plus")',
    '.searchable(text: $searchContext.query)',
):
    if forbidden in source:
        raise SystemExit(f"Desktop chrome verification failed: unexpected {forbidden}")
if ".navigationBarHidden(true)" not in source:
    raise SystemExit("The existing Home Screen navigation bar is not hidden.")
source, toolbar_count = re.subn(r"\n\s*\.toolbar\s*\{\s*\}", "", source, count=1)
if toolbar_count:
    app_list.write_text(source)
elif ".toolbar" in source.split("var JITEnablingModal", 1)[0] and "ToolbarItem" in source.split("var JITEnablingModal", 1)[0]:
    raise SystemExit("Unexpected residual toolbar controls remain on the Home Screen.")

# Persistent, unrestricted icon positions. The canvas expands when icons are
# moved further down, while the bottom control area remains outside the canvas.
replace_once(
    app_list,
    "    @State private var draggedAppID: String? = nil\n",
    """    @State private var draggedAppID: String? = nil
    @AppStorage("LCHomeFreePositions", store: LCUtils.appGroupUserDefault)
    private var homeFreePositionsJSON = "{}"
    @State private var homeFreePositions: [String: CGPoint] = [:]
    @State private var activeHomeDragID: String? = nil
    @State private var activeHomeDragOrigin: CGPoint? = nil
""",
    "add persistent free-position desktop state"
)

replace_once(
    app_list,
    "    // ipa choosing stuff\n",
    """    private let homeTileWidth: CGFloat = 78
    private let homeTileHeight: CGFloat = 104

    private func homeTileIdentifier(for app: LCAppModel) -> String {
        sharedAppSortManager.getUniqueIdentifier(for: app) ?? app.bundleIdentifier
    }

    private func restoreHomeFreePositions() {
        guard let data = homeFreePositionsJSON.data(using: .utf8),
              let stored = try? JSONDecoder().decode([String: [Double]].self, from: data) else {
            return
        }
        var restored: [String: CGPoint] = [:]
        for (identifier, coordinates) in stored where coordinates.count == 2 {
            restored[identifier] = CGPoint(x: coordinates[0], y: coordinates[1])
        }
        homeFreePositions = restored
    }

    private func persistHomeFreePositions() {
        let stored = homeFreePositions.mapValues { [Double($0.x), Double($0.y)] }
        guard let data = try? JSONEncoder().encode(stored),
              let encoded = String(data: data, encoding: .utf8) else {
            return
        }
        homeFreePositionsJSON = encoded
    }

    private func defaultHomePosition(index: Int, width: CGFloat) -> CGPoint {
        let spacingCount = max(1, Int((width - 24) / (homeTileWidth + 16)))
        let spacing = (width - CGFloat(spacingCount) * homeTileWidth) / CGFloat(spacingCount + 1)
        let column = index % spacingCount
        let row = index / spacingCount
        return CGPoint(
            x: spacing + homeTileWidth / 2 + CGFloat(column) * (homeTileWidth + spacing),
            y: 70 + CGFloat(row) * 132
        )
    }

    private func homePosition(for app: LCAppModel, index: Int, width: CGFloat) -> CGPoint {
        let identifier = homeTileIdentifier(for: app)
        return homeFreePositions[identifier] ?? defaultHomePosition(index: index, width: width)
    }

    private func homeDesktopHeight(width: CGFloat) -> CGFloat {
        let lastIconY = filteredApps.enumerated().map { index, app in
            homePosition(for: app, index: index, width: width).y
        }.max() ?? 0
        return max(UIScreen.main.bounds.height - 190, lastIconY + homeTileHeight / 2 + 44, 500)
    }

    // ipa choosing stuff
""",
    "support free movement anywhere on the vertically unbounded desktop"
)

# Replace the grid-only drop targets with a free-position canvas. A drag uses
# the icon's initial centre and clamps only horizontally; vertical growth is unlimited.
replace_between(
    app_list,
    "                    LazyVGrid(columns: appGridColumns, alignment: .center, spacing: 18) {",
    "\n                }\n\n                VStack {",
    """                    GeometryReader { desktop in
                        ZStack(alignment: .topLeading) {
                            ForEach(filteredApps, id: \\.self) { app in
                                let index = filteredApps.firstIndex(of: app) ?? 0
                                let identifier = homeTileIdentifier(for: app)
                                let defaultPosition = defaultHomePosition(index: index, width: desktop.size.width)
                                let currentPosition = homeFreePositions[identifier] ?? defaultPosition

                                LCAppBanner(appModel: app, delegate: self)
                                    .frame(width: homeTileWidth, height: homeTileHeight)
                                    .position(currentPosition)
                                    .zIndex(activeHomeDragID == identifier ? 2 : 1)
                                    .simultaneousGesture(
                                        DragGesture(minimumDistance: 8)
                                            .onChanged { value in
                                                if activeHomeDragID != identifier {
                                                    activeHomeDragID = identifier
                                                    activeHomeDragOrigin = homeFreePositions[identifier] ?? defaultPosition
                                                }
                                                guard let origin = activeHomeDragOrigin else { return }
                                                let halfWidth = homeTileWidth / 2
                                                homeFreePositions[identifier] = CGPoint(
                                                    x: min(max(halfWidth, origin.x + value.translation.width),
                                                           desktop.size.width - halfWidth),
                                                    y: max(homeTileHeight / 2, origin.y + value.translation.height)
                                                )
                                            }
                                            .onEnded { _ in
                                                persistHomeFreePositions()
                                                activeHomeDragID = nil
                                                activeHomeDragOrigin = nil
                                            }
                                    )
                            }
                        }
                        .frame(width: desktop.size.width,
                               height: homeDesktopHeight(width: desktop.size.width))
                        .onAppear(perform: restoreHomeFreePositions)
                    }
                    .frame(height: homeDesktopHeight(width: UIScreen.main.bounds.width))
                    .animation(.interactiveSpring(response: 0.28, dampingFraction: 0.86),
                               value: homeFreePositions)""",
    "replace the rigid app grid with a freeform desktop"
)

# patch-home-screen.py already installs persistent custom app-icon storage,
# a Photos picker and Change App Icon / Reset App Icon in the native long-press
# menu. Keep this single implementation; only verify that it remains present.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
if "LCCustomAppIconStore" not in banner.read_text():
    raise SystemExit("The existing per-app icon store is missing.")
if 'title: "Change App Icon"' not in controller.read_text():
    raise SystemExit("The existing long-press Change App Icon action is missing.")

# Only the edge handle owns switcher activation. Disable the guest-side
# three-finger relay; the two-second edge hold and short edge tap stay intact.
live_process = root / "LiveProcess/LivePlugIn.m"
replace_once(
    live_process,
    "    [[LCGuestTripleTapRelay shared] start];\n",
    "",
    "remove non-edge switcher activation"
)

# The card swipe-up gesture already terminates the corresponding guest.
# Remove the explanatory overlay text for a clean, native-style switcher.
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
helper_text = """                Text("Swipe up on a card to close · Tap empty space to cancel")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(.white.opacity(0.72))
                    .padding(.bottom, 14)
"""
if helper_text in dock.read_text():
    replace_once(
        dock,
        helper_text,
        "",
        "remove switcher helper text and leave the cards unobstructed"
    )
else:
    print("Switcher helper text already removed by the base polish patch.")


# The previous build failed while linking ShareExtension because the static
# transport archive was searched but never linked. Keep all existing frameworks.
xcconfig = root / "xcconfigs/ShareExtension.xcconfig"
source = xcconfig.read_text()
old_flags = "OTHER_LDFLAGS = $(inherited) -Wl,-hidden-lidevice_ffi -framework JavaScriptCore"
new_flags = "OTHER_LDFLAGS = $(inherited) -lidevice_ffi -Wl,-hidden-lidevice_ffi -framework JavaScriptCore"
if source.count(old_flags) == 1:
    xcconfig.write_text(source.replace(old_flags, new_flags, 1))
elif source.count("-lidevice_ffi") != 1:
    raise SystemExit("Built-in JIT linker: expected the pinned libidevice_ffi to be linked exactly once.")
print("Patched Built-in JIT static-library linker flags.")

print("Native iOS desktop, icon customization, and edge-only app switcher patch completed.")
