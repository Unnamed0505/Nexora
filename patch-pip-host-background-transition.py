#!/usr/bin/env python3
"""Propagate the real Home/background transition to the hosted LiveProcess scene."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-host-background-transition.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
source = scene.read_text()

old = '''    LCPiPHostDiagnosticLog(@"host-background-left-to-iOS-scene-manager");'''
new = '''    // The host's UIApplication background notification does not automatically
    // background the remote scene created by _UISceneHostingController.
    // Forward the transition to that scene so its own process receives the
    // background lifecycle event and AVKit can perform automatic inline-to-PiP.
    // Do not set deactivationReasons: -1 here; that hard-deactivates the scene
    // and can interrupt its media/audio session before AVKit completes PiP.
    [self setSceneForegroundFromHostLifecycle:NO];
    LCPiPHostDiagnosticLog(@"host-background-requested-guest-scene-background");
    LCPiPHostDiagnosticLog(@"host-background-forwarded-to-guest-scene");'''

if source.count(old) != 1:
    raise SystemExit(
        "PiP host-background transition: expected exactly one host-background marker, "
        f"found {source.count(old)}"
    )

source = source.replace(old, new, 1)
scene.write_text(source)

updated = scene.read_text()
method_start = updated.find("- (void)lcHostDidEnterBackground:(NSNotification *)notification {")
method_end = updated.find("\n- (void)lcHostWillEnterForeground:", method_start)
if method_start < 0 or method_end < 0:
    raise SystemExit("PiP host-background transition: lifecycle method boundaries not found")

method = updated[method_start:method_end]
if "[self setSceneForegroundFromHostLifecycle:NO];" not in method:
    raise SystemExit("Preflight failed: Home transition is not forwarded to the hosted guest scene.")
if "host-background-requested-guest-scene-background" not in method:
    raise SystemExit("Preflight failed: guest background request diagnostic is missing.")
if "settings.deactivationReasons" in method:
    raise SystemExit("Preflight failed: host background path must not force scene deactivation.")
if "lcGuestPictureInPictureIsActive" not in method:
    raise SystemExit("Preflight failed: active guest PiP is not protected.")
if "self.shouldIgnoreSceneUpdates" not in method:
    raise SystemExit("Preflight failed: LiveContainer's own PiP protection is missing.")

print("PASS: Home background now forwards foreground=NO to the hosted guest scene without forcing deactivation.")
