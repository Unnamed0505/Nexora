#!/usr/bin/env python3
"""Finish the native iOS-style LiveContainer desktop and edge switcher."""

from pathlib import Path
import json
import re
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-native-ios27-shell.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching source block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


def replace_between(path: Path, start_marker: str, end_marker: str, replacement: str, label: str) -> None:
    source = path.read_text()
    if source.count(start_marker) != 1:
        raise SystemExit(f"{label}: expected one start marker in {path}")
    start = source.index(start_marker)
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"{label}: end marker not found in {path}")
    path.write_text(source[:start] + replacement + source[end:])
    print(f"Patched {label}: {path.relative_to(root)}")


app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"

# Remove every remaining top navigation affordance and the search field.
plus_toolbar = """                ToolbarItem(placement: .topBarLeading) {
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
"""
replace_once(app_list, plus_toolbar, "", "remove the upper-left install button")

link_toolbar = """                ToolbarItem(placement: .topBarTrailing) {
                    Button("lc.appList.openLink".loc, systemImage: "link", action: {
                        Task { await onOpenWebViewTapped() }
                    })
                }
"""
replace_once(app_list, link_toolbar, "", "remove the upper-right link button")
replace_once(
    app_list,
    "        .searchable(text: $searchContext.query)\n",
    "",
    "remove the search field from the desktop"
)

# The previous patch already removes the title and sort/SideStore toolbar items.
# Remove the now-empty toolbar and hide the navigation bar completely.
source = app_list.read_text()
source, toolbar_count = re.subn(r"\n\s*\.toolbar\s*\{\s*\}", "", source, count=1)
if toolbar_count != 1:
    raise SystemExit("The now-empty app-list toolbar was not found exactly once.")
app_list.write_text(source)
replace_once(
    app_list,
    "        .navigationViewStyle(StackNavigationViewStyle())",
    "        .navigationViewStyle(StackNavigationViewStyle())\n        .navigationBarHidden(true)",
    "hide the native navigation chrome on the desktop"
)

# Add a single restrained install control to a non-scrollable bottom safe-area dock.
replace_once(
    app_list,
    "        .navigationBarHidden(true)",
    """        .navigationBarHidden(true)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            HStack {
                Spacer()
                if sharedModel.multiLCStatus != 2 {
                    Menu {
                        Button("lc.appList.installFromIpa".loc, systemImage: "doc.badge.plus") {
                            choosingIPA = true
                        }
                        Button("lc.appList.installFromUrl".loc, systemImage: "link.badge.plus") {
                            Task { await startInstallFromUrl() }
                        }
                    } label: {
                        Image(systemName: "plus")
                            .font(.system(size: 19, weight: .semibold))
                            .foregroundStyle(.primary)
                            .frame(width: 52, height: 52)
                            .background(.regularMaterial, in: Circle())
                            .overlay(Circle().strokeBorder(.white.opacity(0.18), lineWidth: 1))
                    }
                    .accessibilityLabel("Install app")
                }
                Spacer()
            }
            .padding(.top, 8)
            .padding(.bottom, 6)
            .background(.clear)
        }""",
    "move the install control into the fixed bottom control area"
)

# Persistent, unrestricted icon positions. The canvas expands when icons are
# moved further down, while the bottom control area remains outside the canvas.
replace_once(
    app_list,
    "    @State private var draggedAppID: String? = nil\n",
    """    @State private var draggedAppID: String? = nil
    @AppStorage("LCHomeFreePositions", store: LCUtils.appGroupUserDefault)
    private var homeFreePositionsJSON = "{}"
    @State private var homeFreePositions: [String: CGPoint] = [:]
    @State private var activeHomeDragID: String? = nil
    @State private var activeHomeDragOrigin: CGPoint? = nil
""",
    "add persistent free-position desktop state"
)

