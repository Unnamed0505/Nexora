#!/usr/bin/env python3
"""Embed a hidden BariStore a-Shell mini guest and route its URL scheme through LiveContainer."""
from pathlib import Path
import plistlib
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-bari-store-host.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
tab = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
info_plist = root / "LiveContainer/Info.plist"
project = root / "LiveContainer.xcodeproj/project.pbxproj"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


# Main Settings: SideStore, BariStore and Local Bridge are adjacent launch/configuration entries.
old_settings_row = '''    @ViewBuilder
    private var sideStoreLauncherSection: some View {
        Section {
            if UserDefaults.sideStoreExist() {
                Button {
                    LCUtils.openSideStore()
                } label: {
                    Label("SideStore", systemImage: "shippingbox")
                }
            }
            NavigationLink {
                StrataLocalBridgeSettingsView()
            } label: {
                Label("Local Bridge", systemImage: "network")
            }
        }
    }'''
new_settings_row = '''    @ViewBuilder
    private var sideStoreLauncherSection: some View {
        Section {
            if UserDefaults.sideStoreExist() {
                Button {
                    LCUtils.openSideStore()
                } label: {
                    Label("SideStore", systemImage: "shippingbox")
                }
            }
            Button {
                openBariStore()
            } label: {
                Label("BariStore", systemImage: "bag")
            }
            NavigationLink {
                StrataLocalBridgeSettingsView()
            } label: {
                Label("Local Bridge", systemImage: "network")
            }
        }
    }'''
replace_once(settings, old_settings_row, new_settings_row, "add BariStore launcher beside SideStore")

replace_once(
    settings,
    '''    func openGitHub() {
        UIApplication.shared.open(URL(string: "https://github.com/LiveContainer/LiveContainer")!)
    }''',
    '''    func openBariStore() {
        sharedModel.selectedTab = .apps
        sharedModel.deepLink = URL(string: "ashellmini://baristore")
    }

    func openGitHub() {
        UIApplication.shared.open(URL(string: "https://github.com/LiveContainer/LiveContainer")!)
    }''',
    "add the internal BariStore launch action"
)

# Register the entry URL in LiveContainer's existing external-URL dispatcher.
replace_once(
    tab,
    '''            if url.isFileURL {
                sharedModel.selectedTab = .apps
                break
            }
            if url.scheme?.lowercased() == "sidestore" {''',
    '''            if url.isFileURL {
                sharedModel.selectedTab = .apps
                break
            }
            if url.scheme?.lowercased() == "ashellmini" {
                sharedModel.selectedTab = .apps
                break
            }
            if url.scheme?.lowercased() == "sidestore" {''',
    "route a-Shell mini URLs into the Apps tab"
)

# Preserve the existing LiveContainer URL handler and add one narrowly scoped service route.
replace_once(
    app_list,
    '''    func handleURL(url : URL) {
        if url.isFileURL {''',
    '''    func handleURL(url : URL) {
        if url.scheme?.lowercased() == "ashellmini" {
            Task { await openBariStoreURL(url) }
            return
        }
        if url.isFileURL {''',
    "dispatch BariStore service URLs before regular install links"
)

# installIpaFile can return the model that has just been installed; existing call sites may ignore it.
replace_once(
    app_list,
    '''    func installIpaFile(_ url:URL) async throws {''',
    '''    @discardableResult
    func installIpaFile(_ url: URL, installAsBariStoreHost: Bool = false) async throws -> LCAppModel? {''',
    "return the installed service guest model"
)

# A-Shell mini is a hidden system guest. Do not match the user's visible/hidden
# a-Shell mini by bundle identifier: the managed service copy has its own folder.
replace_once(
    app_list,
    '''        var sameBundleIdApp = sharedModel.apps.filter { app in
            return app.appInfo.bundleIdentifier()! == newAppInfo.bundleIdentifier()
        }
        if sameBundleIdApp.count == 0 {''',
    '''        var sameBundleIdApp = installAsBariStoreHost ? [] : sharedModel.apps.filter { app in
            return app.appInfo.bundleIdentifier()! == newAppInfo.bundleIdentifier()
        }
        if !installAsBariStoreHost && sameBundleIdApp.count == 0 {''',
    "skip ordinary a-Shell replacement and hidden-app authentication for the private service guest"
)

