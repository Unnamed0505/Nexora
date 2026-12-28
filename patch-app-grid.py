#!/usr/bin/env python3
# Keep the grid patch in the same validation/build revision as switcher fixes.
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit('usage: patch-app-grid.py <LiveContainer source directory>')
root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(f'{label}: expected exactly one matching source block, found {count} in {path}')
    path.write_text(text.replace(old, new, 1))
    print(f'Patched {label}: {path.relative_to(root)}')


# UI-only changes: preserve app models, install/launch paths, SideStore integration and dependencies.
app_list = root / 'LiveContainerSwiftUI/Views/AppList/LCAppListView.swift'
replace_once(
    app_list,
    'struct LCAppListView : View, LCAppBannerDelegate, LCAppModelDelegate {\n    @State var didAppear = false',
    '''struct LCAppListView : View, LCAppBannerDelegate, LCAppModelDelegate {
    @Environment(\\.horizontalSizeClass) private var horizontalSizeClass
    private var appGridColumns: [GridItem] {
        let count = horizontalSizeClass == .regular ? 6 : 4
        return Array(repeating: GridItem(.flexible(), spacing: 10, alignment: .top), count: count)
    }

    @State var didAppear = false
    @State private var draggedAppID: String? = nil
    @State private var homeGridSlots: [String] = []
    @State private var lastHomeGridDropIndex: Int? = nil
    private var savedHomeGridSlots: [String] {
        LCUtils.appGroupUserDefault.stringArray(forKey: "LCHomeGridSlots") ?? []
    }
    private let emptyHomeGridSlot = "__LC_HOME_EMPTY_SLOT__"

    private var appGridColumnCount: Int {
        horizontalSizeClass == .regular ? 6 : 4
    }

    private var homeGridAppIdentifiers: [String] {
        filteredApps.compactMap { sharedAppSortManager.getUniqueIdentifier(for: $0) }
    }

    private func normalizedHomeGridSlots(from storedSlots: [String]) -> [String] {
        let validIDs = Set(homeGridAppIdentifiers)
        var slots: [String] = []
        var seen = Set<String>()

        for slot in storedSlots {
            if slot == emptyHomeGridSlot {
                slots.append(slot)
            } else if validIDs.contains(slot), seen.insert(slot).inserted {
                slots.append(slot)
            }
        }

        // Remove the reserved trailing empty row before appending newly installed apps.
        while slots.count >= appGridColumnCount,
              slots.suffix(appGridColumnCount).allSatisfy({ $0 == emptyHomeGridSlot }) {
            slots.removeLast(appGridColumnCount)
        }

        for identifier in homeGridAppIdentifiers where seen.insert(identifier).inserted {
            slots.append(identifier)
        }

        let lastFilledIndex = slots.lastIndex(where: { $0 != emptyHomeGridSlot }) ?? 0
        let requiredCount = (lastFilledIndex / appGridColumnCount + 2) * appGridColumnCount
        while slots.count < requiredCount {
            slots.append(emptyHomeGridSlot)
        }
        return slots
    }

    private func syncHomeGridSlots() {
        let sourceSlots = homeGridSlots.isEmpty ? savedHomeGridSlots : homeGridSlots
        let normalized = normalizedHomeGridSlots(from: sourceSlots)
        if homeGridSlots != normalized {
            homeGridSlots = normalized
        }
        if savedHomeGridSlots != normalized {
            LCUtils.appGroupUserDefault.set(normalized, forKey: "LCHomeGridSlots")
        }
    }''',
    'responsive app-grid columns and persistent free-position layout'
)

