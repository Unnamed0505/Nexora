#!/usr/bin/env python3
"""Keep a-Shell mini and its iOS 26 shell workers on their own deployment targets."""
from pathlib import Path
import re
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
project_source = project_file.read_text()
target_marker = "/* a-Shell-mini */ = {"
target_position = project_source.find(target_marker)
if target_position < 0 or project_source.find(target_marker, target_position + 1) >= 0:
    raise SystemExit("a-Shell Xcode 27 preflight: expected one a-Shell-mini target")

target_start = project_source.rfind("\n", 0, target_position) + 1
target_end = project_source.find("\n\t\t};", target_position)
if target_end < 0:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini target block is incomplete")
mini_target = project_source[target_start:target_end]

configuration_list_id = re.search(
    r"buildConfigurationList = ([A-F0-9]{24})",
    mini_target,
)
if not configuration_list_id:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini configuration list is missing")

list_id = configuration_list_id.group(1)
list_marker = (
    f'{list_id} /* Build configuration list for PBXNativeTarget "a-Shell-mini" */ = {{'
)
list_position = project_source.find(list_marker)
if list_position < 0:
    raise SystemExit("a-Shell Xcode 27 preflight: could not read a-Shell-mini configurations")
list_end = project_source.find("\n\t\t};", list_position)
if list_end < 0:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini configuration list is incomplete")
configuration_list = project_source[list_position:list_end]

configuration_entries = re.findall(
    r"([A-F0-9]{24}) /\* (Debug|Release) \*/",
    configuration_list,
)
if sorted(name for _, name in configuration_entries) != ["Debug", "Release"]:
    raise SystemExit(
        "a-Shell Xcode 27 preflight: expected Debug and Release a-Shell-mini configurations"
    )

for configuration_id, configuration_name in configuration_entries:
    configuration_marker = f"{configuration_id} /* {configuration_name} */ = {{"
    configuration_position = project_source.find(configuration_marker)
    if configuration_position < 0:
        raise SystemExit("a-Shell Xcode 27 preflight: an a-Shell-mini build configuration is missing")
    configuration_end = project_source.find("\n\t\t};", configuration_position)
    if configuration_end < 0:
        raise SystemExit("a-Shell Xcode 27 preflight: an a-Shell-mini build configuration is incomplete")
    configuration = project_source[configuration_position:configuration_end]
    if not re.search(
        r"(?m)^\t+IPHONEOS_DEPLOYMENT_TARGET = 15\.0;",
        configuration,
    ):
        raise SystemExit(
            "a-Shell Xcode 27 preflight: every a-Shell-mini configuration must "
            "retain its target-specific iOS 15.0 deployment setting"
        )

worker_source = worker_config.read_text()
if not re.search(
    r"(?m)^IPHONEOS_DEPLOYMENT_TARGET\s*=\s*26\.0\s*$",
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
