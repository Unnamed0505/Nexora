#!/usr/bin/env python3
"""Remove user-visible SideStore launch entry points from the pinned LiveContainer baseline."""
from pathlib import Path
import sys
import shutil

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-remove-sidestore-entrypoints.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print("Patched " + label)

def replace_count(path: Path, old: str, new: str, expected: int, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != expected:
        raise SystemExit(f"{label}: expected {expected} matches, found {count} in {path}")
    path.write_text(source.replace(old, new))
    print("Patched " + label + f" ({count} matches)")

app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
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
    "remove SideStore app-list button and preserve Help"
)
source = app_list.read_text()
start = source.find("    private func makeSideStoreItem() -> UIBarButtonItem {")
end = source.find("    func editLayoutAction() -> UIAction {", start)
if start < 0 or end < 0 or source.find("    private func makeSideStoreItem() -> UIBarButtonItem {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate makeSideStoreItem()")
app_list.write_text(source[:start] + source[end:])
print("Removed SideStore-only app-list button implementation")

ops = root / "LiveContainerSwiftUI/Views/AppList/LCAppListOperations.swift"
replace_once(
    ops,
    """        if appFound == nil && bundleId == "builtinSideStore" {
            appFound = LCAppModel(appInfo: BuiltInSideStoreAppInfo.shared, delegate: self)
        }

""",
    "",
    "remove built-in SideStore bundle resolver"
)
replace_once(
    ops,
    """        if url.scheme == "sidestore" && UserDefaults.sideStoreExist() {
            UserDefaults.standard.setValue(url.absoluteString, forKey: "launchAppUrlScheme")
            LCUtils.openSideStore(delegate: self)
            return
        }

""",
    "",
    "remove sidestore URL dispatch"
)

# Remove the built-in SideStore deep-link route from the Launch App extension.
launch_intent = root / "LaunchAppExtension/LaunchAppIntent.swift"
replace_once(
    launch_intent,
    '        if !isLiveContainerURL && normalizedLaunchScheme != "sidestore" {\n',
    '        if !isLiveContainerURL {\n',
    "restrict Launch App intent to LiveContainer URL schemes"
)
replace_once(
    launch_intent,
    """        if normalizedLaunchScheme == "sidestore" {
            lcSharedDefaults.set("livecontainer", forKey: "LCLaunchExtensionScheme")
            lcSharedDefaults.set("builtinSideStore", forKey: "LCLaunchExtensionBundleID")
            lcSharedDefaults.set(Date.now, forKey: "LCLaunchExtensionLaunchDate")
            try await openURL(launchOptions: ["url": launchURL])
            return .result()
        }
        
""",
    "",
    "remove SideStore launch intent handoff"
)
replace_once(
    launch_intent,
    'If you use SideStore, choose "Keep App Extensions (Use Main Profile)". ',
    "",
    "remove SideStore-specific launch extension guidance"
)

# Remove the remaining built-in SideStore URL routes from app and Share Extension.
tab_view = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
replace_once(
    tab_view,
    '        if url.isFileURL || url.scheme?.lowercased() == "sidestore" {\n',
    '        if url.isFileURL {\n',
    "remove SideStore deep-link from main tab router"
)
share_main = root / "ShareExtension/main.m"
replace_once(
    share_main,
    '    if([scheme isEqualToString:@"livecontainer"] || [scheme isEqualToString:@"sidestore"]) {\n',
    '    if([scheme isEqualToString:@"livecontainer"]) {\n',
    "remove SideStore deep-link from Share Extension launcher"
)
info_plist = root / "LiveContainer/Info.plist"
replace_once(
    info_plist,
    '\t\t<string>sidestore</string>\n',
    "",
    "remove SideStore URL query registration"
)
bootstrap_error = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap_error,
    'Please go to LiveContainer settings -> tap \\"Import Certificate from SideStore\\" / \\"Import Certificate\\"',
    'Please go to LiveContainer settings -> tap \\"Import Certificate\\"',
    "remove SideStore-specific certificate guidance"
)

