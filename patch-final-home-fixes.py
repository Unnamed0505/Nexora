#!/usr/bin/env python3
"""Final desktop and appearance repairs applied after all feature patches."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-final-home-fixes.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"{label}: expected exactly one matching source block, found {count} in {path}"
        )
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


def remove_between(path: Path, start_marker: str, end_marker: str, label: str) -> None:
    source = path.read_text()
    if source.count(start_marker) != 1:
        raise SystemExit(f"{label}: expected one start marker in {path}")
    start = source.index(start_marker)
    end = source.index(end_marker, start)
    if end <= start:
        raise SystemExit(f"{label}: markers are out of order in {path}")
    path.write_text(source[:start] + source[end:])
    print(f"Removed {label}: {path.relative_to(root)}")


# 1. Remove AMOLED Black only. Preserve System/Light/Dark, Photos wallpaper,
# dynamic colors, and the normal system-owned tab/navigation surfaces.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    '                Text("AMOLED Black").tag("amoled")\n',
    "",
    "remove the unsupported AMOLED Black appearance option"
)
replace_once(
    settings,
    '.background(interfaceTheme == "amoled" ? Color.black : Color(UIColor.systemGroupedBackground))',
    ".background(Color(UIColor.systemGroupedBackground))",
    "restore the native Settings version-row background"
)
replace_once(
    settings,
    """            .modifier(LCHideScrollContentBackgroundCompatibility())
            .background {
                Color.black
                    .opacity(interfaceTheme == "amoled" ? 1 : 0)
                    .ignoresSafeArea()
            }
""",
    "",
    "remove the AMOLED-only Settings viewport background"
)

tabs = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
replace_once(
    tabs,
    '    @AppStorage("LCInterfaceTheme", store: LCUtils.appGroupUserDefault) private var interfaceTheme = "system"\n',
    "",
    "remove the tab-bar AMOLED preference"
)
replace_once(
    tabs,
    """        .background {
            if interfaceTheme == "amoled" { Color.black.ignoresSafeArea() }
        }
        .modifier(LCTabBarBackgroundCompatibility(isAMOLED: interfaceTheme == "amoled"))
        .onAppear { applyTabBarAppearance() }
        .onChange(of: interfaceTheme) { _ in applyTabBarAppearance() }
