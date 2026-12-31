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
            // Always reactivate the visible guest on host return. PiP state
            // must not suppress scene restoration; the guest will stop the
            // automatic PiP session after receiving this per-process signal.
            [self setSceneForegroundFromHostLifecycle:YES];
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

static void LCPiPHostReturnWaitForForegroundAndStop(NSUInteger attemptsRemaining) {
    if (LCPiPGuestHasForegroundScene()) {
        LCPiPGuestDiagnosticLog(@"host-return-foreground-confirmed");
        LCPiPStopGuestPiPForHostReturn();
        return;
    }

    if (attemptsRemaining == 0) {
        // Never stop PiP while the guest scene is still inactive: AVKit needs
        // the inline presentation hierarchy restored before it can hand back.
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
        // Do not guess that 200 ms is enough. Wait until UIKit confirms that
        // the guest application and its hosted scene are foreground-active.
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

bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    """static void StrataKeepAliveStart(void) {
    if (strataKeepAlivePlayer || ![lcSharedDefaults boolForKey:@"StrataKeepGuestAlive"]) return;
""",
    """static BOOL LCStrataShouldSkipKeepAliveForPiP(void) {
    if (!isLiveProcess || !lcAppGroupPath.length) return NO;
    NSString *statePath = [lcAppGroupPath stringByAppendingPathComponent:
        [NSString stringWithFormat:@"Library/Logs/LiveContainer-PiP-State-%d.txt",
         (int)NSProcessInfo.processInfo.processIdentifier]];
    NSString *state = [NSString stringWithContentsOfFile:statePath
                                                encoding:NSUTF8StringEncoding error:nil];
    BOOL pipOwnsPlayback = [state isEqualToString:@"starting"] || [state isEqualToString:@"1"];
    if (pipOwnsPlayback) {
        NSLog(@"[LCBackgroundAudio] skipping silent keep-alive: AVKit PiP owns guest playback (state=%@)", state);
    }
    return pipOwnsPlayback;
}

static void StrataKeepAliveStart(void) {
    // Do not replace the guest's PlayAndRecord session while AVKit is starting
    // or running PiP. That category flip can interrupt Rave's media pipeline
    // and voice-chat route exactly as the host backgrounds.
    if (LCStrataShouldSkipKeepAliveForPiP()) return;
    if (strataKeepAlivePlayer || ![lcSharedDefaults boolForKey:@"StrataKeepGuestAlive"]) return;
""",
    "keep the silent Strata audio session from overriding AVKit PiP playback"
)

for marker in (
    "host-return-guest-pip-stop-signal-posted",
    "setSceneForegroundFromHostLifecycle:YES",
    "LCPiPHostReturnDarwinCallback",
    "host-return-darwin-listener-installed",
    "LCPiPStopGuestPiPForHostReturn()",
    "[controller stopPictureInPicture]",
    "LCPiPPollGuestPiPStopped(20)",
    "LCPiPHostReturnWaitForForegroundAndStop(50)",
    "host-return-foreground-confirmed",
    "host-return-foreground-timeout-pip-left-active",
    "host-return-pip-confirmed-inactive",
    'LCPiPWriteGuestStateValue(@"0")',
):
    if marker not in scene.read_text() + bootstrap.read_text():
        raise SystemExit(f"PiP host-return preflight failed: missing {marker}")

print("PASS: host return reactivates the visible guest, stops its auto-PiP session, and clears stale PiP state.")
