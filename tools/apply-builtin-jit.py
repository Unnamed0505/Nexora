#!/usr/bin/env python3
"""Port Strata's two-process StikJIT flow into LiveContainer as Built-in JIT."""
from pathlib import Path
import hashlib
import io
import sys
import time
import urllib.error
import urllib.request
import zipfile

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-builtin-jit.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()
STRATA_COMMIT = "3221d76e332ceb1330882b4d55fdb6a1bf565cb0"
RAW = f"https://raw.githubusercontent.com/huzaifahshahid71-ops/Strata/{STRATA_COMMIT}/"
DEPENDENCY_URL = "https://github.com/huzaifahshahid71-ops/Strata/releases/download/v3.8.11-r11/Strata-r11-source.zip"
IDEVICE_SHA256 = "4db23fe1d342927b9480bb9a8577f219994365621dc28aa0018e23ea1990ecc8"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching source block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


_source_cache: dict[str, str] = {}

def download_with_retry(url: str, *, timeout: int = 120) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LiveContainer-BuiltInJIT-Patcher"},
    )
    last_error = None
    for attempt in range(8):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (408, 425, 429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
        if attempt < 7:
            delay = min(30, 2 ** attempt)
            print(f"GitHub download attempt {attempt + 1} failed ({last_error}); retrying in {delay}s…")
            time.sleep(delay)
    raise RuntimeError(f"Unable to download {url} after 8 attempts: {last_error}")

def fetch_source(relative: str) -> str:
    if relative not in _source_cache:
        _source_cache[relative] = download_with_retry(RAW + relative, timeout=120).decode("utf-8")
    return _source_cache[relative]


def write_vendor_source(source_path: str, destination_path: str, replacements=()) -> None:
    destination = root / destination_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = fetch_source(source_path)
    for old, new in replacements:
        source = source.replace(old, new)
    destination.write_text(source)
    print(f"Added {destination_path}")


# The JIT worker is a separate extension process. Its sources are pinned to
# the exact Strata v4.0 implementation, but all user-facing names are LiveContainer.
base_replacements = (
    # Rename both sides of the internal JavaScript bridge. These are private
    # helper symbols, not public Strata branding; keeping names paired preserves
    # the StikJIT command protocol while making the binary neutral.
    ("__strata_send_command", "__lcBuiltInJIT_send_command"),
    ("__strata_prepare_memory_region", "__lcBuiltInJIT_prepare_memory_region"),
    ("__strata_last_error", "__lcBuiltInJIT_last_error"),
    ("strataReadRegister", "lcBuiltInJITReadRegister"),
    ("Strata.JIT.helper", "LiveContainer.BuiltInJIT.helper"),
    ("StrataJITRequestHandler", "LCBuiltInJITRequestHandler"),
    ("StrataWaitForGuestDebugger", "LCWaitForBuiltInJITDebugger"),
    ("StrataJITWorker", "LCBuiltInJITWorker"),
    ("StrataJITScriptSafety", "LCBuiltInJITScriptSafety"),
    ("StrataPairingRecord", "LCBuiltInJITPairingRecord"),
    ("StrataJITHandoff", "LCBuiltInJITHandoff"),
    ("StrataJITScriptPolicy", "LCBuiltInJITScriptPolicy"),
    ("StrataJITScriptMode", "LCBuiltInJITScriptMode"),
    ("StrataJIT", "LCBuiltInJIT"),
    ("strataJIT", "lcBuiltInJIT"),
    ("Strata JIT", "Built-in JIT"),
    ("Strata's", "LiveContainer's"),
    ("Strata ", "Built-in JIT "),
)
swift_files = [
    ("ShareExtension/StrataJITWorker.swift", "ShareExtension/LCBuiltInJITWorker.swift"),
    ("ShareExtension/StrataJITScriptSafety.swift", "ShareExtension/LCBuiltInJITScriptSafety.swift"),
    ("LiveProcess/StrataJITGuestGate.h", "LiveProcess/LCBuiltInJITGuestGate.h"),
    ("LiveProcess/StrataJITGuestGate.m", "LiveProcess/LCBuiltInJITGuestGate.m"),
    ("LiveContainerSwiftUI/Views/StrataPairingRecord.swift", "LiveContainerSwiftUI/Views/LCBuiltInJITPairingRecord.swift"),
    ("LiveContainerSwiftUI/Views/StrataJITHandoff.swift", "LiveContainerSwiftUI/Views/LCBuiltInJITHandoff.swift"),
    ("LiveContainerSwiftUI/Views/StrataJITScriptPolicy.swift", "LiveContainerSwiftUI/Views/LCBuiltInJITScriptPolicy.swift"),
]
for source_path, destination_path in swift_files:
    write_vendor_source(source_path, destination_path, base_replacements)

write_vendor_source(
    "LiveContainerSwiftUI/Views/StrataJITScriptSelection.swift",
    "LiveContainerSwiftUI/Views/LCBuiltInJITScriptSelection.swift",
    base_replacements + (("resolvedJITScript", "lcBuiltInJITResolvedScript"),),
)

write_vendor_source(
    "LiveContainerSwiftUI/Views/LiveBoardBuiltInJIT.swift",
    "LiveContainerSwiftUI/Views/LCBuiltInJIT.swift",
    base_replacements + (
        ("LiveBoardBuiltInJIT", "LCBuiltInJIT"),
        ("LiveBoardJITSession", "LCBuiltInJITSession"),
        ("strataCanDebug", "builtInJITCanDebug"),
        ("strataStartJITHelper", "startBuiltInJITHelper"),
        ("strataStopJITHelper", "stopBuiltInJITHelper"),
        ("StrataJITVPNActiveUntil", "LCBuiltInJITVPNActiveUntil"),
        ("StrataJITVPNOwnerPID", "LCBuiltInJITVPNOwnerPID"),
        ("StrataRevision", "LCBuiltInJITRevision"),
        ("StrataJITLastStatus", "LCBuiltInJITLastStatus"),
        ("StrataJITDeviceAddress", "LCBuiltInJITDeviceAddress"),
        ("StrataJITRemotePairPort", "LCBuiltInJITRemotePairPort"),
        ("Library/StrataJITGuest", "Library/LCBuiltInJITGuest"),
        ("Library/StrataJIT", "Library/LCBuiltInJIT"),
        ("StrataJIT/pairingFile.plist", "BuiltInJIT/pairingFile.plist"),
    ),
)

builtin_view = root / "LiveContainerSwiftUI/Views/LCBuiltInJIT.swift"
replace_once(
    builtin_view,
    "LCUtils.stopBuiltInJITHelper(helper)",
    "LCUtils.stopBuilt(inJITHelper: helper)",
    "use the Swift-imported Built-in JIT helper stop selector"
)
replace_once(
    builtin_view,
    "LCUtils.startBuiltInJITHelper(",
    "LCUtils.startBuilt(inJITHelper: ",
    "use the Swift-imported Built-in JIT helper start selector"
)
# Validate selector spellings immediately; validate the native presenter only
# after the launch integration below has actually been applied.
builtin_source = builtin_view.read_text()
if "LCUtils.startBuilt(inJITHelper:" not in builtin_source:
    raise SystemExit("Built-in JIT start selector was not Swift-renamed")
if "LCUtils.stopBuilt(inJITHelper:" not in builtin_source:
    raise SystemExit("Built-in JIT stop selector was not Swift-renamed")
replace_once(
    builtin_view,
    "import Foundation\nimport Combine",
    "import Foundation\nimport Combine\nimport Darwin",
    "import Darwin for host environment preflight"
)
replace_once(
    builtin_view,
    '''        guard #available(iOS 17.4, *) else { report("Built-in JIT requires iOS 17.4 or later."); return false }
        guard LCUtils.builtInJITCanDebug() else {''',
    '''        guard #available(iOS 17.4, *) else { report("Built-in JIT requires iOS 17.4 or later."); return false }
        guard getenv("LC_HOME_PATH") == nil else {
            report("Built-in JIT cannot run when this LiveContainer is itself hosted inside another container.")
            return false
        }
        guard LCUtils.builtInJITCanDebug() else {''',
    "disable helper launch when LiveContainer is itself hosted inside another container"
)
replace_once(
    builtin_view,
    'guard LCUtils.builtInJITCanDebug() else { report("This installation lacks debugging permission (get-task-allow). Re-sign using a compatible signing method."); return false }',
    'guard LCUtils.builtInJITCanDebug() else { report("LiveContainer is missing get-task-allow. Re-sign it with a compatible debugging profile."); return false }\n        if operation == "enable" && !LCUtils.builtInJITGuestCanDebug() { report("LiveProcess.appex is missing get-task-allow. Re-sign while keeping all extensions and using the same debugging profile."); return false }',
    "require debugger permission on both host and LiveProcess"
)

write_vendor_source(
    "ShareExtension/EXExtensionContextImplementationHook.m",
    "ShareExtension/EXExtensionContextImplementationHook.m",
    base_replacements,
)

# Include the upstream StikJIT implementation in the existing ShareExtension
# target. The helper is an embedded copy of this extension, not a second UI.
stikjit_swift = [
    "BundledScript.swift",
    "DDISession.swift",
    "DeveloperDiskImageService.swift",
    "EndpointProbe.swift",
    "IdeviceFFI.swift",
    "JITSession.swift",
    "ProcessInfo+TXM.swift",
    "ScriptRunner.swift",
    "StikJIT.swift",
    "StikJITError.swift",
    "SynchronousDDIDownloader.swift",
]
for name in stikjit_swift:
    write_vendor_source(
        f"ShareExtension/StikJIT/{name}",
        f"ShareExtension/StikJIT/{name}",
        base_replacements,
    )

# Ensure every StikJIT Swift source references the neutral LiveContainer name
# for the script-safety helper, even if a future upstream file changes its order.
for vendor_swift in (root / "ShareExtension/StikJIT").glob("*.swift"):
    source = vendor_swift.read_text()
    source = source.replace("StrataJITScriptSafety", "LCBuiltInJITScriptSafety")
    if "StrataJITScriptSafety" in source:
        raise SystemExit(f"Unrenamed Strata JIT script-safety reference in {vendor_swift}")
    vendor_swift.write_text(source)
    print(f"Verified Built-in JIT script-safety references: {vendor_swift.name}")

# BundledScript resolves these files from the helper extension's main bundle.
# Without universal.js the debugger can attach but the TXM/SPTM JIT bootstrap fails.
for name in ("universal.js", "legacy.js"):
    write_vendor_source(
        f"ShareExtension/{name}",
        f"ShareExtension/{name}",
    )

gate_source = root / "LiveProcess/LCBuiltInJITGuestGate.m"
gate_text = gate_source.read_text()
if "#import <math.h>" not in gate_text:
    gate_text = gate_text.replace("#import <unistd.h>", "#import <unistd.h>\n#import <math.h>")
    gate_source.write_text(gate_text)

live_main = root / "LiveProcess/main.m"
gate_header = root / "LiveProcess/LCBuiltInJITGuestGate.h"
gate_header_source = gate_header.read_text()
if "#define CS_DEBUGGED" not in gate_header_source:
    gate_header_source = gate_header_source.replace(
        "#import <Foundation/Foundation.h>",
        """#import <Foundation/Foundation.h>
#import <sys/types.h>
#import <stddef.h>

// Code-signing SPI declarations used by the guest debugger readiness gate.
// Keep these local because sys/codesign.h is not shipped in the iOS SDK.
#ifndef CS_DEBUGGED
#define CS_DEBUGGED 0x10000000
#endif
extern int csops(pid_t pid, unsigned int ops, void *useraddr, size_t usersize);"""
    )
    gate_header.write_text(gate_header_source)

# Some Xcode SDKs do not ship sys/codesign.h. Remove any inherited reference
# from the new gate/header or LiveProcess entrypoint; declarations live above.
for codesign_source in (
    live_main,
    gate_header,
    root / "LiveProcess/LCBuiltInJITGuestGate.m",
):
    source_text = codesign_source.read_text()
    source_text = source_text.replace("#import <sys/codesign.h>" + "\n", "")
    source_text = source_text.replace("#include <sys/codesign.h>" + "\n", "")
    codesign_source.write_text(source_text)

for source_path, destination_path in (
    ("Vendor/StikJIT/idevice/idevice.h", "Vendor/StikJIT/idevice/idevice.h"),
    ("Vendor/StikJIT/idevice/module.modulemap", "Vendor/StikJIT/idevice/module.modulemap"),
    ("Vendor/StikJIT/iokit/StikJITIOKit.h", "Vendor/StikJIT/iokit/StikJITIOKit.h"),
    ("Vendor/StikJIT/iokit/module.modulemap", "Vendor/StikJIT/iokit/module.modulemap"),
):
    write_vendor_source(source_path, destination_path)

# Restore the pinned C dependency and verify it before allowing Xcode to link it.
dependency_path = root / "Vendor/StikJIT/idevice/libidevice_ffi.a"
dependency_path.parent.mkdir(parents=True, exist_ok=True)
if not dependency_path.exists() or hashlib.sha256(dependency_path.read_bytes()).hexdigest() != IDEVICE_SHA256:
    print("Downloading the pinned StikJIT transport library…")
    request = urllib.request.Request(
        DEPENDENCY_URL,
        headers={"User-Agent": "LiveContainer-BuiltInJIT-Patcher"},
    )
    archive_bytes = download_with_retry(DEPENDENCY_URL, timeout=180)
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        binary = archive.read("Strata/Vendor/StikJIT/idevice/libidevice_ffi.a")
    if hashlib.sha256(binary).hexdigest() != IDEVICE_SHA256:
        raise SystemExit("StikJIT transport library checksum mismatch.")
    dependency_path.write_bytes(binary)
print("Verified StikJIT transport library SHA-256.")

# Host helper methods. The debugger helper is deliberately a separate app
# extension process; attaching to the host from itself deadlocks.
utils_header = root / "LiveContainerSwiftUI/Utilities/LCUtils.h"
replace_once(
    utils_header,
    "+ (void)launchMultitaskGuestApp:(NSString *)displayName completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler API_AVAILABLE(ios(16.0));",
    """+ (void)launchMultitaskGuestApp:(NSString *)displayName completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler API_AVAILABLE(ios(16.0));
+ (void)launchMultitaskGuestApp:(NSString *)displayName fullScreen:(BOOL)fullScreen waitForJIT:(BOOL)waitForJIT completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler;
+ (BOOL)builtInJITCanDebug;
+ (BOOL)builtInJITGuestCanDebug;
+ (NSObject * _Nullable)startBuiltInJITHelper:(NSDictionary *)payload error:(NSError **)error;
+ (void)stopBuiltInJITHelper:(NSObject *)helper;""",
    "declare Built-in JIT helper and fullscreen guest launch APIs",
)

utils_impl = root / "LiveContainerSwiftUI/Utilities/LCUtils.m"
source = utils_impl.read_text()
if "@import Security;" not in source and "#import <Security/Security.h>" not in source:
    source = source.replace("#import \"LiveContainerSwiftUI-Swift.h\"", "#import \"LiveContainerSwiftUI-Swift.h\"\n@import Security;")
if '#import "../../LiveContainer/FoundationPrivate.h"' not in source:
    source = source.replace('#import "LCUtils.h"\n', '#import "LCUtils.h"\n#import "../../LiveContainer/FoundationPrivate.h"\n')
if "#import <objc/message.h>" not in source:
    source = source.replace('#import "LCUtils.h"\n', '#import "LCUtils.h"\n#import <objc/message.h>\n')
utils_impl.write_text(source)

# The entitlement parser lives in the LiveContainer app target, not in the
# LiveContainerSwiftUI framework. Bridge to that host implementation at runtime
# so the framework never links against symbols from its containing app.
shared_header = root / "LiveContainer/LCSharedUtils.h"
replace_once(
    shared_header,
    "+ (NSString*) teamIdentifier;",
    "+ (BOOL)builtInJITGuestCanDebug;\n+ (NSString*) teamIdentifier;",
    "declare host-side LiveProcess entitlement inspection"
)
shared_impl = root / "LiveContainer/LCSharedUtils.m"
if '#import "LCMachOUtils.h"' not in shared_impl.read_text():
    replace_once(
        shared_impl,
        '#import "LCSharedUtils.h"\n',
        '#import "LCSharedUtils.h"\n#import "LCMachOUtils.h"\n',
        "import the host Mach-O entitlement parser"
    )
replace_once(
    shared_impl,
    "@implementation LCSharedUtils\n",
    """@implementation LCSharedUtils

+ (BOOL)builtInJITGuestCanDebug {
    NSString *guestPath = [NSBundle.mainBundle.builtInPlugInsPath stringByAppendingPathComponent:@"LiveProcess.appex"];
    NSBundle *guest = [NSBundle bundleWithPath:guestPath];
    NSString *xml = guest.executablePath ? getExecutableEntitlementXML(guest.executablePath) : nil;
    NSData *data = [xml dataUsingEncoding:NSUTF8StringEncoding];
    NSDictionary *entitlements = data ? [NSPropertyListSerialization propertyListWithData:data options:0 format:nil error:nil] : nil;
    return [entitlements[@"get-task-allow"] boolValue];
}
""",
    "inspect LiveProcess debugger entitlement in the host app target"
)
replace_once(
    utils_impl,
    """+ (void)launchMultitaskGuestApp:(NSString *)displayName completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler {
    if(!self.liveProcessBundleIdentifier) {
        NSError *error = [NSError errorWithDomain:displayName code:2 userInfo:@{NSLocalizedDescriptionKey: @"LiveProcess extension not found. Please reinstall LiveContainer and select Keep Extensions"}];
        if (completionHandler) completionHandler(nil, error);
        return;
    }
    
    NSUserDefaults *lcUserDefaults = NSUserDefaults.standardUserDefaults;
    NSString* bundleId = [lcUserDefaults stringForKey:@"selected"];
    NSString* dataUUID = [lcUserDefaults stringForKey:@"selectedContainer"];
    
    [lcUserDefaults removeObjectForKey:@"selected"];
    [lcUserDefaults removeObjectForKey:@"selectedContainer"];
    
    dispatch_async(dispatch_get_main_queue(), ^{
        if (@available(iOS 16.1, *)) {
            if(UIApplication.sharedApplication.supportsMultipleScenes && [NSUserDefaults.lcSharedDefaults integerForKey:@"LCMultitaskMode"] == 1) {
                [MultitaskWindowManager openAppWindowWithDisplayName:displayName dataUUID:dataUUID bundleId:bundleId pidCallback:completionHandler];
                MultitaskDockManager *dock = [MultitaskDockManager shared];
                [dock addRunningApp:displayName appUUID:dataUUID view:nil];
                return;
            }
        }
        
        UIViewController *rootVC = ((UIWindowScene *)UIApplication.sharedApplication.connectedScenes.anyObject).keyWindow.rootViewController;
        DecoratedAppSceneViewController *launcherView = [[DecoratedAppSceneViewController alloc] initWindowName:displayName bundleId:bundleId dataUUID:dataUUID rootVC:rootVC];
        // Wire PID callback
        launcherView.pidAvailableHandler = completionHandler;
        launcherView.view.autoresizingMask = UIViewAutoresizingFlexibleTopMargin | UIViewAutoresizingFlexibleLeftMargin | UIViewAutoresizingFlexibleRightMargin | UIViewAutoresizingFlexibleBottomMargin;
        launcherView.view.center = rootVC.view.center;
    });
}""",
    """+ (void)launchMultitaskGuestApp:(NSString *)displayName completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler {
    [self launchMultitaskGuestApp:displayName fullScreen:NO waitForJIT:NO completionHandler:completionHandler];
}

+ (void)launchMultitaskGuestApp:(NSString *)displayName fullScreen:(BOOL)fullScreen waitForJIT:(BOOL)waitForJIT completionHandler:(void (^)(NSNumber *pid, NSError *error))completionHandler {
    if (waitForJIT) {
        if (@available(iOS 17.4, *)) {
        } else {
            NSError *error = [NSError errorWithDomain:@"BuiltInJIT" code:1 userInfo:@{NSLocalizedDescriptionKey:@"Built-in JIT requires iOS 17.4 or later."}];
            if (completionHandler) completionHandler(nil, error);
            return;
        }
    }
    if(!self.liveProcessBundleIdentifier) {
        NSError *error = [NSError errorWithDomain:displayName code:2 userInfo:@{NSLocalizedDescriptionKey: @"LiveProcess extension not found. Please reinstall LiveContainer and select Keep Extensions"}];
        if (completionHandler) completionHandler(nil, error);
        return;
    }

    NSUserDefaults *lcUserDefaults = NSUserDefaults.standardUserDefaults;
    NSString* bundleId = [lcUserDefaults stringForKey:@"selected"];
    NSString* dataUUID = [lcUserDefaults stringForKey:@"selectedContainer"];
    [lcUserDefaults removeObjectForKey:@"selected"];
    [lcUserDefaults removeObjectForKey:@"selectedContainer"];

    dispatch_async(dispatch_get_main_queue(), ^{
        // All supported apps use the same virtual guest window so the iOS 27
        // switcher can snapshot and close every running app consistently.

        UIWindowScene *scene = nil;
        for (UIScene *candidate in UIApplication.sharedApplication.connectedScenes) {
            if ([candidate isKindOfClass:UIWindowScene.class] && candidate.activationState == UISceneActivationStateForegroundActive) {
                scene = (UIWindowScene *)candidate;
                break;
            }
        }
        UIViewController *rootVC = scene.keyWindow.rootViewController;
        if (!rootVC) {
            NSError *error = [NSError errorWithDomain:@"BuiltInJIT" code:2 userInfo:@{NSLocalizedDescriptionKey:@"The LiveContainer home window is unavailable."}];
            if (completionHandler) completionHandler(nil, error);
            return;
        }
        DecoratedAppSceneViewController *launcherView = nil;
        if (@available(iOS 17.4, *)) {
            launcherView = [[DecoratedAppSceneViewController alloc]
                initWindowName:displayName
                bundleId:bundleId
                dataUUID:dataUUID
                rootVC:rootVC
                fullScreen:(fullScreen || waitForJIT)
                waitForJIT:waitForJIT];
        } else {
            launcherView = [[DecoratedAppSceneViewController alloc]
                initWindowName:displayName
                bundleId:bundleId
                dataUUID:dataUUID
                rootVC:rootVC];
        }
        if (!launcherView) {
            NSError *error = [NSError errorWithDomain:@"BuiltInJIT" code:3 userInfo:@{NSLocalizedDescriptionKey:@"The guest window could not be created."}];
            if (completionHandler) completionHandler(nil, error);
            return;
        }
        launcherView.pidAvailableHandler = completionHandler;
        launcherView.view.autoresizingMask = UIViewAutoresizingFlexibleTopMargin | UIViewAutoresizingFlexibleLeftMargin | UIViewAutoresizingFlexibleRightMargin | UIViewAutoresizingFlexibleBottomMargin;
        launcherView.view.center = rootVC.view.center;
    });
}

+ (BOOL)builtInJITCanDebug {
    void *task = SecTaskCreateFromSelf(NULL);
    if (!task) return NO;
    CFTypeRef value = SecTaskCopyValueForEntitlement(task, CFSTR("get-task-allow"), NULL);
    BOOL allowed = value && CFEqual(value, kCFBooleanTrue);
    if (value) CFRelease(value);
    CFRelease(task);
    return allowed;
}

+ (BOOL)builtInJITGuestCanDebug {
    Class sharedUtils = NSClassFromString(@"LCSharedUtils");
    SEL selector = NSSelectorFromString(@"builtInJITGuestCanDebug");
    if (!sharedUtils || ![sharedUtils respondsToSelector:selector]) return NO;
    BOOL (*send)(id, SEL) = (BOOL (*)(id, SEL))objc_msgSend;
    return send(sharedUtils, selector);
}

+ (NSObject *)startBuiltInJITHelper:(NSDictionary *)payload error:(NSError **)error {
    NSExtension *extension = [NSExtension extensionWithIdentifier:[NSBundle.mainBundle.bundleIdentifier stringByAppendingString:@".JITHelper"] error:error];
    if (!extension) return nil;
    NSExtensionItem *item = [NSExtensionItem new];
    item.userInfo = payload;
    [extension beginExtensionRequestWithInputItems:@[item] completion:^(NSUUID *request) {}];
    return extension;
}

+ (void)stopBuiltInJITHelper:(NSObject *)helper {
    [(NSExtension *)helper _kill:0];
}""",
    "add a separate-process Built-in JIT helper launch path",
)

# Add a wait-for-JIT initializer without changing the existing launch path.
scene_header = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.h"
replace_once(
    scene_header,
    "- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate;",
    """- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate;
- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate waitForJIT:(BOOL)waitForJIT;""",
    "declare the guest JIT handshake initializer",
)

decor_header = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.h"
replace_once(
    decor_header,
    "- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC;",
    """- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC;
- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC fullScreen:(BOOL)fullScreen waitForJIT:(BOOL)waitForJIT API_AVAILABLE(ios(17.4));""",
    "declare the fullscreen Built-in JIT guest initializer",
)

decor_impl = root / "LiveContainerSwiftUI/MultitaskSupport/DecoratedAppSceneViewController.m"
replace_once(
    decor_impl,
    """- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC {
    self = [super initWithNibName:nil bundle:nil];""",
    """- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC {
    return [self initWindowName:windowName bundleId:bundleId dataUUID:dataUUID rootVC:rootVC fullScreen:NO waitForJIT:NO];
}

- (instancetype)initWindowName:(NSString*)windowName bundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID rootVC:(UIViewController*)rootVC fullScreen:(BOOL)fullScreen waitForJIT:(BOOL)waitForJIT {
    self = [super initWithNibName:nil bundle:nil];""",
    "add a JIT-aware decorated guest initializer",
)
decorated_source = decor_impl.read_text()
original_maximize = '_isMaximized = [NSUserDefaults.lcUserDefaults boolForKey:@"LCLaunchMultitaskMaximized"];'
if original_maximize in decorated_source:
    decorated_source = decorated_source.replace(
        original_maximize,
        '_isMaximized = fullScreen || [NSUserDefaults.lcUserDefaults boolForKey:@"LCLaunchMultitaskMaximized"];',
        1,
    )
    decor_impl.write_text(decorated_source)
    print("Patched present Built-in JIT guests fullscreen")
elif '_isMaximized = YES;' in decorated_source:
    # The iOS 27 switcher patch already makes all guest windows fullscreen.
    print("Built-in JIT guest already fullscreen from the iOS 27 multitasking patch")
else:
    raise SystemExit("Cannot find the guest-window fullscreen configuration.")
replace_once(
    decor_impl,
    '_appSceneVC = [[AppSceneViewController alloc] initWithBundleId:bundleId dataUUID:dataUUID delegate:self];',
    '_appSceneVC = [[AppSceneViewController alloc] initWithBundleId:bundleId dataUUID:dataUUID delegate:self waitForJIT:waitForJIT];',
    "pass the JIT wait request to the guest process",
)

scene_impl = root / "LiveContainerSwiftUI/MultitaskSupport/AppSceneViewController.m"
replace_once(
    scene_impl,
    '#import "UIKitPrivate+MultitaskSupport.h"',
    '#import "UIKitPrivate+MultitaskSupport.h"\n#import "../../LiveProcess/LCBuiltInJITGuestGate.h"\n#import <signal.h>',
    "import the guest-side Built-in JIT gate",
)
replace_once(
    scene_impl,
    """@property int resizeDebounceToken;
@property CFTimeInterval lastResizeRequestTime;""",
    """@property int resizeDebounceToken;
@property(nonatomic) NSString *lcBuiltInJITToken;
@property(nonatomic) NSURL *lcBuiltInJITRecordURL;
@property CFTimeInterval lastResizeRequestTime;""",
    "store the guest JIT correlation token",
)
replace_once(
    scene_impl,
    """- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate {
    self = [super initWithNibName:nil bundle:nil];""",
    """- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate {
    return [self initWithBundleId:bundleId dataUUID:dataUUID delegate:delegate waitForJIT:NO];
}

- (instancetype)initWithBundleId:(NSString*)bundleId dataUUID:(NSString*)dataUUID delegate:(id<AppSceneViewControllerDelegate>)delegate waitForJIT:(BOOL)waitForJIT {
    self = [super initWithNibName:nil bundle:nil];""",
    "add a JIT-aware guest scene initializer",
)
replace_once(
    scene_impl,
    """    NSMutableDictionary *userInfo = @{
        @"hostUrlScheme": NSUserDefaults.lcAppUrlScheme,
        @"selected": _bundleId,
        @"selectedContainer": _dataUUID,
        @"bookmarks": bookmarks,
        @"lcHomePath": NSHomeDirectory(),
    }.mutableCopy;""",
    """    NSMutableDictionary *userInfo = @{
        @"hostUrlScheme": NSUserDefaults.lcAppUrlScheme,
        @"selected": _bundleId,
        @"selectedContainer": _dataUUID,
        @"bookmarks": bookmarks,
        @"lcHomePath": NSHomeDirectory(),
    }.mutableCopy;

    if (waitForJIT) {
        if (@available(iOS 17.4, *)) {
            NSString *group = LCSharedUtils.appGroupID;
            NSURL *groupRoot = group ? [NSFileManager.defaultManager containerURLForSecurityApplicationGroupIdentifier:group] : nil;
            if (!groupRoot) {
                [delegate appSceneVC:self didInitializeWithError:[NSError errorWithDomain:@"BuiltInJIT" code:4 userInfo:@{NSLocalizedDescriptionKey:@"The LiveContainer shared container is unavailable."}]];
                return nil;
            }
            self.lcBuiltInJITToken = NSUUID.UUID.UUIDString;
            self.lcBuiltInJITRecordURL = [[groupRoot URLByAppendingPathComponent:@"Library/LCBuiltInJITGuest" isDirectory:YES] URLByAppendingPathComponent:[self.lcBuiltInJITToken stringByAppendingPathExtension:@"json"]];
            userInfo[@"lcBuiltInJITToken"] = self.lcBuiltInJITToken;
            userInfo[@"lcBuiltInJITGroup"] = group;
        } else {
            [delegate appSceneVC:self didInitializeWithError:[NSError errorWithDomain:@"BuiltInJIT" code:5 userInfo:@{NSLocalizedDescriptionKey:@"Built-in JIT requires iOS 17.4 or later."}]];
            return nil;
        }
    }""",
    "send a per-launch JIT token to LiveProcess",
)
replace_once(
    scene_impl,
    """    [_extension setRequestCancellationBlock:^(NSUUID *uuid, NSError *error) {
        [weakSelf appTerminationCleanUp];
        [weakSelf.delegate appSceneVC:weakSelf didInitializeWithError:error];
    }];
    [_extension setRequestInterruptionBlock:^(NSUUID *uuid) {
        [weakSelf appTerminationCleanUp];
    }];""",
    """    [_extension setRequestCancellationBlock:^(NSUUID *uuid, NSError *error) {
        [weakSelf recordLCBuiltInJITFailure:error.localizedDescription ?: @"Guest extension cancelled."];
        [weakSelf appTerminationCleanUp];
        [weakSelf.delegate appSceneVC:weakSelf didInitializeWithError:error];
    }];
    [_extension setRequestInterruptionBlock:^(NSUUID *uuid) {
        [weakSelf recordLCBuiltInJITFailure:@"Guest extension interrupted during JIT startup."];
        [weakSelf appTerminationCleanUp];
        if (weakSelf.lcBuiltInJITToken) {
            [weakSelf.delegate appSceneVC:weakSelf didInitializeWithError:[NSError errorWithDomain:@"BuiltInJIT" code:6 userInfo:@{NSLocalizedDescriptionKey:@"Guest extension was interrupted during JIT startup."}]];
        }
    }];""",
    "record guest interruption and cancellation during JIT startup",
)
replace_once(
    scene_impl,
    """            self.pid = [self.extension pidForRequestIdentifier:self.identifier];
            [delegate appSceneVC:self didInitializeWithError:nil];
            dispatch_async(dispatch_get_main_queue(), ^{
                [self setUpAppPresenter];
            });""",
    """            self.pid = [self.extension pidForRequestIdentifier:self.identifier];
            dispatch_async(dispatch_get_main_queue(), ^{
                if (self.lcBuiltInJITToken) {
                    [self awaitLCBuiltInJITGuestUntil:NSProcessInfo.processInfo.systemUptime + 15.0];
                } else {
                    [delegate appSceneVC:self didInitializeWithError:nil];
                    [self setUpAppPresenter];
                }
            });""",
    "wait for guest acknowledgement before launching the JIT helper",
)

# Insert the guest handshake methods before scene presentation.
replace_once(
    scene_impl,
    """- (void)setUpAppPresenter {""",
    """- (void)recordLCBuiltInJITFailure:(NSString *)message {
    if (!self.lcBuiltInJITRecordURL) return;
    NSDictionary *record = @{
        @"token": self.lcBuiltInJITToken ?: @"",
        @"pid": @(self.pid),
        @"stage": @"failed",
        @"message": message,
        @"timestamp": @([NSDate.date timeIntervalSince1970])
    };
    NSData *data = [NSJSONSerialization dataWithJSONObject:record options:0 error:nil];
    if (!data) return;
    [NSFileManager.defaultManager createDirectoryAtURL:self.lcBuiltInJITRecordURL.URLByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
    [data writeToURL:self.lcBuiltInJITRecordURL options:NSDataWritingAtomic error:nil];
    if (self.pid > 0) {
        NSURL *pidURL = [[self.lcBuiltInJITRecordURL URLByDeletingLastPathComponent] URLByAppendingPathComponent:[NSString stringWithFormat:@"%d.json", self.pid]];
        [data writeToURL:pidURL options:NSDataWritingAtomic error:nil];
    }
}

- (void)awaitLCBuiltInJITGuestUntil:(NSTimeInterval)deadline {
    if (self.isAppTerminationCleanUpCalled) return;
    NSData *data = [NSData dataWithContentsOfURL:self.lcBuiltInJITRecordURL];
    NSDictionary *record = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
    int guestPID = [record[@"pid"] intValue];
    if ([record[@"token"] isEqual:self.lcBuiltInJITToken] && guestPID > 0 && guestPID == self.pid && [record[@"stage"] isEqual:@"waiting"]) {
        [self.delegate appSceneVC:self didInitializeWithError:nil];
        [self awaitLCBuiltInJITAttachmentUntil:NSProcessInfo.processInfo.systemUptime + 360.0];
        return;
    }
    if ([record[@"stage"] isEqual:@"failed"] || self.isAppTerminationCleanUpCalled || NSProcessInfo.processInfo.systemUptime >= deadline) {
        [self.extension _kill:SIGTERM];
        NSString *message = record[@"message"] ?: @"Guest did not acknowledge the Built-in JIT startup request.";
        [self.delegate appSceneVC:self didInitializeWithError:[NSError errorWithDomain:@"BuiltInJIT" code:7 userInfo:@{NSLocalizedDescriptionKey:message}]];
        return;
    }
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
        [self awaitLCBuiltInJITGuestUntil:deadline];
    });
}

- (void)awaitLCBuiltInJITAttachmentUntil:(NSTimeInterval)deadline {
    if (self.isAppTerminationCleanUpCalled) return;
    NSData *data = [NSData dataWithContentsOfURL:self.lcBuiltInJITRecordURL];
    NSDictionary *record = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
    if ([record[@"token"] isEqual:self.lcBuiltInJITToken] && [record[@"stage"] isEqual:@"attached"]) {
        [self setUpAppPresenter];
        return;
    }
    if ([record[@"stage"] isEqual:@"failed"] || NSProcessInfo.processInfo.systemUptime >= deadline) {
        [self.extension _kill:SIGTERM];
        [self recordLCBuiltInJITFailure:record[@"message"] ?: @"Built-in JIT attachment timed out."];
        [self appTerminationCleanUp];
        return;
    }
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
        [self awaitLCBuiltInJITAttachmentUntil:deadline];
    });
}

- (void)setUpAppPresenter {""",
    "add guest acknowledgement and debugger-attachment polling",
)

# Add the gate to the LiveProcess extension before the guest runtime is loaded.
replace_once(
    live_main,
    '#import "../LiveContainer/LCSharedUtils.h"',
    '#import "../LiveContainer/LCSharedUtils.h"\n#import "LCBuiltInJITGuestGate.h"',
    "import the guest debugger gate and CS_DEBUGGED flag",
)
replace_once(
    live_main,
    """    
    return LiveContainerMain(argc, argv);
}""",
    """    
    NSString *jitToken = appInfo[@"lcBuiltInJITToken"];
    if (jitToken) {
        NSString *group = appInfo[@"lcBuiltInJITGroup"];
        NSURL *groupRoot = group ? [NSFileManager.defaultManager containerURLForSecurityApplicationGroupIdentifier:group] : nil;
        NSError *gateError = LCWaitForBuiltInJITDebugger(jitToken, groupRoot, 360, ^BOOL(NSError **error) {
            unsigned int flags = 0;
            if (csops(getpid(), 0, &flags, sizeof(flags)) != 0) {
                *error = [NSError errorWithDomain:@"BuiltInJIT" code:8 userInfo:@{NSLocalizedDescriptionKey:@"Cannot inspect guest debugger status."}];
                return NO;
            }
            return (flags & CS_DEBUGGED) != 0;
        });
        if (gateError) {
            [LiveProcessHandler.extensionContext cancelRequestWithError:gateError];
            return 1;
        }
    }
    return LiveContainerMain(argc, argv);
}""",
    "pause the guest until the separate debugger helper attaches",
)

model = root / "LiveContainerSwiftUI/Models/LCAppModel.swift"
replace_once(
    model,
    """        if jitNeeded {
            if multitask, #available(iOS 17.4, *) {
                try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                    LCUtils.launchMultitaskGuestApp(appInfo.displayName()) { pidNumber, error in""",
    """        let builtInJIT = jitNeeded && LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue
        if builtInJIT {
            guard #available(iOS 17.4, *) else { throw "Built-in JIT requires iOS 17.4 or later." }
            guard classicMode == 0 else { throw "Built-in JIT requires normal compatibility mode. Turn off Classic Mode for this app." }
            guard LCUtils.builtInJITCanDebug() else { throw "LiveContainer is missing get-task-allow. Re-sign it with a compatible debugging profile." }
             guard LCUtils.builtInJITGuestCanDebug() else { throw "LiveProcess.appex is missing get-task-allow. Re-sign while keeping all extensions and using the same debugging profile." }
        }
        if jitNeeded {
            if (multitask == true || builtInJIT), #available(iOS 17.4, *) {
                try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                    LCUtils.launchMultitaskGuestApp(appInfo.displayName(), fullScreen: builtInJIT, waitForJIT: builtInJIT) { pidNumber, error in""",
    "route Built-in JIT launches through the fullscreen guest process",
)
replace_once(
    model,
    """                            if let scriptData = self.jitLaunchScriptJs, !scriptData.isEmpty {
                                await self.delegate?.jitLaunch(withPID: pidNumber.intValue, withScript: scriptData, appName: self.appInfo.displayName())
                            } else {
                                await self.delegate?.jitLaunch(withPID: pidNumber.intValue, withScript: nil, appName: self.appInfo.displayName())
                            }""",
    """                            let scriptData = builtInJIT ? self.lcBuiltInJITResolvedScript : self.jitLaunchScriptJs
                            await self.delegate?.jitLaunch(withPID: pidNumber.intValue, withScript: scriptData, appName: self.appInfo.displayName())""",
    "use the app's compatible Built-in JIT script policy",
)

# The JIT method is selectable in the existing settings. Setup remains an ordinary
# Settings page and does not create another home screen or application list.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    "    case StosDebugLC = 6",
    "    case StosDebugLC = 6\n    case BuiltIn = 7",
    "add the Built-in JIT provider",
)
replace_once(
    settings,
    '        case .StikJIT: "StikDebug"',
    '        case .BuiltIn: "Built-in JIT"\n        case .StikJIT: "StikDebug"',
    "show the provider as Built-in JIT without Strata branding",
)
replace_once(
    settings,
    """                    } label: {
                        Text("lc.settings.jitEnabler".loc)
                    }

                } header: {""",
    """                    } label: {
                        Text("lc.settings.jitEnabler".loc)
                    }
                    if JITEnabler == .BuiltIn {
                        if #available(iOS 17.4, *) {
                            NavigationLink {
                                LCBuiltInJITSetup()
                            } label: {
                                Label("Built-in JIT Setup", systemImage: "network")
                            }
                        } else {
                            Text("Built-in JIT requires iOS 17.4 or later.")
                                .foregroundStyle(.secondary)
                        }
                    }

                } header: {""",
    "add Built-in JIT pairing and connection settings",
)

