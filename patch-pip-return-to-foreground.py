#!/usr/bin/env python3
"""Restore the guest scene and stop auto-PiP when LiveContainer returns to foreground."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-return-to-foreground.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
replace_once(
    scene,
    """        if (isVisible && !self.shouldIgnoreSceneUpdates &&
            !self.sceneManuallyBackgrounded && !guestPiPActive) {
            [self setSceneForegroundFromHostLifecycle:YES];
        }""",
    """        if (isVisible && !self.shouldIgnoreSceneUpdates &&
            !self.sceneManuallyBackgrounded) {
            // Do not write FBS scene settings from every guest controller
            // during host activation. UIKit owns scene restoration; this
            // callback only forwards the media handoff to the visible guest.
            if (self.usesHostingControllerAPI && self.pid > 0) {
                NSString *signalName = [NSString stringWithFormat:
                    @"com.livecontainer.guest-pip-host-return.%d", self.pid];
                LCPiPHostDiagnosticLog([NSString stringWithFormat:
                    @"host-return-guest-pip-stop-signal-posted pid=%d name=%@",
                    self.pid, signalName]);
                CFNotificationCenterPostNotification(
                    CFNotificationCenterGetDarwinNotifyCenter(),
                    (__bridge CFStringRef)signalName, NULL, NULL, true
                );
            }
        }""",
    "always reactivate visible guest and signal it to leave automatic PiP on host return"
)

# Host activation is already being coordinated by UIKit. Never push another
# FBS foreground update from every guest controller; only forward the PiP handoff.
scene_text = scene.read_text()
return_start = scene_text.find("- (void)lcHostWillEnterForeground:(NSNotification *)notification {")
return_end = scene_text.find("\n- (void)", return_start + 1)
if return_start < 0 or return_end < 0:
    raise SystemExit("PiP host-return preflight failed: host activation callback boundaries not found")
return_method = scene_text[return_start:return_end]
if "host-return-guest-pip-stop-signal-posted" not in return_method:
    raise SystemExit("PiP host-return preflight failed: visible guest return signal is missing.")
if "setSceneForegroundFromHostLifecycle" in return_method or "updateSettingsWithBlock" in return_method:
    raise SystemExit("PiP host-return preflight failed: per-guest FBS scene writes remain in host activation callback.")

bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    """static void LCPiPHostWillResignDarwinCallback(CFNotificationCenterRef center,
                                               void *observer,
                                               CFStringRef name,
                                               const void *object,
                                               CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestDiagnosticLog(@"host-will-resign-darwin-signal-received");
        LCPiPAutoStartGuestPiPOnWillResignActive();
    });
}

""",
    """static void LCPiPHostWillResignDarwinCallback(CFNotificationCenterRef center,
                                               void *observer,
                                               CFStringRef name,
                                               const void *object,
                                               CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestDiagnosticLog(@"host-will-resign-darwin-signal-received");
        LCPiPAutoStartGuestPiPOnWillResignActive();
    });
}

static void LCPiPPollGuestPiPStopped(NSUInteger attemptsRemaining) {
    BOOL anyActive = NO;
    NSArray<AVPictureInPictureController *> *controllers;
    @synchronized (LCPiPTrackedControllers) {
        controllers = LCPiPTrackedControllers.allObjects;
    }
    for (AVPictureInPictureController *controller in controllers) {
        if (controller.isPictureInPictureActive) {
            anyActive = YES;
            break;
        }
    }

    if (anyActive && attemptsRemaining > 0) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.2 * NSEC_PER_SEC)),
                       dispatch_get_main_queue(), ^{
            LCPiPPollGuestPiPStopped(attemptsRemaining - 1);
        });
        return;
    }

    if (anyActive) {
        // Do not lie to the host or enable a second PiP start while AVKit
        // still reports an active session. Keep the state latched for diagnosis.
        LCPiPGuestDiagnosticLog(@"host-return-pip-stop-timeout-still-active");
        return;
    }

    LCPiPGuestDiagnosticLog(@"host-return-pip-confirmed-inactive");
    LCPiPWriteGuestStateValue(@"0");
    LCPiPAutoStartAttemptedForResign = NO;
}

static void LCPiPStopGuestPiPForHostReturn(void) {
    if (!NSThread.isMainThread) {
        dispatch_async(dispatch_get_main_queue(), ^{
            LCPiPStopGuestPiPForHostReturn();
        });
        return;
    }

    NSArray<AVPictureInPictureController *> *controllers;
    @synchronized (LCPiPTrackedControllers) {
        controllers = LCPiPTrackedControllers.allObjects;
    }

    BOOL requestedStop = NO;
    for (AVPictureInPictureController *controller in controllers) {
        if (controller.isPictureInPictureActive) {
            requestedStop = YES;
            LCPiPGuestDiagnosticLog([NSString stringWithFormat:
                @"host-return-stopping-pip controller=%p class=%@",
                (void *)controller, NSStringFromClass(object_getClass(controller))]);
            [controller stopPictureInPicture];
        }
    }

    if (!requestedStop) {
        LCPiPGuestDiagnosticLog(@"host-return-no-active-pip-to-stop");
        LCPiPWriteGuestStateValue(@"0");
        LCPiPAutoStartAttemptedForResign = NO;
        return;
    }

    // Stop exactly once. Poll the state; repeatedly calling stop while AVKit
    // transitions can race the inline-player restoration and freeze playback.
    LCPiPPollGuestPiPStopped(20);
}

