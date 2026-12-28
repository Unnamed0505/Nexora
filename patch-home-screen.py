#!/usr/bin/env python3
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-home-screen.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


shared = root / "LiveContainerSwiftUI/Utilities/Shared.swift"
replace_once(
    shared,
    """public enum LCTabIdentifier: Hashable {
    case sources
    case apps
    case tweaks
    case settings
}""",
    """public enum LCTabIdentifier: Hashable {
    case apps
    case tweaks
    case settings
    case install
    case sources
}""",
    "home and install tab identifiers"
)
replace_once(
    shared,
    "@Published var selectedTab: LCTabIdentifier = .apps",
    "@Published var selectedTab: LCTabIdentifier = .apps",
    "keep the native Apps list as the launch screen"
)

tabs = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
replace_once(
    tabs,
    """import Foundation
import SwiftUI""",
    """import Foundation
import SwiftUI""",
    "retain only the required tab-view imports"
)

replace_once(
    tabs,
    """        TabView(selection: $sharedModel.selectedTab) {
            if DataManager.shared.model.multiLCStatus != 2 {
                LCSourcesView()
                    .tabItem {
                        Label("lc.tabView.sources".loc, systemImage: "books.vertical")
                    }
                    .tag(LCTabIdentifier.sources)
            }
            LCAppListView()
                .tabItem {
                    Label("lc.tabView.apps".loc, systemImage: "square.stack.3d.up.fill")
                }
                .tag(LCTabIdentifier.apps)
            if DataManager.shared.model.multiLCStatus != 2 {
                LCTweaksView()
                    .tabItem{
                        Label("lc.tabView.tweaks".loc, systemImage: "wrench.and.screwdriver")
                    }
                    .tag(LCTabIdentifier.tweaks)
            }
            
            LCSettingsView()
                .tabItem {
                    Label("lc.tabView.settings".loc, systemImage: "gearshape.fill")
                }
                .tag(LCTabIdentifier.settings)
        }""",
    """        TabView(selection: $sharedModel.selectedTab) {
            LCAppListView()
                .tabItem { Image(systemName: "square.grid.2x2.fill") }
                .tag(LCTabIdentifier.apps)

            if DataManager.shared.model.multiLCStatus != 2 {
                LCTweaksView()
                    .tabItem { Image(systemName: "wrench.and.screwdriver.fill") }
                    .tag(LCTabIdentifier.tweaks)
            }

            LCSettingsView()
                .tabItem { Image(systemName: "gearshape.fill") }
                .tag(LCTabIdentifier.settings)

            if DataManager.shared.model.multiLCStatus != 2 {
                Color.clear
                    .tabItem { Image(systemName: "plus") }
                    .tag(LCTabIdentifier.install)
            }

            if DataManager.shared.model.multiLCStatus != 2 {
                LCSourcesView()
                    .tabItem { Image(systemName: "books.vertical.fill") }
                    .tag(LCTabIdentifier.sources)
            }
        }
        // Do not eagerly construct MultitaskDockManager while the root SwiftUI
        // hierarchy is still being installed. Its initializer attaches UIKit
        // views to the active key window and assumes the window hierarchy exists.
        // It is created lazily by the existing guest-app/multitasking path instead.
        .onChange(of: sharedModel.selectedTab) { selectedTab in
            guard selectedTab == .install else { return }
            sharedModel.selectedTab = .apps
            NotificationCenter.default.post(name: NSNotification.InstallAppNotification, object: nil)
        }""",
    "iPhone-style icon-only tab bar and bottom install action"
)

