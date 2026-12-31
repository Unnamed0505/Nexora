#!/usr/bin/env python3
"""Forward the host's pre-background transition to the hosted guest process for AVKit PiP."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-host-to-guest-signal.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# The iOS 17+ hosted-scene API deliberately removes NSExtension lifecycle
# forwarding and pins the guest scene foreground (upstream issue #942).
# Therefore the guest cannot rely on receiving UIApplicationWillResignActive.
# Send a per-process Darwin notification from the host while it is still active.
scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"

replace_once(
    scene,
    """- (void)lcHostDidEnterBackground:(NSNotification *)notification {
""",
    """- (void)lcHostWillResignActiveForGuestPiP:(NSNotification *)notification {
    // Only the currently visible, non-minimized guest may react to Home.
    // The guest scene remains foreground-shielded; AVKit owns the PiP handoff.
    DecoratedAppSceneViewController *decorated = (DecoratedAppSceneViewController *)self.delegate;
    UIView *windowView = decorated.view;
    BOOL isVisible = windowView && !windowView.hidden && windowView.alpha > 0.1;
    if (!self.usesHostingControllerAPI || self.pid <= 0 ||
        self.sceneManuallyBackgrounded || self.shouldIgnoreSceneUpdates || !isVisible) {
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"host-will-resign-guest-pip-signal-skipped visible=%d minimized=%d ignore=%d hosting=%d pid=%d",
            isVisible, self.sceneManuallyBackgrounded, self.shouldIgnoreSceneUpdates,
            self.usesHostingControllerAPI, self.pid]);
        return;
    }

    NSString *signalName = [NSString stringWithFormat:
        @"com.livecontainer.guest-pip-will-resign.%d", self.pid];
    LCPiPHostDiagnosticLog([NSString stringWithFormat:
        @"host-will-resign-guest-pip-signal-posted pid=%d sceneID=%@ name=%@",
        self.pid, self.sceneID, signalName]);
    CFNotificationCenterPostNotification(
        CFNotificationCenterGetDarwinNotifyCenter(),
        (__bridge CFStringRef)signalName,
        NULL,
        NULL,
        true
    );
}

- (void)lcHostDidEnterBackground:(NSNotification *)notification {
""",
    "forward host will-resign-active to the visible guest before Home backgrounding"
)

replace_once(
    scene,
    """        [center addObserver:self selector:@selector(lcHostDidEnterBackground:)
                       name:UIApplicationDidEnterBackgroundNotification object:UIApp];
        [center addObserver:self selector:@selector(lcHostWillEnterForeground:)
                       name:UIApplicationWillEnterForegroundNotification object:UIApp];
""",
    """        // Only the foreground PiP handoff is observed here. Background and
        // foreground scene settings are owned by UIKit; per-guest observers
        // caused a burst of redundant scene updates during host transitions.
        [center addObserver:self selector:@selector(lcHostWillResignActiveForGuestPiP:)
                       name:UIApplicationWillResignActiveNotification object:UIApp];
        [center addObserver:self selector:@selector(lcHostWillEnterForeground:)
                       name:UIApplicationDidBecomeActiveNotification object:UIApp];
""",
    "observe only host resign-active and did-become-active handoffs"
)

replace_once(
    scene,
    """        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationDidEnterBackgroundNotification
                                                      object:UIApp];
        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationWillEnterForegroundNotification
                                                      object:UIApp];
""",
    """        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationWillResignActiveNotification
                                                      object:UIApp];
        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationDidBecomeActiveNotification
                                                      object:UIApp];
        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationDidEnterBackgroundNotification
                                                      object:UIApp];
        [[NSNotificationCenter defaultCenter] removeObserver:self
                                                        name:UIApplicationWillEnterForegroundNotification
                                                      object:UIApp];
