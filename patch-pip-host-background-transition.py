#!/usr/bin/env python3
"""Preserve upstream scene shielding; PiP must start before host backgrounding."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-host-background-transition.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
source = scene.read_text()

method_start = source.find("- (void)lcHostDidEnterBackground:(NSNotification *)notification {")
method_end = source.find("\n- (void)lcHostWillEnterForeground:", method_start)
if method_start < 0 or method_end < 0:
    raise SystemExit("PiP host lifecycle preflight: lifecycle method boundaries not found")

method = source[method_start:method_end]
required = (
    'host-background-waiting-for-confirmed-guest-PiP',
    'lcGuestPictureInPictureIsActive',
)
for marker in required:
    if marker not in method:
        raise SystemExit(f"PiP host lifecycle preflight failed: missing {marker}")

if ("lcGuestPictureInPictureIsConfirmedActive" not in source or
    "host-background-guest-scene-kept-active-after-pip-confirmation" not in source or
    "host-background-guest-scene-kept-active-pip-not-confirmed" not in source or
    "self.shouldIgnoreSceneUpdates" not in source):
    raise SystemExit("PiP host lifecycle preflight failed: host background must preserve the guest scene, with confirmed and unconfirmed PiP states distinguished.")

if "host-background-deactivating-guest-after-pip-active" in source:
    raise SystemExit("PiP host lifecycle preflight failed: obsolete guest-scene deactivation after PiP activation is still present.")

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
decorated_text = decorated.read_text()
if "settings.foreground = YES;" not in decorated_text:
    raise SystemExit("PiP host lifecycle preflight failed: upstream #942 foreground shield is missing.")

print("PASS: host background does not force the guest scene inactive; upstream #942 shielding is preserved.")