# Explicitly import Darwin for kill(2)/SIGKILL in the JIT cancellation path.
replace_once(
    root / "LiveContainerSwiftUI/Views/AppList/LCAppListOperations.swift",
    "import UIKit",
    "import UIKit\nimport Darwin",
    "import Darwin for stopping an abandoned JIT guest process",
)

# Add the Built-in JIT path to the PID-based launcher. It waits for the helper
# attachment before allowing AppSceneViewController to present the guest UI.
# Reuse the stock native JIT progress sheet for the Built-in JIT PID handshake.
prompts = root / "LiveContainerSwiftUI/Views/AppList/LCAppListPrompts.swift"
replace_once(
    prompts,
    "private final class LCJITLogController: UIViewController, UIAdaptivePresentationControllerDelegate {",
    "final class LCJITLogController: UIViewController, UIAdaptivePresentationControllerDelegate {",
    "make the existing JIT progress controller reusable by the Built-in JIT launcher"
)
replace_once(
    prompts,
    """    var completion: CheckedContinuation<Bool, Never>?
    private let textView = UITextView()""",
    """    var completion: CheckedContinuation<Bool, Never>?
    var showsLaunchNow = true
    private let textView = UITextView()""",
    "allow Built-in JIT to hide the early-launch action"
)
replace_once(
    prompts,
    """        navigationItem.rightBarButtonItem = UIBarButtonItem(title: "lc.appBanner.jitLaunchNow".loc, primaryAction: UIAction { [weak self] _ in
            self?.finish(true)
        })""",
    """        if showsLaunchNow {
            navigationItem.rightBarButtonItem = UIBarButtonItem(title: "lc.appBanner.jitLaunchNow".loc, primaryAction: UIAction { [weak self] _ in
                self?.finish(true)
            })
        }""",
    "hide early launch action while Built-in JIT waits for debugger attachment"
)
replace_once(
    prompts,
    "    private func finish(_ launch: Bool) {",
    "    func finish(_ launch: Bool) {",
    "expose completion of the native JIT progress sheet to the Built-in JIT launcher"
)