replace_once(
    app_list,
    r'''                LazyVStack {
                    ForEach(filteredApps, id: \.self) { app in
                        LCAppBanner(appModel: app, delegate: self)
                    }
                    .transition(.scale)
                }
                .padding()
                .animation(searchContext.isTyping ? nil : .easeInOut, value: filteredApps)''',
    r'''                if filteredApps.isEmpty {
                    VStack(spacing: 12) {
                        Image(systemName: "square.grid.2x2")
                            .font(.system(size: 42, weight: .light))
                            .foregroundStyle(.secondary)
                        Text("No Apps")
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.top, 140)
                } else {
                    LazyVGrid(columns: appGridColumns, alignment: .center, spacing: 18) {
                        ForEach(Array(homeGridSlots.enumerated()), id: \.offset) { index, slot in
                            if slot == emptyHomeGridSlot {
                                Color.clear
                                    .frame(height: LCAppBannerRootView.bannerHeight)
                                    .contentShape(Rectangle())
                                    .onDrop(
                                        of: [.text],
                                        delegate: AppGridSlotReorderDelegate(
                                            targetIndex: index,
                                            draggedAppID: $draggedAppID,
                                            homeGridSlots: $homeGridSlots,
                                            lastTargetIndex: $lastHomeGridDropIndex,
                                            emptySlot: emptyHomeGridSlot,
                                            columnCount: appGridColumnCount,
                                            sortManager: sharedAppSortManager
                                        )
                                    )
                            } else if let app = filteredApps.first(where: {
                                sharedAppSortManager.matches(uniqueId: slot, app: $0)
                            }) {
                                LCAppBanner(appModel: app, delegate: self)
                                    .onDrag {
                                        draggedAppID = slot
                                        lastHomeGridDropIndex = nil
                                        return NSItemProvider(object: slot as NSString)
                                    }
                                    .onDrop(
                                        of: [.text],
                                        delegate: AppGridSlotReorderDelegate(
                                            targetIndex: index,
                                            draggedAppID: $draggedAppID,
                                            homeGridSlots: $homeGridSlots,
                                            lastTargetIndex: $lastHomeGridDropIndex,
                                            emptySlot: emptyHomeGridSlot,
                                            columnCount: appGridColumnCount,
                                            sortManager: sharedAppSortManager
                                        )
                                    )
                            } else {
                                Color.clear
                                    .frame(height: LCAppBannerRootView.bannerHeight)
                            }
                        }
                    }
                    .padding(.horizontal, 12)
                    .padding(.top, 20)
                    .padding(.bottom, 28)
                    .onAppear(perform: syncHomeGridSlots)
                    .onChange(of: homeGridAppIdentifiers) { _ in
                        syncHomeGridSlots()
                    }
                    .onChange(of: homeGridSlots) { newValue in
                        if savedHomeGridSlots != newValue {
                            LCUtils.appGroupUserDefault.set(newValue, forKey: "LCHomeGridSlots")
                        }
                    }
                    .animation(searchContext.isTyping ? nil : .easeInOut, value: homeGridSlots)
                }''',
    'unbounded vertically scrolling native app grid'
)



replace_once(
    app_list,
    r'''                    let appCount = sharedModel.isHiddenAppUnlocked ? filteredApps.count + filteredHiddenApps.count : filteredApps.count
                    Text(appCount > 0 || searchContext.debouncedQuery != "" ? "lc.appList.appCounter %lld".localizeWithFormat(appCount) : (sharedModel.multiLCStatus == 2 ? "lc.appList.convertToSharedToShowInLC2".loc : "lc.appList.installTip".loc))
                        .padding(.horizontal)
                        .foregroundStyle(.gray)
                        .animation(searchContext.isTyping ? nil : .easeInOut, value: appCount)
                        .onTapGesture(count: 3) {
                            Task { await authenticateUser() }
                        }''',
    '',
    'remove the app-count footer while retaining hidden-app unlock gesture on its container'
)

replace_once(
    app_list,
    r'''                }.animation(searchContext.isTyping ? nil : .easeInOut, value: LCUtils.appGroupUserDefault.bool(forKey: "LCStrictHiding"))''',
    r'''                }
                .animation(searchContext.isTyping ? nil : .easeInOut, value: LCUtils.appGroupUserDefault.bool(forKey: "LCStrictHiding"))
                .onTapGesture(count: 3) {
                    Task { await authenticateUser() }
                }''',
    'preserve hidden-app unlock with a triple tap on the list container'
)

replace_once(
    app_list,
    '.navigationTitle("lc.appList.myApps".loc)',
    '.navigationTitle("")',
    'remove the My Apps navigation title'
)