# Remove SideStore URL interception from guest tweak hooks; ordinary URLs remain pass-through.
tweak_hooks = root / "TweakLoader/UIKit+GuestHooks.m"
source = tweak_hooks.read_text()
start = source.find("void LCOpenSideStoreURL(NSURL* sidestoreUrl) {")
end = source.find("void authenticateUser(void (^completion)(BOOL success, NSError *error)) {", start)
if start < 0 or end < 0 or source.find("void LCOpenSideStoreURL(NSURL* sidestoreUrl) {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate LCOpenSideStoreURL()")
tweak_hooks.write_text(source[:start] + source[end:])
print("Removed SideStore URL switch dialog")
replace_once(
    tweak_hooks,
    """    // pass through sidestore urls
    if(NSUserDefaults.isSideStore && ![url.scheme isEqualToString:@"livecontainer"]) {
        return LCControlAppURLHandlingPassThrough;
    }

    if([url.scheme isEqualToString:@"sidestore"]) {
        LCOpenSideStoreURL(url);
        return LCControlAppURLHandlingStop;
    }

""",
    "",
    "remove SideStore URL interception"
)
replace_once(
    tweak_hooks,
    """        // current bundlename and container folder name matches OR sidestore is running and we are launching builtinSideStore
        if (([bundleName isEqualToString:NSBundle.mainBundle.bundlePath.lastPathComponent] && [containerId isEqualToString:containerFolderName]) ||
            (NSUserDefaults.isSideStore && [bundleName isEqualToString:@"builtinSideStore"])) {""",
    """        if ([bundleName isEqualToString:NSBundle.mainBundle.bundlePath.lastPathComponent] && [containerId isEqualToString:containerFolderName]) {""",
    "remove built-in SideStore launch special case"
)
replace_once(
    tweak_hooks,
    """            if([bundleName isEqualToString:@"builtinSideStore"]) {
                LCShowSwitchAppConfirmation(url, @"SideStore", NO);
                return LCControlAppURLHandlingStop;
            }
""",
    "",
    "remove SideStore launch confirmation"
)
replace_once(
    tweak_hooks,
    """    if(NSUserDefaults.isSideStore && ![url.scheme isEqualToString:@"livecontainer"]) {
        [self hook_openURL:url options:options completionHandler:completion];
        return;
    }
    
""",
    "",
    "remove SideStore-specific openURL hook bypass"
)

# Remove the now-unreachable built-in SideStore process mode from LiveContainer.
bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    "bool isSideStore = false;\nbool sideStoreExist = false;\n",
    "",
    "remove built-in SideStore process-mode globals"
)
replace_once(
    bootstrap,
    """+ (bool)isSideStore {
    return isSideStore;
}
+ (bool)sideStoreExist {
    return sideStoreExist;
}
""",
    "",
    "remove built-in SideStore process-mode accessors"
)
replace_count(
    bootstrap,
    "if (!LCSharedUtils.certificatePassword && !isSideStore) {",
    "if (!LCSharedUtils.certificatePassword) {",
    2,
    "remove SideStore certificate bypass from guest JIT checks"
)
replace_count(
    bootstrap,
    'tap \\"Import Certificate from SideStore\\" / \\"Import Certificate\\"',
    'tap \\"Import Certificate\\"',
    2,
    "remove built-in SideStore wording from JITLess errors"
)
replace_once(
    bootstrap,
    """    NSString *bundlePath = 0;
    if(!isSideStore) {
        bundlePath = [NSString stringWithFormat:@"%@/Applications/%@", docPath, selectedApp];
    } else if (isLiveProcess) {
        bundlePath = [[NSBundle.mainBundle.bundleURL.URLByDeletingLastPathComponent.URLByDeletingLastPathComponent URLByAppendingPathComponent:@"Frameworks/SideStoreApp.framework"] path];
    } else {
        bundlePath = [[NSBundle.mainBundle.bundleURL URLByAppendingPathComponent:@"Frameworks/SideStoreApp.framework"] path];
    }
""",
    """    NSString *bundlePath = [NSString stringWithFormat:@"%@/Applications/%@", docPath, selectedApp];
""",
    "remove built-in SideStore app bundle resolution"
)
replace_once(
    bootstrap,
    "if(isLiveProcess && !isSideStore) {",
    "if(isLiveProcess) {",
    "remove SideStore exception from LiveProcess URL handoff"
)
replace_once(
    bootstrap,
    """    if(isSideStore) {
        if(isLiveProcess) {
            newHomePath = [lcUserDefaults stringForKey:@"specifiedSideStoreContainerPath"];;
            [lcUserDefaults removeObjectForKey:@"specifiedSideStoreContainerPath"];
        } else {
            newHomePath = [docPath stringByAppendingPathComponent:@"SideStore"];
        }
    } else if (bookmarkURL) {""",
    """    if (bookmarkURL) {""",
    "remove built-in SideStore container path"
)
replace_once(
    bootstrap,
    """    if(!isSideStore) {
        SecItemGuestHooksInit();
        NSFMGuestHooksInit();
        initDead10ccFix();
    }
""",
    """    SecItemGuestHooksInit();
    NSFMGuestHooksInit();
    initDead10ccFix();
""",
    "remove SideStore exception from normal guest hooks"
)
replace_once(
    bootstrap,
    "BOOL hookDlopen = !isSideStore && !isSharedBundle && LCSharedUtils.certificatePassword && isLiveProcess;",
    "BOOL hookDlopen = !isSharedBundle && LCSharedUtils.certificatePassword && isLiveProcess;",
    "remove SideStore exception from guest dlopen hooks"
)
replace_once(
    bootstrap,
    """    if(isSideStore) {
        tweakLoaderLoaded = true;
        dlopen([lcMainBundle.bundlePath stringByAppendingPathComponent:@"Frameworks/TweakLoader.dylib"].UTF8String, RTLD_LAZY|RTLD_GLOBAL);
    }
    
""",
    "",
    "remove SideStore-only tweak-loader injection"
)
replace_once(
    bootstrap,
    """    if(isLiveProcess) {
        sideStoreExist = [NSFileManager.defaultManager fileExistsAtPath:[lcMainBundle.bundlePath stringByAppendingPathComponent:@"../../Frameworks/SideStoreApp.framework"]];
    } else {
        sideStoreExist = [NSFileManager.defaultManager fileExistsAtPath:[lcMainBundle.bundlePath stringByAppendingPathComponent:@"Frameworks/SideStoreApp.framework"]];
    }

    if([lcUserDefaults boolForKey:@"LCOpenSideStore"] || [selectedApp isEqualToString:@"builtinSideStore"]) {
        if(sideStoreExist) {
            isSideStore = true;
        } else {
            [lcUserDefaults setBool:NO forKey:@"LCOpenSideStore"];
        }
    }
    
""",
    "",
    "remove built-in SideStore framework detection and launch selection"
)
replace_once(
    bootstrap,
    "if(selectedApp && !isSideStore && !selectedContainer) {",
    "if(selectedApp && !selectedContainer) {",
    "remove SideStore selection exception from container resolution"
)
replace_once(
    bootstrap,
    "if (selectedApp || isSideStore) {",
    "if (selectedApp) {",
    "remove built-in SideStore main launch branch"
)

