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
# AVFoundation is imported by patch-background-and-grid.py, which runs immediately before this patch.

replace_once(
    bootstrap,
    "bool isLiveProcess = false;\n",
    "bool isLiveProcess = false;\nstatic void LCPiPGuestDiagnosticsInstall(void);\n",
    "declare guest diagnostics installer before invokeAppMain"
)

guest_logger = r"""
// Behavior-neutral PiP/audio diagnostics. Writes to the shared app-group container
// so the host can import the trace into LiveContainer's Documents folder.
static void LCPiPGuestDiagnosticLog(NSString *event) {
    @autoreleasepool {
        int pid = (int)NSProcessInfo.processInfo.processIdentifier;
        if (!isLiveProcess) {
            NSLog(@"[LCPiPDiag][Guest] installer called outside LiveProcess pid=%d", pid);
            return;
        }
        if (!lcAppGroupPath.length) {
            NSLog(@"[LCPiPDiag][Guest] app-group path unavailable pid=%d", pid);
            return;
        }
        NSString *groupPath = lcAppGroupPath;
        NSString *directory = [groupPath stringByAppendingPathComponent:@"Library/Logs"];
        NSError *directoryError = nil;
        BOOL directoryReady = [NSFileManager.defaultManager createDirectoryAtPath:directory
                                                       withIntermediateDirectories:YES
                                                                        attributes:nil
                                                                             error:&directoryError];
        NSString *path = [directory stringByAppendingPathComponent:@"LiveContainer-PiP-Guest.log"];
        if (!directoryReady || directoryError) {
            NSLog(@"[LCPiPDiag][Guest] mkdir failed pid=%d live=%d group=%@ error=%@",
                  pid, isLiveProcess, groupPath, directoryError);
            return;
        }
        AVAudioSession *audio = AVAudioSession.sharedInstance;
        UIApplication *application = UIApplication.sharedApplication;
        NSString *line = [NSString stringWithFormat:
            @"%@ pid=%d appState=%ld bgRemaining=%.2f audioCategory=%@ audioMode=%@ audioOptions=%lu otherAudio=%d secondarySilenced=%d group=%@ event=%@\n",
            [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]],
            pid, (long)application.applicationState, application.backgroundTimeRemaining,
            audio.category ?: @"(nil)", audio.mode ?: @"(nil)",
            (unsigned long)audio.categoryOptions, audio.isOtherAudioPlaying,
            audio.secondaryAudioShouldBeSilencedHint, groupPath, event ?: @"(nil)"];
        NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
        if (!data) {
            NSLog(@"[LCPiPDiag][Guest] UTF8 encoding failed pid=%d path=%@", pid, path);
            return;
        }
        @synchronized ([NSFileManager defaultManager]) {
            NSFileManager *fm = NSFileManager.defaultManager;
            if (![fm fileExistsAtPath:path]) {
                NSError *writeError = nil;
                BOOL written = [data writeToFile:path options:NSDataWritingAtomic error:&writeError];
                if (!written || writeError) {
                    NSLog(@"[LCPiPDiag][Guest] initial write failed pid=%d path=%@ error=%@", pid, path, writeError);
                } else {
                    NSLog(@"[LCPiPDiag][Guest] log created pid=%d path=%@ bytes=%lu", pid, path, (unsigned long)data.length);
                }
                return;
            }
            NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:path];
            if (!handle) {
                NSLog(@"[LCPiPDiag][Guest] open failed pid=%d path=%@", pid, path);
                return;
            }
            @try {
                [handle seekToEndOfFile];
                [handle writeData:data];
                [handle closeFile];
            } @catch (NSException *exception) {
                NSLog(@"[LCPiPDiag][Guest] append exception pid=%d path=%@ exception=%@", pid, path, exception);
                @try { [handle closeFile]; } @catch (__unused NSException *ignored) {}
            }
        }
    }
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
    if (!groupURL) {
        NSLog(@"[LCPiPDiag][Host] appGroupPath unavailable event=%@", event);
        return;
    }
    NSURL *directory = [groupURL URLByAppendingPathComponent:@"Library/Logs" isDirectory:YES];
    NSError *directoryError = nil;
    BOOL directoryReady = [NSFileManager.defaultManager createDirectoryAtURL:directory
                                                 withIntermediateDirectories:YES
                                                                  attributes:nil
                                                                       error:&directoryError];
    if (!directoryReady || directoryError) {
        NSLog(@"[LCPiPDiag][Host] mkdir failed path=%@ error=%@", directory.path, directoryError);
        return;
    }
    NSURL *url = [directory URLByAppendingPathComponent:@"LiveContainer-PiP-Host.log"];
    NSString *line = [NSString stringWithFormat:@"%@ pid=%d group=%@ event=%@\n",
        [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]],
        (int)NSProcessInfo.processInfo.processIdentifier, groupURL.path, event ?: @"(nil)"];
    NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:url.path];
    if (!handle) {
        NSError *writeError = nil;
        if (![data writeToURL:url options:NSDataWritingAtomic error:&writeError] || writeError) {
            NSLog(@"[LCPiPDiag][Host] initial write failed path=%@ error=%@", url.path, writeError);
        }
        return;
    }
    @try {
        [handle seekToEndOfFile];
        [handle writeData:data];
        [handle closeFile];
    } @catch (NSException *exception) {
        NSLog(@"[LCPiPDiag][Host] append exception path=%@ exception=%@", url.path, exception);
        @try { [handle closeFile]; } @catch (__unused NSException *ignored) {}
    }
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
    "    LCPiPDecoratedHostDiagnosticLog([NSString stringWithFormat:@\"minimizeWindow uuid=%@ hidden=%d alpha=%.2f pid=%d\", self.dataUUID, self.view.hidden, self.view.alpha, self.appSceneVC.pid]);\n"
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
        // Never block UIApplicationDidBecomeActive or scene activation on disk I/O.
        ioQueue.async {
        guard let groupURL = LCSharedUtils.appGroupPath() else {
            append("PiP Import: ERROR appGroupPath unavailable")
            return
        }
        let directory = groupURL.appendingPathComponent("Library/Logs", isDirectory: true)
        append("PiP Import: group=\(groupURL.path) logsDirExists=\(FileManager.default.fileExists(atPath: directory.path))")
        let sources: [(URL, String)] = [
            (directory.appendingPathComponent("LiveContainer-PiP-Guest.log"), "Guest"),
            (directory.appendingPathComponent("LiveContainer-PiP-Host.log"), "Host")
        ]
        for (url, source) in sources {
            guard FileManager.default.fileExists(atPath: url.path) else {
                append("PiP Import: \(source) MISSING path=\(url.path)")
                continue
            }
            do {
                let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
                let size = (attributes[.size] as? NSNumber)?.uint64Value ?? 0
                let data = try Data(contentsOf: url, options: [.mappedIfSafe])
                let offset = source == "Guest" ? importedPiPGuestLogOffset : importedPiPHostLogOffset
                let start = data.count < Int(offset) ? 0 : Int(offset)
                append("PiP Import: \(source) exists size=\(size) bytesRead=\(data.count) offset=\(offset)")
                guard data.count > start else { continue }
                let newText = String(decoding: data.dropFirst(start), as: UTF8.self)
                if source == "Guest" { importedPiPGuestLogOffset = UInt64(data.count) }
                else { importedPiPHostLogOffset = UInt64(data.count) }
                for line in newText.split(separator: "\n") {
                    append("PiP \(source): \(line)")
                }
            } catch {
                append("PiP Import: \(source) READ ERROR path=\(url.path) error=\(error)")
            }
        }
        }
    }
    static func append(_ message: String) {
""",
    "import guest and host PiP traces off the main thread"
)

