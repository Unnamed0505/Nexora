#!/usr/bin/env python3
"""Preserve the active guest across host background transitions and make the home grid truly adaptive."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-background-and-grid.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# 1. Preserve the frontmost guest scene while LiveContainer itself enters background.
# AppSceneViewController already has this lifecycle switch for PiP. On modern
# UISceneHostingController it keeps the guest scene foreground; on the legacy path
# it suppresses host-background notifications to that guest while LC is away.
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"

replace_once(
    dock,
    """    private var isObservingLifecycle = false
    private let tripleTapWindows = NSHashTable<UIWindow>.weakObjects()""",
    """    private var isObservingLifecycle = false
    private var backgroundGuestUUID: String?
    private let tripleTapWindows = NSHashTable<UIWindow>.weakObjects()""",
    "remember the guest that was active before LiveContainer backgrounding"
)

replace_once(
    dock,
    """            NotificationCenter.default.addObserver(
                self,
                selector: #selector(applicationDidBecomeActive(_:)),
                name: UIApplication.didBecomeActiveNotification,
                object: nil
            )
            NotificationCenter.default.addObserver(
                self,
                selector: #selector(deviceOrientationChanged(_:)),""",
    """            NotificationCenter.default.addObserver(
                self,
                selector: #selector(applicationDidBecomeActive(_:)),
                name: UIApplication.didBecomeActiveNotification,
                object: nil
            )
            NotificationCenter.default.addObserver(
                self,
                selector: #selector(hostWillResignActive(_:)),
                name: UIApplication.willResignActiveNotification,
                object: nil
            )
            NotificationCenter.default.addObserver(
                self,
                selector: #selector(hostWillEnterForeground(_:)),
                name: UIApplication.willEnterForegroundNotification,
                object: nil
            )
            NotificationCenter.default.addObserver(
                self,
                selector: #selector(deviceOrientationChanged(_:)),""",
    "observe real host background and foreground transitions"
)

replace_once(
    dock,
    """    @objc private func applicationDidBecomeActive(_ notification: Notification) {
        LCTripleTapFileLogger.importGuestLog()
        installForActiveScene()
    }

    @objc private func deviceOrientationChanged(_ notification: Notification) {""",
    """    @objc private func hostWillResignActive(_ notification: Notification) {
        let manager = MultitaskDockManager.shared
        let foregroundApp = manager.windowHostingView.subviews.reversed().compactMap { topView in
            manager.apps.first(where: { $0.view === topView })
        }.first(where: { app in
            guard let view = app.view else { return false }
            return !view.isHidden && view.alpha > 0.1
        })

        guard let app = foregroundApp,
              let decorated = app.view?._viewDelegate() as? DecoratedAppSceneViewController else {
            backgroundGuestUUID = nil
            NSLog("[LCBackground] no visible guest to preserve")
            return
        }

        backgroundGuestUUID = app.appUUID
        decorated.appSceneVC.setBackgroundNotificationEnabled(false)
        NSLog("[LCBackground] preserved foreground scene for %@ (%@)", app.appName, app.appUUID)
    }

    @objc private func hostWillEnterForeground(_ notification: Notification) {
        guard let uuid = backgroundGuestUUID,
              let app = MultitaskDockManager.shared.apps.first(where: { $0.appUUID == uuid }),
              let decorated = app.view?._viewDelegate() as? DecoratedAppSceneViewController else {
            return
        }

        decorated.appSceneVC.setBackgroundNotificationEnabled(true)
        NSLog("[LCBackground] restored guest lifecycle notifications for %@ (%@)", app.appName, uuid)
    }

    @objc private func applicationDidBecomeActive(_ notification: Notification) {
        LCTripleTapFileLogger.importGuestLog()
        installForActiveScene()

        guard let uuid = backgroundGuestUUID else { return }
        backgroundGuestUUID = nil
        if let app = MultitaskDockManager.shared.apps.first(where: { $0.appUUID == uuid }),
           let decorated = app.view?._viewDelegate() as? DecoratedAppSceneViewController {
            decorated.appSceneVC.setBackgroundNotificationEnabled(true)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) {
            guard UIApplication.shared.applicationState == .active else { return }
            let restored = MultitaskDockManager.shared.bringMultitaskViewToFront(uuid: uuid)
            NSLog("[LCBackground] restored guest %@ after host activation: %@", uuid, restored ? "yes" : "no")
        }
    }

    @objc private func deviceOrientationChanged(_ notification: Notification) {""",
    "restore the last foreground guest after LiveContainer becomes active"
)

