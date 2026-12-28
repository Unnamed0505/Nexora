#!/usr/bin/env python3
"""Patch the pinned, clean LiveContainer source for the requested native Home UI."""
from pathlib import Path
import argparse
import shutil

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True, type=Path)
args = parser.parse_args()
root = args.source.resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"PASS: {label}")


def replace_between(path: Path, start: str, end: str, replacement: str, label: str) -> None:
    source = path.read_text()
    if source.count(start) != 1:
        raise SystemExit(f"{label}: expected exactly one start marker in {path}")
    first = source.index(start)
    last = source.find(end, first + len(start))
    if last < 0:
        raise SystemExit(f"{label}: end marker not found in {path}")
    path.write_text(source[:first] + replacement + source[last:])
    print(f"PASS: {label}")


# The added view replaces the existing Apps page in place; no additional tab or
# second desktop is created. The original controller continues to own installs.
home = root / "LiveContainerSwiftUI/Views/AppList/LCHomeScreenView.swift"
template = Path(__file__).resolve().parent.parent / "LiveContainerSwiftUI/Views/AppList/LCHomeScreenView.swift"
if not template.is_file():
    raise SystemExit(f"Home Screen template not found in build repository: {template}")
home.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(template, home)
print(f"Copied Home Screen template into clean source: {home.relative_to(root)}")

tabs = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
replace_once(
    tabs,
    """        case "apps":
            LCAppListView()
                .ignoresSafeArea(.container)""",
    """        case "apps":
            LCAppListView()""",
    "keep the Home desktop above the bottom control bar"
)
replace_once(
    tabs,
    """            ForEach(sharedModel.visibleTabs) { tab in
                tabContent(tab)
                    .tabItem {
                        Label(tab.title, systemImage: tab.systemImage)
                    }
                    .badge(sharedModel.tabBadges[tab.id].map { Text(verbatim: $0) })
                    .tag(tab.id)
            }
        }""",
    """            ForEach(sharedModel.visibleTabs) { tab in
                tabContent(tab)
                    .tabItem {
                        Label(tab.title, systemImage: tab.systemImage)
                    }
                    .badge(sharedModel.tabBadges[tab.id].map { Text(verbatim: $0) })
                    .tag(tab.id)
            }
            if DataManager.shared.model.multiLCStatus != 2 {
                Color.clear
                    .tabItem { Image(systemName: "plus") }
                    .tag("__install")
            }
        }
        .onChange(of: sharedModel.selectedTab) { selectedTab in
            guard selectedTab == "__install" else { return }
            sharedModel.selectedTab = "apps"
            NotificationCenter.default.post(name: NSNotification.InstallAppNotification, object: "ipa")
        }""",
    "move the add action to the bottom tab bar"
)

