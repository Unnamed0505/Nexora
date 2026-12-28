#!/usr/bin/env python3
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ios27-switcher.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


def replace_method(path: Path, signature: str, next_signature: str, replacement: str, label: str) -> None:
    source = path.read_text()
    if source.count(signature) != 1:
        raise SystemExit(f"{label}: method start must occur exactly once")
    start = source.index(signature)
    end = source.find(next_signature, start + len(signature))
    if end < 0:
        raise SystemExit(f"{label}: following method boundary not found")
    path.write_text(source[:start] + replacement + source[end:])
    print(f"Patched {label}")


# The old dock surface is removed from presentation; its virtual-window manager
# remains intact because it owns the actual guest process/window lifecycle.
replace_method(
    dock,
    "    @objc public func showDock() {",
    "    @objc public func hideDock() {",
    """    @objc public func showDock() {
        EdgeMultitaskHandleController.shared.show()
    }

""",
    "replace the old dock display with the persistent edge handle"
)
replace_method(
    dock,
    "    @objc public func hideDock() {",
    "    @objc public func animateFrame(to finalFrame: CGRect) {",
    """    @objc public func hideDock() {
        DispatchQueue.main.async {
            self.isVisible = false
            self.hostingController?.view.removeFromSuperview()
        }
    }

""",
    "remove the legacy dock surface"
)

# The old Dock width/collapse controls no longer affect the edge handle.
# Keep the rest of the multitasking settings that govern guest-window lifecycle.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCMultitaskSettingView.swift"
replace_once(
    settings,
    """            Section {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("lc.settings.dockWidth".loc)
                            .foregroundColor(.primary)
                        Spacer()
                        Text("\\(Int(dockWidth))px")
                            .foregroundColor(.secondary)
                            .font(.caption)
                    }
                    Slider(value: $dockWidth, in: 20...120) {
                        Text("lc.settings.dockWidth".loc)
                    }
                    .tint(.accentColor)
                }
                .padding(.vertical, 4)
                Toggle(isOn: $hideCollapsedDock) {
                    Text("lc.settings.hideCollapsedDock".loc)
                }
            }
""",
    "",
    "remove obsolete floating Dock width and collapse controls"
)

# The edge handle replaces the old Dock UI. Its running-app registry must
# remain active regardless of the legacy Dock preference.
replace_once(
    dock,
    """    func show() {
        installForActiveScene()
    }""",
    """    func show() {
        start()
    }""",
    "start observing scene and application lifecycle when the edge handle appears"
)

replace_once(
    dock,
    """    @objc public func removeRunningApp(_ appUUID: String) {
        guard isDockEnabled() else { return }
        
        DispatchQueue.main.async {""",
    """    @objc public func removeRunningApp(_ appUUID: String) {
        DispatchQueue.main.async {""",
    "keep app-removal tracking independent of the legacy Dock setting"
)