# A-Shell mini is a hidden system guest. Do not display a replace-app prompt if the user has normal a-Shell mini installed:
# put the LC-managed service copy in its own uniquely named folder instead.
replace_once(
    app_list,
    '''        if fm.fileExists(atPath: outputFolder.path) || sameBundleIdApp.count > 0 {
            appRelativePath = "\\(newAppInfo.bundleIdentifier()!)_\\(Int(CFAbsoluteTimeGetCurrent())).app"''',
    '''        if installAsBariStoreHost {
            appRelativePath = "BariStoreHost_\\(UUID().uuidString).app"
            outputFolder = LCPath.bundlePath.appendingPathComponent(appRelativePath)
        } else if fm.fileExists(atPath: outputFolder.path) || sameBundleIdApp.count > 0 {
            appRelativePath = "\\(newAppInfo.bundleIdentifier()!)_\\(Int(CFAbsoluteTimeGetCurrent())).app"''',
    "install the hidden service copy without replacing the user's a-Shell mini"
)

replace_once(
    app_list,
    '''                    if !(try await LCUtils.authenticateUser()) {
                        self.installprogressVisible = false
                        return
                    }''',
    '''                    if !(try await LCUtils.authenticateUser()) {
                        self.installprogressVisible = false
                        return nil
                    }''',
    "return cancellation from optional installer"
)
replace_once(
    app_list,
    '''                } catch {
                    errorInfo = error.localizedDescription
                    errorShow = true
                    self.installprogressVisible = false
                    return
                }''',
    '''                } catch {
                    errorInfo = error.localizedDescription
                    errorShow = true
                    self.installprogressVisible = false
                    return nil
                }''',
    "return hidden app authentication failure from service installer"
)
replace_once(
    app_list,
    '''            guard let installOptionChosen = await installReplaceAlert.open() else {
                // user cancelled
                self.installprogressVisible = false
                try fm.removeItem(at: payloadPath)
                return
            }''',
    '''            guard let installOptionChosen = await installReplaceAlert.open() else {
                // user cancelled
                self.installprogressVisible = false
                try fm.removeItem(at: payloadPath)
                return nil
            }''',
    "return service installer cancellation without leaving a stale task"
)
replace_once(
    app_list,
    '''        guard let finalNewApp else {
            errorInfo = "lc.appList.appInfoInitError".loc
            errorShow = true
            return
        }
        
        // patch and sign it''',
    '''        guard let finalNewApp else {
            errorInfo = "lc.appList.appInfoInitError".loc
            errorShow = true
            return nil
        }

        // patch and sign it''',
    "return an invalid app bundle from optional installer"
)

# Keep the existing per-app/global DontSign behavior for ordinary guests, but
# require the hidden BariStore runtime itself to go through the LC signer.
replace_once(
    app_list,
    '''            if appToReplace?.uiDontSign ?? false || LCUtils.appGroupUserDefault.bool(forKey: "LCDontSignApp") {
                finalNewApp.dontSign = true
            }''',
    '''            if !installAsBariStoreHost &&
                (appToReplace?.uiDontSign ?? false || LCUtils.appGroupUserDefault.bool(forKey: "LCDontSignApp")) {
                finalNewApp.dontSign = true
            }''',
    "force signature processing for the BariStore service guest"
)

# If this is the embedded host, fail closed if LiveContainer could not patch/sign its executable.
replace_once(
    app_list,
    '''        if let signError {
            if signSuccess {
                errorInfo = "\\("lc.appList.signSuccessWithError".loc)\\n\\n\\(signError)"
            } else {
                errorInfo = signError.loc
            }
            errorShow = true
        }
        
        if let appToReplace {''',
    '''        if let signError {
            if signSuccess {
                errorInfo = "\\("lc.appList.signSuccessWithError".loc)\\n\\n\\(signError)"
            } else {
                errorInfo = signError.loc
            }
            errorShow = true
        }
        if installAsBariStoreHost && !signSuccess {
            try? fm.removeItem(at: outputFolder)
            throw signError ?? "LiveContainer could not sign the embedded BariStore host."
        }
        
        if let appToReplace {''',
    "do not register an unsuccessfully patched BariStore guest"
)

# A guest's own ashellmini URL arrives here via LiveProcess. Resolve only the marked hidden service
# app, bypass ordinary custom-scheme hiding prompts for this private control route, and forward into it.
replace_once(
    app_list,
    '''        if urlToOpen.scheme?.lowercased() == "itms-services" {
            await installFromPlist(urlStr: urlString)
            return
        }''',
    '''        if urlToOpen.scheme?.lowercased() == "ashellmini" {
            guard let internalBariStore = sharedModel.hiddenApps.first(where: {
                $0.appInfo.info()["LCBariStoreHost"] as? Bool == true
            }) else {
                errorInfo = "The hidden BariStore service guest is not installed."
                errorShow = true
                return
            }
            do {
                try await internalBariStore.runApp(multitask: false, urlStr: urlToOpen.url!.absoluteString)
            } catch {
                errorInfo = error.localizedDescription
                errorShow = true
            }
            return
        }
        if urlToOpen.scheme?.lowercased() == "itms-services" {
            await installFromPlist(urlStr: urlString)
            return
        }''',
    "forward BariStore guest self-URLs without weakening global hidden-app security"
)