replace_once(
    root / "LiveContainerSwiftUI/Views/AppList/LCAppListOperations.swift",
    """    func jitLaunch(withPID pid: Int, withScript script: String? = nil, appName: String) async {
        await MainActor.run {""",
    """    func jitLaunch(withPID pid: Int, withScript script: String? = nil, appName: String) async {
        if LCUtils.appGroupUserDefault.integer(forKey: "LCJITEnablerType") == JITEnablerType.BuiltIn.rawValue {
            let session = LCBuiltInJITSession.shared
            let presenter = promptPresenter
            guard presenter.viewIfLoaded?.window != nil, presenter.presentedViewController == nil else {
                kill(Int32(pid), SIGKILL)
                showError("Close the current LiveContainer prompt and try Built-in JIT again.")
                return
            }

            let log = LCJITLogController()
            log.showsLaunchNow = false
            let navigation = UINavigationController(rootViewController: log)
            navigation.presentationController?.delegate = log
            sharedModel.isJITModalOpen = true
            var guestAttached = false
            var didStartSession = false
            var startError: String?

            let completed = await withCheckedContinuation { continuation in
                log.completion = continuation
                presenter.present(navigation, animated: true) {
                    let started = session.startLaunch(
                        pid: Int32(pid),
                        script: script,
                        onGuestAttached: {
                            guestAttached = true
                            log.append("Debugger attached. Opening the app.")
                            log.finish(true)
                        },
                        progress: { message in
                            log.append(message)
                        },
                        completion: { success in
                            if !guestAttached {
                                log.finish(success)
                            }
                        }
                    )
                    didStartSession = started
                    if !started {
                        startError = "Another Built-in JIT operation is already running."
                        log.append(startError!)
                        log.finish(false)
                    }
                }
            }
            sharedModel.isJITModalOpen = false
            if !completed {
                if didStartSession {
                    session.cancel()
                }
                kill(Int32(pid), SIGKILL)
                if let startError {
                    showError(startError)
                }
            }
            return
        }
        await MainActor.run {""",
    "start the Built-in JIT helper in the existing native progress sheet"
)