""",
    "remove host lifecycle observers when the guest exits"
)

# Guest listener. Keep a strong reference to the dynamic Darwin notification
# name for the lifetime of the LiveProcess.
bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    """static void LCPiPGuestDiagnosticsInstall(void) {
""",
    """static NSString *LCPiPHostWillResignSignalName;

static void LCPiPHostWillResignDarwinCallback(CFNotificationCenterRef center,
                                               void *observer,
                                               CFStringRef name,
                                               const void *object,
                                               CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestDiagnosticLog(@"host-will-resign-darwin-signal-received");
        LCPiPAutoStartGuestPiPOnWillResignActive();
    });
}

static void LCPiPGuestDiagnosticsInstall(void) {
""",
    "add guest-side Darwin notification callback"
)

replace_once(
    bootstrap,
    """        LCPiPInstallAVKitStateHooks();
        LCPiPScheduleAVKitHookRetry(40);
""",
    """        LCPiPInstallAVKitStateHooks();
        LCPiPScheduleAVKitHookRetry(40);

        // The iOS 17+ hosted-scene API does not deliver host lifecycle
        // notifications to the extension. Listen for the host's explicit
        // pre-background signal, addressed only to this LiveProcess PID.
        LCPiPHostWillResignSignalName = [NSString stringWithFormat:
            @"com.livecontainer.guest-pip-will-resign.%d",
            (int)NSProcessInfo.processInfo.processIdentifier];
        CFNotificationCenterAddObserver(
            CFNotificationCenterGetDarwinNotifyCenter(),
            NULL,
            LCPiPHostWillResignDarwinCallback,
            (__bridge CFStringRef)LCPiPHostWillResignSignalName,
            NULL,
            CFNotificationSuspensionBehaviorDeliverImmediately
        );
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"host-will-resign-darwin-listener-installed name=%@",
            LCPiPHostWillResignSignalName]);
""",
    "register the per-process host-to-guest PiP signal"
)

# Fail closed: the signal must be wired on both sides and the old foreground
# shield must remain untouched.
scene_text = scene.read_text()
bootstrap_text = bootstrap.read_text()
if "[center addObserver:self selector:@selector(lcHostDidEnterBackground:)\n                       name:UIApplicationDidEnterBackgroundNotification" in scene_text:
    raise SystemExit("Host-to-guest PiP preflight failed: per-guest DidEnterBackground observer still performs lifecycle work.")
if "[center addObserver:self selector:@selector(lcHostWillEnterForeground:)\n                       name:UIApplicationWillEnterForegroundNotification" in scene_text:
    raise SystemExit("Host-to-guest PiP preflight failed: WillEnterForeground observer is still registered per guest.")
if "[center addObserver:self selector:@selector(lcHostWillEnterForeground:)\n                       name:UIApplicationDidBecomeActiveNotification" not in scene_text:
    raise SystemExit("Host-to-guest PiP preflight failed: return handoff is not deferred to host DidBecomeActive.")

for marker in (
    "lcHostWillResignActiveForGuestPiP:",
    "UIApplicationWillResignActiveNotification",
    "UIApplicationDidBecomeActiveNotification",
    "CFNotificationCenterPostNotification",
    "com.livecontainer.guest-pip-will-resign.",
    "sceneManuallyBackgrounded",
    "self.shouldIgnoreSceneUpdates",
):
    if marker not in scene_text:
        raise SystemExit(f"Host-to-guest PiP preflight failed: host missing {marker}")
for marker in (
    "LCPiPHostWillResignDarwinCallback",
    "CFNotificationCenterAddObserver",
    "CFNotificationSuspensionBehaviorDeliverImmediately",
    "host-will-resign-darwin-listener-installed",
    "LCPiPAutoStartGuestPiPOnWillResignActive();",
):
    if marker not in bootstrap_text:
        raise SystemExit(f"Host-to-guest PiP preflight failed: guest missing {marker}")
if "settings.foreground = YES;" not in (root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m").read_text():
    raise SystemExit("Host-to-guest PiP preflight failed: upstream guest foreground shield was removed.")

print("PASS: host WillResignActive is forwarded to the visible guest; guest AVKit starts PiP without deactivating its scene.")
