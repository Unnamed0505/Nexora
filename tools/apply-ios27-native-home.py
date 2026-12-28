#!/usr/bin/env python3
"""Patch the pinned, clean LiveContainer source for the requested native Home UI."""
from pathlib import Path
import argparse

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
if not home.is_file():
    raise SystemExit("The native Home Screen implementation is missing.")

tabs = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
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
replace_once(
    settings,
    """                if #available(iOS 16.1, *) {
                    Section {
                        NavigationLink {
                            LCMultitaskSettingView()
                        } label: {
                            Text("lc.appBanner.multitask".loc)
                        }
                    } footer: {
                        Text("lc.settings.multitaskDesc".loc)
                    }
                }
                
""",
    "",
    "remove the obsolete stock multitasking settings screen"
)

# Route all ordinary app launches into virtual guest windows so every running
# app has a real view available for snapshot cards in the new switcher.
model = root / "LiveContainerSwiftUI/Models/LCAppModel.swift"
replace_once(
    model,
    """                return uiIsMultitaskModeSpecificed == .yes ||
                (uiIsMultitaskModeSpecificed == .default && UserDefaults.standard.bool(forKey: "LCLaunchInMultitaskMode"))""",
    """                return true""",
    "use the single virtual-window backend for the new app switcher"
)

print("Native Home Screen base patch completed.")
