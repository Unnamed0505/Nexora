#!/usr/bin/env python3
"""Port Strata's optional floating per-process memory overlay."""
from pathlib import Path
import shutil
import sys

if len(sys.argv) != 3:
    raise SystemExit("usage: patch-memory-overlay.py <LiveContainer source directory> <pinned Strata source directory>")

root = Path(sys.argv[1]).resolve()
strata = Path(sys.argv[2]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    if new in source:
        print(f"PASS: {label} already present")
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# The floating UI is sourced from the same pinned Strata revision as memory sampling.
overlay_source = strata / "LiveContainerSwiftUI/Views/StrataMemoryOverlay.swift"
overlay_target = root / "LiveContainerSwiftUI/Views/StrataMemoryOverlay.swift"
if not overlay_source.is_file():
    raise SystemExit(f"Missing pinned overlay source: {overlay_source}")
overlay = overlay_source.read_text()
if "import Combine" not in overlay:
    overlay = overlay.replace("import SwiftUI\n", "import SwiftUI\nimport Combine\n", 1)
overlay_target.write_text(overlay)
print("Installed StrataMemoryOverlay.swift")

# Start the host sampler only when the user enables the overlay.
overlay_source = overlay_target.read_text()
overlay_source = overlay_source.replace(
    '        if !enabled { window?.isHidden = true; window = nil; return }',
    '        if !enabled { window?.isHidden = true; window = nil; return }\n'
    '        LCUtils.startMemoryOverlaySampler("Strata", name: "LiveContainer")'
)
if 'LCUtils.startMemoryOverlaySampler("Strata", name: "LiveContainer")' not in overlay_source:
    raise SystemExit("Failed to connect host memory sampler to overlay")
overlay_target.write_text(overlay_source)

utils_header = root / "LiveContainerSwiftUI/Utilities/LCUtils.h"
replace_once(
    utils_header,
    "+ (NSDictionary *)strataMemoryStatus;",
    "+ (NSDictionary *)strataMemoryStatus;\n+ (void)startMemoryOverlaySampler:(NSString *)role name:(NSString *)name;",
    "expose host memory overlay sampler to Swift"
)

utils = root / "LiveContainerSwiftUI/Utilities/LCUtils.m"
replace_once(
    utils,
    '#import "LCUtils.h"\n',
    '#import "LCUtils.h"\n#import "../../LiveContainer/StrataProcessMemory.h"\n',
    "import shared memory sampler API"
)
replace_once(
    utils,
    "#pragma mark Certificate & password",
    "+ (void)startMemoryOverlaySampler:(NSString *)role name:(NSString *)name {\n"
    "    NSString *group = [LCSharedUtils appGroupID];\n"
    "    if (group.length) StrataStartMemoryOverlaySampler(group, role ?: @\"process\", name ?: @\"\");\n"
    "}\n"
    "\n#pragma mark Certificate & password",
    "implement host memory overlay sampler bridge"
)

guest_header = root / "LiveProcess/StrataGuestMemory.h"
replace_once(
    guest_header,
    "void StrataStartGuestMemoryDiagnostics(NSString *group, NSString *guestName);",
    "void StrataStartGuestMemoryDiagnostics(NSString *group, NSString *guestName);\n"
    "void StrataStartGuestMemoryOverlaySampler(NSString *group, NSString *role, NSString *name);",
    "declare guest memory overlay sampler"
)

guest_impl = root / "LiveProcess/StrataGuestMemory.m"
replace_once(
    guest_impl,
    """void StrataStartGuestMemoryDiagnostics(NSString *group, NSString *guestName) {
    StrataStartProcessMemoryDiagnostics(group, guestName, @"guestExtension");
}""",
    """void StrataStartGuestMemoryDiagnostics(NSString *group, NSString *guestName) {
    StrataStartProcessMemoryDiagnostics(group, guestName, @"guestExtension");
}

void StrataStartGuestMemoryOverlaySampler(NSString *group, NSString *role, NSString *name) {
    StrataStartMemoryOverlaySampler(group, role, name);
}""",
    "bridge guest process to shared overlay sampler"
)

live_main = root / "LiveProcess/main.m"
replace_once(
    live_main,
    '    StrataStartGuestMemoryDiagnostics([LCSharedUtils appGroupID], (NSString *)(appInfo[@"selected"] ?: @"Guest"));',
    '    StrataStartGuestMemoryOverlaySampler([LCSharedUtils appGroupID], @"app", (NSString *)(appInfo[@"selected"] ?: @"Guest"));\n'
    '    StrataStartGuestMemoryDiagnostics([LCSharedUtils appGroupID], (NSString *)(appInfo[@"selected"] ?: @"Guest"));',
    "start guest process overlay sampling"
)

tab_view = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
replace_once(
    tab_view,
    "        .task {\n            closeDuplicatedWindow()",
    "        .task {\n            StrataMemoryOverlay.shared.apply()\n            closeDuplicatedWindow()",
    "restore floating overlay when LiveContainer starts"
)
replace_once(
    tab_view,
    "        .onReceive(pub) { out in",
    "        .onChange(of: scenePhase) { phase in\n"
    "            if phase == .active { StrataMemoryOverlay.shared.apply() }\n"
    "        }\n"
    "        .onReceive(pub) { out in",
    "restore floating overlay when the app returns to foreground"
)

memory_view = root / "LiveContainerSwiftUI/Views/StrataMemoryCapabilities.swift"
replace_once(
    memory_view,
    "    @State private var snapshot: [String: Any] = [:]",
    "    @State private var snapshot: [String: Any] = [:]\n"
    "    @AppStorage(StrataMemoryOverlay.key, store: LCUtils.appGroupUserDefault) private var memoryOverlay = false",
    "persist floating memory overlay preference"
)
replace_once(
    memory_view,
    '            Section("Installed process permissions") {',
    '            Section("Installed process permissions") {\n'
    '                Toggle(isOn: Binding(\n'
    '                    get: { memoryOverlay },\n'
    '                    set: { value in memoryOverlay = value; StrataMemoryOverlay.shared.apply() }\n'
    '                )) {\n'
    '                    Label("Floating memory overlay", systemImage: "gauge.with.needle")\n'
    '                }\n'
    '                Text("Shows live memory footprint and available headroom for LiveContainer and guest processes. Touches pass through the overlay.")\n'
    '                    .font(.footnote).foregroundStyle(.secondary)\n',
    "add optional floating memory overlay control to diagnostics"
)

print("PASS: optional memory overlay wired to host and guest process samplers.")
