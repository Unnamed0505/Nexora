#!/usr/bin/env python3
"""Keep guest PiP lifecycle separate from LiveContainer window minimization."""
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


# The explicit flag is for a window deliberately minimized by LiveContainer only.
header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
replace_once(
    header,
    "- (void)setSceneForeground:(BOOL)foreground;\n",
    "- (void)setSceneForeground:(BOOL)foreground;\n"
    "- (void)setSceneForegroundFromHostLifecycle:(BOOL)foreground;\n"
    "@property(nonatomic) BOOL sceneManuallyBackgrounded;\n"
    "- (BOOL)lcGuestPictureInPictureIsActive;\n",
    "declare separate host-lifecycle scene transition and guest PiP query"
)

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
replace_once(
    scene,
    """- (void)setSceneForeground:(BOOL)foreground {
    // The hosting-controller API pins guest scenes to foreground unless the
    // host explicitly updates FBS scene settings. A hidden UIView alone does
    // not background the LiveProcess guest.
    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;

    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {
        settings.foreground = foreground;
        settings.deactivationReasons = foreground ? 0 : (NSUInteger)-1;
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"guest-scene-foreground foreground=%d deactivationReasons=%lu sceneID=%@ pid=%d",
            settings.foreground,
            (unsigned long)settings.deactivationReasons,
            self.sceneID,
            self.pid]);
    }];
}""",
    """- (void)setSceneForeground:(BOOL)foreground {
    // Multitasking may hide a guest window, but it must never deactivate the
    // hosted guest scene. The guest process owns its media/audio lifecycle;
    // UIKit/AVKit must be allowed to keep it executing while LiveContainer
    // itself is in the iOS background.
    self.sceneManuallyBackgrounded = NO;
    if (!foreground) {
        LCPiPHostDiagnosticLog(@"guest-scene-deactivation-blocked-by-live-multitasking");
        return;
    }
    [self setSceneForegroundFromHostLifecycle:YES];
}

- (void)setSceneForegroundFromHostLifecycle:(BOOL)foreground {
    // Only foreground restoration is permitted. A custom deck/window transition
    // must not write foreground=NO or a full deactivation-reason mask to FBS.
    if (!foreground) {
        LCPiPHostDiagnosticLog(@"host-lifecycle-guest-deactivation-blocked");
        return;
    }
    if (!self.usesHostingControllerAPI || !self.presenter.scene) return;

    [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {
        settings.foreground = YES;
        settings.deactivationReasons = 0;
        LCPiPHostDiagnosticLog([NSString stringWithFormat:
            @"guest-scene-foreground foreground=%d deactivationReasons=%lu sceneID=%@ pid=%d",
            settings.foreground,
            (unsigned long)settings.deactivationReasons,
            self.sceneID,
            self.pid]);
    }];
}""",
    "separate manual minimize state from host lifecycle scene updates"
)

replace_once(
    scene,
    "        if (isVisible && !self.shouldIgnoreSceneUpdates) {\n"
    "            [self setSceneForeground:YES];\n"
    "        }",
    "        BOOL guestPiPActive = [self lcGuestPictureInPictureIsActive];\n"
    "        LCPiPHostDiagnosticLog([NSString stringWithFormat:\n"
    "            @\"host-foreground-decision visible=%d manuallyMinimized=%d guestPiP=%d pid=%d\",\n"
    "            isVisible, self.sceneManuallyBackgrounded, guestPiPActive, self.pid]);\n"
    "        if (isVisible && !self.shouldIgnoreSceneUpdates &&\n"
    "            !self.sceneManuallyBackgrounded && !guestPiPActive) {\n"
    "            [self setSceneForegroundFromHostLifecycle:YES];\n"
    "        }",
    "avoid reactivating a guest whose own PiP is active"
)