# Replace the fire-and-forget MainActor block with one that returns the model after it is visible to the app list.
replace_once(
    app_list,
    '''        if let appToReplace {
            LCAppModel.copy(fromApp: appToReplace, toAppInfo: finalNewApp)
        } else {
            // enable SDK version spoof by defalut
            finalNewApp.spoofSDKVersion = true
        }
        finalNewApp.installationDate = Date.now
        
        DispatchQueue.main.async {
            if let appToReplace {
                let newAppModel = LCAppModel(appInfo: finalNewApp, delegate: self)
                
                if appToReplace.uiIsHidden {
                    sharedModel.hiddenApps.removeAll { $0 == appToReplace }
                    sharedModel.hiddenApps.append(newAppModel)
                } else {
                    sharedModel.apps.removeAll { $0 == appToReplace }
                    sharedModel.apps.append(newAppModel)
                }

            } else {
                let newAppModel = LCAppModel(appInfo: finalNewApp, delegate: self)
                sharedModel.apps.append(newAppModel)
                
                // add url schemes
                if let urlSchemes = finalNewApp.urlSchemes(), urlSchemes.count > 0 {
                    UserDefaults.lcShared().mutableArrayValue(forKey: "LCGuestURLSchemes")
                        .addObjects(from: urlSchemes as! [Any])
                }
            }

            self.installprogressVisible = false
        }''',
    '''        if let appToReplace {
            LCAppModel.copy(fromApp: appToReplace, toAppInfo: finalNewApp)
        } else {
            // enable SDK version spoof by defalut
            finalNewApp.spoofSDKVersion = true
        }
        if installAsBariStoreHost {
            finalNewApp.isHidden = true
            finalNewApp.isLocked = true
            finalNewApp.info()["LCBariStoreHost"] = true
            finalNewApp.save()
        }
        finalNewApp.installationDate = Date.now
        
        let installedModel = await MainActor.run { () -> LCAppModel in
            let newAppModel = LCAppModel(appInfo: finalNewApp, delegate: self)
            if installAsBariStoreHost {
                newAppModel.uiIsHidden = true
                newAppModel.uiIsLocked = true
                sharedModel.apps.removeAll { $0 == newAppModel }
                sharedModel.hiddenApps.removeAll { $0 == newAppModel }
                sharedModel.hiddenApps.append(newAppModel)
            } else if let appToReplace {
                if appToReplace.uiIsHidden {
                    sharedModel.hiddenApps.removeAll { $0 == appToReplace }
                    sharedModel.hiddenApps.append(newAppModel)
                } else {
                    sharedModel.apps.removeAll { $0 == appToReplace }
                    sharedModel.apps.append(newAppModel)
                }
            } else {
                sharedModel.apps.append(newAppModel)
            }
            
            if !installAsBariStoreHost && appToReplace == nil {
                let existing = UserDefaults.lcShared().stringArray(forKey: "LCGuestURLSchemes") ?? []
                let incoming = (finalNewApp.urlSchemes() as? [String]) ?? []
                UserDefaults.lcShared().set(Array(Set(existing).union(incoming)), forKey: "LCGuestURLSchemes")
            }
            self.installprogressVisible = false
            return newAppModel
        }
        return installedModel''',
    "register installed guest models before the BariStore launcher starts"
)