app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    """        title = "lc.appList.myApps".loc
        navigationController?.navigationBar.prefersLargeTitles = true
        navigationItem.largeTitleDisplayMode = .always
        search.searchResultsUpdater = self
        search.obscuresBackgroundDuringPresentation = false
        definesPresentationContext = true
        if #available(iOS 16.0, *) {
            navigationItem.preferredSearchBarPlacement = .stacked
        }
        navigationItem.hidesSearchBarWhenScrolling = true

        if !sharedModel.canEditAppGrid {
            NotificationCenter.default.addObserver(self, selector: #selector(refreshSharedLayout),
                                                   name: UIScene.didActivateNotification, object: nil)
        }
        grid.controller = self
        let collection = grid.collection
        // Search animates the top inset while the keyboard resizes the host.
        // Keep the grid's top edge fixed even if its height and position animate out of sync.
        collection.layer.anchorPoint = CGPoint(x: 0.5, y: 0)
        collection.frame = view.bounds
        collection.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(collection)
        setContentScrollView(collection, for: .top)
        installProgress.isHidden = !installing""",
    """        navigationController?.setNavigationBarHidden(true, animated: false)
        view.backgroundColor = .systemBackground
        grid.controller = self
        LCUtils.appGroupUserDefault.set(MultitaskMode.virtualWindow.rawValue, forKey: "LCMultitaskMode")

        let home = LCHomeScreenView(
            sharedModel: sharedModel,
            menuForApp: { [weak self] app in
                self?.menu(for: app) ?? UIMenu(children: [])
            },
            onLaunch: { [weak self] app in self?.launch(app, multitask: true) },
            onInstallIPA: { [weak self] in self?.chooseIPA() },
            onInstallURL: { [weak self] in Task { await self?.startInstallFromUrl() } }
        )
        let host = UIHostingController(rootView: home)
        addChild(host)
        host.view.translatesAutoresizingMaskIntoConstraints = false
        host.view.backgroundColor = .clear
        view.addSubview(host.view)
        NSLayoutConstraint.activate([
            host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            host.view.topAnchor.constraint(equalTo: view.topAnchor),
            host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor)
        ])
        host.didMove(toParent: self)
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleHomeInstallAction(_:)),
            name: NSNotification.InstallAppNotification,
            object: nil
        )
        installProgress.isHidden = !installing""",
    "replace the original app list with the native Home desktop"
)
replace_once(
    app_list,
    """    deinit {
        if let exportTemporaryDirectory {
            try? FileManager.default.removeItem(at: exportTemporaryDirectory)
        }
    }""",
    """    deinit {
        NotificationCenter.default.removeObserver(self)
        if let exportTemporaryDirectory {
            try? FileManager.default.removeItem(at: exportTemporaryDirectory)
        }
    }""",
    "release the Home install observer"
)
replace_once(
    app_list,
    """    @objc private func refreshSharedLayout(_ notification: Notification) {""",
    """    @objc private func handleHomeInstallAction(_ notification: Notification) {
        guard let action = notification.object as? String else { return }
        if action == "ipa" {
            chooseIPA()
        } else if action == "url" {
            Task { await startInstallFromUrl() }
        }
    }

    @objc private func refreshSharedLayout(_ notification: Notification) {""",
    "route the bottom plus button to the existing IPA picker"
)
replace_once(
    app_list,
    """        // Attach after the initial scroll position is set so search starts collapsed.
        if navigationItem.searchController == nil {
            navigationItem.searchController = search
        }
        navigationController?.navigationBar.attachProgressView(installProgress)
        handleAppRequest()""",
    """        navigationController?.setNavigationBarHidden(true, animated: false)
        handleAppRequest()""",
    "remove the stock top search and title area"
)
replace_once(
    app_list,
    """        return UINavigationController(rootViewController: home)""",
    """        let navigation = UINavigationController(rootViewController: home)
        navigation.setNavigationBarHidden(true, animated: false)
        return navigation""",
    "hide the navigation bar from first presentation"
)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    """    @State private var certificateDataFound = false""",
    """    @State private var certificateDataFound = false
    @State private var showHomeWallpaperPicker = false
    @State private var hasHomeWallpaper = LCHomeWallpaperStore.exists""",
    "add wallpaper settings state"
)
replace_once(
    settings,
    """            Form {
                if sharedModel.multiLCStatus != 2 {""",
    """            Form {
                Section("Home Screen") {
                    Button {
                        showHomeWallpaperPicker = true
                    } label: {
                        Label("Choose Wallpaper", systemImage: "photo")
                    }
                    if hasHomeWallpaper {
                        Button(role: .destructive) {
                            LCHomeWallpaperStore.remove()
                            hasHomeWallpaper = false
                        } label: {
                            Label("Remove Wallpaper", systemImage: "trash")
                        }
                    }
                }
                if sharedModel.multiLCStatus != 2 {""",
    "add Home Screen wallpaper controls to Settings"
)
replace_once(
    settings,
    """        .navigationViewStyle(StackNavigationViewStyle())
        .onAppear() {""",
    """        .navigationViewStyle(StackNavigationViewStyle())
        .sheet(isPresented: $showHomeWallpaperPicker) {
            LCHomePhotoPicker { image in
                LCHomeWallpaperStore.save(image)
                hasHomeWallpaper = true
            }
        }
        .onAppear() {""",
    "open the native Photos picker from Settings"
)

# The old dock settings are no longer relevant; the existing guest process
# mechanism remains, but its presentation is replaced by the new edge switcher.

legacy_multitask_settings = """                if #available(iOS 16.1, *) {
                    Section {
                        NavigationLink {
                            LCMultitaskSettingView()
                        } label: {
                            Text("lc.appBanner.multitask".loc)
                        }
                    } footer: {
                        Text("lc.settings.multitaskDesc".loc)
                    }
                }"""
settings_source = settings.read_text()
if legacy_multitask_settings in settings_source:
    settings.write_text(settings_source.replace(legacy_multitask_settings, "", 1))
    print("PASS: remove the obsolete stock multitasking settings screen")
