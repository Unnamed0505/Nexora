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

final class LCHomeAppTileControl: UIControl {
    let iconView = UIImageView()
    let titleLabel = UILabel()

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        isAccessibilityElement = true
        accessibilityTraits = .button

        iconView.contentMode = .scaleAspectFill
        iconView.clipsToBounds = true
        iconView.layer.cornerCurve = .continuous
        addSubview(iconView)

        titleLabel.font = .systemFont(ofSize: 11, weight: .regular)
        titleLabel.textColor = .white
        titleLabel.textAlignment = .center
        titleLabel.numberOfLines = 2
        titleLabel.lineBreakMode = .byTruncatingTail
        titleLabel.shadowColor = .black
        titleLabel.shadowOffset = CGSize(width: 0, height: 1)
        addSubview(titleLabel)
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    override func layoutSubviews() {
        super.layoutSubviews()
        let scale = min(max(bounds.width / 78, 0.75), 1.25)
        let side = 60 * scale
        iconView.frame = CGRect(x: (bounds.width - side) / 2, y: 2 * scale, width: side, height: side)
        iconView.layer.cornerRadius = 14 * scale
        titleLabel.font = .systemFont(ofSize: 11 * scale, weight: .regular)
        titleLabel.frame = CGRect(x: 0, y: 67 * scale, width: bounds.width, height: 35 * scale)
    }

    func configure(image: UIImage, title: String) {
        iconView.image = image
        titleLabel.text = title
        accessibilityLabel = title
        setNeedsLayout()
    }
}

struct LCHomeAppIconTile: UIViewRepresentable {
    let app: LCAppModel
    let menuForApp: (LCAppModel) -> UIMenu
    let iconIdentifier: String
    let image: UIImage
    let onLaunch: () -> Void
    let onChangeIcon: () -> Void
    let onResetIcon: () -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(
            app: app,
            menuForApp: menuForApp,
            iconIdentifier: iconIdentifier,
            onLaunch: onLaunch,
            onChangeIcon: onChangeIcon,
            onResetIcon: onResetIcon
        )
    }

    func makeUIView(context: Context) -> LCHomeAppTileControl {
        let control = LCHomeAppTileControl(frame: .zero)
        control.addTarget(context.coordinator, action: #selector(Coordinator.didTap), for: .touchUpInside)
        control.addInteraction(UIContextMenuInteraction(delegate: context.coordinator))
        control.configure(image: image, title: app.displayName)
        return control
    }

    func updateUIView(_ control: LCHomeAppTileControl, context: Context) {
        context.coordinator.update(
            app: app,
            menuForApp: menuForApp,
            iconIdentifier: iconIdentifier,
            onLaunch: onLaunch,
            onChangeIcon: onChangeIcon,
            onResetIcon: onResetIcon
        )
        control.configure(image: image, title: app.displayName)
    }

    final class Coordinator: NSObject, UIContextMenuInteractionDelegate {
        private var app: LCAppModel
        private var menuForApp: (LCAppModel) -> UIMenu
        private var iconIdentifier: String
        private var onLaunch: () -> Void
        private var onChangeIcon: () -> Void
        private var onResetIcon: () -> Void

        init(
            app: LCAppModel,
            menuForApp: @escaping (LCAppModel) -> UIMenu,
            iconIdentifier: String,
            onLaunch: @escaping () -> Void,
            onChangeIcon: @escaping () -> Void,
            onResetIcon: @escaping () -> Void
        ) {
            self.app = app
            self.menuForApp = menuForApp
            self.iconIdentifier = iconIdentifier
            self.onLaunch = onLaunch
            self.onChangeIcon = onChangeIcon
            self.onResetIcon = onResetIcon
        }

        func update(
            app: LCAppModel,
            menuForApp: @escaping (LCAppModel) -> UIMenu,
            iconIdentifier: String,
            onLaunch: @escaping () -> Void,
            onChangeIcon: @escaping () -> Void,
            onResetIcon: @escaping () -> Void
        ) {
            self.app = app
            self.menuForApp = menuForApp
            self.iconIdentifier = iconIdentifier
            self.onLaunch = onLaunch
            self.onChangeIcon = onChangeIcon
            self.onResetIcon = onResetIcon
        }

        @objc func didTap() { onLaunch() }

        func contextMenuInteraction(
            _ interaction: UIContextMenuInteraction,
            configurationForMenuAtLocation location: CGPoint
        ) -> UIContextMenuConfiguration? {
            guard !app.isAppRunning, !app.isSigningInProgress else { return nil }
            return UIContextMenuConfiguration(identifier: iconIdentifier as NSString, previewProvider: nil) { [weak self] _ in
                guard let self else { return UIMenu(children: []) }
                let stockMenu = self.menuForApp(self.app)
                var actions: [UIMenuElement] = [
                    UIAction(title: "Change App Icon", image: UIImage(systemName: "photo")) { _ in
                        self.onChangeIcon()
                    }
                ]
                if LCHomeCustomIconStore.image(identifier: self.iconIdentifier) != nil {
                    actions.append(UIAction(
                        title: "Reset App Icon",
                        image: UIImage(systemName: "arrow.counterclockwise"),
                        attributes: .destructive
                    ) { _ in
                        self.onResetIcon()
                    })
                }
                actions.append(contentsOf: stockMenu.children)
                return UIMenu(title: stockMenu.title, children: actions)
            }
        }
    }
}

struct LCHomeScreenView: View {
    @ObservedObject var sharedModel: SharedModel
    let menuForApp: (LCAppModel) -> UIMenu
    let onLaunch: (LCAppModel) -> Void
    let onInstallIPA: () -> Void
    let onInstallURL: () -> Void

