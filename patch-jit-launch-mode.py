#!/usr/bin/env python3
"""Add an explicit per-app normal/JIT launch policy without changing the global JIT provider."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-jit-launch-mode.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(text.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


selection = root / "LiveContainerSwiftUI/Views/StrataJITScriptSelection.swift"
replace_once(
    selection,
    "import Foundation\n\nextension LCAppModel {",
    """import Foundation

enum StrataJITLaunchMode: String, CaseIterable, Identifiable {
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
    "declare per-app JIT launch-mode policy"
)

replace_once(
    selection,
    """extension LCAppModel {
    private var scriptModeKey:""",
    """extension LCAppModel {
    private var launchModeKey: String {
        "StrataJITLaunchMode:" + (uiIsShared ? "shared:" : "local:") + (appInfo.relativeBundlePath ?? bundleIdentifier)
    }
    var strataJITLaunchMode: StrataJITLaunchMode {
        get {
            StrataJITLaunchMode(rawValue: LCUtils.appGroupUserDefault.string(forKey: launchModeKey) ?? "") ?? .automatic
        }
        set {
            objectWillChange.send()
            LCUtils.appGroupUserDefault.set(newValue.rawValue, forKey: launchModeKey)
        }
    }

    private var scriptModeKey:""",
    "persist launch mode independently for each installed guest app"
)

const appModel = root / "LiveContainerSwiftUI/Models/LCAppModel.swift";
replace_once(
    appModel,
    """        let builtInJIT = LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue
        let willNeedJIT = forceJIT ?? (appInfo.isJITNeeded || appInfo.is32bit)
        if builtInJIT && willNeedJIT {""",
    """        let builtInJIT = LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue
        let appModeJIT = strataJITLaunchMode.requestedJIT
        let requestedJIT = forceJIT ?? appModeJIT ?? appInfo.isJITNeeded
        let willNeedJIT = appInfo.is32bit || requestedJIT
        if builtInJIT && willNeedJIT {""",
    "apply explicit per-app run mode before selecting the JIT execution path"
)

replace_once(
    appModel,
    """        var jitNeeded = appInfo.isJITNeeded || appInfo.is32bit
        if let forceJIT {
            jitNeeded = forceJIT
        }
#if targetEnvironment(simulator)""",
    """        var jitNeeded = willNeedJIT
#if targetEnvironment(simulator)""",
    "use one resolved JIT decision throughout the launch pipeline"
)

const appSettings = root / "LiveContainerSwiftUI/Views/AppList/AppSettings/LCAppSettingsView.swift";
replace_once(
    appSettings,
    """                if #available(iOS 17.4, *), (model.uiIsJITNeeded || model.uiIs32bit) {""",
    """                Picker("Launch mode", selection: Binding(
                    get: { model.strataJITLaunchMode },
                    set: { model.strataJITLaunchMode = $0 }
                )) {
                    ForEach(StrataJITLaunchMode.allCases) { mode in
                        Text(mode.title).tag(mode)
                    }
                }
                .disabled(model.uiIs32bit)
                Text("Automatic follows the app's JIT requirement. Run normally overrides it for this app; Always run with JIT requests JIT even when the app does not declare it. A 32-bit app always requires JIT.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                if #available(iOS 17.4, *), (model.uiIsJITNeeded || model.uiIs32bit || model.strataJITLaunchMode == .withJIT) {""",
    "expose Normal, Automatic and Force JIT choices in each app's settings"
)

replace_once(
    appSettings,
    """if #available(iOS 26.0, *), (model.uiIsJITNeeded || model.uiIs32bit) {""",
    """if #available(iOS 26.0, *), (model.uiIsJITNeeded || model.uiIs32bit || model.strataJITLaunchMode == .withJIT) {""",
    "keep imported script controls available for forced per-app JIT"
)

if "var strataJITLaunchMode: StrataJITLaunchMode" not in selection.read_text():
    raise SystemExit("JIT launch-mode preflight: model preference is missing.")
if "let willNeedJIT = appInfo.is32bit || requestedJIT" not in appModel.read_text():
    raise SystemExit("JIT launch-mode preflight: resolved per-app decision is not used.")
if 'Picker("Launch mode"' not in appSettings.read_text():
    raise SystemExit("JIT launch-mode preflight: per-app mode picker is missing.")
if appSettings.read_text().count("model.strataJITLaunchMode == .withJIT") != 2:
    raise SystemExit("JIT launch-mode preflight: forced-JIT app script controls are not both exposed.")

print("Per-app JIT launch-mode integration completed.")