# Validate the final patched launch body, not the untouched upstream source.
operations_source = (root / "LiveContainerSwiftUI/Views/AppList/LCAppListOperations.swift").read_text()
jit_launch_start = operations_source.index("func jitLaunch(withPID pid:")
jit_launch_end = operations_source.index("\n    func handleURL(", jit_launch_start)
jit_launch_body = operations_source[jit_launch_start:jit_launch_end]
for stale_name in ("jitAlert", "errorInfo", "errorShow"):
    if stale_name in jit_launch_body:
        raise SystemExit(f"Stale Built-in JIT launch reference remains: {stale_name}")
if "promptPresenter" not in jit_launch_body or "showError(" not in jit_launch_body:
    raise SystemExit("Built-in JIT launch is not wired to the native progress presenter")
print("PASS: Built-in JIT Swift selectors and native launch presenter")

# Add the helper builder. It clones the already-built ShareExtension but makes
# the clone a headless JIT app extension with its own bundle identifier.
embed_script = root / "Scripts/embed-builtin-jit-helper.py"
embed_script.parent.mkdir(parents=True, exist_ok=True)
embed_script.write_text(r'''#!/usr/bin/env python3
"""Embed a headless Built-in JIT helper by cloning ShareExtension.appex."""
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: embed-builtin-jit-helper.py <LiveContainer.app>")
app = Path(sys.argv[1]).resolve()
source = app / "PlugIns/ShareExtension.appex"
target = app / "PlugIns/BuiltInJITHelper.appex"
if not source.is_dir():
    raise SystemExit("ShareExtension must be built before embedding the Built-in JIT helper.")
if target.exists():
    shutil.rmtree(target)
shutil.copytree(source, target, symlinks=True)
info_path = target / "Info.plist"
info = plistlib.loads(info_path.read_bytes())
main_info = plistlib.loads((app / "Info.plist").read_bytes())
info["CFBundleIdentifier"] = main_info["CFBundleIdentifier"] + ".JITHelper"
info["CFBundleDisplayName"] = "Built-in JIT Helper"
info["MinimumOSVersion"] = "17.4"
info["NSExtension"] = {
    "NSExtensionPointIdentifier": "com.apple.ar.viewer",
    "NSExtensionPrincipalClass": "LCBuiltInJITRequestHandler",
    "NSExtensionAttributes": {"NSExtensionActivationRule": "FALSEPREDICATE"},
    "NSExtensionContextClass": "NSExtensionContext",
    "NSExtensionContextHostClass": "NSExtensionContext",
}
info["NSLocalNetworkUsageDescription"] = "Connect to the configured local VPN endpoint to enable JIT."
info_path.write_bytes(plistlib.dumps(info))
identity = os.environ.get("EXPANDED_CODE_SIGN_IDENTITY", "-")
if os.environ.get("CODE_SIGNING_ALLOWED") == "YES":
    subprocess.run(["codesign", "--force", "--sign", identity or "-", "--preserve-metadata=entitlements", str(target)], check=True)
else:
    print("Leaving the helper unsigned for the final IPA signing step.")
print("Embedded Built-in JIT helper extension.")
''')

