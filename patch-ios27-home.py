#!/usr/bin/env python3
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ios27-home.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# Keep the wallpaper implementation beside the existing app-icon store. The app
# list remains the single native LCAppListView; this adds only its background layer.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    "import Foundation\nimport UIKit",
    "import Foundation\nimport UIKit\nimport SwiftUI",
    "SwiftUI support for the Home Screen wallpaper layer"
)

banner_source = banner.read_text()
if "enum LCHomeWallpaperStore" in banner_source:
    raise SystemExit("Home Screen wallpaper store is already present.")
banner.write_text(banner_source.rstrip() + r"""

enum LCHomeWallpaperStore {
    static let changed = Notification.Name("LCHomeScreenWallpaperDidChange")

    private static var fileURL: URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("HomeScreenWallpaper", isDirectory: true)
            .appendingPathComponent("wallpaper.jpg")
    }

    static var exists: Bool {
        FileManager.default.fileExists(atPath: fileURL.path)
    }

    static func image() -> UIImage? {
        guard let data = try? Data(contentsOf: fileURL) else { return nil }
        return UIImage(data: data)
    }

    static func save(_ image: UIImage) throws {
        guard image.size.width > 0, image.size.height > 0 else { return }
        // iPhone portrait aspect ratio; display remains .scaledToFill on every device.
        let target = CGSize(width: 1170, height: 2532)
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
        let rendered = UIGraphicsImageRenderer(size: target, format: format).image { _ in
            image.draw(in: drawRect)
        }
        guard let data = rendered.jpegData(compressionQuality: 0.92) else {
            throw CocoaError(.fileWriteUnknown)
        }
        let directory = fileURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try data.write(
            to: fileURL,
            options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication]
        )
        NotificationCenter.default.post(name: changed, object: nil)
    }

    static func remove() throws {
        if exists {
            try FileManager.default.removeItem(at: fileURL)
        }
        NotificationCenter.default.post(name: changed, object: nil)
    }
}

struct LCHomeWallpaperBackground: View {
    @State private var wallpaper = LCHomeWallpaperStore.image()

    var body: some View {
        GeometryReader { geometry in
            Group {
                if let wallpaper {
                    Image(uiImage: wallpaper)
                        .resizable()
                        .scaledToFill()
                        .frame(width: geometry.size.width, height: geometry.size.height)
                        .clipped()
                } else {
                    Color.clear
                }
            }
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .onReceive(NotificationCenter.default.publisher(for: LCHomeWallpaperStore.changed)) { _ in
            wallpaper = LCHomeWallpaperStore.image()
        }
    }
}
""")

app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    "        .navigationBarHidden(true)",
    "        .navigationBarHidden(true)\n        .background(LCHomeWallpaperBackground())",
    "show wallpaper behind the existing native app list"
)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    "import SwiftUI\nimport UserNotifications",
    "import SwiftUI\nimport UserNotifications\nimport PhotosUI\nimport UIKit",
    "PhotosUI support for wallpaper selection"
)
replace_once(
    settings,
    """            Form {
                if UserDefaults.sideStoreExist() {""",
    """            Form {
                if #available(iOS 16.0, *) {
                    Section("Home Screen") {
                        NavigationLink {
                            LCHomeScreenWallpaperSettings()
                        } label: {
                            Label("Wallpaper", systemImage: "photo")
                        }
                    }
                }
                if UserDefaults.sideStoreExist() {""",
    "add wallpaper settings while preserving the built-in SideStore entry"
)

settings.write_text(settings.read_text() + r"""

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

                Text("The selected image fills the Home Screen background. App icons and the bottom controls stay above it.")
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
""")

# Keep the patch output clean for git diff --check and deterministic builds.
for generated_file in (banner, app_list, settings):
    generated = generated_file.read_text()
    cleaned = "\\n".join(line.rstrip() for line in generated.splitlines()) + "\\n"
    if generated != cleaned:
        generated_file.write_text(cleaned)

print("Home Screen wallpaper picker, storage and background installed.")