# The remaining SideStore references are host signing-group detection, not a bundled app.
headers = root / "LiveContainer/utils.h"
replace_once(headers, "+ (bool)isSideStore;\n+ (bool)sideStoreExist;\n", "", "remove SideStore process-mode declarations")
swift_header = root / "LiveContainerSwiftUI/Utilities/LCUtils.h"
replace_once(swift_header, "+ (bool)sideStoreExist;\n", "", "remove SideStore framework-presence declaration")

diagnostics = root / "LiveContainerSwiftUI/Views/Settings/LCJITLessDiagnoseView.swift"
replace_once(
    diagnostics,
    """            if UserDefaults.sideStoreExist() {
                if fetchedAppGroupId == "group.com.SideStore.SideStore." + teamId {
                    appGroupIdColor = .green
                } else {
                    appGroupIdColor = .orange
                }
            } else {
                appGroupIdColor = .green
            }""",
    """            appGroupIdColor = .green""",
    "remove built-in SideStore presence check from JITLess diagnostics"
)

tweak_hooks = root / "TweakLoader/UIKit+GuestHooks.m"
replace_once(
    tweak_hooks,
    '        [NSUserDefaults.lcUserDefaults setBool:NO forKey:@"LCOpenSideStore"];\n',
    "",
    "remove obsolete built-in SideStore launch flag reset"
)

notification_hooks = root / "TweakLoader/Notification.m"
replace_once(
    notification_hooks,
    'if([NSUserDefaults.guestAppInfo[@"fixLocalNotification"] boolValue] || NSUserDefaults.isSideStore) {',
    'if([NSUserDefaults.guestAppInfo[@"fixLocalNotification"] boolValue]) {',
    "remove SideStore-only notification hook condition"
)
document_hooks = root / "TweakLoader/DocumentPicker.m"
replace_once(
    document_hooks,
    'if ([NSUserDefaults.guestAppInfo[@"fixFilePickerNew"] boolValue] || NSUserDefaults.isSideStore) {',
    'if ([NSUserDefaults.guestAppInfo[@"fixFilePickerNew"] boolValue]) {',
    "remove SideStore-only document picker hook condition"
)