# 2. Derive row count from the measured viewport and actual tile height.
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    '    @Environment(\\.verticalSizeClass) private var verticalSizeClass\n',
    '    @Environment(\\.verticalSizeClass) private var verticalSizeClass\n    @State private var measuredGridRowCount = 6\n',
    "store the measured number of visible desktop rows"
)

replace_once(
    app_list,
    """    private var appGridRowCount: Int {
        verticalSizeClass == .compact ? 3 : 6
    }""",
    """    private var appGridRowCount: Int {
        min(max(measuredGridRowCount, 1), 12)
    }

    private func updateGridRowCount(for viewportHeight: CGFloat) {
        guard viewportHeight > 0 else { return }

        let rowHeight = LCAppBannerRootView.bannerHeight
        let rowSpacing: CGFloat = 3
        let minimumRows = verticalSizeClass == .compact ? 2 : 3
        let isSearching = !searchContext.debouncedQuery.isEmpty
        let itemCount = isSearching ? filteredApps.count : sortedApps.count
        var candidateRows = 12
        var lowestCandidate = candidateRows

        // Page controls alter the usable height, and the page count depends on
        // the row count. Solve locally so SwiftUI receives one stable row count.
        for _ in 0..<8 {
            let candidateCapacity = max(1, appGridColumnCount * candidateRows)
            let requiredPages = max(1, (itemCount + candidateCapacity - 1) / candidateCapacity)
            let pageCount = isSearching ? requiredPages : max(savedHomePageCount, requiredPages)
            let isLastPage = homePage >= pageCount - 1
            let showsAddPage = !isSearching && isLastPage
            let showsDeletePage = !isSearching && isLastPage && savedHomePageCount > requiredPages
            let controlsHeight: CGFloat = (showsAddPage ? 38 : 0)
                + (pageCount > 1 ? 26 : 0)
                + (showsDeletePage ? 28 : 0)
            let usableHeight = max(0, viewportHeight - controlsHeight - 4)
            let fittedRows = Int(floor((usableHeight + rowSpacing) / (rowHeight + rowSpacing)))
            let nextRows = min(max(fittedRows, minimumRows), 12)
            lowestCandidate = min(lowestCandidate, nextRows)

            if nextRows == candidateRows {
                lowestCandidate = nextRows
                break
            }
            candidateRows = nextRows
        }

        if lowestCandidate != measuredGridRowCount {
            measuredGridRowCount = lowestCandidate
        }
    }""",
    "calculate rows from the true viewport and scaled banner height"
)

# The TabView keeps its native interactive page gesture. Animate selection changes
# only; never animate every item in filteredApps as that forces the entire grid to relayout.
replace_once(
    app_list,
    """                        .tabViewStyle(.page(indexDisplayMode: .never))
                        .environment(\\.layoutDirection, .leftToRight)""",
    """                        .tabViewStyle(.page(indexDisplayMode: .never))
                        .animation(.spring(response: 0.34, dampingFraction: 0.92), value: homePage)
                        .environment(\\.layoutDirection, .leftToRight)""",
    "keep native horizontal paging and animate only the selected page"
)

replace_once(
    app_list,
    """                        .onChange(of: searchContext.debouncedQuery) { _ in homePage = 0 }
                        .onChange(of: savedGridColumnCount) { _ in homePage = 0 }
                        .onChange(of: verticalSizeClass) { _ in homePage = 0 }
                        .onChange(of: homePageCount) { newCount in
                            homePage = min(homePage, max(0, newCount - 1))
                        }""",
    """                        .onAppear {
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: viewport.size.height) { newHeight in
                            updateGridRowCount(for: newHeight)
                        }
                        .onChange(of: homePage) { _ in
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: searchContext.debouncedQuery) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: savedGridColumnCount) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: savedGridIconScale) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: verticalSizeClass) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: homePageCount) { newCount in
                            homePage = min(homePage, max(0, newCount - 1))
                        }""",
    "recalculate desktop capacity when size, orientation, or icon scale changes"
)