# Minimal Settings view; it exposes only pairing, connection and preparation.
setup = root / "LiveContainerSwiftUI/Views/LCBuiltInJITSetup.swift"
setup.write_text(r'''import SwiftUI
import UniformTypeIdentifiers

@available(iOS 17.4, *)
struct LCBuiltInJITSetup: View {
    @Environment(\.dismiss) private var dismiss
    @AppStorage("LCBuiltInJITDeviceAddress", store: LCUtils.appGroupUserDefault) private var deviceAddress = "10.7.0.1"
    @AppStorage("LCBuiltInJITRemotePairPort", store: LCUtils.appGroupUserDefault) private var remotePairPort = "49152"
    @ObservedObject private var session = LCBuiltInJITSession.shared
    @State private var importing = false
    @State private var hasPairing = FileManager.default.fileExists(atPath: LCBuiltInJIT.pairingURL.path)

    var body: some View {
        NavigationView {
            Form {
                Section("Pairing") {
                    Label(hasPairing ? "Remote pairing file imported" : "Remote pairing file required",
                          systemImage: hasPairing ? "checkmark.circle.fill" : "doc.badge.plus")
                    Button(hasPairing ? "Replace pairing file" : "Import remote pairing file") {
                        importing = true
                    }
                    if hasPairing {
                        Button("Remove pairing file", role: .destructive) {
                            do {
                                try FileManager.default.removeItem(at: LCBuiltInJIT.pairingURL)
                                hasPairing = false
                                session.message = "Pairing file removed."
                            } catch {
                                session.message = error.localizedDescription
                            }
                        }
                    }
                    Label(LCUtils.builtInJITCanDebug() ? "LiveContainer debugging permission available" : "LiveContainer debugging permission missing",
                          systemImage: LCUtils.builtInJITCanDebug() ? "checkmark.shield" : "exclamationmark.shield")
                    Label(LCUtils.builtInJITGuestCanDebug() ? "LiveProcess debugging permission available" : "LiveProcess debugging permission missing",
                          systemImage: LCUtils.builtInJITGuestCanDebug() ? "checkmark.shield" : "exclamationmark.shield")
                    Text("Built-in JIT requires iOS 17.4 or later, Developer Mode, a remote pairing file, Wi-Fi and your configured VPN connection. Both LiveContainer and LiveProcess must be signed with get-task-allow.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Section("Device connection") {
                    TextField("Device IP address", text: $deviceAddress)
                        .keyboardType(.decimalPad).autocorrectionDisabled()
                    TextField("Remote pairing port", text: $remotePairPort)
                        .keyboardType(.numberPad)
                    Text("Use the device endpoint and RemotePair port shown by your VPN/provider. The defaults are 10.7.0.1 and 49152.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Section("Device preparation") {
                    Button("Prepare device") { session.start("prepare") }
                        .disabled(session.busy || !hasPairing)
                    Button("Reset developer disk image cache", role: .destructive) {
                        session.start("reset")
                    }.disabled(session.busy || !hasPairing)
                    if session.busy {
                        ProgressView("Working…")
                        Button("Cancel", role: .cancel) { session.cancel() }
                    }
                    if let success = session.success {
                        Label(success ? "Completed" : "Could not complete",
                              systemImage: success ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                            .foregroundStyle(success ? .green : .orange)
                    }
                    if !session.message.isEmpty {
                        Text(session.message).font(.footnote).textSelection(.enabled)
                    }
                }
                Section("App compatibility") {
                    Text("On devices with TXM/SPTM enabled, apps need a compatible JIT script. LiveContainer uses the script already configured for that app; it will not substitute an unverified script.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Built-in JIT")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
            .fileImporter(isPresented: $importing, allowedContentTypes: [.data]) { result in
                do {
                    try LCBuiltInJIT.importPairing(result.get())
                    hasPairing = true
                    session.message = "Remote pairing file imported."
                } catch {
                    session.message = error.localizedDescription
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}
''')