# Remove the built-in SideStore tile and launch route from the Share Extension.
share_vm = root / "ShareExtension/ShareExtensionViewModel.swift"
replace_once(
    share_vm,
    """        var apps = recommendedApps()
        if shouldShowInstallAction(),
           let sideStoreApp = visibleApps.first(where: { $0.isBuiltInSideStore }),
           !apps.contains(where: { $0.id == sideStoreApp.id }) {
            apps.append(sideStoreApp)
        }
        return apps""",
    """        recommendedApps()""",
    "remove built-in SideStore from suggested share targets"
)
replace_once(
    share_vm,
    """        var visible = gridApps(hidden: false)
        if let builtInSideStore = loadBuiltInSideStoreApp() {
            visible.append(builtInSideStore)
        }
        visibleApps = visible""",
    """        visibleApps = gridApps(hidden: false)""",
    "remove built-in SideStore from Share Extension app grid"
)
replace_once(
    share_vm,
    "            isBuiltInSideStore: false\n",
    "",
    "remove built-in SideStore model flag from regular apps"
)
source = share_vm.read_text()
start = source.find("    private func loadBuiltInSideStoreApp() -> ShareApp? {")
end = source.find("    private func iconURL(for appURL: URL) -> URL? {", start)
if start < 0 or end < 0 or source.find("    private func loadBuiltInSideStoreApp() -> ShareApp? {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate built-in SideStore share-app loader")
share_vm.write_text(source[:start] + source[end:])
print("Removed built-in SideStore Share Extension loader")
replace_once(
    share_vm,
    """            if app.isBuiltInSideStore {
                try launchBuiltInSideStore(context: context)
                return
            }

""",
    "",
    "remove built-in SideStore share launch branch"
)
source = share_vm.read_text()
start = source.find("    private func launchBuiltInSideStore(context: NSExtensionContext?) throws {")
end = source.find("    private func storeBookmark(for fileURL: URL) throws {", start)
if start < 0 or end < 0 or source.find("    private func launchBuiltInSideStore(context: NSExtensionContext?) throws {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate built-in SideStore share launch method")
share_vm.write_text(source[:start] + source[end:])
print("Removed built-in SideStore Share Extension launcher")

share_models = root / "ShareExtension/ShareModels.swift"
replace_once(share_models, "    let isBuiltInSideStore: Bool\n", "", "remove built-in SideStore flag from ShareApp model")

# Remove the built-in SideStore install choice; retain normal IPA sharing.
multi = root / "LiveContainerSwiftUI/Views/Settings/LCMultiLCManagementView.swift"
replace_once(
    multi,
    """            if(UserDefaults.sideStoreExist()) {
                Button {
                    installLC2Alert.close(result: 2)
                } label: {
                    Text("lc.settings.multiLCInstall.installWithBuiltInSideStore".loc)
                }
            }
            
""",
    "",
    "remove built-in SideStore install option"
)
replace_once(
    multi,
    """            if(result == 2) {
                let launchURLStr = packedIpaUrl.absoluteString
                let bookmark = try packedIpaUrl.bookmarkData(
                    options: URL.BookmarkCreationOptions(rawValue: 1 << 11),
                    includingResourceValuesForKeys: nil,
                    relativeTo: nil
                )
                LCUtils.appGroupUserDefault.set(bookmark, forKey: "LCLaunchExtensionFileBookmark")
                LCUtils.openSideStore(urlStr: launchURLStr)
                return
            }
            
""",
    "",
    "remove built-in SideStore install handoff"
)

