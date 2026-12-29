#!/usr/bin/env python3
"""Add file-based, behavior-neutral diagnostics for LiveProcess PiP/audio lifecycle."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-diagnostics.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    '#import "StrataProcessMemory.h"\n',
    '#import "StrataProcessMemory.h"\n@import AVFoundation;\n',
    "import AVFoundation for guest diagnostics"
)

guest_logger = r"""
// Behavior-neutral PiP/audio diagnostics. Writes to the shared app-group container
// so the host can import the trace into LiveContainer's Documents folder.
static void LCPiPGuestDiagnosticLog(NSString *event) {
    if (!isLiveProcess || !lcAppGroupPath.length) return;
    NSString *directory = [lcAppGroupPath stringByAppendingPathComponent:@"Library/Logs"];
    NSError *directoryError = nil;
    [NSFileManager.defaultManager createDirectoryAtPath:directory
                            withIntermediateDirectories:YES
                                             attributes:nil
                                                  error:&directoryError];
    if (directoryError) {
        NSLog(@"[LCPiPDiag][Guest] log directory error: %@", directoryError);
        return;
    }
    NSString *path = [directory stringByAppendingPathComponent:@"LiveContainer-PiP-Guest.log"];
    AVAudioSession *audio = AVAudioSession.sharedInstance;
    UIApplication *application = UIApplication.sharedApplication;
    NSString *line = [NSString stringWithFormat:
        @"%@ pid=%d appState=%ld bgRemaining=%.2f audioCategory=%@ audioMode=%@ audioOptions=%lu otherAudio=%d secondarySilenced=%d event=%@\n",
        [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]],
        (int)[NSProcessInfo processInfo].processIdentifier,
        (long)application.applicationState,
        application.backgroundTimeRemaining,
        audio.category ?: @"(nil)",
        audio.mode ?: @"(nil)",
        (unsigned long)audio.categoryOptions,
        audio.isOtherAudioPlaying,
        audio.secondaryAudioShouldBeSilencedHint,
        event ?: @"(nil)"];
    NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle *handle = nil;
    if ([NSFileManager.defaultManager fileExistsAtPath:path]) {
        handle = [NSFileHandle fileHandleForWritingAtPath:path];
        [handle seekToEndOfFile];
    } else {
        [data writeToFile:path atomically:YES];
        return;
    }
    [handle writeData:data];
    [handle closeFile];
}