# Add a strict, URL-only launcher. The URL is revalidated by a-Shell mini before any CLI command is run.
replace_once(
    app_list,
    '''    func handleURL(url : URL) {
        if url.scheme?.lowercased() == "ashellmini" {''',
    '''    private func validatedBariStoreURL(_ url: URL) -> URL? {
        guard url.scheme?.lowercased() == "ashellmini",
              url.user == nil, url.password == nil, url.port == nil,
              url.fragment == nil else {
            return nil
        }
        let prefix = "ashellmini://"
        let absolute = url.absoluteString
        guard absolute.lowercased().hasPrefix(prefix),
              let payload = String(absolute.dropFirst(prefix.count)).removingPercentEncoding,
              payload.utf8.count <= 131072,
              !payload.unicodeScalars.contains(where: { $0.value == 0 || $0.value == 10 || $0.value == 13 }) else {
            return nil
        }
        if payload == "baristore" || payload == "install" {
            return url
        }
        if payload.hasPrefix("exec?") {
            guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
                  components.host?.lowercased() == "exec",
                  components.path.isEmpty,
                  components.queryItems?.count == 1,
                  let encoded = components.queryItems?.first(where: { $0.name == "cmd" })?.value,
                  encoded.utf8.count <= 8192,
                  let data = Data(base64Encoded: encoded),
                  let command = String(data: data, encoding: .utf8),
                  command.utf8.count <= 4096,
                  !command.unicodeScalars.contains(where: {
                      $0.value == 0 || $0.value == 10 || $0.value == 13
                  }) else {
                return nil
            }
            // The hidden guest applies the canonical BariStore command allowlist.
            return url
        }
        if payload.hasPrefix("baristore module ") ||
           payload.hasPrefix("baristore action ") ||
           payload.hasPrefix("baristore openjit ") {
            return url
        }
        if ["baristore refresh", "baristore update", "baristore log",
            "baristore expiry", "baristore expiry --json"].contains(payload) {
            return url
        }
        guard payload.hasPrefix("baristore open ") else { return nil }
        let remainder = String(payload.dropFirst("baristore open ".count))
        guard let firstToken = remainder.split(whereSeparator: { $0.isWhitespace }).first else { return nil }
        if firstToken == "sidestore" {
            return url
        }
        let kindParts = firstToken.split(separator: ".", omittingEmptySubsequences: false)
        let requiredParts: [String: Int] = [
            "module": 2, "action": 1, "source": 1, "app": 1, "sourceapp": 2,
            "ipa": 1, "certificate": 2, "jit": 1, "lcjit": 1
        ]
        guard let kind = kindParts.first, let count = requiredParts[String(kind)] else { return nil }
        if kindParts.count > 1 {
            guard kindParts.count == count + 1,
                  kindParts.dropFirst().allSatisfy({ !$0.isEmpty && $0.allSatisfy {
                      $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-")
                  } }) else { return nil }
        }
        return url
    }

    private func openBariStoreURL(_ incomingURL: URL) async {
        guard let url = validatedBariStoreURL(incomingURL) else {
            errorInfo = "Invalid BariStore service URL."
            errorShow = true
            return
        }
        if installprogressVisible {
            errorInfo = "Another app installation is already in progress."
            errorShow = true
            return
        }
        guard sharedModel.multiLCStatus != 2 else {
            errorInfo = "Install or open BariStore from the primary LiveContainer."
            errorShow = true
            return
        }

        let isBariStoreHost: (LCAppModel) -> Bool = { app in
            app.appInfo.info()["LCBariStoreHost"] as? Bool == true
        }
        var host = sharedModel.hiddenApps.first(where: isBariStoreHost)
        if host == nil, let visibleHost = sharedModel.apps.first(where: isBariStoreHost) {
            visibleHost.appInfo.isHidden = true
            visibleHost.appInfo.isLocked = true
            visibleHost.appInfo.save()
            visibleHost.uiIsHidden = true
            visibleHost.uiIsLocked = true
            sharedModel.apps.removeAll { $0 == visibleHost }
            sharedModel.hiddenApps.append(visibleHost)
            host = visibleHost
        }

        if host == nil {
            let embeddedIPA = Bundle.main.bundleURL.appendingPathComponent("BariStoreHost.ipa")
            guard FileManager.default.isReadableFile(atPath: embeddedIPA.path) else {
                errorInfo = "The embedded BariStore host IPA is missing."
                errorShow = true
                return
            }
            installprogressVisible = true
            do {
                host = try await installIpaFile(embeddedIPA, installAsBariStoreHost: true)
            } catch {
                errorInfo = error.localizedDescription
                errorShow = true
                installprogressVisible = false
                return
            }
            installprogressVisible = false
        }

        guard let host else {
            errorInfo = "LiveContainer did not register the BariStore service guest."
            errorShow = true
            return
        }
        do {
            try await host.runApp(multitask: false, urlStr: url.absoluteString)
        } catch {
            errorInfo = error.localizedDescription
            errorShow = true
        }
    }

    func handleURL(url : URL) {
        if url.scheme?.lowercased() == "ashellmini" {''',
    "add hidden BariStore install, validation and guest launch flow"
)