static BOOL LCPiPGuestHasForegroundScene(void) {
    UIApplication *application = UIApplication.sharedApplication;
    if (application.applicationState != UIApplicationStateActive) return NO;

    NSSet<UIScene *> *scenes = application.connectedScenes;
    if (scenes.count == 0) return YES;
    for (UIScene *scene in scenes) {
        if (scene.activationState == UISceneActivationStateForegroundActive) return YES;
    }
    return NO;
}

// The hosted guest scene is intentionally foreground-shielded even while the
// host is on the Home Screen. A single "active" sample is therefore not enough
// to prove that the inline player hierarchy has been restored. Require a
// sustained host-active window before stopping AVKit PiP.
static NSUInteger LCPiPHostReturnActiveStreak = 0;

static void LCPiPHostReturnWaitForForegroundAndStop(NSUInteger attemptsRemaining) {
    if (LCPiPGuestHasForegroundScene()) {
        LCPiPHostReturnActiveStreak++;
        if (LCPiPHostReturnActiveStreak < 6 && attemptsRemaining > 0) {
            LCPiPGuestDiagnosticLog([NSString stringWithFormat:
                @"host-return-active-stability-check streak=%lu",
                (unsigned long)LCPiPHostReturnActiveStreak]);
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.1 * NSEC_PER_SEC)),
                           dispatch_get_main_queue(), ^{
                LCPiPHostReturnWaitForForegroundAndStop(attemptsRemaining - 1);
            });
            return;
        }

        LCPiPHostReturnActiveStreak = 0;
        LCPiPGuestDiagnosticLog(@"host-return-foreground-stable-confirmed");
        LCPiPStopGuestPiPForHostReturn();
        return;
    }

    LCPiPHostReturnActiveStreak = 0;
    if (attemptsRemaining == 0) {
        // Never stop PiP while the host/guest lifecycle is not stably active.
        LCPiPGuestDiagnosticLog(@"host-return-foreground-timeout-pip-left-active");
        return;
    }

    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.1 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        LCPiPHostReturnWaitForForegroundAndStop(attemptsRemaining - 1);
    });
}

static void LCPiPHostReturnDarwinCallback(CFNotificationCenterRef center,
                                           void *observer,
                                           CFStringRef name,
                                           const void *object,
                                           CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestDiagnosticLog(@"host-return-darwin-signal-received");
        // Reset the stability gate for each return. The hosted guest scene may
        // report foreground-active before LiveContainer's inline player view
        // has completed its own foreground/layout transition.
        LCPiPHostReturnActiveStreak = 0;
        LCPiPHostReturnWaitForForegroundAndStop(50);
    });
}

""",
    "add guest PiP teardown and state reset for host return"
)

replace_once(
    bootstrap,
    """        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"host-will-resign-darwin-listener-installed name=%@",
            LCPiPHostWillResignSignalName]);
""",
    """        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"host-will-resign-darwin-listener-installed name=%@",
            LCPiPHostWillResignSignalName]);

        NSString *returnSignalName = [NSString stringWithFormat:
            @"com.livecontainer.guest-pip-host-return.%d",
            (int)NSProcessInfo.processInfo.processIdentifier];
        CFNotificationCenterAddObserver(
            CFNotificationCenterGetDarwinNotifyCenter(),
            NULL,
            LCPiPHostReturnDarwinCallback,
            (__bridge CFStringRef)returnSignalName,
            NULL,
            CFNotificationSuspensionBehaviorDeliverImmediately
        );
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"host-return-darwin-listener-installed name=%@", returnSignalName]);
""",
    "register per-process host-return notification"
)

for marker in (
    "host-return-guest-pip-stop-signal-posted",
    "LCPiPHostReturnDarwinCallback",
    "host-return-darwin-listener-installed",
    "LCPiPStopGuestPiPForHostReturn()",
    "[controller stopPictureInPicture]",
    "LCPiPPollGuestPiPStopped(20)",
    "LCPiPHostReturnWaitForForegroundAndStop(50)",
    "host-return-active-stability-check",
    "host-return-foreground-stable-confirmed",
    "host-return-foreground-timeout-pip-left-active",
    "host-return-pip-confirmed-inactive",
    'LCPiPWriteGuestStateValue(@"0")',
):
    if marker not in scene.read_text() + bootstrap.read_text():
        raise SystemExit(f"PiP host-return preflight failed: missing {marker}")

print("PASS: host return forwards PiP teardown only after host activation; guest scene settings remain owned by UIKit.")
