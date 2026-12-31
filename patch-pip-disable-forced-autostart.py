#!/usr/bin/env python3
"""Stop LiveContainer from forcibly starting/stopping guest-owned PiP sessions."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-disable-forced-autostart.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
path = root / "LiveContainer/LCBootstrap.m"
source = path.read_text()

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count}")
    source = source.replace(old, new, 1)
    print(f"Patched {label}")

# Do not change AVKit's per-app policy. Forcing this flag on every discovered
# controller overrides the guest app's own PiP decision and can hijack live streams.
replace_once(
    """    controller.canStartPictureInPictureAutomaticallyFromInline = YES;
    @synchronized (LCPiPTrackedControllers) {""",
    """    // Preserve the guest application's own AVKit automatic-PiP policy.
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-controller-keeps-app-owned-auto-inline-policy controller=%p value=%d",
        (void *)controller, controller.canStartPictureInPictureAutomaticallyFromInline]);
    @synchronized (LCPiPTrackedControllers) {""",
    "preserve app-owned automatic-inline-PiP policy"
)

replace_once(
    """    // AVPlayerViewController owns these settings. Setting them only on the
    // lower-level AVPictureInPictureController does not configure this path.
    controller.allowsPictureInPicturePlayback = YES;
    controller.canStartPictureInPictureAutomaticallyFromInline = YES;

    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-player-view-controller-ready controller=%p player=%d allows=%d autoFromInline=%d",
        (void *)controller, controller.player != nil,
        controller.allowsPictureInPicturePlayback,
        controller.canStartPictureInPictureAutomaticallyFromInline]);""",
    """    // Do not override the guest application's AVPlayerViewController PiP policy.
    // The host must not turn every inline player into a forced PiP session.
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-player-view-controller-keeps-app-owned-policy controller=%p player=%d allows=%d autoFromInline=%d",
        (void *)controller, controller.player != nil,
        controller.allowsPictureInPicturePlayback,
        controller.canStartPictureInPictureAutomaticallyFromInline]);""",
    "preserve AVPlayerViewController's own PiP policy"
)

start = source.find("static void LCPiPAutoStartGuestPiPOnWillResignActive(void) {")
end = source.find("\nstatic id LCPiPInitWithContentSourceHook", start)
if start < 0 or end < 0:
    raise SystemExit("Forced PiP preflight: auto-start function boundaries not found.")
source = source[:start] + """static void LCPiPAutoStartGuestPiPOnWillResignActive(void) {
    // Host backgrounding is not permission to start PiP in an arbitrary guest.
    // Starting here steals AVKit/media lifecycle ownership from the guest app.
    LCPiPGuestDiagnosticLog(@"pip-auto-start-disabled-preserve-app-owned-pip");
}
""" + source[end:]

# The previous patch sent a return signal that stopped every active guest PiP.
# Remove the now-dead host-driven PiP stop/poll machinery completely.
stop_helpers = source.find("static void LCPiPPollGuestPiPStopped(NSUInteger attemptsRemaining) {")
callback_start = source.find("static void LCPiPHostReturnDarwinCallback(CFNotificationCenterRef center,", stop_helpers)
if stop_helpers < 0 or callback_start < 0:
    raise SystemExit("Forced PiP preflight: host-return stop helper boundaries not found.")
source = source[:stop_helpers] + source[callback_start:]

# Leave any PiP explicitly owned by the guest app untouched on host activation.
start = source.find("static void LCPiPHostReturnDarwinCallback(CFNotificationCenterRef center,")
end = source.find("\\nstatic void LCPiPGuestDiagnosticsInstall(void)", start)
if start < 0 or end < 0:
    raise SystemExit("Forced PiP preflight: host-return callback boundaries not found.")
source = source[:start] + """static void LCPiPHostReturnDarwinCallback(CFNotificationCenterRef center,
                                           void *observer,
                                           CFStringRef name,
                                           const void *object,
                                           CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestDiagnosticLog(@"host-return-pip-left-under-guest-app-control");
        // Do not stop AVKit PiP during host activation. The guest application
        // and AVKit must complete their own inline/PiP handoff.
    });
}
""" + source[end:]

required = (
    "pip-auto-start-disabled-preserve-app-owned-pip",
    "pip-controller-keeps-app-owned-auto-inline-policy",
    "pip-player-view-controller-keeps-app-owned-policy",
    "host-return-pip-left-under-guest-app-control",
)
for marker in required:
    if marker not in source:
        raise SystemExit(f"Forced PiP preflight failed: missing {marker}")
if "controller.canStartPictureInPictureAutomaticallyFromInline = YES;" in source:
    raise SystemExit("Forced PiP preflight failed: AVKit automatic-inline policy is still overridden.")
if "controller.allowsPictureInPicturePlayback = YES;" in source:
    raise SystemExit("Forced PiP preflight failed: AVPlayerViewController PiP policy is still overridden.")
if "[controller startPictureInPicture];" in source:
    raise SystemExit("Forced PiP preflight failed: guest PiP is still started by host lifecycle.")
if "[controller stopPictureInPicture];" in source:
    raise SystemExit("Forced PiP preflight failed: guest PiP is still stopped by host lifecycle.")

path.write_text(source)
print("PASS: host lifecycle no longer forces guest PiP start/stop or overrides app-owned AVKit policy.")