# Remove the BuiltInSideStoreAppInfo model and its storage/container special cases.
storage = root / "LiveContainerSwiftUI/Models/LCStorageManagementModel.swift"
replace_once(
    storage,
    """        if UserDefaults.sideStoreExist() {
            allApps.append(LCAppModel(appInfo: BuiltInSideStoreAppInfo.shared))
        }

""",
    "",
    "remove built-in SideStore from storage app inventory"
)
replace_once(
    storage,
    """        var sideStoreContainerSize: Int64 = 0
        for appItem in appItems {
            if !(appItem.appModel.appInfo is BuiltInSideStoreAppInfo) {
                sizesByCategory[.appBundle]! += appItem.bundleSize ?? 0
            } else {
                sideStoreContainerSize = appItem.containersSize
            }
            
            for containerDetail in appItem.containerDetails {""",
    """        for appItem in appItems {
            sizesByCategory[.appBundle]! += appItem.bundleSize ?? 0
            
            for containerDetail in appItem.containerDetails {""",
    "remove SideStore-specific storage accounting"
)
replace_once(
    storage,
    """        let totalSize: Int64
        if input.appInfo is BuiltInSideStoreAppInfo {
            totalSize = containersSize
        } else {
            totalSize = (bundleSize ?? 0) + containersSize
        }

""",
    """        let totalSize = (bundleSize ?? 0) + containersSize

""",
    "remove SideStore-specific app storage size"
)
data_management = root / "LiveContainerSwiftUI/Views/Settings/DataManagement/LCDataManagementView.swift"
replace_once(
    data_management,
    """        if UserDefaults.sideStoreExist() {
            allApps.append(LCAppModel(appInfo: BuiltInSideStoreAppInfo.shared))
        }
        
""",
    "",
    "remove built-in SideStore from cache cleanup inventory"
)
container_model = root / "LiveContainerSwiftUI/Models/LCContainer.swift"
replace_once(
    container_model,
    """            if self is BuiltInSideStoreAppInfo {
                let container = LCContainer(folderName: "", name: "SideStore", isShared: false)
                container.resolvedContainerURL = LCPath.docPath.appendingPathComponent("SideStore")
                return [container]
            }
            
""",
    "",
    "remove built-in SideStore container special case"
)
built_in_info = root / "LiveContainerSwiftUI/Models/BuiltInSideStoreAppInfo.swift"
if not built_in_info.exists():
    raise SystemExit("BuiltInSideStoreAppInfo.swift missing before removal")
built_in_info.unlink()
print("Removed BuiltInSideStoreAppInfo model")

utils_ext = root / "LiveContainerSwiftUI/Utilities/LCUtilsExtensions.swift"
replace_once(
    utils_ext,
    """    static func openSideStore(delegate: LCAppModelDelegate? = nil, urlStr: String? = nil) {
        let sideStoreApp = LCAppModel(appInfo: BuiltInSideStoreAppInfo.shared, delegate: delegate)
        
        Task {
            try await sideStoreApp.runApp(multitask: false, bundleIdOverride: "builtinSideStore", urlStr: urlStr)
        }
    }
""",
    "",
    "remove built-in SideStore launcher helper"
)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
storage_ui = root / "LiveContainerSwiftUI/Views/Settings/DataManagement/LCStorageManagementSections.swift"
replace_once(
    storage_ui,
    "                            .strikethrough(appItem.appModel.appInfo is BuiltInSideStoreAppInfo)\n",
    "",
    "remove SideStore-specific storage row styling"
)
replace_once(
    settings,
    "    @StateObject private var certificateImportFromBuiltInSideStoreAlert = YesNoHelper()\n",
    "",
    "remove built-in SideStore certificate alert state"
)
replace_once(
    settings,
    """            .alert("lc.settings.importCertFromBuiltinSideStore".loc, isPresented: $certificateImportFromBuiltInSideStoreAlert.show) {
                Button {
                    certificateImportFromBuiltInSideStoreAlert.close(result: true)
                } label: {
                    Text("lc.common.ok".loc)
                }
                Button("lc.common.cancel".loc, role: .cancel) {
                    certificateImportFromBuiltInSideStoreAlert.close(result: false)
                }
            } message: {
                Text("lc.settings.importCertFromBuiltinSideStoreDesc".loc)
            }
""",
    "",
    "remove built-in SideStore certificate confirmation alert"
)
replace_once(
    settings,
    """        if UserDefaults.sideStoreExist() {
            if let ans = await certificateImportFromBuiltInSideStoreAlert.open(), ans {
                let query: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrAccount as String: "signingCertificate",
                    kSecReturnData as String: true,
                    kSecMatchLimit as String: kSecMatchLimitOne,
                    kSecAttrService as String: "com.kdt.livecontainer",
                    kSecAttrSynchronizable as String: kSecAttrSynchronizableAny
                ]
                
                var item: CFTypeRef?
                let status = SecItemCopyMatching(query as CFDictionary, &item)
                
                guard status == errSecSuccess else {
                    if status == errSecItemNotFound {
                        errorInfo = "lc.settings.importCertFromBuiltinSideStore.certNotFounndErr".loc
                        errorShow = true
                    } else {
                        errorInfo = "Keychain read error: \\(status)"
                        errorShow = true
                    }
                    return
                }
                
                guard let data = item as? Data else {
                    errorInfo = "Failed to decode certificate data"
                    errorShow = true
                    return
                }
                
                let passwordQuery: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrAccount as String: "signingCertificatePassword",
                    kSecReturnData as String: true,
                    kSecMatchLimit as String: kSecMatchLimitOne,
                    kSecAttrService as String: "com.kdt.livecontainer",
                    kSecAttrSynchronizable as String: kSecAttrSynchronizableAny
                ]
                
                var passwordItem: CFTypeRef?
                let passwordStatus = SecItemCopyMatching(passwordQuery as CFDictionary, &passwordItem)
                var password = ""
                if passwordStatus == errSecSuccess,
                   let passwordData = passwordItem as? Data,
                   let pwd = String(data: passwordData, encoding: .utf8) {
                    password = pwd
                }
                
                onSideStoreCertificateCallback(certificateData: data, password: password)
                
                return
            }
        }
        
""",
    "",
    "remove built-in SideStore keychain certificate import"
)