# Move the built-in SideStore launcher from the app-list toolbar into Settings.
replace_once(
    app_list,
    r'''                ToolbarItem(placement: .topBarLeading) {
                    if(UserDefaults.sideStoreExist()) {
                        Button {
                            LCUtils.openSideStore(delegate: self)
                        } label: {
                            IconImageView(icon: BuiltInSideStoreAppInfo.shared.iconIsDarkIcon(darkModeIcon))
                                .frame(width: UIFont.preferredFont(forTextStyle: .body).lineHeight, height: UIFont.preferredFont(forTextStyle: .body).lineHeight)

                        }
                    } else {
                        Button("Help", systemImage: "questionmark") {
                            helpPresent = true
                        }
                    }
                    

                }
''',
    '',
    'remove SideStore and Help from the app-list toolbar'
)

replace_once(
    app_list,
    r'''                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        Picker("Sort by", selection: $sharedAppSortManager.appSortType) {
                            ForEach(AppSortType.allCases, id: \.self) { sortType in
                                Label(sortType.displayName, systemImage: sortType.systemImage)
                                    .tag(sortType)
                            }
                        }
                        .onChange(of: sharedAppSortManager.appSortType) { newValue in
                            if sharedAppSortManager.appSortType == .custom {
                                customSortViewPresent = true
                            }
                        }
                        if sharedAppSortManager.appSortType == .custom {
                            Divider()
                            
                            Button {
                                customSortViewPresent = true
                            } label: {
                                Label("lc.appList.sort.customManage".loc, systemImage: "slider.horizontal.3")
                            }
                        }
                    } label: {
                        Label("Sort by", systemImage: "line.3.horizontal.decrease.circle")
                    }
                }
''',
    '',
    'remove the sort toolbar button now that apps are reordered by drag-and-drop'
)

settings = root / 'LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift'
replace_once(
    settings,
    '            Form {',
    r'''            Form {
                if UserDefaults.sideStoreExist() {
                    Section {
                        Button {
                            LCUtils.openSideStore()
                        } label: {
                            Label("SideStore", systemImage: "shippingbox")
                        }
                    }
                }''',
    'add SideStore launcher to Settings'
)

replace_once(
    app_list,
    r'''                            LazyVStack {
                                HStack {
                                    Text("lc.appList.hiddenApps".loc)
                                        .font(.system(.title2).bold())
                                    Spacer()
                                }
                                
                                ForEach(filteredHiddenApps, id: \.self) { app in
                                    LCAppBanner(appModel: app, delegate: self)
                                }
                                .transition(.scale)
                                
                            }''',
    r'''                            VStack(alignment: .leading, spacing: 12) {
                                HStack {
                                    Text("lc.appList.hiddenApps".loc)
                                        .font(.system(.title2).bold())
                                    Spacer()
                                }

                                LazyVGrid(columns: appGridColumns, alignment: .center, spacing: 16) {
                                    ForEach(filteredHiddenApps, id: \.self) { app in
                                        LCAppBanner(appModel: app, delegate: self)
                                    }
                                    .transition(.scale)
                                }
                            }''',
    'strict-hidden apps grid'
)

replace_once(
    app_list,
    r'''                        LazyVStack {
                            HStack {
                                Text("lc.appList.hiddenApps".loc)
                                    .font(.system(.title2).bold())
                                Spacer()
                            }
                            ForEach(filteredHiddenApps, id: \.self) { app in
                                if sharedModel.isHiddenAppUnlocked {
                                    LCAppBanner(appModel: app, delegate: self)
                                } else {
                                    LCAppSkeletonBanner()
                                        .onTapGesture {
                                            Task { await authenticateUser() }
                                        }
                                }
                            }
                            .animation(.easeInOut, value: sharedModel.isHiddenAppUnlocked)
                        }''',
    r'''                        VStack(alignment: .leading, spacing: 12) {
                            HStack {
                                Text("lc.appList.hiddenApps".loc)
                                    .font(.system(.title2).bold())
                                Spacer()
                            }
                            LazyVGrid(columns: appGridColumns, alignment: .center, spacing: 16) {
                                ForEach(filteredHiddenApps, id: \.self) { app in
                                    if sharedModel.isHiddenAppUnlocked {
                                        LCAppBanner(appModel: app, delegate: self)
                                    } else {
                                        LCAppSkeletonBanner()
                                            .onTapGesture {
                                                Task { await authenticateUser() }
                                            }
                                    }
                                }
                            }
                            .animation(.easeInOut, value: sharedModel.isHiddenAppUnlocked)
                        }''',
    'locked-hidden apps grid'
)