replace_once(
    app_list,
    "    // ipa choosing stuff\n",
    """    private let homeTileWidth: CGFloat = 78
    private let homeTileHeight: CGFloat = 104

    private func homeTileIdentifier(for app: LCAppModel) -> String {
        sharedAppSortManager.getUniqueIdentifier(for: app) ?? app.bundleIdentifier
    }

    private func restoreHomeFreePositions() {
        guard let data = homeFreePositionsJSON.data(using: .utf8),
              let stored = try? JSONDecoder().decode([String: [Double]].self, from: data) else {
            return
        }
        var restored: [String: CGPoint] = [:]
        for (identifier, coordinates) in stored where coordinates.count == 2 {
            restored[identifier] = CGPoint(x: coordinates[0], y: coordinates[1])
        }
        homeFreePositions = restored
    }

    private func persistHomeFreePositions() {
        let stored = homeFreePositions.mapValues { [Double($0.x), Double($0.y)] }
        guard let data = try? JSONEncoder().encode(stored),
              let encoded = String(data: data, encoding: .utf8) else {
            return
        }
        homeFreePositionsJSON = encoded
    }

    private func defaultHomePosition(index: Int, width: CGFloat) -> CGPoint {
        let spacingCount = max(1, Int((width - 24) / (homeTileWidth + 16)))
        let spacing = (width - CGFloat(spacingCount) * homeTileWidth) / CGFloat(spacingCount + 1)
        let column = index % spacingCount
        let row = index / spacingCount
        return CGPoint(
            x: spacing + homeTileWidth / 2 + CGFloat(column) * (homeTileWidth + spacing),
            y: 70 + CGFloat(row) * 132
        )
    }

    private func homePosition(for app: LCAppModel, index: Int, width: CGFloat) -> CGPoint {
        let identifier = homeTileIdentifier(for: app)
        return homeFreePositions[identifier] ?? defaultHomePosition(index: index, width: width)
    }

    private func homeDesktopHeight(width: CGFloat) -> CGFloat {
        let lastIconY = filteredApps.enumerated().map { index, app in
            homePosition(for: app, index: index, width: width).y
        }.max() ?? 0
        return max(UIScreen.main.bounds.height - 190, lastIconY + homeTileHeight / 2 + 44, 500)
    }

    // ipa choosing stuff
""",
    "support free movement anywhere on the vertically unbounded desktop"
)

# Replace the grid-only drop targets with a free-position canvas. A drag uses
# the icon's initial centre and clamps only horizontally; vertical growth is unlimited.
replace_between(
    app_list,
    "                    LazyVGrid(columns: appGridColumns, alignment: .center, spacing: 18) {",
    "\n                }\n\n                VStack {",
    """                    GeometryReader { desktop in
                        ZStack(alignment: .topLeading) {
                            ForEach(filteredApps, id: \\.self) { app in
                                let index = filteredApps.firstIndex(of: app) ?? 0
                                let identifier = homeTileIdentifier(for: app)
                                let defaultPosition = defaultHomePosition(index: index, width: desktop.size.width)
                                let currentPosition = homeFreePositions[identifier] ?? defaultPosition

                                LCAppBanner(appModel: app, delegate: self)
                                    .frame(width: homeTileWidth, height: homeTileHeight)
                                    .position(currentPosition)
                                    .zIndex(activeHomeDragID == identifier ? 2 : 1)
                                    .simultaneousGesture(
                                        DragGesture(minimumDistance: 8)
                                            .onChanged { value in
                                                if activeHomeDragID != identifier {
                                                    activeHomeDragID = identifier
                                                    activeHomeDragOrigin = homeFreePositions[identifier] ?? defaultPosition
                                                }
                                                guard let origin = activeHomeDragOrigin else { return }
                                                let halfWidth = homeTileWidth / 2
                                                homeFreePositions[identifier] = CGPoint(
                                                    x: min(max(halfWidth, origin.x + value.translation.width),
                                                           desktop.size.width - halfWidth),
                                                    y: max(homeTileHeight / 2, origin.y + value.translation.height)
                                                )
                                            }
                                            .onEnded { _ in
                                                persistHomeFreePositions()
                                                activeHomeDragID = nil
                                                activeHomeDragOrigin = nil
                                            }
                                    )
                            }
                        }
                        .frame(width: desktop.size.width,
                               height: homeDesktopHeight(width: desktop.size.width))
                        .onAppear(perform: restoreHomeFreePositions)
                    }
                    .frame(height: homeDesktopHeight(width: UIScreen.main.bounds.width))
                    .animation(.interactiveSpring(response: 0.28, dampingFraction: 0.86),
                               value: homeFreePositions)""",
    "replace the rigid app grid with a freeform desktop"
)

