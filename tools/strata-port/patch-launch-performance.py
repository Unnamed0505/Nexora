#!/usr/bin/env python3
"""Keep launch validation intact while prioritizing taps and measuring launch stages."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-launch-performance.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count == 0 and new in source:
        print(f"PASS: {label} already present")
        return
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(
    controller,
    """        Task { [weak self] in
            await self?.runApp()
        }""",
    """        Task(priority: .userInitiated) { [weak self] in
            await self?.runApp()
        }""",
    "schedule app launches at user-initiated priority"
)

model = root / "LiveContainerSwiftUI/Models/LCAppModel.swift"
replace_once(
    model,
    """        if uiContainers.isEmpty {""",
    """        let lcLaunchStartedAt = ProcessInfo.processInfo.systemUptime
        var lcSigningDuration: TimeInterval = 0

        if uiContainers.isEmpty {""",
    "start launch timing"
)
replace_once(
    model,
    """        try await signApp(force: false)""",
    """        let lcSigningStartedAt = ProcessInfo.processInfo.systemUptime
        try await signApp(force: false)
        lcSigningDuration = ProcessInfo.processInfo.systemUptime - lcSigningStartedAt
        let lcLaunchDispatchStartedAt = ProcessInfo.processInfo.systemUptime""",
    "measure signature validation without skipping it"
)
replace_once(
    model,
    """        // Record the launch time
        appInfo.lastLaunched = Date()""",
    """        let lcLaunchDispatchDuration = ProcessInfo.processInfo.systemUptime - lcLaunchDispatchStartedAt
        let lcTotalLaunchDuration = ProcessInfo.processInfo.systemUptime - lcLaunchStartedAt
        print(String(
            format: "[LCLaunchPerf] %@ | sign %.3fs | launch %.3fs | total %.3fs | mode %@ | JIT %@",
            appInfo.displayName(),
            lcSigningDuration,
            lcLaunchDispatchDuration,
            lcTotalLaunchDuration,
            multitask ? "multitask" : "classic",
            jitNeeded ? "yes" : "no"
        ))

        // Record the launch time
        appInfo.lastLaunched = Date()""",
    "log launch timing without bypassing signing or tweak validation"
)

print("PASS: launch scheduling and stage timing instrumentation installed.")
