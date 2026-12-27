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
mini_target = re.search(
    r'(?ms)^\\t\\t[A-F0-9]{24} /\\* a-Shell-mini \\*/ = \\{\\n(.*?)^\\t\\t\\};',
    project_source,
)
if not mini_target:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini target was not found")

configuration_list_id = re.search(
    r"buildConfigurationList = ([A-F0-9]{24})",
    mini_target.group(1),
)
if not configuration_list_id:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini configuration list is missing")

list_id = configuration_list_id.group(1)
configuration_list = re.search(
    rf'(?ms)^\\t\\t{re.escape(list_id)} /\\* Build configuration list for PBXNativeTarget "a-Shell-mini" \\*/ = \\{{\\n(.*?)^\\t\\t\\}};',
    project_source,
)
if not configuration_list:
    raise SystemExit("a-Shell Xcode 27 preflight: could not read a-Shell-mini configurations")

configuration_ids = re.findall(
    r"([A-F0-9]{24}) /\\* (?:Debug|Release) \\*/",
    configuration_list.group(1),
)
if not configuration_ids:
    raise SystemExit("a-Shell Xcode 27 preflight: a-Shell-mini build configurations are missing")

for configuration_id in configuration_ids:
    configuration = re.search(
        rf'(?ms)^\\t\\t{re.escape(configuration_id)} /\\* (?:Debug|Release) \\*/ = \\{{\\n(.*?)^\\t\\t\\}};',
        project_source,
    )
    if not configuration or not re.search(
        r"(?m)^\\t+IPHONEOS_DEPLOYMENT_TARGET = 15\\.0;",
        configuration.group(1),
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