# Move the empty-area drop target into a full-size background layer. Cell drop
# delegates remain on top, while the transparent background catches lower blank rows.
replace_once(
    app_list,
    """                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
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
    """                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                                .background {
                                    Color.clear
                                        .contentShape(Rectangle())
                                        .onDrop(
                                            of: [.text],
                                            delegate: AppGridReorderDelegate(
                                                targetIndex: min(pageIndex * appPageCapacity + pageApps.count, sharedAppSortManager.sortedApps.count),
                                                isEnabled: searchContext.debouncedQuery.isEmpty,
                                                draggedAppID: $draggedAppID,
                                                sortManager: sharedAppSortManager
                                            )
                                        )
                                }
                                .contentShape(Rectangle())""",
    "attach empty-area drop handling to the full page-sized grid background"
)

# 3. Scale actual cell height with the icon-size setting so extra vertical rows
# become physically available; the icon itself already uses the same scale transform.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    "    static let bannerHeight: CGFloat = 92",
    """    static var bannerHeight: CGFloat {
        let storedScale = LCUtils.appGroupUserDefault.double(forKey: "LCNativeGridIconScale")
        let scale = storedScale == 0 ? 1.0 : min(max(storedScale, 0.70), 1.35)
        return 92 * CGFloat(scale)
    }""",
    "make each app tile height follow the icon-size control"
)

controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(
    controller,
    """        configuration = LCAppBannerConfiguration(
            model: model,
            dynamicColors: dynamicColors,
            darkModeIcon: darkModeIcon
        )
        refreshView()""",
    """        configuration = LCAppBannerConfiguration(
            model: model,
            dynamicColors: dynamicColors,
            darkModeIcon: darkModeIcon
        )
        preferredContentSize = CGSize(width: 0, height: LCAppBannerRootView.bannerHeight)
        bannerView.invalidateIntrinsicContentSize()
        bannerView.setNeedsLayout()
        refreshView()""",
    "refresh UIKit tile height when the user changes icon scale"
)

# 4. Final preflight guards.
final_list = app_list.read_text()
if "verticalSizeClass == .compact ? 3 : 6" in final_list:
    raise SystemExit("Final preflight: fixed three/six-row desktop capacity remains.")
if "private func updateGridRowCount(for viewportHeight: CGFloat)" not in final_list:
    raise SystemExit("Final preflight: measured row-count calculation is missing.")
if ".animation(.spring(response: 0.34, dampingFraction: 0.92), value: homePage)" not in final_list:
    raise SystemExit("Final preflight: page-selection animation is missing.")
if ".animation(searchContext.isTyping ? nil : .easeInOut, value: filteredApps)" in final_list:
    raise SystemExit("Final preflight: heavy whole-grid data animation has returned.")
if ".background {" not in final_list or "targetIndex: min(pageIndex * appPageCapacity + pageApps.count" not in final_list:
    raise SystemExit("Final preflight: full-size lower-page drop target is missing.")
if "static var bannerHeight: CGFloat" not in banner.read_text():
    raise SystemExit("Final preflight: tile height is not linked to icon scale.")

dock_text = dock.read_text()
for marker in (
    "hostWillResignActive(_:)",
    "hostWillEnterForeground(_:)",
    "setBackgroundNotificationEnabled(false)",
    "setBackgroundNotificationEnabled(true)",
    "restored guest %@ after host activation",
):
    if marker not in dock_text:
        raise SystemExit(f"Final preflight: background lifecycle handling is missing: {marker}")

print("PASS: guest foreground restoration, smooth page selection, adaptive rows, scaled tiles, and full-area drops.")
