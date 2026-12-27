#!/usr/bin/env python3
"""Make the pinned a-Shell mini build compatible with the Xcode 27 iOS SDK."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ashell-ios27.py <a-Shell source directory>")

root = Path(sys.argv[1]).resolve()
build_script = root / "ci/build-app.py"
source = build_script.read_text()

old = '''                "CODE_SIGNING_ALLOWED=NO",
                "build",'''
new = '''                "IPHONEOS_DEPLOYMENT_TARGET=15.0",
                "CODE_SIGNING_ALLOWED=NO",
                "build",'''

count = source.count(old)
if count != 1:
    raise SystemExit(
        "a-Shell Xcode 27 preflight: expected one xcodebuild signing/build block, "
        f"found {count}"
    )

source = source.replace(old, new, 1)
if "IPHONEOS_DEPLOYMENT_TARGET=15.0" not in source:
    raise SystemExit("a-Shell Xcode 27 preflight: deployment target override missing")

build_script.write_text(source)
print("Pinned a-Shell mini build to iOS 15.0 for Xcode 27 SDK compatibility.")