elif "LCMultitaskSettingView()" not in settings_source:
    print("PASS: the obsolete stock multitasking settings screen is already absent")
else:
    raise SystemExit("The stock multitasking settings section changed unexpectedly; refusing a broad edit.")





# Route all ordinary app launches into virtual guest windows so every running
# app has a real view available for snapshot cards in the new switcher.
model = root / "LiveContainerSwiftUI/Models/LCAppModel.swift"
model_source = model.read_text()
multitask_gate = """                return uiIsMultitaskModeSpecificed == .yes ||
                (uiIsMultitaskModeSpecificed == .default && UserDefaults.standard.bool(forKey: "LCLaunchInMultitaskMode"))"""
if multitask_gate in model_source:
    replace_once(
        model,
        multitask_gate,
        """                return true""",
        "use the single virtual-window backend for the new app switcher"
    )
else:
    marker = "var shouldLaunchInMultitaskMode"
    start = model_source.find(marker)
    end = model_source.find("\\n    }", start)
    if start < 0 or end < 0 or "return true" not in model_source[start:end]:
        raise SystemExit("The app launch backend is neither original nor already configured for the Home switcher.")
    print("PASS: Built-in JIT already configured the single virtual-window backend.")



# 5. Replace the stock floating dock with the thin right-edge handle. The
# existing DecoratedAppSceneViewController remains the guest-window host; cards
# capture its latest app content and return/close through its native lifecycle.
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
replace_once(
    dock,
    """    let view: UIView?
    
    @objc init(appName: String, appUUID: String, appInfo: LCAppInfo? = nil, view: UIView?) {
        self.appName = appName
        self.appUUID = appUUID
        self.appInfo = appInfo
        self.view = view
        super.init()
    }""",
    """    let view: UIView?
    @Published var previewImage: UIImage?

    @objc init(appName: String, appUUID: String, appInfo: LCAppInfo? = nil, view: UIView?) {
        self.appName = appName
        self.appUUID = appUUID
        self.appInfo = appInfo
        self.view = view
        super.init()
        capturePreview()
    }

    func capturePreview() {
        let capture = { [weak self] in
            guard let self, let view = self.view, !view.bounds.isEmpty,
                  !view.isHidden, view.alpha > 0.1 else { return }
            view.layoutIfNeeded()
            let format = UIGraphicsImageRendererFormat()
            format.scale = UIScreen.main.scale
            format.opaque = true
            let renderer = UIGraphicsImageRenderer(size: view.bounds.size, format: format)
            self.previewImage = renderer.image { context in
                if !view.drawHierarchy(in: view.bounds, afterScreenUpdates: false) {
                    view.layer.render(in: context.cgContext)
                }
            }
        }
        if Thread.isMainThread {
            capture()
        } else {
            DispatchQueue.main.async(execute: capture)
        }
    }""",
    "capture an image for every running-app card"
)
replace_once(
    dock,
    """    @Published var settingsChanged: Bool = false

    @objc public var windowHostingView""",
    """    @Published var settingsChanged: Bool = false
    @Published var isSwitcherVisible: Bool = false

    @objc public var windowHostingView""",
    "track the native switcher presentation state"
)
replace_between(
    dock,
    """    public var dockWidth: CGFloat {""",
    """    // Calculate icon size based on dock width""",
    """    public var dockWidth: CGFloat { 32.0 }

""",
    "set the right-edge handle width to its actual touch area"
)
replace_once(
    dock,
    """    private func calculateTargetDockHeight(forWidth width: CGFloat) -> CGFloat {
        if isCollapsed {
            let collapsedHeight = collapsedDockHeight(for: width)
            return max(Constants.minCollapsedHeight, collapsedHeight)
        } else {
            let currentIconSize = calculateIconSize(for: width)
            return expandedDockHeight(for: width, iconSize: currentIconSize)
        }
    }""",
    """    private func calculateTargetDockHeight(forWidth width: CGFloat) -> CGFloat {
        76
    }""",
    "size the edge handle independently of the retired dock layout"
)
replace_once(
    dock,
    """    private func setupDockView() {
        DispatchQueue.main.async {
            let dockView = AnyView(MultitaskDockSwiftView()
                .environmentObject(self))
            
            self.hostingController = UIHostingController(rootView: dockView)
            self.hostingController?.view.autoresizingMask = [.flexibleTopMargin, .flexibleLeftMargin, .flexibleRightMargin, .flexibleBottomMargin]
            self.hostingController?.view.backgroundColor = .clear
        }
    }""",
    """    private func setupDockView() {
        DispatchQueue.main.async {
            let dockView = AnyView(MultitaskDockSwiftView()
                .environmentObject(self))
            
            self.hostingController = UIHostingController(rootView: dockView)
            self.hostingController?.view.autoresizingMask = [.flexibleTopMargin, .flexibleLeftMargin, .flexibleRightMargin, .flexibleBottomMargin]
            self.hostingController?.view.backgroundColor = .clear
            if !self.apps.isEmpty {
                self.showDock()
            }
        }
    }""",
    "show the edge handle when the dock host finishes loading"
)