# Keep the external AltStore certificate callback, but remove SideStore URL import from settings.
replace_once(
    settings,
    "if store == .AltStore || store == .SideStore {",
    "if store == .AltStore {",
    "remove SideStore certificate-import settings option"
)
replace_once(
    settings,
    "Task{ await importCertificateFromSideStore() }",
    "Task{ await importCertificateFromStore() }",
    "rename certificate import action without SideStore coupling"
)
replace_once(
    settings,
    "func importCertificateFromSideStore() async {",
    "func importCertificateFromStore() async {",
    "rename certificate import routine"
)
replace_once(
    settings,
    """        let storeScheme : String
        if store == .AltStore {
            storeScheme = "altstore-classic"
        } else {
            storeScheme = "sidestore"
        }
        
""",
    """        let storeScheme = "altstore-classic"
        
""",
    "restrict external certificate callback URL to AltStore"
)
replace_once(
    settings,
    "onSideStoreCertificateCallback(certificateData: certData, password: password)",
    "onStoreCertificateCallback(certificateData: certData, password: password)",
    "rename generic certificate callback call"
)
replace_once(
    settings,
    "func onSideStoreCertificateCallback(certificateData: Data, password: String)",
    "func onStoreCertificateCallback(certificateData: Data, password: String)",
    "rename generic certificate callback handler"
)
# Remove SideStore-only debug control and its destructive file operation.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    """                        Button {
                            Task { await nukeSideStore() }
                        } label: {
                            Text("Nuke SideStore")
                        }
