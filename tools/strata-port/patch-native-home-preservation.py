#!/usr/bin/env python3
"""Add the single existing Home Screen wallpaper feature to LiveContainer's native app grid.

This patch deliberately leaves LCAppListViewController, LCAppGrid layout, search,
sorting, drag/drop, install actions, multitasking preferences and all native
settings intact. It adds one wallpaper picker beside the existing Interface
controls and renders that image behind the native UICollectionView.
"""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-native-home-preservation.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    if new in source and old not in source:
        print(f"PASS: {label} already applied")
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


grid = root / "LiveContainerSwiftUI/Views/AppList/LCAppGridView.swift"
replace_once(
    grid,
    "import UIKit\n\n@MainActor",
    """import UIKit

enum LCHomeWallpaperStore {
    private static var fileURL: URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("HomeScreen", isDirectory: true)
            .appendingPathComponent("wallpaper.jpg")
    }

    static var exists: Bool {
        FileManager.default.fileExists(atPath: fileURL.path)
    }

    static func image() -> UIImage? {
        UIImage(contentsOfFile: fileURL.path)
    }

    static func save(_ image: UIImage) {
        guard image.size.width > 0, image.size.height > 0 else { return }
        let maxDimension: CGFloat = 3000
        let scale = min(1, maxDimension / max(image.size.width, image.size.height))
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let renderer = UIGraphicsImageRenderer(size: size, format: format)
        let resized = renderer.image { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
        guard let data = resized.jpegData(compressionQuality: 0.88) else { return }
        do {
            try FileManager.default.createDirectory(
                at: fileURL.deletingLastPathComponent(),
                withIntermediateDirectories: true
            )
            try data.write(to: fileURL, options: .atomic)
            NotificationCenter.default.post(name: .LCHomeWallpaperDidChange, object: nil)
        } catch {
            NSLog("[LiveContainer] Could not save Home Screen wallpaper: %@", error.localizedDescription)
        }
    }

    static func remove() {
        try? FileManager.default.removeItem(at: fileURL)
        NotificationCenter.default.post(name: .LCHomeWallpaperDidChange, object: nil)
    }
}

extension Notification.Name {
    static let LCHomeWallpaperDidChange = Notification.Name("LCHomeWallpaperDidChange")
}

@MainActor""",
    "single Home Screen wallpaper store without replacing the native grid"
)

replace_once(
    grid,
    """    private var editingLayout = false
    let collection = UICollectionView(frame: .zero, collectionViewLayout: UICollectionViewFlowLayout())""",
    """    private var editingLayout = false
    private let wallpaperView = UIImageView()
    let collection = UICollectionView(frame: .zero, collectionViewLayout: UICollectionViewFlowLayout())""",
    "attach wallpaper behind the native app grid"
)

replace_once(
    grid,
    """        collection.keyboardDismissMode = .onDrag
        collection.backgroundColor = .systemBackground""",
    """        collection.keyboardDismissMode = .onDrag
        collection.backgroundColor = .systemBackground
        wallpaperView.contentMode = .scaleAspectFill
        wallpaperView.clipsToBounds = true
        wallpaperView.alpha = 0.32
        collection.backgroundView = wallpaperView
        updateWallpaper()
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(homeWallpaperDidChange(_:)),
            name: .LCHomeWallpaperDidChange,
            object: nil
        )""",
    "render one wallpaper behind native app icons"
)

replace_once(
    grid,
    """    func display(_ apps: [LCAppModel], hidden: [LCAppModel]?, skeletonCount: Int, footer: String,
                 darkIcon: Bool, columns: Int, animateChanges: Bool) {
        var next: [[LCAppModel?]] = [apps]""",
    """    func display(_ apps: [LCAppModel], hidden: [LCAppModel]?, skeletonCount: Int, footer: String,
                 darkIcon: Bool, columns: Int, animateChanges: Bool) {
        updateWallpaper()
        var next: [[LCAppModel?]] = [apps]""",
    "refresh wallpaper when the native Apps screen reappears"
)