""",
    "",
    "remove global AMOLED tab and navigation bar overrides"
)
remove_between(
    tabs,
    "    private func applyTabBarAppearance() {",
    "    func dispatchURL(url: URL) {",
    "the AMOLED UIKit appearance override"
)

display_preferences = root / "LiveContainerSwiftUI/Utilities/LCDisplayPreferences.swift"
display_source = display_preferences.read_text()
tab_bar_modifier = "struct LCTabBarBackgroundCompatibility: ViewModifier {"
if display_source.count(tab_bar_modifier) != 1:
    raise SystemExit("Expected exactly one AMOLED tab-bar compatibility modifier.")
display_preferences.write_text(
    display_source[:display_source.index(tab_bar_modifier)].rstrip() + "\n"
)
print("Removed the unused AMOLED tab-bar compatibility modifier.")

wallpaper = root / "LiveContainerSwiftUI/Utilities/LCInterfaceWallpaperBackground.swift"
replace_once(
    wallpaper,
    '    @AppStorage("LCInterfaceTheme", store: LCUtils.appGroupUserDefault) private var theme = "system"\n',
    "",
    "remove the AMOLED theme dependency from wallpaper rendering"
)
replace_once(
    wallpaper,
    """                if enabled, let image = UIImage(contentsOfFile: wallpaperURL.path) {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                        .frame(width: geometry.size.width, height: geometry.size.height)
                        .clipped()
                        .overlay { Color.black.opacity(theme == "amoled" ? 0.0 : 0.16) }
                } else if theme == "amoled" {
                    Color.black
                } else {
                    Color.clear
                }""",
    """                if enabled, let image = UIImage(contentsOfFile: wallpaperURL.path) {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                        .frame(width: geometry.size.width, height: geometry.size.height)
                        .clipped()
                        .overlay { Color.black.opacity(0.16) }
                } else {
                    Color.clear
                }""",
    "render wallpaper without AMOLED-created black bars"
)

dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
replace_once(
    dock,
    'let colorScheme: ColorScheme? = (theme == "dark" || theme == "amoled") ? .dark : (theme == "light" ? .light : nil)',
    'let colorScheme: ColorScheme? = theme == "dark" ? .dark : (theme == "light" ? .light : nil)',
    "restore standard System/Light/Dark switcher appearance"
)

app_root = root / "LiveContainerSwiftUI/App/LiveContainerSwiftUIApp.swift"
replace_once(
    app_root,
    """(interfaceTheme == "dark" || interfaceTheme == "amoled") ? .dark :
                    (interfaceTheme == "light" ? .light : nil)
                )""",
    """interfaceTheme == "dark" ? .dark :
                    (interfaceTheme == "light" ? .light : nil)
                )
                .onAppear {
                    if interfaceTheme == "amoled" {
                        interfaceTheme = "system"
                    }
                }""",
    "restore the normal app color scheme and reset old AMOLED preference"
)

# 2. Give the app grid a real portrait/landscape capacity. The old fixed five
# rows could extend below the visible landscape viewport, making the lower
# cells impossible to reach and drop onto.
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    '    @Environment(\\.horizontalSizeClass) private var horizontalSizeClass\n',
    '    @Environment(\\.horizontalSizeClass) private var horizontalSizeClass\n    @Environment(\\.verticalSizeClass) private var verticalSizeClass\n',
    "read the actual vertical size class for desktop capacity"
)
replace_once(
    app_list,
    """    private var appPageCapacity: Int {
        appGridColumnCount * 5
    }""",
    """    private var appGridRowCount: Int {
        verticalSizeClass == .compact ? 3 : 6
    }

    private var appPageCapacity: Int {
        appGridColumnCount * appGridRowCount
    }""",
    "size page capacity to three landscape rows or six portrait rows"
)
replace_once(
    app_list,
    """    private var homePageCount: Int {
        max(savedHomePageCount, max(1, (filteredApps.count + appPageCapacity - 1) / appPageCapacity))
    }""",
    """    private var minimumHomePageCount: Int {
        max(1, (filteredApps.count + appPageCapacity - 1) / appPageCapacity)
    }

    private var homePageCount: Int {
        max(savedHomePageCount, minimumHomePageCount)
    }""",
    "separate populated pages from manually added empty pages"
)

# Avoid re-rendering every icon during a page swipe or an order change.
replace_once(
    app_list,
    """                        .onChange(of: filteredApps) { _ in homePage = 0 }
                        .onChange(of: savedGridColumnCount) { _ in homePage = 0 }
                        .animation(searchContext.isTyping ? nil : .easeInOut, value: filteredApps)""",
    """                        .onChange(of: searchContext.debouncedQuery) { _ in homePage = 0 }
                        .onChange(of: savedGridColumnCount) { _ in homePage = 0 }
                        .onChange(of: verticalSizeClass) { _ in homePage = 0 }
                        .onChange(of: homePageCount) { newCount in
                            homePage = min(homePage, max(0, newCount - 1))
                        }""",
    "remove whole-grid animation and reset only when search or layout changes"
)
replace_once(
    app_list,
    """                                let nextPage = savedHomePageCount
                                savedHomePageCount += 1""",
    """                                let nextPage = homePageCount
                                savedHomePageCount = nextPage + 1""",
    "append a page after all currently populated and saved pages"
)
replace_once(
    app_list,
    ".frame(height: max(0, viewport.size.height - (homePage == homePageCount - 1 ? 38 : 0) - (homePageCount > 1 ? 26 : 0)))",
    ".frame(height: max(0, viewport.size.height - (homePage == homePageCount - 1 ? 38 + (savedHomePageCount > minimumHomePageCount ? 28 : 0) : 0) - (homePageCount > 1 ? 26 : 0)))",
    "reserve the correct space for Add Page, Delete Page, and page indicators"
)

# The cell-level target now uses a stable global insertion index. Add a drop
# target to the entire grid so empty cells at the bottom of a page also work.
replace_once(
    app_list,
    """                                let pageApps = Array(filteredApps.dropFirst(pageIndex * appPageCapacity).prefix(appPageCapacity))
                                LazyVGrid(columns: appGridColumns, alignment: .leading, spacing: 8) {""",
    """                                let pageApps = Array(filteredApps.dropFirst(pageIndex * appPageCapacity).prefix(appPageCapacity))
                                LazyVGrid(columns: appGridColumns, alignment: .leading, spacing: 4) {""",
    "fit all three compact landscape rows inside the visible page viewport"
)
replace_once(
    app_list,
    '                                    ForEach(pageApps, id: \\.self) { app in\n',
    '                                    ForEach(pageApps.indices, id: \\.self) { index in\n                                        let app = pageApps[index]\n',
    "give each app tile a stable page-relative index"
)
replace_once(
    app_list,
    """                                                guard let uniqueID = sharedAppSortManager.getUniqueIdentifier(for: app) else {
                                                    return NSItemProvider()
                                                }""",
    """                                                guard searchContext.debouncedQuery.isEmpty,
                                                      let uniqueID = sharedAppSortManager.getUniqueIdentifier(for: app) else {
                                                    return NSItemProvider()
                                                }""",
    "avoid changing global order while the app list is filtered"
)
replace_once(
    app_list,
    """                                                delegate: AppGridReorderDelegate(
                                                    targetApp: app,
                                                    draggedAppID: $draggedAppID,
                                                    sortManager: sharedAppSortManager
                                                )""",
    """                                                delegate: AppGridReorderDelegate(
                                                    targetIndex: pageIndex * appPageCapacity + index,
                                                    isEnabled: searchContext.debouncedQuery.isEmpty,
                                                    draggedAppID: $draggedAppID,
                                                    sortManager: sharedAppSortManager
                                                )""",
    "route tile drops to the exact global position"
)
replace_once(
    app_list,
    """                                .padding(.top, 10)
                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)""",
    """                                .padding(.top, 4)
                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                                .contentShape(Rectangle())
                                .onDrop(
                                    of: [.text],
                                    delegate: AppGridReorderDelegate(
                                        targetIndex: min(pageIndex * appPageCapacity + pageApps.count, sharedAppSortManager.sortedApps.count),
                                        isEnabled: searchContext.debouncedQuery.isEmpty,
                                        draggedAppID: $draggedAppID,
                                        sortManager: sharedAppSortManager
                                    )
                                )""",
    "allow drops in unused grid space, including the bottom row"
)

# Slightly tighten the app tile so three landscape rows fit above the page controls.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    "static let bannerHeight: CGFloat = 96",
    "static let bannerHeight: CGFloat = 92",
    "fit the complete third landscape row above the page controls"
)
replace_once(
    banner,
    "iconImageView.widthAnchor.constraint(equalToConstant: 56)",
    "iconImageView.widthAnchor.constraint(equalToConstant: 52)",
    "slightly compact the landscape app icon width"
)
replace_once(
    banner,
    "iconImageView.heightAnchor.constraint(equalToConstant: 56)",
    "iconImageView.heightAnchor.constraint(equalToConstant: 52)",
    "slightly compact the landscape app icon height"
)

# 3. The old page counter supported Add Page but never offered a way back.
# Delete is shown only for the trailing manually-created empty page; populated
# pages are never deleted or have their apps discarded.
replace_once(
    app_list,
    """                            .buttonStyle(.plain)
                        }

                        if homePageCount > 1 {""",
    """                            .buttonStyle(.plain)

                            if savedHomePageCount > minimumHomePageCount {
                                Button {
                                    let newPageCount = max(minimumHomePageCount, savedHomePageCount - 1)
                                    savedHomePageCount = newPageCount
                                    withAnimation(.easeInOut(duration: 0.22)) {
                                        homePage = min(homePage, max(0, newPageCount - 1))
                                    }
                                } label: {
                                    Label("Delete Page", systemImage: "minus")
                                        .font(.system(size: 11, weight: .medium))
                                        .foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity)
                                        .frame(height: 28)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                            }
                        }

                        if homePageCount > 1 {""",
    "add deletion for the trailing empty desktop page"
)

# 4. Reordering works across tiles and blank grid space, and preserves the
# insertion point when moving an item forward in the array.
helper_start = "private struct AppGridReorderDelegate: DropDelegate {"
helper_end = "\n}\n"
source = app_list.read_text()
if source.count(helper_start) != 1:
    raise SystemExit("AppGridReorderDelegate declaration is missing or duplicated.")
start = source.index(helper_start)
end = source.index(helper_end, start) + len(helper_end)
new_helper = """private struct AppGridReorderDelegate: DropDelegate {
    let targetIndex: Int
    let isEnabled: Bool
    @Binding var draggedAppID: String?
    let sortManager: LCAppSortManager

    func dropEntered(info: DropInfo) {
        guard isEnabled,
              let draggedAppID,
              let sourceIndex = sortManager.sortedApps.firstIndex(where: {
                  sortManager.matches(uniqueId: draggedAppID, app: $0)
              }) else { return }

        let boundedTarget = min(max(targetIndex, 0), sortManager.sortedApps.count)
        var reordered = sortManager.sortedApps
        let moving = reordered.remove(at: sourceIndex)
        let destination = sourceIndex < boundedTarget ? boundedTarget - 1 : boundedTarget
        let insertionIndex = min(max(destination, 0), reordered.count)
        guard insertionIndex != sourceIndex else { return }
        reordered.insert(moving, at: insertionIndex)

        let visibleIDs = reordered.compactMap { sortManager.getUniqueIdentifier(for: $0) }
        let otherIDs = sortManager.customSortOrder.filter { !visibleIDs.contains($0) }
        sortManager.customSortOrder = visibleIDs + otherIDs
        sortManager.appSortType = .custom
    }

    func dropUpdated(info: DropInfo) -> DropProposal? {
        DropProposal(operation: .move)
    }

    func performDrop(info: DropInfo) -> Bool {
        draggedAppID = nil
        return true
    }
}
"""
app_list.write_text(source[:start] + new_helper + source[end:])
print("Patched AppGridReorderDelegate: page-relative insertion and empty-area drops")

# Final preflight: fail before Xcode if AMOLED-only code, old fixed five-row
# capacity, or the non-removable page implementation is still present.
checks = {
    settings: ('AMOLED Black', 'interfaceTheme == "amoled"', 'opacity(interfaceTheme == "amoled"'),
    tabs: ('amoled', 'LCTabBarBackgroundCompatibility', 'applyTabBarAppearance'),
    wallpaper: ('amoled', 'LCInterfaceTheme'),
    display_preferences: ('LCTabBarBackgroundCompatibility',),
    dock: ('theme == "amoled"',),
}
for path, forbidden in checks.items():
    text = path.read_text()
    for marker in forbidden:
        if marker in text:
            raise SystemExit(f"Final preflight: obsolete AMOLED code remains in {path}: {marker}")

root_source = app_root.read_text()
if root_source.count('if interfaceTheme == "amoled"') != 1:
    raise SystemExit("Final preflight: persisted AMOLED preference must be reset exactly once.")
if "private var appGridRowCount: Int" not in app_list.read_text():
    raise SystemExit("Final preflight: adaptive landscape/portrait row count is missing.")
if 'Label("Delete Page"' not in app_list.read_text():
    raise SystemExit("Final preflight: Delete Page control is missing.")
if "targetIndex: pageIndex * appPageCapacity + index" not in app_list.read_text():
    raise SystemExit("Final preflight: tile drop targets are not page-indexed.")
final_app_list = app_list.read_text()
if "targetIndex: min(pageIndex * appPageCapacity + pageApps.count" not in final_app_list:
    raise SystemExit("Final preflight: grid-wide drop target is missing.")
if "appGridColumnCount * 5" in final_app_list:
    raise SystemExit("Final preflight: stale fixed five-row capacity remains.")
if ".animation(searchContext.isTyping ? nil : .easeInOut, value: filteredApps)" in final_app_list:
    raise SystemExit("Final preflight: the whole-grid animation that caused paging jitter remains.")
print("PASS: AMOLED removed; wallpaper preserved; page controls, orientation-aware capacity, and empty-area reordering are installed.")
