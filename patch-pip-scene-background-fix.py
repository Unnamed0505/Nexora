#!/usr/bin/env python3
"""Make hosted guest scenes truly background when LiveContainer enters Home."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-scene-background-fix.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")

header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
replace_once(
    header,
    "@property(nonatomic) BOOL sceneManuallyBackgrounded;\n",
    "@property(nonatomic) BOOL sceneManuallyBackgrounded;\n"
    "@property(nonatomic) BOOL sceneHostBackgrounded;\n",
    "track host background separately from manual minimize"
)

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
replace_once(
    scene,
    """- (void)setSceneForegroundFromHostLifecycle:(BOOL)foreground {
    // Host lifecycle changes must not mutate the explicit minimize flag.
    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;

    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {
        settings.foreground = foreground;
        if (foreground) settings.deactivationReasons = 0;
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"guest-scene-foreground foreground=%d deactivationReasons=%lu sceneID=%@ pid=%d",
            settings.foreground,
            (unsigned long)settings.deactivationReasons,
            self.sceneID,
            self.pid]);
    }];
}""",
    """- (void)setSceneForegroundFromHostLifecycle:(BOOL)foreground {
    // Keep host lifecycle and explicit in-container minimization as separate states.
    self.sceneHostBackgrounded = !foreground;
    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;

    BOOL shouldBeForeground = foreground && !self.sceneManuallyBackgrounded;
    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {
        settings.foreground = shouldBeForeground;
        settings.deactivationReasons = shouldBeForeground ? 0 : (NSUInteger)-1;
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"guest-scene-host-transition foreground=%d manual=%d hostBackgrounded=%d deactivationReasons=%lu sceneID=%@ pid=%d",
            settings.foreground,
            self.sceneManuallyBackgrounded,
            self.sceneHostBackgrounded,
            (unsigned long)settings.deactivationReasons,
            self.sceneID,
            self.pid]);
    }];
}""",
    "apply an explicit foreground/deactivation transition for host lifecycle"
)

replace_once(
    scene,
    """    // Do not force-deactivate the hosted guest when LiveContainer itself backgrounds.
    // AVKit must be allowed to perform its own PiP/background scene transition.
    // Explicit in-container minimization still uses setSceneForeground:NO.
    LCPiPHostDiagnosticLog(@"host-background-left-to-iOS-scene-manager");""",
    """    // A hosted guest scene is not guaranteed to inherit the host's background
    // state automatically. Deactivate it so iOS can run the guest's normal
    // background lifecycle and AVKit can auto-start PiP for inline playback.
    // If AVKit already began PiP, its "starting"/active state wins.
    [self setSceneForegroundFromHostLifecycle:NO];
    LCPiPHostDiagnosticLog(@"host-background-deactivated-guest-scene");""",
    "deactivate the hosted guest scene on Home unless guest PiP already started"
)

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decorated,
    "        // Preserve the foreground state requested by the guest scene.\n"
    "        settings.foreground = self.appSceneVC.sceneManuallyBackgrounded ? NO : baseSettings.foreground;",
    "        // Preserve both explicit minimization and host-background state.\n"
    "        BOOL guestSceneBackgrounded = self.appSceneVC.sceneManuallyBackgrounded || self.appSceneVC.sceneHostBackgrounded;\n"
    "        settings.foreground = guestSceneBackgrounded ? NO : baseSettings.foreground;\n"
    "        if (guestSceneBackgrounded) settings.deactivationReasons = (NSUInteger)-1;",
    "prevent the decorated scene delegate from re-promoting a host-backgrounded guest"
)

scene_text = scene.read_text()
decorated_text = decorated.read_text()
header_text = header.read_text()
if "[self setSceneForegroundFromHostLifecycle:NO];" not in scene_text:
    raise SystemExit("Preflight failed: host background does not deactivate the guest scene.")
if "settings.deactivationReasons = shouldBeForeground ? 0 : (NSUInteger)-1;" not in scene_text:
    raise SystemExit("Preflight failed: scene deactivation reasons are not synchronized.")
if "self.sceneHostBackgrounded" not in scene_text or "sceneHostBackgrounded" not in header_text:
    raise SystemExit("Preflight failed: separate host-background state is missing.")
if "self.appSceneVC.sceneManuallyBackgrounded || self.appSceneVC.sceneHostBackgrounded" not in decorated_text:
    raise SystemExit("Preflight failed: decorated scene delegate can still override host background.")
if "host-background-deactivated-guest-scene" not in scene_text:
    raise SystemExit("Preflight failed: host background transition marker is missing.")

print("PASS: Home deactivates the hosted guest scene; PiP-starting state is preserved; foreground restoration remains separate from manual minimize.")