# ShareExtension links the StikJIT C transport library only in its own process.
share_xcconfig = root / "xcconfigs/ShareExtension.xcconfig"
share_xcconfig.write_text('''#include "Global.xcconfig"

PRODUCT_BUNDLE_IDENTIFIER = $(LIVECONTAINER_BUNDLE_IDENTIFIER).ShareExtension

SWIFT_INCLUDE_PATHS = $(inherited) $(SRCROOT)/Vendor/StikJIT/idevice $(SRCROOT)/Vendor/StikJIT/iokit
HEADER_SEARCH_PATHS = $(inherited) $(SRCROOT)/Vendor/StikJIT/idevice $(SRCROOT)/Vendor/StikJIT/iokit
LIBRARY_SEARCH_PATHS = $(inherited) $(SRCROOT)/Vendor/StikJIT/idevice
OTHER_LDFLAGS = $(inherited) -lidevice_ffi -Wl,-hidden-lidevice_ffi -framework JavaScriptCore -framework Network -framework Security -framework CFNetwork -framework SystemConfiguration -framework IOKit
''')

# The upstream target-level OTHER_LDFLAGS = "" overrides the xcconfig. Preserve
# the inherited xcconfig flags for both ShareExtension configurations so the
# pinned StikJIT transport archive and its required system frameworks are linked.
project_file = root / "LiveContainer.xcodeproj/project.pbxproj"
project_source = project_file.read_text()
for config_id, config_name in (
    ("17E23DEB2F443A9300C55733", "Debug"),
    ("17E23DEC2F443A9300C55733", "Release"),
):
    token = f"{config_id} /* {config_name} */ = {{"
    if project_source.count(token) != 1:
        raise SystemExit(f"Could not locate the ShareExtension {config_name} build configuration exactly once.")
    start = project_source.index(token)
    end = project_source.find("\n\t\t};", start)
    if end < 0:
        raise SystemExit(f"Could not find the end of the ShareExtension {config_name} build configuration.")
    block = project_source[start:end]
    empty_flags = 'OTHER_LDFLAGS = "";'
    inherited_flags = 'OTHER_LDFLAGS = "$(inherited)";'
    if block.count(empty_flags) == 1:
        block = block.replace(empty_flags, inherited_flags, 1)
    elif block.count(inherited_flags) != 1:
        raise SystemExit(f"Unexpected ShareExtension {config_name} OTHER_LDFLAGS setting.")
    project_source = project_source[:start] + block + project_source[end:]
project_file.write_text(project_source)
print("Patched both ShareExtension target configurations to inherit Built-in JIT linker flags.")

# Keep the normal share-sheet path intact; only the cloned extension's principal
# class is the headless request handler.
# Verify no old Strata bridge/queue identifiers remain in the newly added
# JIT implementation. StikJIT is the transport's protocol name, not a product label.
for relative in (
    "ShareExtension/LCBuiltInJITWorker.swift",
    "ShareExtension/LCBuiltInJITScriptSafety.swift",
    "ShareExtension/StikJIT/ScriptRunner.swift",
):
    text = (root / relative).read_text()
    for old_identifier in (
        "__strata_send_command",
        "__strata_prepare_memory_region",
        "__strata_last_error",
        "strataReadRegister",
        "Strata.JIT.helper",
    ):
        if old_identifier in text:
            raise SystemExit(f"Legacy Strata helper identifier remains in {relative}: {old_identifier}")
print("Verified neutral Built-in JIT helper identifiers.")

print("Built-in JIT source integration completed.")