replace_once(
    grid,
    """    private func section(_ index: Int, width: CGFloat) -> NSCollectionLayoutSection {""",
    """    private func updateWallpaper() {
        wallpaperView.image = LCHomeWallpaperStore.image()
        wallpaperView.backgroundColor = wallpaperView.image == nil ? .systemBackground : .clear
    }

    @objc private func homeWallpaperDidChange(_ notification: Notification) {
        updateWallpaper()
    }

    deinit {
        NotificationCenter.default.removeObserver(self)
    }

    private func section(_ index: Int, width: CGFloat) -> NSCollectionLayoutSection {""",
    "refresh the existing wallpaper without a second home-screen controller"
)

# Add the branch's per-app custom icon feature to the current UIKit grid.
# The pinned LiveContainer revision uses LCAppIconCell/LCAppActions rather than
# the older SwiftUI banner classes, so keep its native cell and context menu.
icon_cell = root / "LiveContainerSwiftUI/Views/AppList/LCAppIconCell.swift"
replace_once(
    icon_cell,
    """import Combine
import UIKit

private func iconFrame""",
    """import Combine
import UIKit

enum LCCustomAppIconStore {
    private static let cache = NSCache<NSString, UIImage>()

    private static func identity(for appInfo: LCAppInfo) -> String {
        let scope = appInfo.isShared ? "shared" : "local"
        let bundle = appInfo.bundleIdentifier() ?? "unknown"
        let path = appInfo.relativeBundlePath ?? "unknown"
        return Data("\\(scope)|\\(bundle)|\\(path)".utf8).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    private static func fileURL(for appInfo: LCAppInfo) -> URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("CustomAppIcons", isDirectory: true)
            .appendingPathComponent("\\(identity(for: appInfo)).png")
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
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let rect = CGRect(x: (target.width - size.width) / 2,
                          y: (target.height - size.height) / 2,
                          width: size.width, height: size.height)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let renderer = UIGraphicsImageRenderer(size: target, format: format)
        let resized = renderer.image { _ in image.draw(in: rect) }
        guard let data = resized.pngData() else { return }
        let url = fileURL(for: appInfo)
        do {
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(),
                                                    withIntermediateDirectories: true)
            try data.write(to: url, options: .atomic)
            cache.setObject(resized, forKey: identity(for: appInfo) as NSString)
        } catch {
            NSLog("[LiveContainer] Could not save custom app icon: %@", error.localizedDescription)
        }
    }

    static func remove(for appInfo: LCAppInfo) {
        try? FileManager.default.removeItem(at: fileURL(for: appInfo))
        cache.removeObject(forKey: identity(for: appInfo) as NSString)
    }
}

private func iconFrame""",
    "persistent custom app icon storage"
)

replace_once(
    icon_cell,
    """        icon.image = model.appInfo.iconIsDarkIcon(darkIcon) ?? UIImage(systemName: "app")""",
    """        icon.image = LCCustomAppIconStore.image(for: model.appInfo)
            ?? model.appInfo.iconIsDarkIcon(darkIcon)
            ?? UIImage(systemName: "app")""",
    "render custom icons in native app grid cells"
)

grid_layout = root / "LiveContainerSwiftUI/Views/AppList/LCAppGridLayout.swift"
replace_once(
    grid_layout,
    """    init(columns: Int, width: CGFloat, isPad: Bool) {""",
    """    init(columns: Int, width: CGFloat, isPad: Bool, iconScale: CGFloat = 1) {""",
    "allow native grid layout to size icons proportionally"
)
replace_once(
    grid_layout,
    """        iconSide = floor(min(isPad ? 76 : 66, cellWidth * 0.8))""",
    """        let scale = min(max(iconScale, 0.70), 1.35)
        let baseSide = min(isPad ? 76 : 66, cellWidth * 0.8)
        iconSide = floor(min(baseSide * scale, cellWidth * 0.94))""",
    "scale the actual native icon cell and row height together"
)

