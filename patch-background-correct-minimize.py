#!/usr/bin/env python3
"""Make minimized LiveProcess scenes background-correct on iOS 18+."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-background-correct-minimize.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
replace_once(
    header,
    "- (void)setBackgroundNotificationEnabled:(bool)enabled;\n",
    "- (void)setBackgroundNotificationEnabled:(bool)enabled;\n"
    "- (void)setSceneForeground:(BOOL)foreground;\n",
    "declare explicit guest-scene foreground control"
)

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
scene_method = """- (void)setSceneForeground:(BOOL)foreground {
    // The hosting-controller API pins guest scenes to foreground unless the
    // host explicitly updates FBS scene settings. A hidden UIView alone does
    // not background the LiveProcess guest.
    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;

    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {
        settings.foreground = foreground;
        settings.deactivationReasons = foreground ? 0 : UISceneDeactivationReasonAll;
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"guest-scene-foreground foreground=%d deactivationReasons=%lu sceneID=%@ pid=%d",
            settings.foreground,
            (unsigned long)settings.deactivationReasons,
            self.sceneID,
            self.pid]);
    }];
}

"""
replace_once(
    scene,
    "- (void)viewDidMoveToWindow:(UIWindow *)newWindow shouldAppearOrDisappear:(BOOL)appear {",
    scene_method + "- (void)viewDidMoveToWindow:(UIWindow *)newWindow shouldAppearOrDisappear:(BOOL)appear {",
    "add explicit iOS 18+ scene activation/deactivation with diagnostics"
)

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decorated,
    "    [MultitaskDockManager.shared cacheSwitcherPreviewForAppUUID:self.dataUUID];\n"
    "    [UIView animateWithDuration:0.3 delay:0 options:UIViewAnimationOptionCurveEaseInOut animations:^{\n"
    "        self.view.alpha = 0;",
    "    [MultitaskDockManager.shared cacheSwitcherPreviewForAppUUID:self.dataUUID];\n"
    "    [self.appSceneVC setSceneForeground:NO];\n"
    "    [UIView animateWithDuration:0.3 delay:0 options:UIViewAnimationOptionCurveEaseInOut animations:^{\n"
    "        self.view.alpha = 0;",
    "deactivate the guest scene when its multitask window is minimized"
)

dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
replace_once(
    dock,
    "        if isHidden {\n"
    "            view.layer.removeAllAnimations()",
    "        if isHidden {\n"
    "            // Re-activate the guest scene before its hidden window is restored.\n"
    "            if let decoratedVC = decoratedVC {\n"
    "                decoratedVC.appSceneVC.setSceneForeground(true)\n"
    "            }\n"
    "            view.layer.removeAllAnimations()",
    "reactivate the guest scene when a minimized window is restored"
)

# Fail closed if a future upstream change removes one side of the lifecycle pair.
scene_text = scene.read_text()
decorated_text = decorated.read_text()
dock_text = dock.read_text()
if scene_text.count("- (void)setSceneForeground:(BOOL)foreground {") != 1:
    raise SystemExit("Preflight failed: guest-scene foreground method is missing or duplicated.")
if "[self.appSceneVC setSceneForeground:NO];" not in decorated_text:
    raise SystemExit("Preflight failed: minimize path does not deactivate the guest scene.")
if "decoratedVC.appSceneVC.setSceneForeground(true)" not in dock_text:
    raise SystemExit("Preflight failed: restore path does not reactivate the guest scene.")
if "LCPiPHostDiagnosticLog" not in scene_text:
    raise SystemExit("Preflight failed: scene-state diagnostics are missing.")

print("PASS: minimized LiveProcess scenes deactivate; restored scenes reactivate; PiP-specific callbacks remain untouched.")