replace_once(
    dock,
    """    @objc public func addRunningAppWithInfo(_ appInfo: LCAppInfo?, appUUID: String, view: UIView?) {
        guard isDockEnabled() else { return }

        DispatchQueue.main.async {
            if let index = self.apps.firstIndex(where: { $0.appUUID == appUUID }) {
                let existing = self.apps[index]
                let resolvedInfo = appInfo ?? existing.appInfo
                let resolvedView = view ?? existing.view
                let resolvedName = resolvedInfo?.displayName() ?? existing.appName
                if let resolvedView {
                    EdgeMultitaskHandleController.shared.installThreeFingerGesture(on: resolvedView)
                }
                self.apps[index] = DockAppModel(
                    appName: resolvedName,
                    appUUID: appUUID,
                    appInfo: resolvedInfo,
                    view: resolvedView
                )
                if self.isVisible {
                    self.updateDockFrame()
                }
                return
            }

            let appName = appInfo?.displayName() ?? "Unknown App"
            let appModel = DockAppModel(appName: appName, appUUID: appUUID, appInfo: appInfo, view: view)
            if let view {
                EdgeMultitaskHandleController.shared.installThreeFingerGesture(on: view)
            }
            self.apps.append(appModel)

            if self.apps.count == 1 {
                self.showDock()
            } else if self.isVisible {
                self.updateDockFrame()
            }
        }
    }
""",
    """    @objc public func addRunningAppWithInfo(_ appInfo: LCAppInfo?, appUUID: String, view: UIView?) {
        DispatchQueue.main.async {
            if let index = self.apps.firstIndex(where: { $0.appUUID == appUUID }) {
                let existing = self.apps[index]
                let resolvedInfo = appInfo ?? existing.appInfo
                let resolvedView = view ?? existing.view
                let resolvedName = resolvedInfo?.displayName() ?? existing.appName
                if let resolvedView {
                    EdgeMultitaskHandleController.shared.installThreeFingerGesture(on: resolvedView)
                }
                self.apps[index] = DockAppModel(
                    appName: resolvedName,
                    appUUID: appUUID,
                    appInfo: resolvedInfo,
                    view: resolvedView
                )
                if self.isVisible {
                    self.updateDockFrame()
                }
                return
            }

            let appName = appInfo?.displayName() ?? "Unknown App"
            let appModel = DockAppModel(appName: appName, appUUID: appUUID, appInfo: appInfo, view: view)
            if let view {
                EdgeMultitaskHandleController.shared.installThreeFingerGesture(on: view)
            }
            self.apps.append(appModel)

            if self.apps.count == 1 {
                self.showDock()
            } else if self.isVisible {
                self.updateDockFrame()
            }
        }
    }
""",
    "track all guest apps even when the old Dock preference is disabled"
)

# A short press returns to the one existing LC home screen. A two-second hold
# presents the new card switcher. A tap waits for the long-press recognizer to fail.
replace_method(
    dock,
    "private func configureGestures(on handle: EdgeMultitaskHandleView) {",
    "private func bringToFront() {",
    """private func configureGestures(on handle: EdgeMultitaskHandleView) {
        guard handle.gestureRecognizers?.isEmpty ?? true else { return }
        let longPress = UILongPressGestureRecognizer(target: self, action: #selector(openSwitcher(_:)))
        longPress.minimumPressDuration = 2.0
        longPress.allowableMovement = 12
        longPress.cancelsTouchesInView = false

        let tap = UITapGestureRecognizer(target: self, action: #selector(returnToHome))
        tap.cancelsTouchesInView = false
        tap.require(toFail: longPress)

        handle.addGestureRecognizer(longPress)
        handle.addGestureRecognizer(tap)
    }

""",
    "make right-edge handle use short tap for Home and two-second hold for switcher"
)

replace_method(
    dock,
    "@objc private func openSwitcher() {",
    "@objc private func handleSwipe(",
    """@objc private func returnToHome() {
        let manager = MultitaskDockManager.shared
        manager.dismissAppSwitcher()
        manager.minimizeForegroundWindowForHome()
    }

    @objc private func openSwitcher(_ gesture: UILongPressGestureRecognizer) {
        guard gesture.state == .began else { return }
        MultitaskDockManager.shared.showAppSwitcher()
    }

""",
    "separate Home and switcher actions"
)

# Keep the last visual state for each running guest across switcher dismissals.
# Each guest is snapshotted as it leaves the foreground by the existing
# minimizeWindow hook. Do not clear the cache just because the cards were closed.
replace_once(
    dock,
    """            self.switcherPreviews.removeAll()
            self.switcherPreviewRects.removeAll()""",
    """            // Keep the latest per-app previews until that guest process exits.""",
    "retain each running app's last preview after dismissing the switcher"
)

replace_once(
    dock,
    """            self.apps.removeAll { $0.appUUID == appUUID }""",
    """            self.apps.removeAll { $0.appUUID == appUUID }
            self.switcherPreviews.removeValue(forKey: appUUID)
            self.switcherPreviewRects.removeValue(forKey: appUUID)""",
    "release the preview only when its app is actually closed"
)