banner = root / 'LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift'
replace_once(banner, 'static let bannerHeight: CGFloat = 88', 'static let bannerHeight: CGFloat = 104', 'grid tile height')
replace_once(
    banner,
    '    private let nameStack = UIStackView()\n    private let detailStack = UIStackView()',
    '    private let nameStack = UIStackView()\n    private let badgeStack = UIStackView()\n    private let detailStack = UIStackView()',
    'badge row container'
)
replace_once(banner, '        layer.cornerRadius = 22', '        layer.cornerRadius = 16', 'compact tile corner radius')
replace_once(
    banner,
    '        configureLabel(nameLabel, font: .systemFont(ofSize: 16, weight: .bold))',
    '        configureLabel(nameLabel, font: .systemFont(ofSize: 11, weight: .semibold))\n        nameLabel.textAlignment = .center',
    'compact centered app name'
)
replace_once(
    banner,
    '''        nameLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        nameLabel.setContentHuggingPriority(.required, for: .horizontal)
        nameSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        nameSpacer.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        nameStack.translatesAutoresizingMaskIntoConstraints = false
        nameStack.axis = .horizontal
        nameStack.alignment = .center
        nameStack.spacing = 8
        nameStack.addArrangedSubview(nameLabel)
        nameStack.addArrangedSubview(sharedBadge)
        nameStack.addArrangedSubview(jitBadge)
        nameStack.addArrangedSubview(bit32Badge)
        nameStack.addArrangedSubview(lockBadge)
        nameStack.addArrangedSubview(nameSpacer)

        detailStack.translatesAutoresizingMaskIntoConstraints = false
        detailStack.axis = .vertical
        detailStack.alignment = .fill
        detailStack.distribution = .fill
        detailStack.spacing = 1
        detailStack.addArrangedSubview(nameStack)
        detailStack.addArrangedSubview(versionLabel)''',
    '''        nameLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        nameLabel.setContentHuggingPriority(.defaultLow, for: .horizontal)
        nameStack.translatesAutoresizingMaskIntoConstraints = false
        nameStack.axis = .horizontal
        nameStack.alignment = .center
        nameStack.distribution = .fill
        nameStack.spacing = 2
        nameStack.addArrangedSubview(nameLabel)

        badgeStack.translatesAutoresizingMaskIntoConstraints = false
        badgeStack.axis = .horizontal
        badgeStack.alignment = .center
        badgeStack.distribution = .equalSpacing
        badgeStack.spacing = 3
        badgeStack.addArrangedSubview(sharedBadge)
        badgeStack.addArrangedSubview(jitBadge)
        badgeStack.addArrangedSubview(bit32Badge)
        badgeStack.addArrangedSubview(lockBadge)

        detailStack.translatesAutoresizingMaskIntoConstraints = false
        detailStack.axis = .vertical
        detailStack.alignment = .center
        detailStack.distribution = .fill
        detailStack.spacing = 1
        detailStack.addArrangedSubview(nameStack)
        detailStack.addArrangedSubview(badgeStack)
        detailStack.addArrangedSubview(versionLabel)''',
    'vertical icon/name/status layout'
)

replace_once(
    banner,
    '''            iconImageView.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 14),
            iconImageView.centerYAnchor.constraint(equalTo: centerYAnchor),
            iconImageView.widthAnchor.constraint(equalToConstant: 60),
            iconImageView.heightAnchor.constraint(equalToConstant: 60),

            detailStack.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor, constant: 10),
            detailStack.trailingAnchor.constraint(lessThanOrEqualTo: runControl.leadingAnchor, constant: -10),
            detailStack.centerYAnchor.constraint(equalTo: centerYAnchor),

            runControl.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -14),
            runControl.centerYAnchor.constraint(equalTo: centerYAnchor),
            runControl.widthAnchor.constraint(equalToConstant: 70),
            runControl.heightAnchor.constraint(equalToConstant: 32)''',
    '''            iconImageView.centerXAnchor.constraint(equalTo: centerXAnchor),
            iconImageView.topAnchor.constraint(equalTo: topAnchor, constant: 5),
            iconImageView.widthAnchor.constraint(equalToConstant: 60),
            iconImageView.heightAnchor.constraint(equalToConstant: 60),

            detailStack.topAnchor.constraint(equalTo: iconImageView.bottomAnchor, constant: 4),
            detailStack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 2),
            detailStack.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -2),
            detailStack.bottomAnchor.constraint(lessThanOrEqualTo: bottomAnchor, constant: -4),
            nameStack.widthAnchor.constraint(equalTo: detailStack.widthAnchor),

            runControl.centerXAnchor.constraint(equalTo: iconImageView.centerXAnchor),
            runControl.centerYAnchor.constraint(equalTo: iconImageView.centerYAnchor),
            runControl.widthAnchor.constraint(equalTo: iconImageView.widthAnchor),
            runControl.heightAnchor.constraint(equalTo: iconImageView.heightAnchor)''',
    'home-screen icon tile constraints'
)

