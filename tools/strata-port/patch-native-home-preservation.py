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
    "import UIKit\\n\\n@MainActor",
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
        guard let data = image.jpegData(compressionQuality: 0.92) else { return }
        do {
            try FileManager.default.createDirectory(
                at: fileURL.deletingLastPathComponent(),
                withIntermediateDirectories: true
            )
            try data.write(to: fileURL, options: .atomic)
        } catch {
            NSLog("[LiveContainer] Could not save Home Screen wallpaper: %@", error.localizedDescription)
        }
    }

    static func remove() {
        try? FileManager.default.removeItem(at: fileURL)
    }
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
        updateWallpaper()""",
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

    private func section(_ index: Int, width: CGFloat) -> NSCollectionLayoutSection {""",
    "refresh the existing wallpaper without a second home-screen controller"
)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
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
            provider.loadObject(ofClass: UIImage.self) { [onPick] object, _ in
                guard let image = object as? UIImage else { return }
                DispatchQueue.main.async { onPick(image) }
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
