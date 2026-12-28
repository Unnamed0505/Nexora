import SwiftUI
import UIKit
import PhotosUI

enum LCHomeWallpaperStore {
    private static var fileURL: URL {
        LCPath.lcGroupDocPath
            .appendingPathComponent("HomeScreen", isDirectory: true)
            .appendingPathComponent("wallpaper.jpg")
    }
    static var exists: Bool { FileManager.default.fileExists(atPath: fileURL.path) }
    static func image() -> UIImage? { UIImage(contentsOfFile: fileURL.path) }

    static func save(_ image: UIImage) {
        guard let data = image.jpegData(compressionQuality: 0.92) else { return }
        do {
            try FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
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

private extension Notification.Name {
    static let LCHomeWallpaperDidChange = Notification.Name("LCHomeWallpaperDidChange")
}

enum LCHomeCustomIconStore {
    private static func fileURL(identifier: String) -> URL {
        let safe = Data(identifier.utf8).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
        return LCPath.lcGroupDocPath
            .appendingPathComponent("HomeScreen/CustomIcons", isDirectory: true)
            .appendingPathComponent("\(safe).png")
    }

    static func image(identifier: String) -> UIImage? {
        guard let data = try? Data(contentsOf: fileURL(identifier: identifier)) else { return nil }
        return UIImage(data: data)
    }

    static func save(_ image: UIImage, identifier: String) {
        guard image.size.width > 0, image.size.height > 0 else { return }
        let target = CGSize(width: 256, height: 256)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let renderer = UIGraphicsImageRenderer(size: target, format: format)
        let fitted = renderer.image { _ in
            let scale = max(target.width / image.size.width, target.height / image.size.height)
            let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
            image.draw(in: CGRect(x: (target.width - size.width) / 2,
                                  y: (target.height - size.height) / 2,
                                  width: size.width, height: size.height))
        }
        guard let data = fitted.pngData() else { return }
        let url = fileURL(identifier: identifier)
        do {
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try data.write(to: url, options: .atomic)
        } catch {
            NSLog("[LiveContainer] Could not save custom app icon: %@", error.localizedDescription)
        }
    }

    static func remove(identifier: String) {
        try? FileManager.default.removeItem(at: fileURL(identifier: identifier))
    }
}

struct LCHomePhotoPicker: UIViewControllerRepresentable {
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

struct LCHomeScreenView: View {
    @ObservedObject var sharedModel: SharedModel
    let onLaunch: (LCAppModel) -> Void
    let onInstallIPA: () -> Void
    let onInstallURL: () -> Void

    @AppStorage("darkModeIcon", store: LCUtils.appGroupUserDefault) private var darkModeIcon = false
    @AppStorage("LCHomeFreePositions", store: LCUtils.appGroupUserDefault) private var positionsJSON = "{}"
    @State private var positions: [String: CGPoint] = [:]
    @State private var dragOrigins: [String: CGPoint] = [:]
    @State private var showIconPicker = false
    @State private var selectedAppIdentifier: String?
    @State private var iconRevision = 0
    @State private var wallpaperRevision = 0

    private let tileWidth: CGFloat = 78
    private let tileHeight: CGFloat = 104
    private let rowSpacing: CGFloat = 132

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                wallpaperBackground
                ScrollView(.vertical, showsIndicators: false) {
                    ZStack(alignment: .topLeading) {
                        ForEach(sharedModel.apps, id: \.gridIdentifier) { app in
                            let index = sharedModel.apps.firstIndex(where: { $0.gridIdentifier == app.gridIdentifier }) ?? 0
                            let identifier = app.gridIdentifier
                            let position = position(for: app, index: index, width: geometry.size.width)
                            Button {
                                onLaunch(app)
                            } label: {
                                VStack(spacing: 5) {
                                    Group {
                                        if let custom = LCHomeCustomIconStore.image(identifier: identifier) {
                                            Image(uiImage: custom).resizable().scaledToFill()
                                        } else {
                                            Image(uiImage: app.appInfo.iconIsDarkIcon(darkModeIcon) ?? UIImage(systemName: "app.fill")!)
                                                .resizable().scaledToFill()
                                        }
                                    }
                                    .frame(width: 60, height: 60)
                                    .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                                    Text(app.displayName)
                                        .font(.system(size: 11, weight: .regular))
                                        .foregroundStyle(.white)
                                        .lineLimit(2)
                                        .multilineTextAlignment(.center)
                                        .shadow(color: .black.opacity(0.9), radius: 3, x: 0, y: 1)
                                }
                                .frame(width: tileWidth, height: tileHeight)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .position(position)
                            .zIndex(dragOrigins[identifier] == nil ? 0 : 1)
                            .simultaneousGesture(
                                DragGesture(minimumDistance: 8)
                                    .onChanged { value in
                                        let origin = dragOrigins[identifier] ?? position
                                        dragOrigins[identifier] = origin
                                        positions[identifier] = CGPoint(
                                            x: min(max(tileWidth / 2, origin.x + value.translation.width),
                                                   geometry.size.width - tileWidth / 2),
                                            y: max(tileHeight / 2, origin.y + value.translation.height)
                                        )
                                    }
                                    .onEnded { _ in
                                        persistPositions()
                                        dragOrigins[identifier] = nil
                                    }
                            )
                            .contextMenu {
                                Button {
                                    selectedAppIdentifier = identifier
                                    showIconPicker = true
                                } label: {
                                    Label("Change App Icon", systemImage: "photo")
                                }
                                if LCHomeCustomIconStore.image(identifier: identifier) != nil {
                                    Button(role: .destructive) {
                                        LCHomeCustomIconStore.remove(identifier: identifier)
                                        iconRevision += 1
                                    } label: {
                                        Label("Reset App Icon", systemImage: "arrow.counterclockwise")
                                    }
                                }
                            }
                        }
                    }
                    .frame(width: geometry.size.width,
                           height: desktopHeight(width: geometry.size.width),
                           alignment: .topLeading)
                    .frame(maxWidth: .infinity, alignment: .top)
                }
            }
            .onAppear {
                LCUtils.appGroupUserDefault.set(MultitaskMode.virtualWindow.rawValue, forKey: "LCMultitaskMode")
                UserDefaults.standard.set(true, forKey: "LCLaunchMultitaskMaximized")
                restorePositions()
                wallpaperRevision += 1
            }
            .onReceive(NotificationCenter.default.publisher(for: .LCHomeWallpaperDidChange)) { _ in
                wallpaperRevision += 1
            }
            .sheet(isPresented: $showIconPicker) {
                LCHomePhotoPicker { image in
                    guard let identifier = selectedAppIdentifier else { return }
                    LCHomeCustomIconStore.save(image, identifier: identifier)
                    iconRevision += 1
                }
            }
        }
        .background(Color.black)
        .id(iconRevision)
        .accessibilityIdentifier("LiveContainerNativeHome")
    }

    @ViewBuilder
    private var wallpaperBackground: some View {
        if wallpaperRevision >= 0, let image = LCHomeWallpaperStore.image() {
            GeometryReader { geometry in
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: geometry.size.width, height: geometry.size.height)
                    .clipped()
                    .overlay(Color.black.opacity(0.10))
                    .ignoresSafeArea()
            }
        } else {
            Color.black.ignoresSafeArea()
        }
    }

    private func restorePositions() {
        guard let data = positionsJSON.data(using: .utf8),
              let stored = try? JSONDecoder().decode([String: [Double]].self, from: data) else { return }
        positions = stored.reduce(into: [:]) { result, item in
            guard item.value.count == 2 else { return }
            result[item.key] = CGPoint(x: item.value[0], y: item.value[1])
        }
    }

    private func persistPositions() {
        let encoded = positions.mapValues { [Double($0.x), Double($0.y)] }
        guard let data = try? JSONEncoder().encode(encoded),
              let json = String(data: data, encoding: .utf8) else { return }
        positionsJSON = json
    }

    private func position(for app: LCAppModel, index: Int, width: CGFloat) -> CGPoint {
        if let saved = positions[app.gridIdentifier] {
            return CGPoint(x: min(max(tileWidth / 2, saved.x), width - tileWidth / 2),
                           y: max(tileHeight / 2, saved.y))
        }
        let columns = max(1, Int((width - 24) / 94))
        let cellWidth = width / CGFloat(columns)
        return CGPoint(x: cellWidth * (CGFloat(index % columns) + 0.5),
                       y: 64 + CGFloat(index / columns) * rowSpacing)
    }

    private func desktopHeight(width: CGFloat) -> CGFloat {
        let last = sharedModel.apps.enumerated().map { index, app in
            position(for: app, index: index, width: width).y
        }.max() ?? 0
        return max(520, last + tileHeight / 2 + 60)
    }
}
