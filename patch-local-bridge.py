#!/usr/bin/env python3
"""Add the documented Clash Mi loopback profile as an optional Local Bridge provider."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-local-bridge.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
setup = root / "LiveContainerSwiftUI/Views/LiveBoardJITSetup.swift"


def replace_once(old: str, new: str, label: str) -> None:
    text = setup.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {setup}")
    setup.write_text(text.replace(old, new, 1))
    print(f"Patched {label}")


replace_once(
    "import UniformTypeIdentifiers\n",
    "import UniformTypeIdentifiers\nimport UIKit\n",
    "import UIKit for the native Clash Mi and clipboard handoff"
)

replace_once(
    "    @State private var importing = false\n",
    """    @State private var importing = false
    @State private var localBridgeMessage = ""
    private static let clashMiImportURL = URL(string:
        "clashmi://install-config?url=https%3A%2F%2Fraw.githubusercontent.com%2Fbarismd%2FBariStore%2Fmain%2Fdocs%2Floopback.yaml&name=BariStore"
    )!
    private static let manualLoopbackConfiguration = "mode: rule\\nproxies: []\\nrules:\\n  - MATCH,DIRECT\\ntun:\\n  enable: true\\n  stack: gvisor\\n  auto-route: true\\n  loopback-address:\\n    - 10.7.0.1"
""",
    "store the documented Clash Mi import link and manual loopback profile"
)

replace_once(
    """                Section { NavigationLink("JIT-less setup and diagnostics") { LCJITLessDiagnoseView() } }
            }.navigationTitle("JIT setup")""",
    """                Section("Local Bridge") {
                    Label("Clash Mi loopback profile", systemImage: "network")
                    Text("The profile returns TCP connections addressed to 10.7.0.1 to this iPhone. It keeps other traffic DIRECT and does not create a custom VPN extension.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Button("Add profile in Clash Mi") {
                        UIApplication.shared.open(Self.clashMiImportURL, options: [:]) { opened in
                            DispatchQueue.main.async {
                                localBridgeMessage = opened
                                    ? "Clash Mi opened the BariStore loopback profile. Review and add it there; it is not connected automatically."
                                    : "Clash Mi could not be opened. Install Clash Mi or copy the manual profile below."
                            }
                        }
                    }
                    Button("Copy manual loopback profile") {
                        UIPasteboard.general.string = Self.manualLoopbackConfiguration
                        localBridgeMessage = "Manual loopback configuration copied."
                    }
                    if !localBridgeMessage.isEmpty {
                        Text(localBridgeMessage)
                            .font(.footnote)
                            .textSelection(.enabled)
                    }
                    Text("This profile is an alternative to LocalDevVPN, not an additional tunnel. Use only one VPN at a time. The bridge does not replace Remote Pairing, Developer Mode or the per-app JIT script.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                Section { NavigationLink("JIT-less setup and diagnostics") { LCJITLessDiagnoseView() } }
            }.navigationTitle("JIT setup")""",
    "add Local Bridge controls without adding a Network Extension"
)

source = setup.read_text()
for token in (
    'Section("Local Bridge")',
    "clashmi://install-config?",
    "loopback-address:",
    "UIPasteboard.general.string",
    "Remote Pairing"
):
    if token not in source:
        raise SystemExit(f"Local Bridge preflight: missing {token}")

if 'private static let manualLoopbackConfiguration = """' in source:
    raise SystemExit("Local Bridge preflight: YAML string must not open an unterminated multiline literal.")
if 'manualLoopbackConfiguration = "mode: rule\\nproxies: []' not in source:
    raise SystemExit("Local Bridge preflight: escaped profile data is missing.")

print("Optional Clash Mi Local Bridge controls installed.")