replace_once(
    scene,
    "    [self setSceneForeground:NO];\n",
    "    // Do not force-deactivate the hosted guest when LiveContainer itself backgrounds.\n"
    "    // AVKit must be allowed to perform its own PiP/background scene transition.\n"
    "    // Explicit in-container minimization still uses setSceneForeground:NO.\n"
    "    LCPiPHostDiagnosticLog(@\"host-background-left-to-iOS-scene-manager\");\n",
    "leave host-background scene transitions to iOS so guest AVKit PiP and audio can continue"
)

replace_once(
    scene,
    "- (void)lcHostDidEnterBackground:(NSNotification *)notification {",
    "- (BOOL)lcGuestPictureInPictureIsActive {\n"
    "    NSURL *groupURL = [LCSharedUtils appGroupPath];\n"
    "    if (!groupURL || self.pid <= 0) return NO;\n"
    "    NSURL *stateURL = [groupURL URLByAppendingPathComponent:\n"
    "        [NSString stringWithFormat:@\"Library/Logs/LiveContainer-PiP-State-%d.txt\", self.pid]];\n"
    "    NSString *state = [NSString stringWithContentsOfURL:stateURL\n"
    "                                                encoding:NSUTF8StringEncoding error:nil];\n"
    "    return [state isEqualToString:@\"1\"] || [state isEqualToString:@\"starting\"];\n"
    "}\n\n"
    "- (BOOL)lcGuestPictureInPictureIsConfirmedActive {\n"
    "    NSURL *groupURL = [LCSharedUtils appGroupPath];\n"
    "    if (!groupURL || self.pid <= 0) return NO;\n"
    "    NSURL *stateURL = [groupURL URLByAppendingPathComponent:\n"
    "        [NSString stringWithFormat:@\"Library/Logs/LiveContainer-PiP-State-%d.txt\", self.pid]];\n"
    "    NSString *state = [NSString stringWithContentsOfURL:stateURL encoding:NSUTF8StringEncoding error:nil];\n"
    "    return [state isEqualToString:@\"1\"];\n"
    "}\n\n"
    "- (void)lcWaitForGuestPiPActivationBeforeBackground:(NSUInteger)attemptsRemaining {\n"
    "    if (self.sceneManuallyBackgrounded || self.shouldIgnoreSceneUpdates) return;\n"
    "    (void)attemptsRemaining;\n"
    "    // Never deactivate the hosted guest when the host enters the iOS background.\n"
    "    // The guest process must retain its scene/media lifecycle for AVPlayer, audio,\n"
    "    // and AVKit PiP. UIKit owns the host Home transition; the custom deck only\n"
    "    // controls visibility of its own window.\n"
    "    BOOL confirmedPiP = [self lcGuestPictureInPictureIsConfirmedActive];\n"
    "    LCPiPHostDiagnosticLog(confirmedPiP\n"
    "        ? @\"host-background-guest-scene-kept-active-after-pip-confirmation\"\n"
    "        : @\"host-background-guest-scene-kept-active-pip-not-confirmed\");\n"
    "}\n\n"
    "- (void)lcHostDidEnterBackground:(NSNotification *)notification {\n"
    "    if ([self lcGuestPictureInPictureIsActive]) {\n"
    "        LCPiPHostDiagnosticLog(@\"host-background-waiting-for-confirmed-guest-PiP\");\n"
    "        [self lcWaitForGuestPiPActivationBeforeBackground:80];\n"
    "        return;\n"
    "    }\n",
        "read the guest process's own AVKit PiP state"
)

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decorated,
    "    [self.appSceneVC setSceneForeground:NO];",
    "    if (![self.appSceneVC lcGuestPictureInPictureIsActive]) {\n"
    "        [self.appSceneVC setSceneForeground:NO];\n"
    "    }",
    "do not deactivate a guest scene while guest AVKit PiP is starting or active"
)