""",
    "",
    "remove Nuke SideStore settings button"
)
source = settings.read_text()
start = source.find("    func nukeSideStore() async {")
end = source.find("    func exportDyld() {", start)
if start < 0 or end < 0 or source.find("    func nukeSideStore() async {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate nukeSideStore()")
settings.write_text(source[:start] + source[end:])
print("Removed SideStore-only destructive settings action")

# Remove SideStore as a Built-in JIT acquisition route; retain StikJIT and StosDebug options.
replace_once(settings, "    case SideStore = 4\n", "", "remove SideStore Built-in JIT option")
replace_once(settings, '        case .SideStore: "SideStore"\n', "", "remove SideStore Built-in JIT label")
utils_ext = root / "LiveContainerSwiftUI/Utilities/LCUtilsExtensions.swift"
replace_once(
    utils_ext,
    """        } else if jitEnabler == .SideStore {
            onServerMessage?("JIT acquisition will continue in SideStore.")
            let launchURL = URL(string: "sidestore://enable-jit?bundle-id=\\(Bundle.main.bundleIdentifier!)")!
            await UIApplication.shared.open(launchURL)
""",
    "",
    "remove SideStore JIT acquisition URL"
)

main = root / "LiveProcess/main.m"
replace_once(
    main,
    """    bool access = false;
    NSArray* bookmarks = appInfo[@"bookmarks"];
    NSMutableArray<NSURL *>* bookmarkedUrls = [NSMutableArray array];
    for(int i = 0; i < bookmarks.count; i++) {
        bool isStale = false;
        NSError* error = nil;
        bookmarkedUrls[i] = [NSURL URLByResolvingBookmarkData:bookmarks[i] options:0 relativeToURL:nil bookmarkDataIsStale:&isStale error:&error];
        access = [bookmarkedUrls[i] startAccessingSecurityScopedResource];
    }
    
""",
    "",
    "remove SideStore-only security-scoped bookmark handoff"
)
replace_once(
    main,
    '#import "../SideStoreSupport/XPCServer.h"\n',
    "",
    "remove SideStore XPC header from LiveProcess"
)
replace_once(
    main,
    """    if ([appInfo[@"selected"] isEqualToString:@"builtinSideStore"]) {
        if(access && bookmarkedUrls.count > 0) {
            [lcUserDefaults setObject:bookmarkedUrls.firstObject.path forKey:@"specifiedSideStoreContainerPath"];
        }
        NSXPCListenerEndpoint* endpoint = appInfo[@"endpoint"];

        NSXPCConnection* connection = [[NSXPCConnection alloc] initWithListenerEndpoint:endpoint];
        connection.remoteObjectInterface = [NSXPCInterface interfaceWithProtocol:@protocol(RefreshServer)];
        connection.interruptionHandler = ^{
            NSLog(@"interrupted!!!");
        };

        [connection activate];

        NSObject<RefreshServer>* proxy = [connection remoteObjectProxy];
        LiveProcessSideStoreHandler.shared.server = proxy;
        LiveProcessSideStoreHandler.shared.connection = connection;

    }

""",
    "",
    "remove SideStore-only LiveProcess XPC startup"
)

plugin = root / "LiveProcess/LivePlugIn.m"
replace_once(
    plugin,
    '#import "../SideStoreSupport/XPCServer.h"\n',
    "",
    "remove SideStore XPC header from guest relay"
)

project = root / "LiveContainer.xcodeproj/project.pbxproj"
replace_once(
    project,
    '\t\t173545AF2E2C7913001B3B4C /* SideStoreSupport.framework in Embed Frameworks */ = {isa = PBXBuildFile; fileRef = 173545A82E2C7913001B3B4C /* SideStoreSupport.framework */; settings = {ATTRIBUTES = (CodeSignOnCopy, RemoveHeadersOnCopy, ); }; };\n',
    "",
    "remove SideStoreSupport framework embed build file"
)
replace_once(
    project,
    '\t\t\t\t173545AF2E2C7913001B3B4C /* SideStoreSupport.framework in Embed Frameworks */,\n',
    "",
    "remove SideStoreSupport from app Embed Frameworks phase"
)
replace_once(
    project,
    '\t\t\t\t173545AD2E2C7913001B3B4C /* PBXTargetDependency */,\n',
    "",
    "remove SideStoreSupport app target dependency"
)
proxy = """\t\t173545AC2E2C7913001B3B4C /* PBXContainerItemProxy */ = {
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = 17DCE9952C7067EC00731D42 /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = 173545A72E2C7913001B3B4C;
\t\t\tremoteInfo = SideStoreSupport;
\t\t};
"""
replace_once(project, proxy, "", "remove SideStoreSupport target proxy")
dependency = """\t\t173545AD2E2C7913001B3B4C /* PBXTargetDependency */ = {
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = 173545A72E2C7913001B3B4C /* SideStoreSupport */;
\t\t\ttargetProxy = 173545AC2E2C7913001B3B4C /* PBXContainerItemProxy */;
\t\t};
"""
replace_once(project, dependency, "", "remove SideStoreSupport PBXTargetDependency")
replace_once(
    project,
    '\t\t\t\tE1292AE72DCA3A660065E12D /* LiveProcess */,\n\t\t\t\t173545A92E2C7913001B3B4C /* SideStoreSupport */,\n\t\t\t\t17CAE6182F230449008B1977 /* LaunchAppExtension */,\n',
    '\t\t\t\tE1292AE72DCA3A660065E12D /* LiveProcess */,\n\t\t\t\t17CAE6182F230449008B1977 /* LaunchAppExtension */,\n',
    "remove SideStoreSupport source group from main project navigator"
)
replace_once(
    project,
    '\t\t\t\t173545A82E2C7913001B3B4C /* SideStoreSupport.framework */,\n',
    "",
    "remove SideStoreSupport product from project navigator"
)
replace_once(
    project,
    '\t\t\t\t173545A72E2C7913001B3B4C /* SideStoreSupport */,\n',
    "",
    "remove SideStoreSupport from project target list"
)
def remove_pbx_object(path: Path, marker: str, label: str) -> None:
    source = path.read_text()
    if source.count(marker) != 1:
        raise SystemExit(f"{label}: expected exactly one object, found {source.count(marker)}")
    start = source.find(marker)
    end = source.find("\n\t\t};", start)
    if end < 0:
        raise SystemExit(f"{label}: could not find object terminator")
    path.write_text(source[:start] + source[end + len("\n\t\t};"):])
    print("Removed " + label)

for marker, label in (
    ('\t\t173545A72E2C7913001B3B4C /* SideStoreSupport */ = {', 'SideStoreSupport native target'),
    ('\t\t173545A92E2C7913001B3B4C /* SideStoreSupport */ = {', 'SideStoreSupport synchronized source group'),
    ('\t\t173545A82E2C7913001B3B4C /* SideStoreSupport.framework */ = {', 'SideStoreSupport product file reference'),
    ('\t\t173545B02E2C7913001B3B4C /* Build configuration list for PBXNativeTarget "SideStoreSupport" */ = {', 'SideStoreSupport build configuration list'),
    ('\t\t173545B12E2C7913001B3B4C /* Debug */ = {', 'SideStoreSupport Debug build configuration'),
    ('\t\t173545B22E2C7913001B3B4C /* Release */ = {', 'SideStoreSupport Release build configuration'),
    ('\t\t173545A32E2C7913001B3B4C /* Headers */ = {', 'SideStoreSupport Headers build phase'),
    ('\t\t173545A42E2C7913001B3B4C /* Sources */ = {', 'SideStoreSupport Sources build phase'),
    ('\t\t173545A52E2C7913001B3B4C /* Frameworks */ = {', 'SideStoreSupport Frameworks build phase'),
    ('\t\t173545A62E2C7913001B3B4C /* Resources */ = {', 'SideStoreSupport Resources build phase'),
    ('\t\t173546D32E2C82AE001B3B4C /* PBXFileSystemSynchronizedBuildFileExceptionSet */ = {', 'SideStoreSupport synchronized build-file exceptions'),
    ('\t\t176614FC2E2C851800B1F478 /* PBXFileSystemSynchronizedGroupBuildPhaseMembershipExceptionSet */ = {', 'SideStoreSupport synchronized group exceptions'),
):
    remove_pbx_object(project, marker, label)

project_text = project.read_text()
if "SideStoreSupport" in project_text:
    raise SystemExit("SideStoreSupport references remain in the Xcode project")
print("PASS: SideStoreSupport target, product, phases and build settings removed")

side_store_source = root / "SideStoreSupport"
if side_store_source.exists():
    shutil.rmtree(side_store_source)
if side_store_source.exists():
    raise SystemExit("SideStoreSupport source directory was not removed")
print("PASS: SideStoreSupport source directory removed")

bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    """    if(sideStoreExist) {
        if (!isLiveProcess && (isSideStore || ![guestAppInfo[@"dontInjectTweakLoader"] boolValue])) {
            dlopen([lcMainBundle.bundlePath stringByAppendingPathComponent:@"Frameworks/SideStoreSupport.framework/SideStoreSupport"].UTF8String, RTLD_LAZY);
        } else if (isLiveProcess && isSideStore) {
            dlopen([lcMainBundle.bundlePath stringByAppendingPathComponent:@"../../Frameworks/SideStoreSupport.framework/SideStoreSupport"].UTF8String, RTLD_LAZY);
        }
    }

""",
    "",
    "remove SideStoreSupport runtime loading from guest bootstrap"
)
replace_once(
    bootstrap,
    """    if(sideStoreExist) {
        void* sideStoreHandle = dlopen("@executable_path/Frameworks/SideStoreSupport.framework/SideStoreSupport", RTLD_LAZY);
    }

""",
    "",
    "remove SideStoreSupport runtime loading from app bootstrap"
)

# The SideStore-only handler implementation is not used by LiveProcess after the XPC startup path is removed.
handler = root / "LiveProcess/SideStoreLiveProcessHandler.m"
if handler.exists():
    handler.unlink()
    print("Removed SideStore-only LiveProcess handler source")

# Validate no executable source still imports or invokes the removed XPC bridge.
for path in (main, plugin, bootstrap):
    text = path.read_text()
    if "SideStoreSupport" in text or "RefreshServer" in text or "LiveProcessSideStoreHandler" in text:
        raise SystemExit(f"SideStore XPC bridge reference remains in {path}")
print("PASS: SideStore-only XPC runtime entry points removed")

for path in (
    bootstrap,
    root / "LiveContainer/utils.h",
    root / "LiveContainerSwiftUI/Utilities/LCUtils.h",
    notification_hooks,
    document_hooks,
    tweak_hooks,
):
    content = path.read_text()
    if any(token in content for token in ("isSideStore", "sideStoreExist", "builtinSideStore", "LCOpenSideStore")):
        raise SystemExit(f"Obsolete built-in SideStore process-mode reference remains in {path}")
print("PASS: no built-in SideStore process-mode symbols remain")
