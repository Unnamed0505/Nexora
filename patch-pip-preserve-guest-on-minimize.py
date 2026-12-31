#!/usr/bin/env python3
"""Keep hosted guest scenes alive when only the in-container multitask window is hidden."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-preserve-guest-on-minimize.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
path = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
source = path.read_text()

old = """    [MultitaskDockManager.shared cacheSwitcherPreviewForAppUUID:self.dataUUID];
    if (![self.appSceneVC lcGuestPictureInPictureIsActive]) {
        [self.appSceneVC setSceneForeground:NO];
    }
    [UIView animateWithDuration:0.3 delay:0 options:UIViewAnimationOptionCurveEaseInOut animations:^{
"""
new = """    [MultitaskDockManager.shared cacheSwitcherPreviewForAppUUID:self.dataUUID];
    // LCMultitaskMinimizeKeepsGuestSceneAlive:
    // Hiding this in-container window is not the same as the host app entering
    // the iOS background. Forcing foreground=NO here deactivates the hosted
    // scene before AVKit can perform its automatic inline-to-PiP handoff and
    // causes UIKit to interrupt the guest audio session. Keep the guest scene
    // attached and active while the custom switcher merely hides its window.
    // When LiveContainer itself is sent to Home, UIKit owns the real lifecycle
    // transition and AVKit can start automatic PiP from the still-attached view.
    [UIView animateWithDuration:0.3 delay:0 options:UIViewAnimationOptionCurveEaseInOut animations:^{
"""
if source.count(old) != 1:
    raise SystemExit(f"PiP minimize fix: expected one minimize block, found {source.count(old)}")
source = source.replace(old, new, 1)
if "[self.appSceneVC setSceneForeground:NO];" in source:
    raise SystemExit("PiP minimize fix: explicit guest scene deactivation remains in minimizeWindow.")
if "LCMultitaskMinimizeKeepsGuestSceneAlive" not in source:
    raise SystemExit("PiP minimize fix: marker missing.")
path.write_text(source)
print("PASS: custom-window minimize no longer backgrounds the hosted guest scene; Home lifecycle remains owned by iOS.")
