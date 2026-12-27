#!/usr/bin/env python3
"""Keep a-Shell mini and its iOS 26 shell workers on their own deployment targets."""
from pathlib import Path
import json
import re
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ashell-ios27.py <a-Shell source directory>")

root = Path(sys.argv[1]).resolve()
build_script = root / "ci/build-app.py"
project_file = root / "a-Shell.xcodeproj/project.pbxproj"
worker_config = root / "ShellWorkers/Worker.xcconfig"

source = build_script.read_text()
legacy = '''                "IPHONEOS_DEPLOYMENT_TARGET=15.0",
                "CODE_SIGNING_ALLOWED=NO",'''
fixed = '''                "CODE_SIGNING_ALLOWED=NO",'''

if source.count(legacy) == 1:
    source = source.replace(legacy, fixed, 1)
elif source.count("IPHONEOS_DEPLOYMENT_TARGET=15.0") == 0:
    # Already using target-specific deployment settings.
    pass
else:
    raise SystemExit(
        "a-Shell Xcode 27 preflight: unexpected global deployment-target override"
    )

if "IPHONEOS_DEPLOYMENT_TARGET=15.0" in source:
    raise SystemExit(
        "a-Shell Xcode 27 preflight: global deployment-target override must be absent"
    )

# Xcode 27 requires iOS 15 as the minimum app target. The mini target already
# declares 15.0 in project.pbxproj; preserve that setting instead of overriding
# every dependent target from the xcodebuild command line.
try:
    project_data = json.loads(
        subprocess.check_output(
            ["plutil", "-convert", "json", "-o", "-", str(project_file)],
            text=True,
        )
    )
except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
    raise SystemExit(
        f"a-Shell Xcode 27 preflight: could not inspect Xcode project: {error}"
    ) from error

objects = project_data.get("objects", {})
mini_targets = [
    item for item in objects.values()
    if item.get("isa") == "PBXNativeTarget" and item.get("name") == "a-Shell-mini"
]
if len(mini_targets) != 1:
    raise SystemExit(
        f"a-Shell Xcode 27 preflight: expected one a-Shell-mini target, found {len(mini_targets)}"
    )

configuration_list = objects.get(mini_targets[0].get("buildConfigurationList"), {})
configuration_ids = configuration_list.get("buildConfigurations", [])
if not configuration_ids:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini build configurations are missing")

for configuration_id in configuration_ids:
    configuration = objects.get(configuration_id, {})
    deployment = configuration.get("buildSettings", {}).get("IPHONEOS_DEPLOYMENT_TARGET")
    if deployment != "15.0":
        raise SystemExit(
            "a-Shell Xcode 27 preflight: a-Shell-mini must retain its target-specific "
            f"iOS 15.0 deployment setting (found {deployment!r})"
        )

worker_source = worker_config.read_text()
if not re.search(
    r"(?m)^IPHONEOS_DEPLOYMENT_TARGET\\s*=\\s*26\\.0\\s*$",
    worker_source,
):
    raise SystemExit(
        "a-Shell Xcode 27 preflight: ShellWorkers/Worker.xcconfig must retain iOS 26.0"
    )

build_script.write_text(source)
print(
    "Preserved target-specific deployment settings: a-Shell-mini iOS 15.0, "
    "ShellWorker extensions iOS 26.0; removed the global xcodebuild override."
)