    @AppStorage("darkModeIcon", store: LCUtils.appGroupUserDefault) private var darkModeIcon = false
    @AppStorage("LCHomeFreePositions", store: LCUtils.appGroupUserDefault) private var positionsJSON = "{}"
    @AppStorage("LCNativeHomeColumns", store: LCUtils.appGroupUserDefault) private var savedColumns = SharedModel.isPhone ? 4 : 6
    @AppStorage("LCNativeHomeIconScale", store: LCUtils.appGroupUserDefault) private var iconScale = 1.0
    @AppStorage("LCNativeHomePageCount", store: LCUtils.appGroupUserDefault) private var savedPageCount = 1
    @State private var positions: [String: CGPoint] = [:]
    @State private var dragOrigins: [String: CGPoint] = [:]
    @State private var showIconPicker = false
    @State private var selectedAppIdentifier: String?
    @State private var iconRevision = 0
    @State private var wallpaperRevision = 0
    @State private var homePage = 0

    private var columns: Int { min(max(savedColumns, 3), 8) }
    private var pageCapacity: Int { columns * 6 }
    private var homePageCount: Int {
        max(savedPageCount, max(1, (sharedModel.apps.count + pageCapacity - 1) / pageCapacity))
    }
    private var tileWidth: CGFloat { 78 * CGFloat(min(max(iconScale, 0.75), 1.25)) }
    private var tileHeight: CGFloat { 104 * CGFloat(min(max(iconScale, 0.75), 1.25)) }
    private var rowSpacing: CGFloat { 132 * CGFloat(min(max(iconScale, 0.75), 1.25)) }

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                wallpaperBackground
                TabView(selection: $homePage) {
                    ForEach(0..<homePageCount, id: \.self) { pageIndex in
                        let pageApps = Array(
                            sharedModel.apps
                                .dropFirst(pageIndex * pageCapacity)
                                .prefix(pageCapacity)
                        )
                        ScrollView(.vertical, showsIndicators: false) {
                            ZStack(alignment: .topLeading) {
                                ForEach(pageApps.indices, id: \.self) { index in
                                    let app = pageApps[index]
                                    let identifier = app.gridIdentifier
                                    let position = position(for: app, index: index, width: geometry.size.width)
                                    LCHomeAppIconTile(
                                        app: app,
                                        menuForApp: menuForApp,
                                        iconIdentifier: identifier,
                                        image: LCHomeCustomIconStore.image(identifier: identifier)
                                            ?? app.appInfo.iconIsDarkIcon(darkModeIcon)
                                            ?? UIImage(systemName: "app.fill")!,
                                        onLaunch: { onLaunch(app) },
                                        onChangeIcon: {
                                            selectedAppIdentifier = identifier
                                            showIconPicker = true
                                        },
                                        onResetIcon: {
                                            LCHomeCustomIconStore.remove(identifier: identifier)
                                            iconRevision += 1
                                        }
                                    )
                                    .frame(width: tileWidth, height: tileHeight)
                                    .position(position)
                                    .zIndex(dragOrigins[identifier] == nil ? 0 : 1)
                                    .highPriorityGesture(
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
                                }
                            }
                            .frame(
                                width: geometry.size.width,
                                height: desktopHeight(apps: pageApps, width: geometry.size.width),
                                alignment: .topLeading
                            )
                            .frame(maxWidth: .infinity, alignment: .top)
                        }
                        .tag(pageIndex)
                    }
                }
                .tabViewStyle(.page(indexDisplayMode: .never))
                .overlay(alignment: .bottom) {
                    HStack {
                        Spacer()
                        HStack(spacing: 8) {
                            ForEach(0..<homePageCount, id: \.self) { page in
                                Capsule()
                                    .fill(page == homePage ? Color.primary : Color.secondary.opacity(0.38))
                                    .frame(width: page == homePage ? 16 : 6, height: 6)
                                    .contentShape(Rectangle())
                                    .onTapGesture { homePage = page }
                            }
                        }
                        Spacer()
                        if homePage == homePageCount - 1 {
                            Button {
                                let nextPage = homePageCount
                                savedPageCount = max(savedPageCount, nextPage + 1)
                                homePage = nextPage
                            } label: {
                                Image(systemName: "plus.circle.fill")
                                    .font(.system(size: 19, weight: .medium))
                                    .foregroundStyle(.primary)
                            }
                            .accessibilityLabel("Add Home Screen page")
                        }
                    }
                    .padding(.horizontal, 22)
                    .padding(.bottom, 14)
                }
            }
            .onAppear {
                restorePositions()
                wallpaperRevision += 1
                homePage = min(homePage, homePageCount - 1)
            }
            .onChange(of: sharedModel.apps.count) { _ in
                homePage = min(homePage, homePageCount - 1)
            }
            .onChange(of: savedColumns) { _ in
                homePage = min(homePage, homePageCount - 1)
            }
            .onChange(of: savedPageCount) { _ in
                homePage = min(homePage, homePageCount - 1)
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
        .background(Color(uiColor: .systemBackground))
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
            Color(uiColor: .systemBackground).ignoresSafeArea()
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
        let cellWidth = width / CGFloat(columns)
        return CGPoint(x: cellWidth * (CGFloat(index % columns) + 0.5),
                       y: 64 + CGFloat(index / columns) * rowSpacing)
    }

    private func desktopHeight(apps: [LCAppModel], width: CGFloat) -> CGFloat {
        let last = apps.enumerated().map { index, app in
            position(for: app, index: index, width: width).y
        }.max() ?? 0
        return max(520, last + tileHeight / 2 + 60)
    }
}