# The install action now lives in the bottom tab bar, not in the app-list navigation bar.
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    """                ToolbarItem(placement: .topBarLeading) {
                    if sharedModel.multiLCStatus != 2 {
                        if !installprogressVisible {
                            Menu {
                                
                                Button("lc.appList.installFromIpa".loc, systemImage: "doc.badge.plus", action: {
                                    choosingIPA = true
                                })
                                Button("lc.appList.installFromUrl".loc, systemImage: "link.badge.plus", action: {
                                    Task{ await startInstallFromUrl() }
                                })
                            } label: {
                                Label("add", systemImage: "plus")
                            }
                            
                        } else {
                            ProgressView().progressViewStyle(.circular).padding(.horizontal, 8)
                        }
                    }
                }
""",
    "",
    "remove the upper install plus menu"
)
replace_once(
    app_list,
    """                ToolbarItem(placement: .topBarTrailing) {
                    Button("lc.appList.openLink".loc, systemImage: "link", action: {
                        Task { await onOpenWebViewTapped() }
                    })
                }
""",
    "",
    "remove the upper link/paperclip button"
)
replace_once(
    app_list,
    """        .onReceive(NotificationCenter.default.publisher(for: NSNotification.InstallAppNotification)) { obj in
            if let obj2 = obj.object as? [String: Any], let installUrl = obj2["url"] as? URL {
                Task { await installFromUrl(urlStr: installUrl.absoluteString) }
            }
        }""",
    """        .onReceive(NotificationCenter.default.publisher(for: NSNotification.InstallAppNotification)) { obj in
            if let obj2 = obj.object as? [String: Any], let installUrl = obj2["url"] as? URL {
                Task { await installFromUrl(urlStr: installUrl.absoluteString) }
            } else if let action = obj.object as? String, action == "url" {
                Task { await startInstallFromUrl() }
            } else if let action = obj.object as? String, action == "web" {
                Task { await onOpenWebViewTapped() }
            } else if let action = obj.object as? String, action == "help" {
                helpPresent = true
            } else {
                choosingIPA = true
            }
        }""",
    "route bottom install action to the existing IPA picker"
)

# Remove the stock search field and the navigation-bar strip above the app grid.
replace_once(
    app_list,
    '        .searchable(text: $searchContext.query)',
    '',
    'remove the stock app search field'
)
replace_once(
    app_list,
    '        .navigationViewStyle(StackNavigationViewStyle())',
    '        .navigationViewStyle(StackNavigationViewStyle())\n        .navigationBarHidden(true)',
    'remove the stock navigation bar and its black top strip'
)

replace_once(
    app_list,
    '        .navigationBarHidden(true)',
    '        .navigationBarHidden(true)\\n        .background(LCHomeWallpaperBackground())',
    'display the user-selected wallpaper behind the native app grid'
)

# Reuse custom icons in both the Home Screen and the app-list tiles.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    """import Foundation
import UIKit
import SwiftUI""",
    """import Foundation
import UIKit

enum LCCustomAppIconStore {
    private static let cache = NSCache<NSString, UIImage>()

    private static func identity(for appInfo: LCAppInfo) -> String {
        let scope = appInfo.isShared ? "shared" : "local"
        let bundle = appInfo.bundleIdentifier() ?? "unknown"
        let path = appInfo.relativeBundlePath ?? "unknown"
        let raw = Data("\(scope)|\(bundle)|\(path)".utf8).base64EncodedString()
        return raw
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    private static func fileURL(for appInfo: LCAppInfo) -> URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("CustomAppIcons", isDirectory: true)
            .appendingPathComponent("\(identity(for: appInfo)).png")
    }

    static func image(for appInfo: LCAppInfo) -> UIImage? {
        let key = identity(for: appInfo) as NSString
        if let cached = cache.object(forKey: key) { return cached }
        guard let data = try? Data(contentsOf: fileURL(for: appInfo)),
              let image = UIImage(data: data) else { return nil }
        cache.setObject(image, forKey: key)
        return image
    }

