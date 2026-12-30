#!/usr/bin/env python3
"""Force-load AVKit before installing guest PiP hooks and make installation verifiable."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-avkit-hook.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
bootstrap = root / "LiveContainer/LCBootstrap.m"
source = bootstrap.read_text()

start_marker = "static void LCPiPInstallAVKitStateHooks(void) {\n"
end_marker = "static void LCPiPGuestDiagnosticsInstall(void) {\n"
if source.count(start_marker) != 1 or source.count(end_marker) != 1:
    raise SystemExit("PiP AVKit hook patch: expected one installer and one diagnostics entry point.")

start = source.index(start_marker)
end = source.index(end_marker, start)
if end <= start:
    raise SystemExit("PiP AVKit hook patch: invalid installer block boundaries.")

replacement = r"""
static BOOL LCPiPHooksInstalled = NO;
static void *LCPiPAVKitHandle = NULL;

static void LCPiPInstallAVKitStateHooks(void) {
    static dispatch_once_t initToken;
    dispatch_once(&initToken, ^{
        LCPiPTrackedControllers = [NSHashTable weakObjectsHashTable];
    });
    if (LCPiPHooksInstalled) return;

    // The guest hook is installed before the guest executable is dlopen'ed.
    // AVKit may therefore not yet be present in this process. A string-only
    // NSClassFromString lookup does not force the framework to load.
    if (!LCPiPAVKitHandle) {
        dlerror();
        LCPiPAVKitHandle = dlopen(
            "/System/Library/Frameworks/AVKit.framework/AVKit",
            RTLD_NOW | RTLD_GLOBAL
        );
    }

    Class controllerClass = NSClassFromString(@"AVPictureInPictureController");
    if (!controllerClass) {
        const char *loadError = dlerror();
        NSString *errorText = loadError ? [NSString stringWithUTF8String:loadError] : @"(none)";
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"pip-hook-class-missing avkitHandle=%d dlerror=%@",
            LCPiPAVKitHandle != NULL, errorText]);
        NSLog(@"[LCPiPState] AVPictureInPictureController not loaded; AVKit handle=%p error=%@",
              LCPiPAVKitHandle, errorText);
        return;
    }

    SEL startSelector = NSSelectorFromString(@"startPictureInPicture");
    SEL stopSelector = NSSelectorFromString(@"stopPictureInPicture");
    Method startMethod = class_getInstanceMethod(controllerClass, startSelector);
    Method stopMethod = class_getInstanceMethod(controllerClass, stopSelector);

    if (!startMethod) {
        LCPiPGuestDiagnosticLog(@"pip-hook-start-selector-missing");
        NSLog(@"[LCPiPState] startPictureInPicture method not found on %@", controllerClass);
        return;
    }

    if (!LCPiPOriginalStart) {
        LCPiPOriginalStart = method_setImplementation(startMethod, (IMP)LCPiPStartHook);
    }
    if (stopMethod && !LCPiPOriginalStop) {
        LCPiPOriginalStop = method_setImplementation(stopMethod, (IMP)LCPiPStopHook);
    }

    LCPiPHooksInstalled = (LCPiPOriginalStart != NULL);
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-hook-installed class=%@ start=%d stop=%d avkitHandle=%d",
        NSStringFromClass(controllerClass),
        LCPiPOriginalStart != NULL,
        LCPiPOriginalStop != NULL,
        LCPiPAVKitHandle != NULL]);
    NSLog(@"[LCPiPState] AVKit guest PiP tracking %@ start=%d stop=%d class=%@",
          LCPiPHooksInstalled ? @"installed" : @"FAILED",
          LCPiPOriginalStart != NULL, LCPiPOriginalStop != NULL,
          NSStringFromClass(controllerClass));
}

static void LCPiPScheduleAVKitHookRetry(NSUInteger remaining) {
    if (remaining == 0 || LCPiPHooksInstalled) return;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.25 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        if (LCPiPHooksInstalled) return;
        LCPiPInstallAVKitStateHooks();
        if (!LCPiPHooksInstalled) {
            LCPiPScheduleAVKitHookRetry(remaining - 1);
        }
    });
}

"""
source = source[:start] + replacement + source[end:]

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count}")
    source = source.replace(old, new, 1)
    print(f"Patched {label}")

replace_once(
    """        LCPiPInstallAVKitStateHooks();
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
""",
    """        LCPiPInstallAVKitStateHooks();
        if (!LCPiPHooksInstalled) LCPiPScheduleAVKitHookRetry(40);
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
""",
    "force-load AVKit and retry hook installation until available"
)

replace_once(
    """static void LCPiPStartHook(AVPictureInPictureController *controller, SEL selector) {
    // Publish the transition before calling AVKit: startPictureInPicture can
    // trigger host backgrounding before AVKit reports isPictureInPictureActive.
    LCPiPWriteGuestStateValue(@"starting");
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    if (LCPiPOriginalStart) ((void (*)(id, SEL))LCPiPOriginalStart)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    """static void LCPiPStartHook(AVPictureInPictureController *controller, SEL selector) {
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-start-enter controller=%p possible=%d active=%d",
        (void *)controller, controller.isPictureInPicturePossible,
        controller.isPictureInPictureActive]);

    // Publish the transition before calling AVKit: startPictureInPicture can
    // trigger host backgrounding before AVKit reports isPictureInPictureActive.
    LCPiPWriteGuestStateValue(@"starting");
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    if (LCPiPOriginalStart) {
        ((void (*)(id, SEL))LCPiPOriginalStart)(controller, selector);
    } else {
        LCPiPGuestDiagnosticLog(@"pip-start-original-implementation-missing");
    }

    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-start-return controller=%p possible=%d active=%d",
        (void *)controller, controller.isPictureInPicturePossible,
        controller.isPictureInPictureActive]);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    "log PiP start entry and AVKit return values"
)

replace_once(
    """static void LCPiPStopHook(AVPictureInPictureController *controller, SEL selector) {
    if (LCPiPOriginalStop) ((void (*)(id, SEL))LCPiPOriginalStop)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    """static void LCPiPStopHook(AVPictureInPictureController *controller, SEL selector) {
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-stop-enter controller=%p active=%d", (void *)controller,
        controller.isPictureInPictureActive]);
    if (LCPiPOriginalStop) ((void (*)(id, SEL))LCPiPOriginalStop)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    "log PiP stop requests"
)

for marker in (
    'dlopen(\n            "/System/Library/Frameworks/AVKit.framework/AVKit"',
    "LCPiPScheduleAVKitHookRetry(40);",
    "pip-hook-installed",
    "pip-start-enter",
    "pip-start-return",
    "method_setImplementation(startMethod",
):
    if marker not in source:
        raise SystemExit(f"PiP AVKit hook preflight failed: missing {marker}")

bootstrap.write_text(source)
print("PASS: AVKit is explicitly loaded, PiP hook installation retries, and start events are logged.")