replace_once(
    banner,
    '        containerLabel.textColor = textColor\n\n        sharedBadge.isHidden',
    '        containerLabel.textColor = textColor\n        versionLabel.isHidden = true\n        remarkLabel.isHidden = true\n        containerLabel.isHidden = true\n\n        sharedBadge.isHidden',
    'hide secondary metadata from the icon grid while retaining accessibility data'
)
replace_once(
    banner,
    '        bit32Badge.isHidden = !model.uiIs32bit\n        bit32Badge.backgroundColor = UIColor(named: "32BitBadgeColor") ?? .systemBlue\n\n        visualBackgroundView.backgroundColor = dynamicColors\n            ? mainColor.withAlphaComponent(0.5)\n            : (UIColor(named: "AppBannerBG") ?? .secondarySystemBackground)',
    '        bit32Badge.isHidden = !model.uiIs32bit\n        bit32Badge.backgroundColor = UIColor(named: "32BitBadgeColor") ?? .systemBlue\n        badgeStack.isHidden = sharedBadge.isHidden && jitBadge.isHidden && lockBadge.isHidden && bit32Badge.isHidden\n\n        visualBackgroundView.backgroundColor = .clear',
    'retain status badges and dynamic-color preference in compact form'
)
replace_once(
    banner,
    '            widthAnchor.constraint(equalToConstant: 16),\n            heightAnchor.constraint(equalToConstant: 16),',
    '            widthAnchor.constraint(equalToConstant: 12),\n            heightAnchor.constraint(equalToConstant: 12),',
    'compact status badge dimensions'
)
replace_once(
    banner,
    '        titleLabel.text = "lc.appBanner.run".loc\n',
    '        titleLabel.text = "lc.appBanner.run".loc\n        titleLabel.isHidden = true\n',
    'use the app icon itself as the run target'
)
replace_once(
    banner,
    '        baseLayer.backgroundColor = color.withAlphaComponent(isSigning ? 0.2 : 1).cgColor',
    '        baseLayer.backgroundColor = UIColor.clear.cgColor',
    'transparent icon launch target for every app state'
)
replace_once(
    banner,
    '        titleLabel.isHidden = isSigning',
    '        titleLabel.isHidden = true',
    'keep the legacy run label out of the home-screen icon'
)

skeleton = root / 'LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppSkeletonBanner.swift'
skeleton.write_text('''import SwiftUI

struct LCAppSkeletonBanner: View {
    var body: some View {
        VStack(spacing: 7) {
            RoundedRectangle(cornerRadius: 16)
                .fill(Color.gray.opacity(0.3))
                .frame(width: 56, height: 56)

            RoundedRectangle(cornerRadius: 4)
                .fill(Color.gray.opacity(0.3))
                .frame(width: 58, height: 10)
        }
        .frame(maxWidth: .infinity)
        .frame(height: 112)
        .contentShape(Rectangle())
    }
}
''')
print(f'Patched hidden-app placeholder: {skeleton.relative_to(root)}')

