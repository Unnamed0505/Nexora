#!/usr/bin/env python3
"""Add the documented Clash Mi loopback profile to main Settings beside SideStore."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-local-bridge.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
setup = root / "LiveContainerSwiftUI/Views/LiveBoardJITSetup.swift"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


old_launcher = """    @ViewBuilder
    private var sideStoreLauncherSection: some View {
        if UserDefaults.sideStoreExist() {
            Section {
                Button {
                    LCUtils.openSideStore()
                } label: {
                    Label("SideStore", systemImage: "shippingbox")
                }
            }
        }
    }"""
new_launcher = """    private var sideStoreLauncherSection: some View {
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
    }"""
replace_once(settings, old_launcher, new_launcher, "place Local Bridge beside SideStore in main Settings")

replace_once(
    setup,
    "import UniformTypeIdentifiers\n",
    "import UniformTypeIdentifiers\nimport UIKit\n",
    "import UIKit for profile handoff and clipboard"
)

setup_source = setup.read_text()
if "private struct StrataLocalBridgeSettingsView: View" in setup_source:
    raise SystemExit("Local Bridge Settings view already exists; refusing duplicate append.")

bridge_view = r'''


private struct StrataLocalBridgeSettingsView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var statusMessage = ""

    private static let clashMiImportURL = URL(string:
        "clashmi://install-config?url=https%3A%2F%2Fbarismd.github.io%2FBariStore%2Floopback.yaml&name=BariStore"
    )!

    private static let profileURL = "https://barismd.github.io/BariStore/loopback.yaml"

    private static let loopbackYAML = """
# BariStore loopback profile for Clash Mi (mihomo).
# TCP traffic for 10.7.0.1 is returned to this iPhone; all other traffic is DIRECT.
mode: rule
proxies: []
rules:
  - MATCH,DIRECT
tun:
  enable: true
  stack: gvisor
  auto-route: true
  loopback-address:
    - 10.7.0.1
"""

    var body: some View {
        NavigationView {
            Form {
                Section("Clash Mi") {
                    Text("Add the BariStore loopback profile to Clash Mi. After it opens, review the profile, add it, then select and connect it in Clash Mi.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Button("Add profile in Clash Mi") {
                        UIApplication.shared.open(Self.clashMiImportURL, options: [:]) { opened in
                            DispatchQueue.main.async {
                                statusMessage = opened
                                    ? "Clash Mi opened the profile link. Review and add the profile there, then connect it manually."
                                    : "Clash Mi did not open. Install it or add the profile URL manually."
                            }
                        }
                    }
                    Button("Copy profile URL") {
                        UIPasteboard.general.string = Self.profileURL
                        statusMessage = "Profile URL copied."
                    }
                    Button("Copy profile YAML") {
                        UIPasteboard.general.string = Self.loopbackYAML
                        statusMessage = "Profile YAML copied."
                    }
                    if !statusMessage.isEmpty {
                        Text(statusMessage)
                            .font(.footnote)
                            .textSelection(.enabled)
                    }
                }
                Section("Connection") {
                    Text("This profile is a loopback route for 10.7.0.1. It keeps other traffic DIRECT and does not proxy it.")
                    Text("Use this instead of LocalDevVPN; do not run both VPNs at the same time. LiveContainer cannot activate or inspect Clash Mi's VPN state automatically.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                Section("JIT requirements") {
                    Text("The loopback route only provides local device networking. It does not replace Developer Mode, the Remote Pairing file, StikJIT pairing, or the compatible JIT script required by the app.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Local Bridge")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}
'''
setup_source = setup_source.rstrip() + bridge_view + "\n"
setup.write_text(setup_source)

settings_source = settings.read_text()
for marker in (
    'Label("Local Bridge", systemImage: "network")',
    "StrataLocalBridgeSettingsView()",
):
    if settings_source.count(marker) != 1:
        raise SystemExit(f"Local Bridge preflight: expected exactly one Settings marker: {marker}")
for marker in (
    "private struct StrataLocalBridgeSettingsView: View",
    "clashmi://install-config?url=https%3A%2F%2Fbarismd.github.io%2FBariStore%2Floopback.yaml&name=BariStore",
    "https://barismd.github.io/BariStore/loopback.yaml",
    "loopback-address:",
    "MATCH,DIRECT",
    "UIPasteboard.general.string",
    "do not run both VPNs",
):
    if marker not in setup_source:
        raise SystemExit(f"Local Bridge preflight: missing {marker}")
if 'Section("Local Bridge")' in setup_source:
    raise SystemExit("Local Bridge preflight: obsolete JIT-only section remains.")
print("Local Bridge Settings screen installed beside SideStore; Clash Mi profile and manual YAML verified.")
