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
source = source[:start] + """static AVAudioPlayer *LCPiPGuestBackgroundAudioPlayer = nil;

static NSData *LCPiPGuestBackgroundSilentWAV(void) {
    const uint32_t rate = 8000, samples = 8000, dataSize = samples * 2;
    NSMutableData *data = [NSMutableData dataWithCapacity:44 + dataSize];
    uint32_t chunk = 36 + dataSize, fmtSize = 16, byteRate = rate * 2;
    uint16_t pcm = 1, channels = 1, align = 2, bits = 16;
    [data appendBytes:"RIFF" length:4];
    [data appendBytes:&chunk length:4];
    [data appendBytes:"WAVEfmt " length:8];
    [data appendBytes:&fmtSize length:4];
    [data appendBytes:&pcm length:2];
    [data appendBytes:&channels length:2];
    [data appendBytes:&rate length:4];
    [data appendBytes:&byteRate length:4];
    [data appendBytes:&align length:2];
    [data appendBytes:&bits length:2];
    [data appendBytes:"data" length:4];
    [data appendBytes:&dataSize length:4];
    [data increaseLengthBy:dataSize];
    return data;
}

// Keep the LiveProcess extension eligible for background audio execution.
// Crucially, do not call setCategory or alter mode/options: Rave and other
// guests may require PlayAndRecord for voice chat while their media continues.
static void LCPiPGuestBackgroundAudioKeepAliveStart(void) {
    if (LCPiPGuestBackgroundAudioPlayer) return;

    AVAudioSession *session = AVAudioSession.sharedInstance;
    NSError *sessionError = nil;
    BOOL activated = [session setActive:YES error:&sessionError];
    if (!activated) {
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"guest-background-audio-session-activation-warning category=%@ mode=%@ options=%lu error=%@",
            session.category, session.mode, (unsigned long)session.categoryOptions, sessionError]);
    }

    NSError *playerError = nil;
    AVAudioPlayer *player = [[AVAudioPlayer alloc] initWithData:LCPiPGuestBackgroundSilentWAV()
                                                          error:&playerError];
    if (!player) {
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"guest-background-audio-keepalive-player-create-failed error=%@", playerError]);
        return;
    }
    player.numberOfLoops = -1;
    player.volume = 0.0;
    [player prepareToPlay];
    if (![player play]) {
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"guest-background-audio-keepalive-play-failed error=%@", playerError]);
        [player stop];
        return;
    }

    LCPiPGuestBackgroundAudioPlayer = player;
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"guest-background-audio-keepalive-started category=%@ mode=%@ options=%lu",
        session.category, session.mode, (unsigned long)session.categoryOptions]);
}

static void LCPiPGuestBackgroundAudioKeepAliveStop(void) {
    if (!LCPiPGuestBackgroundAudioPlayer) return;
    [LCPiPGuestBackgroundAudioPlayer stop];
    LCPiPGuestBackgroundAudioPlayer = nil;
    // Do not deactivate or reconfigure the guest session; the guest app owns it.
    AVAudioSession *session = AVAudioSession.sharedInstance;
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"guest-background-audio-keepalive-stopped category=%@ mode=%@ options=%lu",
        session.category, session.mode, (unsigned long)session.categoryOptions]);
}

static void LCPiPAutoStartGuestPiPOnWillResignActive(void) {
    // The host signal arrives before Home backgrounding. Keep the actual
    // LiveProcess guest process running without hijacking its AVKit PiP policy.
    LCPiPGuestDiagnosticLog(@"pip-auto-start-disabled-preserve-app-owned-pip");
    LCPiPGuestBackgroundAudioKeepAliveStart();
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
end = source.find("\nstatic void LCPiPGuestDiagnosticsInstall(void)", start)
if start < 0 or end < 0:
    raise SystemExit("Forced PiP preflight: host-return callback boundaries not found.")
source = source[:start] + """static void LCPiPHostReturnDarwinCallback(CFNotificationCenterRef center,
                                           void *observer,
                                           CFStringRef name,
                                           const void *object,
                                           CFDictionaryRef userInfo) {
    dispatch_async(dispatch_get_main_queue(), ^{
        LCPiPGuestBackgroundAudioKeepAliveStop();
        LCPiPGuestDiagnosticLog(@"host-return-pip-left-under-guest-app-control");
        // AVKit PiP remains guest-owned; only our temporary silent keep-alive
        // stream is stopped after the host has returned to the foreground.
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