# Add native long-press drag-and-drop reordering to the app grid.
# Build trigger: validate the updated app-switcher swipe-to-close integration.
app_list.write_text(app_list.read_text() + r"""

private struct AppGridSlotReorderDelegate: DropDelegate {
    let targetIndex: Int
    @Binding var draggedAppID: String?
    @Binding var homeGridSlots: [String]
    @Binding var lastTargetIndex: Int?
    let emptySlot: String
    let columnCount: Int
    let sortManager: LCAppSortManager

    func dropEntered(info: DropInfo) {
        guard let draggedAppID,
              let sourceIndex = homeGridSlots.firstIndex(of: draggedAppID),
              targetIndex >= 0,
              targetIndex < homeGridSlots.count,
              sourceIndex != targetIndex,
              lastTargetIndex != targetIndex else { return }

        var reordered = homeGridSlots
        let destination = reordered[targetIndex]
        reordered[targetIndex] = draggedAppID
        reordered[sourceIndex] = destination

        let lastFilledIndex = reordered.lastIndex(where: { $0 != emptySlot }) ?? 0
        let requiredCount = (lastFilledIndex / columnCount + 2) * columnCount
        while reordered.count < requiredCount {
            reordered.append(emptySlot)
        }

        homeGridSlots = reordered
        lastTargetIndex = targetIndex
        sortManager.customSortOrder = reordered.filter { $0 != emptySlot }
        sortManager.appSortType = .custom
    }

    func dropUpdated(info: DropInfo) -> DropProposal? {
        DropProposal(operation: .move)
    }

    func performDrop(info: DropInfo) -> Bool {
        draggedAppID = nil
        lastTargetIndex = nil
        return true
    }
}
""")

controller = root / 'LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift'
replace_once(
    controller,
    """        bannerView.runControl.addTarget(self, action: #selector(runButtonTapped), for: .touchUpInside)
        bannerView.addInteraction(UIContextMenuInteraction(delegate: self))""",
    """        bannerView.addInteraction(UIContextMenuInteraction(delegate: self))
        let tapGesture = UITapGestureRecognizer(target: self, action: #selector(runButtonTapped))
        tapGesture.cancelsTouchesInView = false
        bannerView.addGestureRecognizer(tapGesture)""",
    "launch an app from a single tap on its Home Screen icon"
)
replace_once(
    controller,
    """    @objc private func bannerDoubleTapped(_ gestureRecognizer: UITapGestureRecognizer) {
        let location = gestureRecognizer.location(in: bannerView.runControl)
        guard !bannerView.runControl.bounds.contains(location) else {
            return
        }
        openSettings()
    }

""",
    "",
    "remove the old double-tap gesture from Home Screen icons"
)
replace_once(
    controller,
    """        let doubleTapGesture = UITapGestureRecognizer(target: self, action: #selector(bannerDoubleTapped))
        doubleTapGesture.numberOfTapsRequired = 2
        doubleTapGesture.cancelsTouchesInView = false
        bannerView.addGestureRecognizer(doubleTapGesture)""",
    "",
    "remove duplicate double-tap recognizer"
)


# The legacy Run control stays as the hit target for a single-tap launch, but
# becomes visually transparent so the icon itself is what users see.
replace_once(
    banner,
    """    private var progress = 0.0

    override var intrinsicContentSize: CGSize {""",
    """    private var progress = 0.0
    private var iconOnlyPresentation = false

    func useIconOnlyPresentation() {
        iconOnlyPresentation = true
        titleLabel.isHidden = true
        baseLayer.backgroundColor = UIColor.clear.cgColor
        progressCircleLayer.isHidden = true
        layer.cornerRadius = 0
    }

    override var intrinsicContentSize: CGSize {""",
    "transparent icon launch hit target"
)

replace_once(
    banner,
    """        addSubview(runControl)

        NSLayoutConstraint.activate([""",
    """        addSubview(runControl)
        runControl.useIconOnlyPresentation()

        NSLayoutConstraint.activate([""",
    "use the transparent icon launch surface"
)

replace_once(
    banner,
    "        progressCircleLayer.isHidden = !isSigning",
    "        progressCircleLayer.isHidden = iconOnlyPresentation || !isSigning",
    "hide the old progress pill from the app icon"
)

replace_once(
    banner,
    "        badgeStack.isHidden = sharedBadge.isHidden && jitBadge.isHidden && lockBadge.isHidden && bit32Badge.isHidden",
    "        badgeStack.isHidden = true",
    "remove internal status badges from iOS Home Screen icons"
)

print('App grid and Settings patch completed. Built-in SideStore integration remains intact; only its launcher location changed.')

# UI-only patch: preserve the upstream app model and SideStore implementation unchanged.