# Change the per-app icon on a long-press menu using the system Photos picker.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    "        let icon = appInfo.iconIsDarkIcon(darkModeIcon) ?? UIImage()",
    "        let icon = LCHomeAppIconStore.image(for: model.bundleIdentifier) ?? appInfo.iconIsDarkIcon(darkModeIcon) ?? UIImage()",
    "render a user-selected app icon when one is saved"
)
banner.write_text(banner.read_text().rstrip() + """

enum LCHomeAppIconStore {
    private static var directory: URL {
        LCPath.lcGroupDocPath.appendingPathComponent("HomeScreenAppIcons", isDirectory: true)
    }

    private static func fileURL(for bundleIdentifier: String) -> URL {
        let safeName = bundleIdentifier.replacingOccurrences(of: "/", with: "_")
        return directory.appendingPathComponent(safeName + ".png")
    }

    static func image(for bundleIdentifier: String) -> UIImage? {
        guard let data = try? Data(contentsOf: fileURL(for: bundleIdentifier)) else { return nil }
        return UIImage(data: data)
    }

    static func save(_ image: UIImage, for bundleIdentifier: String) throws {
        guard let data = image.pngData() else {
            throw CocoaError(.fileWriteUnknown)
        }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try data.write(to: fileURL(for: bundleIdentifier), options: .atomic)
    }
}
""")

controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(controller, "import UIKit\n", "import UIKit\nimport PhotosUI\n", "import PhotosUI for custom app icons")
replace_once(
    controller,
    "final class LCAppBannerViewController: UIViewController, UIContextMenuInteractionDelegate, UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate {",
    "final class LCAppBannerViewController: UIViewController, UIContextMenuInteractionDelegate, UIDocumentPickerDelegate, UIAdaptivePresentationControllerDelegate, PHPickerViewControllerDelegate {",
    "adopt the system photo picker delegate"
)
replace_once(
    controller,
    "        var sectionChildren: [UIMenuElement] = []\n",
    """        var sectionChildren: [UIMenuElement] = []
        sectionChildren.append(UIAction(
            title: "Change Icon",
            image: UIImage(systemName: "photo")
        ) { [weak self] _ in
            self?.presentIconPicker()
        })
""",
    "add Change Icon to the app long-press menu"
)
replace_once(
    controller,
    "    private func openSettings() {\n",
    """    private func presentIconPicker() {
        var pickerConfiguration = PHPickerConfiguration(photoLibrary: .shared())
        pickerConfiguration.filter = .images
        pickerConfiguration.selectionLimit = 1
        let picker = PHPickerViewController(configuration: pickerConfiguration)
        picker.delegate = self
        present(picker, animated: true)
    }

    func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
        picker.dismiss(animated: true)
        guard let provider = results.first?.itemProvider,
              provider.canLoadObject(ofClass: UIImage.self) else {
            return
        }
        provider.loadObject(ofClass: UIImage.self) { [weak self] object, _ in
            guard let self, let image = object as? UIImage else { return }
            do {
                try LCHomeAppIconStore.save(image, for: self.configuration.model.bundleIdentifier)
                DispatchQueue.main.async { self.refreshView() }
            } catch {
                DispatchQueue.main.async { self.showError(error.localizedDescription) }
            }
        }
    }

    private func openSettings() {
""",
    "save the selected icon and refresh its desktop tile"
)

# Only the edge handle owns switcher activation. Disable the guest-side
# three-finger relay; the two-second edge hold and short edge tap stay intact.
live_process = root / "LiveProcess/LivePlugIn.m"
replace_once(
    live_process,
    "    [[LCGuestTripleTapRelay shared] start];\n",
    "",
    "remove non-edge switcher activation"
)

# The card swipe-up gesture already terminates the corresponding guest.
# Remove the explanatory overlay text for a clean, native-style switcher.
dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
replace_once(
    dock,
    """                Text("Swipe up on a card to close · Tap empty space to cancel")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(.white.opacity(0.72))
                    .padding(.bottom, 14)
""",
    "",
    "remove switcher helper text and leave the cards unobstructed"
)

# The previous build failed while linking ShareExtension because the static
# transport archive was searched but never linked. Keep all existing frameworks.
xcconfig = root / "xcconfigs/ShareExtension.xcconfig"
source = xcconfig.read_text()
old_flags = "OTHER_LDFLAGS = $(inherited) -Wl,-hidden-lidevice_ffi -framework JavaScriptCore"
new_flags = "OTHER_LDFLAGS = $(inherited) -lidevice_ffi -Wl,-hidden-lidevice_ffi -framework JavaScriptCore"
if source.count(old_flags) == 1:
    xcconfig.write_text(source.replace(old_flags, new_flags, 1))
elif source.count("-lidevice_ffi") != 1:
    raise SystemExit("Built-in JIT linker: expected the pinned libidevice_ffi to be linked exactly once.")
print("Patched Built-in JIT static-library linker flags.")

print("Native iOS desktop, icon customization, and edge-only app switcher patch completed.")