replace_once(
    decorated,
    "        settings.foreground = YES;\n",
    "        // Match upstream #1459: clear stale deactivation reasons as well as\n"
    "        // pinning the hosted guest foreground. A stale controlCenter reason\n"
    "        // can synthesize duplicate resign-active transitions.\n"
    "        settings.foreground = YES;\n"
    "        settings.deactivationReasons = 0;",
    "forward guest scene lifecycle state through the decorated window delegate"
)

# The upstream file contains whitespace-only/trailing-space lines around the
# maximized-window branch. Normalize this touched file before git diff --check.
decorated.write_text("\n".join(line.rstrip() for line in decorated.read_text().splitlines()) + "\n")

# Guest-side AVKit state tracking: the guest process writes one small state file
# per PID. The host consults it before restoring a hosted scene on foreground.
bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    "@import AVFoundation;\n",
    "@import AVFoundation;\n@import AVKit;\n",
    "import AVKit and Objective-C runtime for guest PiP state tracking"
)

pip_tracker = r"""
// Track AVKit PiP owned by the guest process, separately from LiveContainer's
// own PiPManager. This lets the host avoid foregrounding a guest while its
// AVPictureInPictureController is still active.
static NSHashTable<AVPictureInPictureController *> *LCPiPTrackedControllers;
static IMP LCPiPOriginalStart;
static IMP LCPiPOriginalStop;

static void LCPiPWriteGuestStateValue(NSString *value) {
    if (!isLiveProcess || !lcAppGroupPath.length) return;
    NSString *directory = [lcAppGroupPath stringByAppendingPathComponent:@"Library/Logs"];
    [NSFileManager.defaultManager createDirectoryAtPath:directory
                            withIntermediateDirectories:YES attributes:nil error:nil];
    NSString *path = [directory stringByAppendingPathComponent:
        [NSString stringWithFormat:@"LiveContainer-PiP-State-%d.txt",
         (int)NSProcessInfo.processInfo.processIdentifier]];
    [[value dataUsingEncoding:NSUTF8StringEncoding] writeToFile:path atomically:YES];
}

static void LCPiPWriteGuestState(BOOL active) {
    LCPiPWriteGuestStateValue(active ? @"1" : @"0");
}

static BOOL LCPiPRefreshGuestState(void) {
    BOOL active = NO;
    @synchronized (LCPiPTrackedControllers) {
        for (AVPictureInPictureController *controller in LCPiPTrackedControllers.allObjects) {
            if (controller.isPictureInPictureActive) {
                active = YES;
                break;
            }
        }
    }
    if (active) LCPiPWriteGuestState(YES);
    return active;
}

static void LCPiPScheduleGuestStateRefresh(id controller,
                                           NSUInteger attempts,
                                           NSTimeInterval delay) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        @synchronized (LCPiPTrackedControllers) {
            [LCPiPTrackedControllers addObject:controller];
        }
        BOOL active = LCPiPRefreshGuestState();
        if (attempts > 0) {
            LCPiPScheduleGuestStateRefresh(controller, attempts - 1, 0.25);
        } else if (!active) {
            LCPiPWriteGuestState(NO);
        }
    });
}

static void LCPiPStartHook(AVPictureInPictureController *controller, SEL selector) {
    // Publish the transition before calling AVKit: startPictureInPicture can
    // trigger host backgrounding before AVKit reports isPictureInPictureActive.
    LCPiPWriteGuestStateValue(@"starting");
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    if (LCPiPOriginalStart) ((void (*)(id, SEL))LCPiPOriginalStart)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 24, 0.15);
}

static void LCPiPStopHook(AVPictureInPictureController *controller, SEL selector) {
    if (LCPiPOriginalStop) ((void (*)(id, SEL))LCPiPOriginalStop)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}

static void LCPiPInstallAVKitStateHooks(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        LCPiPTrackedControllers = [NSHashTable weakObjectsHashTable];
        Class controllerClass = NSClassFromString(@"AVPictureInPictureController");
        Method startMethod = class_getInstanceMethod(controllerClass, NSSelectorFromString(@"startPictureInPicture"));
        Method stopMethod = class_getInstanceMethod(controllerClass, NSSelectorFromString(@"stopPictureInPicture"));
        if (startMethod) {
            LCPiPOriginalStart = method_setImplementation(startMethod, (IMP)LCPiPStartHook);
        }
        if (stopMethod) {
            LCPiPOriginalStop = method_setImplementation(stopMethod, (IMP)LCPiPStopHook);
        }
        LCPiPWriteGuestState(NO);
        NSLog(@"[LCPiPState] AVKit guest PiP tracking installed start=%d stop=%d",
              startMethod != NULL, stopMethod != NULL);
    });
}
"""