replace_once(
    dock,
    "            // Resolve the foreground guest from actual host-view z-order.\n",
    "            LCTripleTapFileLogger.importPiPGuestLog()\n"
    "            LCTripleTapFileLogger.append(\"Host: presenting custom switcher; runningApps=\\(self.apps.count)\")\n"
    "            // Resolve the foreground guest from actual host-view z-order.\n",
    "import lifecycle traces when the user opens the switcher"
)


app_delegate = root / "LiveContainerSwiftUI/App/AppDelegate.swift"
replace_once(
    app_delegate,
    "        application.shortcutItems = nil\n",
    "        application.shortcutItems = nil\n"
    "        // Independent host trace: this file is written even when multitasking is disabled.\n"
    "        func lcWriteIndependentPiPLog(_ event: String) {\n"
    "            let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]\n"
    "            let url = documents.appendingPathComponent(\"LiveContainer-PiP-Independent.log\")\n"
    "            let line = ISO8601DateFormatter().string(from: Date()) + \" pid=\\(ProcessInfo.processInfo.processIdentifier) event=\\(event)\\n\"\n"
    "            let data = Data(line.utf8)\n"
    "            if let handle = try? FileHandle(forWritingTo: url) {\n"
    "                do { try handle.seekToEnd(); try handle.write(contentsOf: data); try handle.close() }\n"
    "                catch { NSLog(\"[LCPiPDiag][Independent] append failed: %@\", error as NSError) }\n"
    "            } else {\n"
    "                do { try data.write(to: url, options: .atomic) }\n"
    "                catch { NSLog(\"[LCPiPDiag][Independent] create failed: %@\", error as NSError) }\n"
    "            }\n"
    "        }\n"
    "        lcWriteIndependentPiPLog(\"host-didFinishLaunching\")\n"
    "        NotificationCenter.default.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { _ in\n"
    "            lcWriteIndependentPiPLog(\"host-willEnterForeground\")\n"
    "        }\n"
    "        NotificationCenter.default.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil, queue: .main) { _ in\n"
    "            lcWriteIndependentPiPLog(\"host-didBecomeActive\")\n"
    "        }\n"
    "        NotificationCenter.default.addObserver(forName: UIApplication.willResignActiveNotification, object: nil, queue: .main) { _ in\n"
    "            lcWriteIndependentPiPLog(\"host-willResignActive\")\n"
    "        }\n"
    "        NotificationCenter.default.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { _ in\n"
    "            lcWriteIndependentPiPLog(\"host-didEnterBackground\")\n"
    "        }\n"
    "        NotificationCenter.default.addObserver(forName: UIApplication.willTerminateNotification, object: nil, queue: .main) { _ in\n"
    "            lcWriteIndependentPiPLog(\"host-willTerminate\")\n"
    "        }\n",
    "install multitasking-independent host PiP log and import guest trace on lifecycle"
)

dock_text = dock.read_text()
if 'private static let ioQueue = DispatchQueue(label: "LCTripleTapFileLogger.io"' not in dock_text:
    raise SystemExit("PiP diagnostics preflight failed: logger I/O queue is missing.")
if "static func importPiPGuestLog() {\n        // Never block UIApplicationDidBecomeActive or scene activation on disk I/O.\n        ioQueue.async {" not in dock_text:
    raise SystemExit("PiP diagnostics preflight failed: PiP log import is not asynchronous.")

print("PASS: PiP diagnostics are installed; all lifecycle log imports run off the main thread.")
