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

# The iOS 27 switcher replaces the old Run/Multitask toggle in the icon menu.
app_banner_controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(
    app_banner_controller,
    """        // Multitask Toggle
        if #available(iOS 16.0, *) {
            let shouldLaunchInMultitaskMode = model.shouldLaunchInMultitaskMode
            sectionChildren.append(UIAction(
                title: shouldLaunchInMultitaskMode ? "lc.appBanner.run".loc : "lc.appBanner.multitask".loc,
                image: UIImage(systemName: shouldLaunchInMultitaskMode ? "play.fill" : "macwindow.badge.plus")
            ) { [weak self] _ in
                Task { [weak self] in
                    await self?.runApp(multitask: !shouldLaunchInMultitaskMode)
                }
            })
        }

""",
    "",
    "remove the legacy Run/Multitask mode action from the icon menu"
)

# Hide the old multitasking settings screen; its window/Dock model is no longer user-facing.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
settings_source = settings.read_text()
link_index = settings_source.find("LCMultitaskSettingView()")
if link_index < 0:
    raise SystemExit("Legacy multitasking settings link was not found.")
start_index = settings_source.rfind("                if #available(iOS 16.1, *) {", 0, link_index)
description_index = settings_source.find('Text("lc.settings.multitaskDesc".loc)', link_index)
if description_index < 0:
    raise SystemExit("Legacy multitasking settings description was not found.")
end_index = settings_source.find("\n                }", description_index)
if end_index < 0:
    raise SystemExit("Legacy multitasking settings closing boundary was not found.")
end_index += len("\n                }")
settings_source = settings_source[:start_index] + settings_source[end_index:]
settings.write_text(settings_source)
print("Removed the legacy multitasking Settings section.")

# Per-app "Default / No / Yes" multitasking overrides are obsolete now that
# every supported app uses the same virtual switcher path.
app_settings = root / "LiveContainerSwiftUI/Views/AppList/AppSettings/LCAppSettingsView.swift"
replace_once(
    app_settings,
    """            if #available(iOS 16.0, *) {
                Section {
                    Picker(selection: $model.uiIsMultitaskModeSpecificed) {
                        Text("lc.common.default".loc).tag(MultitaskSpecified.default)
                        Text("lc.common.no".loc).tag(MultitaskSpecified.no)
                        Text("lc.common.yes".loc).tag(MultitaskSpecified.yes)
                    } label: {
                        Text("lc.appBanner.multitask".loc)
                    }
                }
            }
""",
    "",
    "remove the obsolete per-app multitasking mode selector"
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

# Start the edge handle independently of the retired Dock preference.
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

def remove_dock_guard(method_start: str, next_method: str, label: str) -> None:
    source = dock.read_text()
    if source.count(method_start) != 1:
        raise SystemExit(f"{label}: method start was not found exactly once.")
    start = source.index(method_start)
    end = source.find(next_method, start + len(method_start))
    if end < 0:
        # Some earlier UI patches rename/reorder helper methods. Fall back to
        # the next class-level Swift function declaration, still within this file.
        candidates = []
        search_from = start + len(method_start)
        for token in ("\n    @objc ", "\n    public func ", "\n    private func ", "\n    func "):
            candidate = source.find(token, search_from)
            if candidate >= 0:
                candidates.append(candidate)
        if candidates:
            end = min(candidates)
    if end < 0:
        raise SystemExit(f"{label}: next method boundary was not found.")
    block = source[start:end]
    guard_line = "guard isDockEnabled() else { return }"
    block_lines = block.splitlines(keepends=True)
    guard_indices = [index for index, line in enumerate(block_lines) if line.strip() == guard_line]
    if len(guard_indices) == 0:
        print(f"Legacy Dock guard already absent: {label}")
        return
    if len(guard_indices) != 1:
        raise SystemExit(f"{label}: expected one legacy Dock guard, found {len(guard_indices)}.")
    del block_lines[guard_indices[0]]
    block = "".join(block_lines)
    dock.write_text(source[:start] + block + source[end:])
    print(f"Patched {label}")

# The virtual guest registry is now the sole source of switcher cards.
remove_dock_guard(
    "    @objc public func removeRunningApp(_ appUUID: String) {",
    "    @objc public func showDock() {",
    "track closed guest apps independently of the old Dock mode",
)
remove_dock_guard(
    "    @objc public func addRunningAppWithInfo(_ appInfo: LCAppInfo?, appUUID: String, view: UIView?) {",
    "    @objc public func cacheCurrentForegroundSwitcherPreview() {",
    "register every virtual guest in the new switcher",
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
    "func gestureRecognizer(",
    """@objc private func returnToHome() {
        let manager = MultitaskDockManager.shared
        manager.dismissAppSwitcherToAppMenu()
        manager.minimizeForegroundWindowForHome()
    }

    // Shared by the edge-handle hold, the three-finger tap, and the optional swipe route.
    @objc private func openSwitcher() {
        MultitaskDockManager.shared.showAppSwitcher()
    }

    @objc private func openSwitcher(_ gesture: UILongPressGestureRecognizer) {
        guard gesture.state == .began else { return }
        openSwitcher()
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

# When a live snapshot is not available yet, show a neutral glass surface.
# Do not fall back to app icons, app names or status text in the switcher.
replace_once(
    dock,
    """                } else {
                    ZStack {
                        RoundedRectangle(cornerRadius: 18)
                            .fill(Color.white.opacity(0.08))
                        VStack(spacing: 12) {
                            if let icon = app.appInfo?.iconIsDarkIcon(false) {
                                Image(uiImage: icon)
                                    .resizable()
                                    .scaledToFit()
                                    .frame(width: 64, height: 64)
                                    .clipShape(RoundedRectangle(cornerRadius: 14))
                            } else {
                                Image(systemName: "app.fill")
                                    .font(.system(size: 48))
                                    .foregroundStyle(.white.opacity(0.55))
                            }
                            Text(app.appName)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(.white.opacity(0.75))
                                .lineLimit(1)
                        }
                    }
                }""",
    """                } else {
                    Rectangle()
                        .fill(.ultraThinMaterial)
                        .overlay(Color.black.opacity(0.18))
                }""",
    "remove app-name and icon placeholders from switcher cards"
)

print("iOS-style card switcher and edge-handle gesture patch completed.")