replace_once(
    dock,
    """    @objc public func showDock() {""",
    """    @objc public func showNativeSwitcher() {
        guard isDockEnabled(), !apps.isEmpty, let window = keyWindow,
              let hostingController else { return }
        apps.forEach { $0.capturePreview() }
        isSwitcherVisible = true
        window.bringSubviewToFront(hostingController.view)
        UIView.animate(withDuration: 0.32, delay: 0, options: [.curveEaseInOut]) {
            hostingController.view.frame = window.bounds
            hostingController.view.layer.cornerRadius = 0
            hostingController.view.clipsToBounds = false
        }
    }

    @objc public func dismissNativeSwitcher() {
        guard isSwitcherVisible, let window = keyWindow, let hostingController else { return }
        isSwitcherVisible = false
        let width = dockWidth
        let height: CGFloat = 76
        let target = CGRect(x: max(0, window.bounds.width - width),
                            y: (window.bounds.height - height) / 2,
                            width: width,
                            height: height)
        UIView.animate(withDuration: 0.32, delay: 0, options: [.curveEaseInOut]) {
            hostingController.view.frame = target
            hostingController.view.alpha = 1
            hostingController.view.transform = .identity
        }
    }

    @objc public func returnToHome() {
        guard !isSwitcherVisible else { return }
        let foreground = apps.reversed().first { app in
            guard let view = app.view else { return false }
            return !view.isHidden && view.alpha > 0.1
        }
        if let foreground {
            foreground.capturePreview()
        }
        if let view = foreground?.view,
           let controller = view._viewDelegate() as? DecoratedAppSceneViewController {
            controller.minimizeWindow()
        }
        // Keep the edge handle available on the Home Screen so the user can
        // reopen the switcher without first launching another app.
    }

    @objc public func closeRunningApp(_ appUUID: String) {
        guard let app = apps.first(where: { $0.appUUID == appUUID }),
              let view = app.view,
              let controller = view._viewDelegate() as? DecoratedAppSceneViewController else { return }
        controller.closeWindow()
    }

    @objc public func showDock() {""",
    "add the short-tap Home action, two-second switcher and close action"
)
replace_once(
    dock,
    """        for window in windowScene.windows {
            if let targetView = findMultitaskView(in: window, withUUID: uuid) {""",
    """        if !isVisible {
            showDock()
        }
        for window in windowScene.windows {
            if let targetView = findMultitaskView(in: window, withUUID: uuid) {""",
    "reveal the edge handle when an existing app is reopened"
)
replace_once(
    dock,
    """            self.apps.append(appModel)
            
            if self.apps.count == 1 {""",
    """            self.apps.append(appModel)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) {
                appModel.capturePreview()
            }
            
            if self.apps.count == 1 {""",
    "refresh the app snapshot after its guest view appears"
)
replace_once(
    dock,
    """            if self.apps.isEmpty {
                self.hideDock()
            } else if self.isVisible {""",
    """            if self.apps.isEmpty {
                self.dismissNativeSwitcher()
                self.hideDock()
            } else if self.isVisible {""",
    "close the switcher when the last running app exits"
)