static void LCPiPGuestDiagnosticsInstall(void) {
    if (!isLiveProcess) return;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        NSArray<NSNotificationName> *applicationEvents = @[
            UIApplicationWillResignActiveNotification,
            UIApplicationDidBecomeActiveNotification,
            UIApplicationDidEnterBackgroundNotification,
            UIApplicationWillEnterForegroundNotification,
            UISceneWillDeactivateNotification,
            UISceneDidActivateNotification,
            UISceneDidEnterBackgroundNotification,
            UISceneWillEnterForegroundNotification
        ];
        for (NSNotificationName name in applicationEvents) {
            [center addObserverForName:name object:nil queue:nil usingBlock:^(NSNotification *note) {
                LCPiPGuestDiagnosticLog([NSString stringWithFormat:@"lifecycle:%@", note.name]);
            }];
        }
        [center addObserverForName:AVAudioSessionInterruptionNotification object:nil queue:nil usingBlock:^(NSNotification *note) {
            NSNumber *type = note.userInfo[AVAudioSessionInterruptionTypeKey];
            NSNumber *options = note.userInfo[AVAudioSessionInterruptionOptionKey];
            LCPiPGuestDiagnosticLog([NSString stringWithFormat:@"audio-interruption:type=%@ options=%@", type, options]);
        }];
        [center addObserverForName:AVAudioSessionRouteChangeNotification object:nil queue:nil usingBlock:^(NSNotification *note) {
            NSNumber *reason = note.userInfo[AVAudioSessionRouteChangeReasonKey];
            LCPiPGuestDiagnosticLog([NSString stringWithFormat:@"audio-route-change:reason=%@", reason]);
        }];
        [center addObserverForName:AVAudioSessionMediaServicesWereLostNotification object:nil queue:nil usingBlock:^(NSNotification *note) {
            LCPiPGuestDiagnosticLog(@"audio-media-services-lost");
        }];
        [center addObserverForName:AVAudioSessionMediaServicesWereResetNotification object:nil queue:nil usingBlock:^(NSNotification *note) {
            LCPiPGuestDiagnosticLog(@"audio-media-services-reset");
        }];
        LCPiPGuestDiagnosticLog(@"diagnostics-installed");
    });
}
"""

replace_once(
    bootstrap,
    "\nint LiveContainerMain(int argc, char *argv[]) {",
    "\n" + guest_logger + "\nint LiveContainerMain(int argc, char *argv[]) {",
    "add LiveProcess lifecycle and audio diagnostic logger"
)

replace_once(
    bootstrap,
    "        initDead10ccFix();\n",
    "        initDead10ccFix();\n        LCPiPGuestDiagnosticsInstall();\n",
    "install diagnostics in the guest process"
)

scene = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
host_logger = r"""
static void LCPiPHostDiagnosticLog(NSString *event) {
    NSURL *groupURL = [LCSharedUtils appGroupPath];
    if (!groupURL) return;
    NSURL *directory = [groupURL URLByAppendingPathComponent:@"Library/Logs" isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:directory
                           withIntermediateDirectories:YES
                                            attributes:nil
                                                 error:nil];
    NSURL *url = [directory URLByAppendingPathComponent:@"LiveContainer-PiP-Host.log"];
    NSString *line = [NSString stringWithFormat:@"%@ pid=%d event=%@\n",
        [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]], (int)[NSProcessInfo processInfo].processIdentifier, event ?: @"(nil)"];
    NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:url.path];
    if (!handle) {
        [data writeToURL:url atomically:YES];
        return;
    }
    [handle seekToEndOfFile];
    [handle writeData:data];
    [handle closeFile];
}
"""

replace_once(
    scene,
    '#import "UIKitPrivate+MultitaskSupport.h"\n',
    '#import "UIKitPrivate+MultitaskSupport.h"\n\n' + host_logger,
    "add host-side scene diagnostic logger"
)

replace_once(
    scene,
    "- (void)setBackgroundNotificationEnabled:(bool)enabled {\n",
    "- (void)setBackgroundNotificationEnabled:(bool)enabled {\n"
    "    LCPiPHostDiagnosticLog([NSString stringWithFormat:@\"setBackgroundNotificationEnabled enabled=%d hostingAPI=%d sceneID=%@ pid=%d\", enabled, self.usesHostingControllerAPI, self.sceneID, self.pid]);\n",
    "record background-notification toggle requests"
)

replace_once(
    scene,
    "        [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {\n"
    "            settings.foreground = YES;\n"
    "            settings.deactivationReasons = 0;\n"
    "        }];\n"
    "        return;\n",
    "        [self.presenter.scene updateSettingsWithBlock:^(UIMutableApplicationSceneSettings *settings) {\n"
    "            settings.foreground = YES;\n"
    "            settings.deactivationReasons = 0;\n"
    "            LCPiPHostDiagnosticLog([NSString stringWithFormat:@\"hosting-scene-settings foreground=%d deactivationReasons=%lu\", settings.foreground, (unsigned long)settings.deactivationReasons]);\n"
    "        }];\n"
    "        return;\n",
    "record hosting-controller scene settings"
)

decorated = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
decorated_logger = r"""
static void LCPiPDecoratedHostDiagnosticLog(NSString *event) {
    NSURL *groupURL = [LCSharedUtils appGroupPath];
    if (!groupURL) return;
    NSURL *directory = [groupURL URLByAppendingPathComponent:@"Library/Logs" isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:directory
                           withIntermediateDirectories:YES
                                            attributes:nil
                                                 error:nil];
    NSURL *url = [directory URLByAppendingPathComponent:@"LiveContainer-PiP-Host.log"];
    NSString *line = [NSString stringWithFormat:@"%@ pid=%d event=%@\n",
        [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]], (int)[NSProcessInfo processInfo].processIdentifier, event ?: @"(nil)"];
    NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:url.path];
    if (!handle) {
        [data writeToURL:url atomically:YES];
        return;
    }
    [handle seekToEndOfFile];
    [handle writeData:data];
    [handle closeFile];
}
"""
replace_once(
    decorated,
    '#import "utils.h"\n',
    '#import "utils.h"\n#import "../../LiveContainer/LCSharedUtils.h"\n\n' + decorated_logger,
    "add decorated-window host diagnostic logger"
)
replace_once(
    decorated,
    "- (void)minimizeWindow {\n    if (self.view.hidden) return;\n",
    "- (void)minimizeWindow {\n"
    "    LCPiPHostDiagnosticLog([NSString stringWithFormat:@\"minimizeWindow uuid=%@ hidden=%d alpha=%.2f pid=%d\", self.dataUUID, self.view.hidden, self.view.alpha, self.appSceneVC.pid]);\n"
    "    if (self.view.hidden) return;\n",
    "record custom switcher visual minimization"
)

dock = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
replace_once(
    dock,
    "    static func append(_ message: String) {\n",
    r"""    private static var importedPiPGuestLogOffset: UInt64 = 0
    private static var importedPiPHostLogOffset: UInt64 = 0

    static func importPiPGuestLog() {
        guard let groupURL = LCSharedUtils.appGroupPath() else { return }
        let sources = [
            (groupURL.appendingPathComponent("Library/Logs/LiveContainer-PiP-Guest.log"), "Guest"),
            (groupURL.appendingPathComponent("Library/Logs/LiveContainer-PiP-Host.log"), "Host")
        ]
        for (url, source) in sources {
            guard let data = try? Data(contentsOf: url) else { continue }
            let offset = source == "Guest" ? importedPiPGuestLogOffset : importedPiPHostLogOffset
            let currentSize = UInt64(data.count)
            let start = currentSize < offset ? 0 : Int(offset)
            guard currentSize > UInt64(start) else { continue }
            let newText = String(decoding: data.dropFirst(start), as: UTF8.self)
            if source == "Guest" { importedPiPGuestLogOffset = currentSize }
            else { importedPiPHostLogOffset = currentSize }
            for line in newText.split(separator: "\n") {
                append("PiP \(source): \(line)")
            }
        }
    }

    static func append(_ message: String) {
""",
    "import guest and host PiP traces into the local Documents log"
)

replace_once(
    dock,
    "        DispatchQueue.main.async {\n            guard let window = EdgeMultitaskHandleController.shared.overlayWindow else { return }\n\n            // Capture previews before minimizing; minimized remote views may no longer render.\n",
    "        DispatchQueue.main.async {\n            LCTripleTapFileLogger.importPiPGuestLog()\n            LCTripleTapFileLogger.append(\"Host: presenting custom switcher; runningApps=\\(self.apps.count)\")\n            guard let window = EdgeMultitaskHandleController.shared.overlayWindow else { return }\n\n            // Capture previews before minimizing; minimized remote views may no longer render.\n",
    "import lifecycle traces when the user opens the switcher"
)

print("PASS: behavior-neutral PiP diagnostics patch applied.")