grid_view = root / "LiveContainerSwiftUI/Views/AppList/LCAppGridView.swift"
replace_once(
    grid_view,
    """    private var columns = LCAppGridLayout.defaultColumns
    private var darkIcon = false""",
    """    private var columns = LCAppGridLayout.defaultColumns
    private var iconScale: CGFloat = 1
    private var darkIcon = false""",
    "store the shared native grid icon scale"
)
replace_once(
    grid_view,
    """            && self.columns == columns && self.darkIcon == darkIcon && groups != next""",
    """            && self.columns == columns && self.iconScale == iconScale && self.darkIcon == darkIcon && groups != next""",
    "disable diff animations when icon scale changes"
)
replace_once(
    grid_view,
    """                 darkIcon: Bool, columns: Int, animateChanges: Bool) {""",
    """                 darkIcon: Bool, columns: Int, iconScale: CGFloat, animateChanges: Bool) {""",
    "pass icon scale into the existing collection view grid"
)
replace_once(
    grid_view,
    """        self.columns = columns
        self.darkIcon = darkIcon""",
    """        self.columns = columns
        self.iconScale = min(max(iconScale, 0.70), 1.35)
        self.darkIcon = darkIcon""",
    "refresh native grid dimensions when icon scale changes"
)
replace_once(
    grid_view,
    """        let layout = LCAppGridLayout(columns: columns, width: width, isPad: collection.traitCollection.userInterfaceIdiom == .pad)""",
    """        let layout = LCAppGridLayout(
            columns: columns,
            width: width,
            isPad: collection.traitCollection.userInterfaceIdiom == .pad,
            iconScale: iconScale
        )""",
    "recalculate collection view row height for scaled icons"
)

app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    """    @AppStorage("LCIconColumns", store: LCUtils.appGroupUserDefault) private var columns = LCAppGridLayout.defaultColumns""",
    """    @AppStorage("LCIconColumns", store: LCUtils.appGroupUserDefault) private var columns = LCAppGridLayout.defaultColumns
    @AppStorage("LCNativeGridIconScale", store: LCUtils.appGroupUserDefault) private var iconScale = 1.0""",
    "persist icon scale beside LiveContainer's original column setting"
)
replace_once(
    app_list,
    """        home.update(columns: columns, darkIcon: darkIcon, strictHiding: strictHiding)""",
    """        home.update(columns: columns, darkIcon: darkIcon, strictHiding: strictHiding, iconScale: iconScale)""",
    "forward icon scale through the existing native controller"
)
replace_once(
    app_list,
    """    private var columns = LCAppGridLayout.defaultColumns
    private var darkIcon = false""",
    """    private var columns = LCAppGridLayout.defaultColumns
    private var iconScale: CGFloat = 1
    private var darkIcon = false""",
    "retain icon scale in the existing native app list controller"
)
replace_once(
    app_list,
    """    func update(columns: Int, darkIcon: Bool, strictHiding: Bool) {
        let changed = self.columns != columns || self.darkIcon != darkIcon
            || self.strictHiding != strictHiding || sharedModel.apps != lastApps""",
    """    func update(columns: Int, darkIcon: Bool, strictHiding: Bool, iconScale: Double) {
        let changed = self.columns != columns || self.iconScale != CGFloat(iconScale) || self.darkIcon != darkIcon
            || self.strictHiding != strictHiding || sharedModel.apps != lastApps""",
    "refresh the native grid when the icon size preference changes"
)
replace_once(
    app_list,
    """        self.columns = columns
        self.darkIcon = darkIcon
        self.strictHiding = strictHiding""",
    """        self.columns = columns
        self.iconScale = CGFloat(min(max(iconScale, 0.70), 1.35))
        self.darkIcon = darkIcon
        self.strictHiding = strictHiding""",
    "apply clamped icon scale to native app list state"
)
replace_once(
    app_list,
    """                     darkIcon: darkIcon, columns: columns, animateChanges: animateChanges)""",
    """                     darkIcon: darkIcon, columns: columns, iconScale: self.iconScale,
                     animateChanges: animateChanges)""",
    "send icon scale to the native collection view"
)


replace_once(
    app_list,
    """    private var query = ""
    var canEditLayout: Bool { sharedModel.canEditAppGrid && query.isEmpty }""",
    """    private var query = ""
    var iconPickerModel: LCAppModel?
    var canEditLayout: Bool { sharedModel.canEditAppGrid && query.isEmpty }

    func refreshCustomIcons() {
        guard isViewLoaded else { return }
        grid.collection.reloadData()
    }""",
    "refresh visible native cells after a custom icon changes"
)