new_dock_ui = r'''// MARK: - Native iOS-style edge handle and recent-app switcher
@available(iOS 16.0, *)
public struct MultitaskDockSwiftView: View {
    @EnvironmentObject var dockManager: MultitaskDockManager

    public init() {}

    public var body: some View {
        ZStack {
            if dockManager.isSwitcherVisible {
                LCHomeRecentAppsSwitcher()
                    .environmentObject(dockManager)
                    .transition(.opacity)
            } else {
                ZStack(alignment: .trailing) {
                    Capsule()
                        .fill(.ultraThinMaterial)
                        .overlay(Capsule().stroke(Color.white.opacity(0.22), lineWidth: 0.6))
                        .frame(width: 4, height: 58)
                        .shadow(color: .black.opacity(0.20), radius: 3, x: -1, y: 0)
                    LCHomeEdgeHandleTouchView(
                        onTap: { dockManager.returnToHome() },
                        onLongPress: { dockManager.showNativeSwitcher() }
                    )
                    .frame(width: 32, height: 76)
                    .contentShape(Rectangle())
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .transition(.opacity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.clear)
        .ignoresSafeArea()
        .animation(.easeInOut(duration: 0.22), value: dockManager.isSwitcherVisible)
    }
}

@available(iOS 16.0, *)
private struct LCHomeRecentAppsSwitcher: View {
    @EnvironmentObject private var dockManager: MultitaskDockManager

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                Color.black.opacity(0.34).ignoresSafeArea()
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 18) {
                        ForEach(Array(dockManager.apps.reversed())) { app in
                            LCHomeRecentAppCard(
                                app: app,
                                cardWidth: min(geometry.size.width * 0.78, 420),
                                cardHeight: geometry.size.height * 0.70
                            )
                        }
                    }
                    .padding(.horizontal, max(24, geometry.size.width * 0.11))
                    .frame(minHeight: geometry.size.height, alignment: .center)
                }
            }
        }
        .background(.ultraThinMaterial)
        .ignoresSafeArea()
        .animation(.spring(response: 0.34, dampingFraction: 0.86),
                   value: dockManager.apps.map(\.appUUID))
    }
}

@available(iOS 16.0, *)
private struct LCHomeRecentAppCard: View {
    @ObservedObject var app: DockAppModel
    @EnvironmentObject private var dockManager: MultitaskDockManager
    @GestureState private var upwardDrag: CGFloat = 0
    @State private var isClosing = false
    let cardWidth: CGFloat
    let cardHeight: CGFloat

    var body: some View {
        Button {
            _ = dockManager.bringMultitaskViewToFront(uuid: app.appUUID)
            dockManager.dismissNativeSwitcher()
        } label: {
            VStack(spacing: 11) {
                HStack(spacing: 8) {
                    if let image = app.appInfo?.iconIsDarkIcon(false) {
                        Image(uiImage: image)
                            .resizable()
                            .scaledToFill()
                            .frame(width: 26, height: 26)
                            .clipShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
                    }
                    Text(app.appName)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(.primary)
                        .lineLimit(1)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 4)

                Group {
                    if let preview = app.previewImage {
                        Image(uiImage: preview)
                            .resizable()
                            .scaledToFill()
                    } else if let icon = app.appInfo?.iconIsDarkIcon(false) {
                        Image(uiImage: icon)
                            .resizable()
                            .scaledToFit()
                            .padding(48)
                            .background(Color(uiColor: .secondarySystemBackground))
                    } else {
                        Color(uiColor: .secondarySystemBackground)
                    }
                }
                .frame(width: cardWidth, height: cardHeight)
                .clipped()
                .clipShape(RoundedRectangle(cornerRadius: 30, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: 30, style: .continuous)
                        .stroke(Color.white.opacity(0.22), lineWidth: 0.8)
                }
                .shadow(color: .black.opacity(0.28), radius: 18, x: 0, y: 9)
            }
        }
        .buttonStyle(.plain)
        .offset(y: isClosing ? -cardHeight * 1.15 : min(0, upwardDrag))
        .scaleEffect(isClosing ? 0.88 : 1)
        .opacity(isClosing ? 0 : 1)
        .animation(.interactiveSpring(response: 0.24, dampingFraction: 0.84), value: upwardDrag)
        .animation(.spring(response: 0.28, dampingFraction: 0.82), value: isClosing)
        .transition(.move(edge: .top).combined(with: .opacity))
        .disabled(isClosing)
        .highPriorityGesture(
            DragGesture(minimumDistance: 10)
                .updating($upwardDrag) { value, state, _ in
                    guard !isClosing,
                          value.translation.height < 0,
                          abs(value.translation.height) > abs(value.translation.width) else { return }
                    state = value.translation.height
                }
                .onEnded { value in
                    guard !isClosing,
                          value.translation.height < -100,
                          abs(value.translation.height) > abs(value.translation.width) else { return }
                    withAnimation(.spring(response: 0.28, dampingFraction: 0.82)) {
                        isClosing = true
                    }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.20) {
                        dockManager.closeRunningApp(app.appUUID)
                    }
                }
        )
        .accessibilityLabel("Open \(app.appName)")
        .accessibilityHint("Swipe up to close")
    }
}

@available(iOS 16.0, *)
private struct LCHomeEdgeHandleTouchView: UIViewRepresentable {
    let onTap: () -> Void
    let onLongPress: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onTap: onTap, onLongPress: onLongPress) }

    func makeUIView(context: Context) -> UIView {
        let view = UIView(frame: .zero)
        view.backgroundColor = .clear
        let hold = UILongPressGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handleLongPress(_:)))
        hold.minimumPressDuration = 2.0
        hold.cancelsTouchesInView = true
        let tap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handleTap))
        tap.require(toFail: hold)
        view.addGestureRecognizer(hold)
        view.addGestureRecognizer(tap)
        return view
    }

    func updateUIView(_ uiView: UIView, context: Context) {}

    final class Coordinator: NSObject {
        private let onTap: () -> Void
        private let onLongPress: () -> Void
        init(onTap: @escaping () -> Void, onLongPress: @escaping () -> Void) {
            self.onTap = onTap
            self.onLongPress = onLongPress
        }
        @objc func handleTap() { onTap() }
        @objc func handleLongPress(_ gesture: UILongPressGestureRecognizer) {
            if gesture.state == .began { onLongPress() }
        }
    }
}

'''
replace_between(
    dock,
    "// MARK: - SwiftUI Dock View",
    "// MARK: - Collapsed Dock View",
    new_dock_ui,
    "replace the old dock UI with the iOS-style edge handle and snapshot cards"
)

