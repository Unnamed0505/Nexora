#!/usr/bin/env python3
"""Add a simple System/Light/Dark preference without an AMOLED mode."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-appearance-settings.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"


def replace_once(old: str, new: str, label: str) -> None:
    source = settings.read_text()
    count = source.count(old)
    if count == 0 and new in source:
        print(f"PASS: {label} already present")
        return
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count}")
    settings.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


replace_once(
    '    @AppStorage("darkModeIcon", store: LCUtils.appGroupUserDefault) var darkModeIcon = false',
    '    @AppStorage("darkModeIcon", store: LCUtils.appGroupUserDefault) var darkModeIcon = false\n    @AppStorage("LCInterfaceTheme", store: LCUtils.appGroupUserDefault) private var interfaceTheme = "system"',
    "persist System/Light/Dark appearance"
)

replace_once(
    """                if #available(iOS 16.1, *) {
                    Section {
                        NavigationLink {
                            LCMultitaskSettingView()
                        } label: {
                            Text("lc.appBanner.multitask".loc)
                        }
                    } footer: {
                        Text("lc.settings.multitaskDesc".loc)
                    }
                }

                Section {""",
    """                if #available(iOS 16.1, *) {
                    Section {
                        NavigationLink {
                            LCMultitaskSettingView()
                        } label: {
                            Text("lc.appBanner.multitask".loc)
                        }
                    } footer: {
                        Text("lc.settings.multitaskDesc".loc)
                    }
                }

                Section("Appearance") {
                    Picker("Appearance", selection: $interfaceTheme) {
                        Text("System").tag("system")
                        Text("Light").tag("light")
                        Text("Dark").tag("dark")
                    }
                }

                Section {""",
    "place standard appearance control beside native settings"
)

print("PASS: appearance supports only System, Light and Dark.")
