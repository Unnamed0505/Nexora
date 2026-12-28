#!/usr/bin/env python3
"""Preserve the active guest across host background transitions and make the home grid truly adaptive."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-background-keepalive.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# 1. Port Strata's optional background audio keep-alive.
# The audio session belongs to the in-process guest. A zero-volume, mixable audio
# stream keeps that process eligible for the iOS background audio execution mode
# while preserving the guest's own category/mode/options for restoration.
bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    '#import "StrataProcessMemory.h"\n',
    '#import "StrataProcessMemory.h"\n@import AVFoundation;\n',
    "import AVFoundation for guest background keep-alive"
)

keep_alive_functions = r"""
// Optional background keep-alive, matching Strata's proven in-process guest path.
// The silent stream is mixable and zero-volume, so guest audio remains audible.
static AVAudioPlayer *strataKeepAlivePlayer;
static AVAudioSessionCategory strataSavedCategory;
static AVAudioSessionMode strataSavedMode;
static AVAudioSessionCategoryOptions strataSavedOptions;
static BOOL strataKeepAliveSessionActive = NO;

static NSData *StrataSilentWAV(void) {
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

static void StrataKeepAliveRestoreAudioSession(void) {
    if (!strataKeepAliveSessionActive) return;
    AVAudioSession *session = AVAudioSession.sharedInstance;
    NSError *restoreError = nil;
    if (![session setCategory:strataSavedCategory
                        mode:(strataSavedMode ?: AVAudioSessionModeDefault)
                     options:strataSavedOptions
                       error:&restoreError]) {
        NSLog(@"[LCBackgroundAudio] failed to restore guest audio session: %@", restoreError);
    }
    strataKeepAliveSessionActive = NO;
}

static void StrataKeepAliveStart(void) {
    if (strataKeepAlivePlayer || ![lcSharedDefaults boolForKey:@"StrataKeepGuestAlive"]) return;

    AVAudioSession *session = AVAudioSession.sharedInstance;
    strataSavedCategory = session.category;
    strataSavedMode = session.mode;
    strataSavedOptions = session.categoryOptions;

    NSError *error = nil;
    if (![session setCategory:AVAudioSessionCategoryPlayback
                         mode:AVAudioSessionModeDefault
                      options:AVAudioSessionCategoryOptionMixWithOthers
                        error:&error] ||
        ![session setActive:YES error:&error]) {
        NSLog(@"[LCBackgroundAudio] could not activate keep-alive audio session: %@", error);
        return;
    }
    strataKeepAliveSessionActive = YES;

    strataKeepAlivePlayer = [[AVAudioPlayer alloc] initWithData:StrataSilentWAV() error:&error];
    strataKeepAlivePlayer.numberOfLoops = -1;
    strataKeepAlivePlayer.volume = 0.0;
    if (!strataKeepAlivePlayer || ![strataKeepAlivePlayer play]) {
        NSLog(@"[LCBackgroundAudio] silent keep-alive playback failed: %@", error);
        [strataKeepAlivePlayer stop];
        strataKeepAlivePlayer = nil;
        StrataKeepAliveRestoreAudioSession();
        return;
    }

    NSLog(@"[LCBackgroundAudio] silent mixable keep-alive started");
}

static void StrataKeepAliveStop(void) {
    if (strataKeepAlivePlayer) {
        [strataKeepAlivePlayer stop];
        strataKeepAlivePlayer = nil;
    }
    StrataKeepAliveRestoreAudioSession();
    NSLog(@"[LCBackgroundAudio] keep-alive stopped; guest audio session restored");
}
"""

replace_once(
    bootstrap,
    "\nint LiveContainerMain(int argc, char *argv[]) {",
    "\n" + keep_alive_functions + "\nint LiveContainerMain(int argc, char *argv[]) {",
    "add Strata silent audio keep-alive implementation"
)

replace_once(
    bootstrap,
    """    NSSetUncaughtExceptionHandler(&exceptionHandler);
    if (selectedApp || isSideStore) {""",
    """    NSSetUncaughtExceptionHandler(&exceptionHandler);

    // In-process guests share LiveContainer's audio session. Keep them eligible
    // for background audio execution while the host is away, then restore their
    // original audio category when LiveContainer returns. LiveProcess guests use
    // their own process-level audio session and the extension's audio background mode.
    if (!isLiveProcess && selectedApp && !isSideStore) {
        [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationDidEnterBackgroundNotification
                                                         object:nil
                                                          queue:nil
                                                     usingBlock:^(NSNotification *note) {
            StrataKeepAliveStart();
        }];
        [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationWillEnterForegroundNotification
                                                         object:nil
                                                          queue:nil
                                                     usingBlock:^(NSNotification *note) {
            StrataKeepAliveStop();
        }];
    }

    if (selectedApp || isSideStore) {""",
    "start and stop keep-alive with host background transitions"
)

# Expose the same opt-in as Strata. It is disabled by default and can be enabled
# in Settings; the original Strata build uses the same default.

# Place the opt-in directly after the preserved native Home Screen section.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    """                Section("Appearance") {
                    Picker("Appearance", selection: $interfaceTheme) {
                        Text("System").tag("system")
                        Text("Light").tag("light")
                        Text("Dark").tag("dark")
                    }
                }

                Section {""",
    """                Section("Appearance") {
                    Picker("Appearance", selection: $interfaceTheme) {
                        Text("System").tag("system")
                        Text("Light").tag("light")
                        Text("Dark").tag("dark")
                    }
                }

                LCBackgroundKeepAliveSettingsSection()

                Section {""",
    "place background keep-alive beside native appearance and multitasking settings"
)
if "private struct LCBackgroundKeepAliveSettingsSection: View" in settings.read_text():
    raise SystemExit("Background audio Settings helper already exists; refusing duplicate append.")
settings.write_text(settings.read_text() + r"""

private struct LCBackgroundKeepAliveSettingsSection: View {
    @AppStorage("StrataKeepGuestAlive", store: LCUtils.appGroupUserDefault)
    private var keepGuestAlive = false

    var body: some View {
        Section {
            Toggle("Keep running app alive in the background", isOn: $keepGuestAlive)
        } footer: {
            Text("Uses silent, mixed background audio to keep an in-process guest running while LiveContainer is away. This uses more battery. iOS may still terminate an app under memory pressure.")
        }
    }
}
""")

for plist in (
    root / "LiveContainer/Info.plist",
    root / "LiveProcess/Info.plist",
):
    plist_text = plist.read_text()
    if "<key>UIBackgroundModes</key>" not in plist_text or "<string>audio</string>" not in plist_text:
        raise SystemExit(f"Background audio preflight: audio UIBackgroundMode is missing from {plist}")

print("Installed opt-in background keep-alive without replacing native settings or wallpaper.")
