#!/usr/bin/env python3
"""Keep host background transitions under iOS scene management for guest AVKit PiP."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-scene-background-fix.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"

header_text = header.read_text()
scene_text = scene.read_text()
decorated_text = decorated.read_text()

# patch-pip-scene-state.py deliberately leaves UIApplication backgrounding to
# UIKit/FrontBoard. That ordering is required: AVKit must see the real host
# background transition while the inline player and guest scene are still
# attached. Forcing FBS foreground=NO here freezes the hosted video layer
# before AVKit can perform automatic PiP and can silence its audio session.
required = (
    'host-background-waiting-for-confirmed-guest-PiP',
    'host-background-guest-scene-kept-active-after-pip-confirmation',
    'lcHostDidEnterBackground:',
    'lcHostWillEnterForeground:',
    'setSceneForegroundFromHostLifecycle:(BOOL)foreground',
    'self.sceneManuallyBackgrounded = !foreground;',
)
for marker in required:
    if marker not in scene_text:
        raise SystemExit(f"PiP scene lifecycle preflight failed: missing {marker}")

if 'lcGuestPictureInPictureIsConfirmedActive' not in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: no confirmed PiP activation gate before guest backgrounding.")
if 'host-background-deactivating-guest-after-pip-active' in scene_text or 'setSceneForegroundFromHostLifecycle:NO' in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: obsolete forced-deactivation path is present.")
if 'sceneHostBackgrounded' in header_text or 'sceneHostBackgrounded' in decorated_text:
    raise SystemExit("PiP scene lifecycle preflight failed: obsolete host-background scene override is present.")
if 'settings.deactivationReasons = (NSUInteger)-1;' in decorated_text:
    raise SystemExit("PiP scene lifecycle preflight failed: decorated delegate still forces scene deactivation.")

# The custom multitasking deck is presentation-only: it may hide a guest
# window, but it may never deactivate the hosted scene or its media process.
if 'guest-scene-deactivation-blocked-by-live-multitasking' not in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: guest-scene deactivation guard is missing.")
if 'host-lifecycle-guest-deactivation-blocked' not in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: host lifecycle deactivation guard is missing.")
if 'settings.foreground = foreground;' in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: a false foreground value can still reach FBS.")
if 'settings.deactivationReasons = foreground ? 0 : (NSUInteger)-1;' in scene_text:
    raise SystemExit("PiP scene lifecycle preflight failed: full guest scene deactivation mask is still generated.")

# Explicit in-container minimize remains independent and continues to call
# setSceneForeground:NO. Only the host's Home/background transition is left
# to the system so AVKit can automatically enter PiP and keep audio alive.
if '[self.appSceneVC setSceneForeground:NO];' not in decorated_text:
    raise SystemExit("PiP scene lifecycle preflight failed: manual minimize path was unexpectedly removed.")
if "settings.foreground = YES;" not in decorated_text:
    raise SystemExit("PiP scene lifecycle preflight failed: upstream foreground shielding is missing.")

print("PASS: host Home transition is owned by iOS; only explicit LiveContainer minimize deactivates the guest scene.")