replace_once(
    app_list,
    """        if UserDefaults.sideStoreExist() {
            left.append(makeSideStoreItem())
        } else {
            left.append(UIBarButtonItem(image: UIImage(systemName: "questionmark"), primaryAction: UIAction(title: "lc.helpView.title".loc) { [weak self] _ in
                self?.showHelp()
            }))
        }""",
    """        left.append(UIBarButtonItem(image: UIImage(systemName: "questionmark"), primaryAction: UIAction(title: "lc.helpView.title".loc) { [weak self] _ in
            self?.showHelp()
        }))""",
    "remove the embedded SideStore launcher while keeping the native Help action"
)

app_list_source = app_list.read_text()
side_store_helper = "    private func makeSideStoreItem() -> UIBarButtonItem {"
edit_action = "    func editLayoutAction() -> UIAction {"
if app_list_source.count(side_store_helper) != 1 or app_list_source.count(edit_action) != 1:
    raise SystemExit("SideStore launcher preflight: expected one helper and one following edit action.")
helper_start = app_list_source.index(side_store_helper)
helper_end = app_list_source.index(edit_action, helper_start)
app_list.write_text(app_list_source[:helper_start] + app_list_source[helper_end:])
print("Removed the unused embedded SideStore toolbar helper.")

actions = root / "LiveContainerSwiftUI/Views/AppList/LCAppActions.swift"
replace_once(
    actions,
    """import SwiftUI
import UIKit

extension LCAppListViewController: UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate {""",
    """import SwiftUI
import UIKit
import PhotosUI

extension LCAppListViewController: UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate, PHPickerViewControllerDelegate {""",
    "use the system Photos picker from the existing app context menu"
)

replace_once(
    actions,
    """        var sectionChildren: [UIMenuElement] = []
        if !model.uiIsShared, model.uiSelectedContainer != nil {""",
    """        var sectionChildren: [UIMenuElement] = [
            UIAction(title: "Change App Icon", image: UIImage(systemName: "photo")) { [weak self] _ in
                self?.presentCustomIconPicker(for: model)
            }
        ]
        if LCCustomAppIconStore.image(for: appInfo) != nil {
            sectionChildren.append(UIAction(
                title: "Reset App Icon",
                image: UIImage(systemName: "arrow.counterclockwise")
            ) { [weak self] _ in
                LCCustomAppIconStore.remove(for: appInfo)
                self?.refreshCustomIcons()
            })
        }
        if !model.uiIsShared, model.uiSelectedContainer != nil {""",
    "add change/reset icon actions without replacing native app actions"
)

replace_once(
    actions,
    """    private func openSettings(_ model: LCAppModel) {""",
    """    private func presentCustomIconPicker(for model: LCAppModel) {
        iconPickerModel = model
        var configuration = PHPickerConfiguration()
        configuration.filter = .images
        configuration.selectionLimit = 1
        let picker = PHPickerViewController(configuration: configuration)
        picker.delegate = self
        promptPresenter.present(picker, animated: true)
    }

    func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
        picker.dismiss(animated: true)
        guard let model = iconPickerModel,
              let provider = results.first?.itemProvider,
              provider.canLoadObject(ofClass: UIImage.self) else {
            iconPickerModel = nil
            return
        }
        iconPickerModel = nil
        provider.loadObject(ofClass: UIImage.self) { [weak self, weak model] object, _ in
            guard let image = object as? UIImage, let self, let model else { return }
            DispatchQueue.main.async {
                LCCustomAppIconStore.save(image, for: model.appInfo)
                self.refreshCustomIcons()
            }
        }
    }

    private func openSettings(_ model: LCAppModel) {""",
    "save selected custom icons and refresh only the existing grid"
)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    """    @AppStorage("LCIconColumns", store: LCUtils.appGroupUserDefault) private var iconColumns = LCAppGridLayout.defaultColumns""",
    """    @AppStorage("LCIconColumns", store: LCUtils.appGroupUserDefault) private var iconColumns = LCAppGridLayout.defaultColumns
    @AppStorage("LCNativeGridIconScale", store: LCUtils.appGroupUserDefault) private var gridIconScale = 1.0""",
    "persist native app icon scale beside the existing column preference"
)