# The main LiveContainer URL scheme forwards into this hidden guest when it is already running.
replace_once(
    info_plist,
    '''\t\t\t<key>CFBundleURLSchemes</key>
\t\t\t<array>
\t\t\t\t<string>livecontainer</string>
\t\t\t</array>
\t\t</dict>''',
    '''\t\t\t<key>CFBundleURLSchemes</key>
\t\t\t<array>
\t\t\t\t<string>livecontainer</string>
\t\t\t</array>
\t\t</dict>
\t\t<dict>
\t\t\t<key>CFBundleURLName</key>
\t\t\t<string>com.kdt.livecontainer.baristore</string>
\t\t\t<key>CFBundleURLSchemes</key>
\t\t\t<array>
\t\t\t\t<string>ashellmini</string>
\t\t\t</array>
\t\t</dict>''',
    "register external Shortcuts URL scheme on LiveContainer"
)

replace_once(
    info_plist,
    '''\t\t<string>livecontainer3</string>
\t</array>''',
    '''\t\t<string>livecontainer3</string>
\t\t<string>ashellmini</string>
\t</array>''',
    "allow URL queries for the BariStore service scheme"
)

# Embed the prepared a-Shell mini IPA and its license notices into the host application.
replace_once(
    project,
    r'''cp -n -r \"$SRCROOT\"/Resources/*.lproj \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH\"\necho 1\n''',
    r'''cp -n -r \"$SRCROOT\"/Resources/*.lproj \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH\"\nmkdir -p \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStore/Legal\"\nfor FILE in BariStoreHost.ipa BariStore-LICENSE.txt A-Shell-LICENSE.txt BariStore-THIRD-PARTY-NOTICES.md A-Shell-THIRD-PARTY-NOTICES.md; do\n  if [ ! -s \"$SRCROOT/Resources/$FILE\" ]; then echo \"Missing required BariStore integration resource: $FILE\"; exit 1; fi\ndone\ncp -f \"$SRCROOT/Resources/BariStoreHost.ipa\" \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStoreHost.ipa\"\ncp -f \"$SRCROOT/Resources/BariStore-LICENSE.txt\" \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStore/Legal/\"\ncp -f \"$SRCROOT/Resources/A-Shell-LICENSE.txt\" \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStore/Legal/\"\ncp -f \"$SRCROOT/Resources/BariStore-THIRD-PARTY-NOTICES.md\" \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStore/Legal/\"\ncp -f \"$SRCROOT/Resources/A-Shell-THIRD-PARTY-NOTICES.md\" \"$TARGET_BUILD_DIR/$CONTENTS_FOLDER_PATH/BariStore/Legal/\"\necho 1\n''',
    "embed the hidden BariStore host IPA and attribution documents"
)

# Pairing uses local-network sockets from the LiveContainer host process. The hidden guest's
# own NSLocalNetworkUsageDescription is not consulted by iOS when it runs inside LiveContainer.
host_info = plistlib.loads(info_plist.read_bytes())
host_info["NSLocalNetworkUsageDescription"] = (
    "BariStore uses your local network to pair with this device and connect to its developer services."
)
bonjour = set(host_info.get("NSBonjourServices", []))
bonjour.add("_remotepairing._tcp")
host_info["NSBonjourServices"] = sorted(bonjour)
info_plist.write_bytes(plistlib.dumps(host_info, fmt=plistlib.FMT_XML, sort_keys=False))
print("Added the host Local Network permission description and Remote Pairing Bonjour service.")

# Prevent a silent partial integration from being built.
for path, markers in (
    (settings, ('Label("BariStore", systemImage: "bag")', "openBariStore()")),
    (tab, ('url.scheme?.lowercased() == "ashellmini"',)),
    (app_list, ('installAsBariStoreHost: Bool = false', 'installAsBariStoreHost ? []', 'LCBariStoreHost', 'validatedBariStoreURL', 'payload.hasPrefix("baristore openjit ")', 'baristore refresh', 'payload.utf8.count <= 131072', 'components.host?.lowercased() == "exec"', 'firstToken.split(separator: ".")', 'openBariStoreURL')),
    (info_plist, ('<string>ashellmini</string>', 'NSLocalNetworkUsageDescription', '_remotepairing._tcp')),
    (project, ('BariStoreHost.ipa', 'A-Shell-LICENSE.txt', 'BariStore-THIRD-PARTY-NOTICES.md')),
):
    content = path.read_text()
    for marker in markers:
        if marker not in content:
            raise SystemExit(f"preflight: {path} is missing {marker}")
print("PASS: hidden BariStore host route, URL registration, installation metadata and bundle resources are present.")