    static func save(_ image: UIImage, for appInfo: LCAppInfo) {
        guard image.size.width > 0, image.size.height > 0 else { return }
        let target = CGSize(width: 256, height: 256)
        let scale = max(target.width / image.size.width, target.height / image.size.height)
        let scaledSize = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let drawRect = CGRect(
            x: (target.width - scaledSize.width) / 2,
            y: (target.height - scaledSize.height) / 2,
            width: scaledSize.width,
            height: scaledSize.height
        )
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let renderer = UIGraphicsImageRenderer(size: target, format: format)
        let resized = renderer.image { _ in image.draw(in: drawRect) }
        guard let data = resized.pngData() else { return }
        let url = fileURL(for: appInfo)
        try? FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        do {
            try data.write(to: url, options: .atomic)
            cache.setObject(resized, forKey: identity(for: appInfo) as NSString)
        } catch {
            return
        }
    }

    static func remove(for appInfo: LCAppInfo) {
        try? FileManager.default.removeItem(at: fileURL(for: appInfo))
        cache.removeObject(forKey: identity(for: appInfo) as NSString)
    }
}""",
    "persistent per-app custom icon storage"
)

enum LCHomeWallpaperStore {
    static let changed = Notification.Name("LCHomeScreenWallpaperDidChange")
    private static var fileURL: URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("HomeScreenWallpaper", isDirectory: true)
            .appendingPathComponent("wallpaper.jpg")
    }
    static func image() -> UIImage? {
        guard let data = try? Data(contentsOf: fileURL) else { return nil }
        return UIImage(data: data)
    }
    static var exists: Bool { FileManager.default.fileExists(atPath: fileURL.path) }
    static func save(_ image: UIImage) throws {
        guard image.size.width > 0, image.size.height > 0 else { return }
        let target = CGSize(width: 1170, height: 2532)
        let scale = max(target.width / image.size.width, target.height / image.size.height)
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let rect = CGRect(x: (target.width - size.width) / 2, y: (target.height - size.height) / 2,
                          width: size.width, height: size.height)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let rendered = UIGraphicsImageRenderer(size: target, format: format).image { _ in image.draw(in: rect) }
        guard let data = rendered.jpegData(compressionQuality: 0.92) else { throw CocoaError(.fileWriteUnknown) }
        let directory = fileURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try data.write(to: fileURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        NotificationCenter.default.post(name: changed, object: nil)
    }
    static func remove() throws {
        if exists { try FileManager.default.removeItem(at: fileURL) }
        NotificationCenter.default.post(name: changed, object: nil)
    }
}

struct LCHomeWallpaperBackground: View {
    @State private var wallpaper = LCHomeWallpaperStore.image()
    var body: some View {
        GeometryReader { geometry in
            Group {
                if let wallpaper {
                    Image(uiImage: wallpaper).resizable().scaledToFill()
                        .frame(width: geometry.size.width, height: geometry.size.height).clipped()
                } else { Color.clear }
            }
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .onReceive(NotificationCenter.default.publisher(for: LCHomeWallpaperStore.changed)) { _ in
            wallpaper = LCHomeWallpaperStore.image()
        }
    }
}

replace_once(
    banner,
    "let icon = appInfo.iconIsDarkIcon(darkModeIcon) ?? UIImage()",
    "let icon = LCCustomAppIconStore.image(for: appInfo) ?? appInfo.iconIsDarkIcon(darkModeIcon) ?? UIImage()",
    "display custom icons in the app list"
)

controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(
    controller,
    "import UIKit",
    "import UIKit\nimport PhotosUI",
    "Photos picker support for custom app icons"
)
replace_once(
    controller,
    "final class LCAppBannerViewController: UIViewController, UIContextMenuInteractionDelegate, UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate {",
    "final class LCAppBannerViewController: UIViewController, UIContextMenuInteractionDelegate, UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate, PHPickerViewControllerDelegate {",
    "custom icon picker delegate"
)
replace_once(
    controller,
    """        var sectionChildren: [UIMenuElement] = []
        if !model.uiIsShared, model.uiSelectedContainer != nil {""",
    """        var sectionChildren: [UIMenuElement] = []
        sectionChildren.append(UIAction(
            title: "Change App Icon",
            image: UIImage(systemName: "photo")
        ) { [weak self] _ in
            self?.presentIconPicker()
        })
        if LCCustomAppIconStore.image(for: appInfo) != nil {
            sectionChildren.append(UIAction(
                title: "Reset App Icon",
                image: UIImage(systemName: "arrow.counterclockwise")
            ) { [weak self] _ in
                LCCustomAppIconStore.remove(for: appInfo)
                self?.refreshView()
                NotificationCenter.default.post(name: Notification.Name("LCCustomAppIconDidChange"), object: nil)
            })
        }
        if !model.uiIsShared, model.uiSelectedContainer != nil {""",
    "add change and reset icon actions to the long-press menu"
)
replace_once(
    controller,
    """    private func openSettings() {
        delegate.openNavigationView(view: AnyView(LCAppSettingsView(model: configuration.model)))
    }""",
    """    private func presentIconPicker() {
        var pickerConfiguration = PHPickerConfiguration()
        pickerConfiguration.filter = .images
        pickerConfiguration.selectionLimit = 1
        let picker = PHPickerViewController(configuration: pickerConfiguration)
        picker.delegate = self
        present(picker, animated: true)
    }

    func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
        picker.dismiss(animated: true)
        guard let provider = results.first?.itemProvider,
              provider.canLoadObject(ofClass: UIImage.self) else { return }
        let appInfo = configuration.model.appInfo
        provider.loadObject(ofClass: UIImage.self) { [weak self] object, _ in
            guard let image = object as? UIImage else { return }
            DispatchQueue.main.async {
                LCCustomAppIconStore.save(image, for: appInfo)
                self?.refreshView()
                NotificationCenter.default.post(name: Notification.Name("LCCustomAppIconDidChange"), object: nil)
            }
        }
    }

    private func openSettings() {
        delegate.openNavigationView(view: AnyView(LCAppSettingsView(model: configuration.model)))
    }""",
    "present photo picker and persist selected app icon"
)


settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    "import SwiftUI\\nimport UserNotifications",
    "import SwiftUI\\nimport UserNotifications\\nimport PhotosUI\\nimport UIKit",
    "photo-library picker support for Home Screen wallpaper"
)
replace_once(
    settings,
    '            Form {\\n                if UserDefaults.sideStoreExist() {',
    r'''            Form {
                if #available(iOS 16.0, *) {
                    Section("Home Screen") {
                        NavigationLink {
                            LCHomeScreenWallpaperSettings()
                        } label: {
                            Label("Wallpaper", systemImage: "photo")
                        }
                    }
                }
                if UserDefaults.sideStoreExist() {''',
    "add Home Screen wallpaper settings without changing other settings"
)

@available(iOS 16.0, *)
struct LCHomeScreenWallpaperSettings: View {
    @State private var selectedPhoto: PhotosPickerItem?
    @State private var hasWallpaper = LCHomeWallpaperStore.exists

    var body: some View {
        Form {
            Section("Wallpaper") {
                PhotosPicker(selection: $selectedPhoto, matching: .images, photoLibrary: .shared()) {
                    Label("Choose Wallpaper", systemImage: "photo.on.rectangle")
                }
                if hasWallpaper {
                    Button(role: .destructive) {
                        do {
                            try LCHomeWallpaperStore.remove()
                            hasWallpaper = false
                        } catch {
                            NSLog("[HomeWallpaper] remove failed: %@", error.localizedDescription)
                        }
                    } label: {
                        Label("Remove Wallpaper", systemImage: "trash")
                    }
                }
                Text("The image fills the Home Screen background. App icons and the bottom controls remain above it.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .navigationTitle("Home Screen")
        .onChange(of: selectedPhoto) { item in
            guard let item else { return }
            Task {
                do {
                    guard let data = try await item.loadTransferable(type: Data.self),
                          let image = UIImage(data: data) else { return }
                    try LCHomeWallpaperStore.save(image)
                    hasWallpaper = true
                } catch {
                    NSLog("[HomeWallpaper] save failed: %@", error.localizedDescription)
                }
            }
        }
    }
}


print("Home Screen pages, icon-only tabs, and bottom install action patched.")