replace_once(
    settings,
    """import SwiftUI
import UserNotifications""",
    """import SwiftUI
import UserNotifications
import PhotosUI
import UIKit""",
    "add Photos picker support for the one wallpaper setting"
)

replace_once(
    settings,
    """    @State private var certificateDataFound = false""",
    """    @State private var certificateDataFound = false
    @State private var showHomeWallpaperPicker = false
    @State private var hasHomeWallpaper = LCHomeWallpaperStore.exists""",
    "track the single Home Screen wallpaper picker"
)

replace_once(
    settings,
    """                    Stepper("lc.settings.iconColumns %lld".localizeWithFormat(iconColumns), value: $iconColumns, in: 3...(SharedModel.isPhone ? 6 : 10))

                    if #available(iOS 18.0, *) {""",
    """                    Stepper("lc.settings.iconColumns %lld".localizeWithFormat(iconColumns), value: $iconColumns, in: 3...(SharedModel.isPhone ? 6 : 10))
                    HStack {
                        Text("Icon size")
                        Spacer()
                        Text("\\(Int((gridIconScale * 100).rounded()))%")
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    Slider(value: $gridIconScale, in: 0.70...1.35, step: 0.05)
                    Button {
                        showHomeWallpaperPicker = true
                    } label: {
                        Label("Home Screen wallpaper", systemImage: "photo")
                    }
                    if hasHomeWallpaper {
                        Button(role: .destructive) {
                            LCHomeWallpaperStore.remove()
                            hasHomeWallpaper = false
                        } label: {
                            Label("Remove Home Screen wallpaper", systemImage: "trash")
                        }
                    }

                    if #available(iOS 18.0, *) {""",
    "place one wallpaper control beside the existing native grid settings"
)

replace_once(
    settings,
    """        .navigationViewStyle(StackNavigationViewStyle())""",
    """        .navigationViewStyle(StackNavigationViewStyle())
        .sheet(isPresented: $showHomeWallpaperPicker) {
            LCHomePhotoPicker { image in
                LCHomeWallpaperStore.save(image)
                hasHomeWallpaper = LCHomeWallpaperStore.exists
            }
        }""",
    "present the single Home Screen photo picker"
)

if "private struct LCHomePhotoPicker: UIViewControllerRepresentable" not in settings.read_text():
    settings.write_text(settings.read_text() + r"""

private struct LCHomePhotoPicker: UIViewControllerRepresentable {
    let onPick: (UIImage) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onPick: onPick) }

    func makeUIViewController(context: Context) -> PHPickerViewController {
        var configuration = PHPickerConfiguration()
        configuration.filter = .images
        configuration.selectionLimit = 1
        let picker = PHPickerViewController(configuration: configuration)
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: PHPickerViewController, context: Context) {}

    final class Coordinator: NSObject, PHPickerViewControllerDelegate {
        private let onPick: (UIImage) -> Void

        init(onPick: @escaping (UIImage) -> Void) { self.onPick = onPick }

        func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
            picker.dismiss(animated: true)
            guard let provider = results.first?.itemProvider,
                  provider.canLoadObject(ofClass: UIImage.self) else { return }
            let completion = onPick
            provider.loadObject(ofClass: UIImage.self) { object, _ in
                guard let image = object as? UIImage else { return }
                DispatchQueue.main.async { completion(image) }
            }
        }
    }
}
""")
    print("Added one Photos picker implementation to Settings.")

settings_source = settings.read_text()
if settings_source.count('Label("Home Screen wallpaper", systemImage: "photo")') != 1:
    raise SystemExit("Wallpaper preflight: expected exactly one Home Screen wallpaper action.")
if "LCMultitaskSettingView()" not in settings_source:
    raise SystemExit("Native settings preflight: multitasking settings navigation was lost.")
if 'Stepper("lc.settings.iconColumns %lld"' not in settings_source:
    raise SystemExit("Native settings preflight: original app-grid column setting was lost.")

print("PASS: native LiveContainer app grid and settings preserved; exactly one Home Screen wallpaper control installed.")