replace_once(
    bootstrap,
    "static void LCPiPGuestDiagnosticsInstall(void) {\n",
    pip_tracker + "\nstatic void LCPiPGuestDiagnosticsInstall(void) {\n",
    "add guest-owned AVKit PiP state tracking"
)

replace_once(
    bootstrap,
    "    dispatch_once(&onceToken, ^{\n        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;\n",
    "    dispatch_once(&onceToken, ^{\n"
    "        LCPiPInstallAVKitStateHooks();\n"
    "        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;\n",
    "install guest PiP tracking with lifecycle diagnostics"
)

# Fail closed: never build if the two kinds of backgrounding are conflated again.
scene_text = scene.read_text()
header_text = header.read_text()
decorated_text = decorated.read_text()
bootstrap_text = bootstrap.read_text()
if "self.sceneManuallyBackgrounded = NO;" not in scene_text:
    raise SystemExit("Preflight failed: custom multitasking must not mark the guest scene as manually backgrounded.")
if 'guest-scene-deactivation-blocked-by-live-multitasking' not in scene_text:
    raise SystemExit("Preflight failed: custom multitasking guest-scene deactivation guard is missing.")
if 'host-lifecycle-guest-deactivation-blocked' not in scene_text:
    raise SystemExit("Preflight failed: host lifecycle guest-scene deactivation guard is missing.")
if "settings.foreground = foreground;" in scene_text:
    raise SystemExit("Preflight failed: a false foreground value can still reach FBS.")
if 'host-background-waiting-for-confirmed-guest-PiP' not in scene_text:
    raise SystemExit("Preflight failed: host background is not delegated to iOS scene management.")
if "host-background-guest-scene-kept-active-after-pip-confirmation" not in scene_text:
    raise SystemExit("Preflight failed: host background does not explicitly preserve the hosted guest scene.")
if "lcGuestPictureInPictureIsConfirmedActive" not in scene_text:
    raise SystemExit("Preflight failed: host cannot distinguish PiP startup from confirmed active PiP.")
if "!guestPiPActive" not in scene_text:
    raise SystemExit("Preflight failed: host foreground can still reactivate a guest in PiP.")
if "lcGuestPictureInPictureIsActive" not in scene_text:
    raise SystemExit("Preflight failed: host does not read guest PiP state.")
if "lcGuestPictureInPictureIsActive" not in decorated_text:
    raise SystemExit("Preflight failed: manual minimize still deactivates a guest during PiP.")
if 'LCPiPWriteGuestStateValue(@"starting");' not in bootstrap_text:
    raise SystemExit("Preflight failed: AVKit PiP startup is not published before the AVKit call.")
if "setSceneForegroundFromHostLifecycle:(BOOL)foreground" not in header_text:
    raise SystemExit("Preflight failed: host lifecycle method is not declared.")
if "LCPiPInstallAVKitStateHooks();" not in bootstrap_text:
    raise SystemExit("Preflight failed: guest AVKit PiP tracking is not installed.")
if "method_setImplementation(startMethod" not in bootstrap_text or "method_setImplementation(stopMethod" not in bootstrap_text:
    raise SystemExit("Preflight failed: AVKit start/stop tracking hooks are missing.")

print("PASS: explicit window minimization, host lifecycle backgrounding, and guest-owned AVKit PiP are tracked independently.")