# Capture the currently visible guest before another guest is brought forward.
replace_once(
    dock,
    """    func bringMultitaskViewToFront(uuid: String, from center: CGPoint? = nil) -> Bool {
        guard let windowScene = UIApplication.shared.connectedScenes.first as? UIWindowScene else {""",
    """    func bringMultitaskViewToFront(uuid: String, from center: CGPoint? = nil) -> Bool {
        if let foregroundApp = self.windowHostingView.subviews.reversed().compactMap({ topView in
            self.apps.first(where: { $0.view === topView })
        }).first(where: { candidate in
            guard let view = candidate.view else { return false }
            return !view.isHidden && view.alpha > 0.1
        }) {
            self.captureSwitcherPreview(for: foregroundApp)
        }

        guard let windowScene = UIApplication.shared.connectedScenes.first as? UIWindowScene else {""",
    "cache the outgoing guest snapshot before app-to-app switching"
)

# Full-screen preview cards: no icon/name footer, labels, buttons or utility chrome.
replace_once(
    dock,
    """    private var cardWidth: CGFloat { min(UIScreen.main.bounds.width * 0.78, 340) }
    private var cardHeight: CGFloat { min(UIScreen.main.bounds.height * 0.72, 680) }""",
    """    private var cardWidth: CGFloat { min(UIScreen.main.bounds.width * 0.84, 356) }
    private var cardHeight: CGFloat { min(UIScreen.main.bounds.height * 0.76, 720) }""",
    "set iOS-style portrait card proportions"
)

replace_once(
    dock,
    "            .frame(height: cardHeight - 70)",
    "            .frame(height: cardHeight)",
    "extend the captured app image over the entire card"
)

footer_start = """            HStack(spacing: 10) {
                if let icon = app.appInfo?.iconIsDarkIcon(false) {"""
footer_end = """            .background(.regularMaterial)
"""
source = dock.read_text()
if source.count(footer_start) != 1:
    raise SystemExit("The app-name footer start was not found exactly once.")
start = source.index(footer_start)
end = source.find(footer_end, start)
if end < 0:
    raise SystemExit("The app-name footer end was not found.")
end += len(footer_end)
dock.write_text(source[:start] + source[end:])
print("Patched full-bleed switcher cards without footer metadata")

replace_once(
    dock,
    """.clipShape(RoundedRectangle(cornerRadius: 30))""",
    """.clipShape(RoundedRectangle(cornerRadius: 34, style: .continuous))""",
    "use continuous iOS-style card corners"
)

replace_once(
    dock,
    """.offset(y: verticalOffset)
        .scaleEffect(isClosing ? 0.96 : 1)
        .opacity(isClosing ? 0 : 1)""",
    """.offset(y: verticalOffset + (app.appUUID == dockManager.switcherForegroundAppUUID ? 0 : 10))
        .scaleEffect(isClosing ? 0.96 : (app.appUUID == dockManager.switcherForegroundAppUUID ? 1 : 0.94))
        .opacity(isClosing ? 0 : 1)""",
    "visually distinguish the foreground card without labels"
)


# The background remains the current LiveContainer Home Screen/wallpaper through
# a system material blur. Avoid a separate opaque black utility screen.
replace_once(
    dock,
    """                Color.black.opacity(isPresented ? 0.97 : 0)
                    .contentShape(Rectangle())
                    .ignoresSafeArea()""",
    """                Rectangle()
                    .fill(.ultraThinMaterial)
                    .overlay(Color.black.opacity(isPresented ? 0.36 : 0))
                    .contentShape(Rectangle())
                    .ignoresSafeArea()""",
    "use a blurred Liquid Glass background behind the card deck"
)

print("iOS-style card switcher and edge-handle gesture patch completed.")
