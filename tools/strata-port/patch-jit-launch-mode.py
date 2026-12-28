#!/usr/bin/env python3
"""Add a per-app Automatic/Normal/Always-JIT launch policy to Built-in JIT."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-jit-launch-mode.py <LiveContainer source directory>")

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


selection = root / "LiveContainerSwiftUI/Views/LCBuiltInJITScriptSelection.swift"
replace_once(
    selection,
    "import Foundation\n\nextension LCAppModel {",
    """import Foundation

enum LCBuiltInJITLaunchMode: String, CaseIterable, Identifiable {
    case automatic
    case normal
    case withJIT

    var id: String { rawValue }
    var title: String {
        switch self {
        case .automatic: return "Automatic"
        case .normal: return "Run normally"
        case .withJIT: return "Always run with JIT"
        }
    }
    var requestedJIT: Bool? {
        switch self {
        case .automatic: return nil
        case .normal: return false
        case .withJIT: return true
        }
    }
}

extension LCAppModel {""",
    "declare per-app Built-in JIT launch-mode policy"
)

replace_once(
    selection,
    """extension LCAppModel {
    private var scriptModeKey:""",
    """extension LCAppModel {
    private var launchModeKey: String {
        "LCBuiltInJITLaunchMode:" + (uiIsShared ? "shared:" : "local:") + (appInfo.relativeBundlePath ?? bundleIdentifier)
    }
    var lcBuiltInJITLaunchMode: LCBuiltInJITLaunchMode {
        get {
            LCBuiltInJITLaunchMode(rawValue: LCUtils.appGroupUserDefault.string(forKey: launchModeKey) ?? "") ?? .automatic
        }
        set {
            objectWillChange.send()
            LCUtils.appGroupUserDefault.set(newValue.rawValue, forKey: launchModeKey)
        }
    }

    private var scriptModeKey:""",
    "persist launch mode independently for each installed guest app"
)

appModel = root / "LiveContainerSwiftUI/Models/LCAppModel.swift"
replace_once(
    appModel,
    """        var jitNeeded = appInfo.isJITNeeded || appInfo.is32bit
        if let forceJIT {
            jitNeeded = forceJIT
        }""",
    """        let builtInJITProvider = LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue
        let appModeJIT = builtInJITProvider ? lcBuiltInJITLaunchMode.requestedJIT : nil
        let requestedJIT = forceJIT ?? appModeJIT ?? appInfo.isJITNeeded
        var jitNeeded = appInfo.is32bit || requestedJIT""",
    "resolve the per-app JIT preference before Built-in JIT selects its launch path"
)

appSettings = root / "LiveContainerSwiftUI/Views/AppList/AppSettings/LCAppSettingsView.swift"
replace_once(
    appSettings,
    """                Toggle(isOn: $model.uiIsJITNeeded) {
                    Text("lc.appSettings.launchWithJit".loc)
                }
                .disabled(model.uiIs32bit)
                if #available(iOS 26.0, *), model.uiIsJITNeeded, !model.uiIs32bit {""",
    """                Toggle(isOn: $model.uiIsJITNeeded) {
                    Text("lc.appSettings.launchWithJit".loc)
                }
                .disabled(model.uiIs32bit)
                if LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue {
                    Picker("Launch mode", selection: Binding(
                        get: { model.lcBuiltInJITLaunchMode },
                        set: { model.lcBuiltInJITLaunchMode = $0 }
                    )) {
                        ForEach(LCBuiltInJITLaunchMode.allCases) { mode in
                            Text(mode.title).tag(mode)
                        }
                    }
                    .disabled(model.uiIs32bit)
                    Text("Automatic follows the app's JIT requirement. Run normally overrides it for this app; Always run with JIT requests JIT even when the app does not declare it. A 32-bit app always requires JIT.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                if #available(iOS 26.0, *), (model.uiIsJITNeeded || model.lcBuiltInJITLaunchMode == .withJIT), !model.uiIs32bit {""",
    "expose Automatic/Normal/Always-JIT policy in Built-in JIT app settings"
)

replace_once(
    appSettings,
    """                    if #available(iOS 26.0, *), model.uiIsJITNeeded {""",
    """                    if #available(iOS 26.0, *), (model.uiIsJITNeeded || model.lcBuiltInJITLaunchMode == .withJIT) {""",
    "keep JIT script guidance visible for apps forced to use JIT"
)

if "var lcBuiltInJITLaunchMode: LCBuiltInJITLaunchMode" not in selection.read_text():
    raise SystemExit("JIT launch-mode preflight: model preference is missing.")
if "let appModeJIT = builtInJITProvider ? lcBuiltInJITLaunchMode.requestedJIT : nil" not in appModel.read_text():
    raise SystemExit("JIT launch-mode preflight: resolved per-app decision is not used.")
if 'Picker("Launch mode"' not in appSettings.read_text():
    raise SystemExit("JIT launch-mode preflight: per-app mode picker is missing.")
if appSettings.read_text().count("model.lcBuiltInJITLaunchMode == .withJIT") != 2:
    raise SystemExit("JIT launch-mode preflight: forced-JIT app script controls are not both exposed.")

print("Per-app Built-in JIT launch-mode integration completed.")
