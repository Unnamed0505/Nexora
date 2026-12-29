#!/usr/bin/env python3
"""Preserve guest-requested scene backgrounding through LiveContainer's host delegate."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-scene-state.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")

header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
replace_once(
    header,
    "- (void)setSceneForeground:(BOOL)foreground;\n",
    "- (void)setSceneForeground:(BOOL)foreground;\n@property(nonatomic) BOOL sceneManuallyBackgrounded;\n",
    "declare explicit guest scene background state"
)

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
replace_once(
    scene,
    "    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;\n\n"
    "    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {\n"
    "        settings.foreground = foreground;\n"
    "        settings.deactivationReasons = foreground ? 0 : (NSUInteger)-1;",
    "    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;\n\n"
    "    self.sceneManuallyBackgrounded = !foreground;\n"
    "    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {\n"
    "        settings.foreground = foreground;\n"
    "        if (foreground) settings.deactivationReasons = 0;",
    "track explicit scene state and remove the invalid all-bits deactivation mask"
)
replace_once(
    scene,
    "            settings.foreground = YES;\n            settings.deactivationReasons = 0;\n",
    "            settings.foreground = self.sceneManuallyBackgrounded ? NO : settings.foreground;\n",
    "preserve current guest foreground state during background-notification toggles"
)

replace_once(
    scene,
    "        if (isVisible && !self.shouldIgnoreSceneUpdates) {\n"
    "            [self setSceneForeground:YES];\n"
    "        }",
    "        if (isVisible && !self.shouldIgnoreSceneUpdates && !self.sceneManuallyBackgrounded) {\n"
    "            [self setSceneForeground:YES];\n"
    "        }",
    "do not reactivate a manually backgrounded guest when the host returns"
)

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decorated,
    "        settings.foreground = YES;\n        \n        if(self.isMaximized) {",
    "        // Preserve the guest's scene lifecycle request. Forcing YES here\n"
    "        // cancels the background transition required by guest AVPlayer PiP.\n"
    "        settings.foreground = self.appSceneVC.sceneManuallyBackgrounded ? NO : baseSettings.foreground;\n"
    "        \n        if(self.isMaximized) {",
    "forward guest foreground state instead of forcing every guest foreground"
)

scene_text = scene.read_text()
decorated_text = decorated.read_text()
if "settings.deactivationReasons = foreground ? 0 : (NSUInteger)-1;" in scene_text:
    raise SystemExit("Preflight failed: invalid all-bits deactivation mask remains.")
if "self.sceneManuallyBackgrounded = !foreground;" not in scene_text:
    raise SystemExit("Preflight failed: explicit minimized state is not tracked.")
if "self.appSceneVC.sceneManuallyBackgrounded ? NO : baseSettings.foreground" not in decorated_text:
    raise SystemExit("Preflight failed: decorated delegate still overrides guest background requests.")
if "settings.foreground = self.sceneManuallyBackgrounded ? NO : settings.foreground;" not in scene_text:
    raise SystemExit("Preflight failed: background-notification toggle does not preserve the current guest scene state.")
if "isVisible && !self.shouldIgnoreSceneUpdates && !self.sceneManuallyBackgrounded" not in scene_text:
    raise SystemExit("Preflight failed: host foreground callback can still reactivate a manually backgrounded guest.")

print("PASS: manually backgrounded guest scenes stay backgrounded across host foreground callbacks and settings changes.")