decor_header = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.h"
replace_once(
    decor_header,
    """- (void)minimizeWindow;
- (void)minimizeWindowPiP;""",
    """- (void)minimizeWindow;
- (void)closeWindow;
- (void)minimizeWindowPiP;""",
    "expose the built-in guest close operation to the swipe-up gesture"
)

# Make virtual app windows occupy the full display without the legacy title bar,
# window frame, or resize affordance. Their UIView remains available for snapshots.
decor_impl = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decor_impl,
    """    CGFloat navBarHeight = 44;""",
    """    CGFloat navBarHeight = 0;""",
    "remove the legacy guest-window title bar height"
)

replace_once(
    decor_impl,
    """    self.view.layer.cornerRadius = 10;""",
    """    self.view.layer.cornerRadius = _isMaximized ? 0 : 10;""",
    "remove floating-window corner radius from fullscreen guest apps"
)

replace_once(
    decor_impl,
    """    } else {
        self.view.frame = frame;
    }
    
    // Navigation bar""",
    """    } else {
        self.view.frame = frame;
    }
    if (_isMaximized) {
        self.view.frame = self.view.superview.bounds;
        self.originalFrame = CGRectMake(0, 0, 1, 1);
    }

    // Navigation bar""",
    "make virtual guest apps full-screen by default"
)
replace_once(
    decor_impl,
    """    if (!self.navigationBar.superview) {
        [self.view addArrangedSubview:self.navigationBar];
    }""",
    """    self.navigationBar.hidden = YES;""",
    "hide guest-window navigation buttons"
)

replace_once(
    dock,
    """    private func updateDockFrame(animated: Bool = true) {
        guard let hostingController = hostingController else { return }

        let screenBounds = keyWindow!.bounds""",
    """    private func updateDockFrame(animated: Bool = true) {
        guard let hostingController = hostingController else { return }
        if isSwitcherVisible, let window = keyWindow {
            if animated {
                UIView.animate(withDuration: Constants.standardAnimationDuration,
                               delay: 0,
                               options: [.curveEaseInOut]) {
                    hostingController.view.frame = window.bounds
                }
            } else {
                hostingController.view.frame = window.bounds
            }
            return
        }

        let screenBounds = keyWindow!.bounds""",
    "keep the switcher fullscreen when running-app cards are removed"
)

replace_once(
    dock,
    """            self.updateDockFrame(animated: false) 
            
            self.setupEdgeGestureRecognizers()
            
            hostingController.view.alpha = 0""",
    """            self.updateDockFrame(animated: false) 
            
            hostingController.view.alpha = 0""",
    "remove the legacy global edge-gesture sweep from the permanent Home handle"
)

print("Native Home Screen and App Switcher patch completed.")
