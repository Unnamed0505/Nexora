#!/usr/bin/env python3
"""Preserve a BariStore-granted Increased Memory entitlement on LC guest binaries.

The guest IPA is signed by BariStore before handoff. LiveContainer subsequently
patches and re-signs the guest executable, so this patch carries only the
Increased Memory entitlement through that second signing step. It deliberately
does not copy the guest IPA's other entitlements.
"""
from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
KEY = "com.apple.developer.kernel.increased-memory-limit"


def replace_once(path: Path, old: str, new: str, label: str, marker: str | None = None) -> None:
    source = path.read_text()
    if marker and marker in source:
        return
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one anchor in {path}, found {count}")
    path.write_text(source.replace(old, new, 1))


def patch() -> None:
    app_info_h = ROOT / "LiveContainerSwiftUI/Models/LCAppInfo.h"
    app_info_m = ROOT / "LiveContainerSwiftUI/Models/LCAppInfo.m"
    utils_h = ROOT / "LiveContainerSwiftUI/Utilities/LCUtils.h"
    utils_m = ROOT / "LiveContainerSwiftUI/Utilities/LCUtils.m"
    signer_h = ROOT / "LiveContainerSwiftUI/codesign/CodeSigner.h"
    signer_m = ROOT / "LiveContainerSwiftUI/codesign/CodeSigner.m"

    for path in (app_info_h, app_info_m, utils_h, utils_m, signer_h, signer_m):
        if not path.is_file():
            raise RuntimeError(f"Missing source file: {path}")

    replace_once(
        app_info_h,
        "@property bool is32bit;\n",
        "@property bool is32bit;\n@property (nonatomic, readonly) BOOL guestIncreasedMemory;\n",
        "LCAppInfo guest memory property",
        "guestIncreasedMemory",
    )

    replace_once(
        app_info_m,
        '    NSString *execPath = [NSString stringWithFormat:@"%@/%@", appPath, _infoPlist[@"CFBundleExecutable"]];\n',
        """    NSString *execPath = [NSString stringWithFormat:@"%@/%@", appPath, _infoPlist[@"CFBundleExecutable"]];

    // Read the original signed guest IPA before patchExec changes its Mach-O.
    // Only the Increased Memory entitlement is retained; all other guest
    // entitlements continue to be stripped by LiveContainer's normal signer.
    NSString *originalEntitlementXML = getExecutableEntitlementXML(execPath);
    if (originalEntitlementXML.length) {
        NSData *originalEntitlementData = [originalEntitlementXML dataUsingEncoding:NSUTF8StringEncoding];
        NSDictionary *originalEntitlements = [NSPropertyListSerialization propertyListWithData:originalEntitlementData
                                                                                       options:NSPropertyListImmutable
                                                                                        format:nil
                                                                                         error:nil];
        if ([originalEntitlements isKindOfClass:NSDictionary.class]) {
            BOOL hasGuestMemory = [originalEntitlements[@"com.apple.developer.kernel.increased-memory-limit"] boolValue];
            if (!info[@"LCGuestIncreasedMemory"] || [info[@"LCGuestIncreasedMemory"] boolValue] != hasGuestMemory) {
                info[@"LCGuestIncreasedMemory"] = @(hasGuestMemory);
                [self save];
            }
        }
    }
""",
        "LCAppInfo capture guest memory entitlement",
        "originalEntitlementXML",
    )

    replace_once(
        app_info_m,
        "- (void)save {\n",
        """- (BOOL)guestIncreasedMemory {
    return [_info[@"LCGuestIncreasedMemory"] boolValue];
}

- (void)save {
""",
        "LCAppInfo guest memory getter",
        "- (BOOL)guestIncreasedMemory",
    )

    replace_once(
        app_info_m,
        "[LCUtils signAppBundleWithURL:appPathURL completionHandler:",
        "[LCUtils signAppBundleWithURL:appPathURL increasedMemory:self.guestIncreasedMemory completionHandler:",
        "LCAppInfo memory-aware signing call",
        "increasedMemory:self.guestIncreasedMemory",
    )

    replace_once(
        utils_h,
        "+ (NSProgress *)signAppBundleWithURL:(NSURL *)path completionHandler:(void (^)(BOOL success, NSError *error))completionHandler;\n",
        "+ (NSProgress *)signAppBundleWithURL:(NSURL *)path completionHandler:(void (^)(BOOL success, NSError *error))completionHandler;\n+ (NSProgress *)signAppBundleWithURL:(NSURL *)path increasedMemory:(BOOL)increasedMemory completionHandler:(void (^)(BOOL success, NSError *error))completionHandler;\n",
        "LCUtils memory-aware declaration",
        "increasedMemory:(BOOL)increasedMemory",
    )

    replace_once(
        utils_m,
        """+ (NSProgress *)signAppBundleWithURL:(NSURL *)url completionHandler:(void (^)(BOOL success, NSError *error))completionHandler {
    return [SecuritySigner signWithAppURL:url key:self.certificateData pass:LCSharedUtils.certificatePassword completionHandler:completionHandler];
}
""",
        """+ (NSProgress *)signAppBundleWithURL:(NSURL *)url completionHandler:(void (^)(BOOL success, NSError *error))completionHandler {
    return [self signAppBundleWithURL:url increasedMemory:NO completionHandler:completionHandler];
}

+ (NSProgress *)signAppBundleWithURL:(NSURL *)url increasedMemory:(BOOL)increasedMemory completionHandler:(void (^)(BOOL success, NSError *error))completionHandler {
    return [SecuritySigner signWithAppURL:url key:self.certificateData pass:LCSharedUtils.certificatePassword increasedMemory:increasedMemory completionHandler:completionHandler];
}
""",
        "LCUtils memory-aware implementation",
        "increasedMemory:increasedMemory completionHandler",
    )

    replace_once(
        signer_h,
        "+ (NSProgress *)signWithAppURL:(NSURL *)appURL key:(nullable NSData *)key pass:(nullable NSString *)pass completionHandler:(void (^)(BOOL success, NSError * _Nullable error))completionHandler;\n",
        "+ (NSProgress *)signWithAppURL:(NSURL *)appURL key:(nullable NSData *)key pass:(nullable NSString *)pass completionHandler:(void (^)(BOOL success, NSError * _Nullable error))completionHandler;\n+ (NSProgress *)signWithAppURL:(NSURL *)appURL key:(nullable NSData *)key pass:(nullable NSString *)pass increasedMemory:(BOOL)increasedMemory completionHandler:(void (^)(BOOL success, NSError * _Nullable error))completionHandler;\n",
        "SecuritySigner memory-aware declaration",
        "increasedMemory:(BOOL)increasedMemory",
    )

    replace_once(
        signer_m,
        """static void signFiles(NSArray<NSURL *> *files, NSData *data, NSString *password, NSProgress *progress,
                      void (^completion)(BOOL, NSError *)) {
""",
        """static NSData *increasedMemoryEntitlementsBlob(void) {
    NSDictionary *entitlements = @{@"com.apple.developer.kernel.increased-memory-limit": @YES};
    NSData *plist = [NSPropertyListSerialization dataWithPropertyList:entitlements
                                                               format:NSPropertyListXMLFormat_v1_0
                                                              options:0
                                                                error:nil];
    if (!plist) return nil;
    uint32_t header[] = {
        OSSwapHostToBigInt32(0xFADE7171),
        OSSwapHostToBigInt32((uint32_t)(2 * sizeof(uint32_t) + plist.length))
    };
    NSMutableData *blob = [NSMutableData dataWithBytes:header length:sizeof(header)];
    [blob appendData:plist];
    return blob;
}

static void signFiles(NSArray<NSURL *> *files, NSData *data, NSString *password, NSProgress *progress,
                      NSURL *mainExecutableURL, BOOL increasedMemory,
                      void (^completion)(BOOL, NSError *)) {
""",
        "SecuritySigner signFiles memory-aware signature",
        "increasedMemoryEntitlementsBlob",
    )

    replace_once(
        signer_m,
        """    NSDictionary *parameters = @{
        (__bridge id)kSecCodeSignerIdentity: CFBridgingRelease(identity),
        (__bridge id)kSecCodeSignerIdentifier: NSBundle.mainBundle.bundleIdentifier
    };
""",
        """    NSDictionary *baseParameters = @{
        (__bridge id)kSecCodeSignerIdentity: CFBridgingRelease(identity),
        (__bridge id)kSecCodeSignerIdentifier: NSBundle.mainBundle.bundleIdentifier
    };
    NSData *memoryEntitlements = increasedMemory ? increasedMemoryEntitlementsBlob() : nil;
    if (increasedMemory && !memoryEntitlements) {
        completion(NO, [NSError errorWithDomain:@"LCGuestMemory" code:1
                                        userInfo:@{NSLocalizedDescriptionKey: @"Could not encode the guest Increased Memory entitlement"}]);
        return;
    }
""",
        "SecuritySigner per-file base parameters",
        "NSData *memoryEntitlements =",
    )

    replace_once(
        signer_m,
        "            NSError *fileError = signFile(url, parameters);\n",
        """            NSDictionary *fileParameters = baseParameters;
            if (memoryEntitlements && mainExecutableURL &&
                [url.standardizedFileURL.path isEqualToString:mainExecutableURL.standardizedFileURL.path]) {
                NSMutableDictionary *withMemory = [baseParameters mutableCopy];
                withMemory[(__bridge id)kSecCodeSignerEntitlements] = memoryEntitlements;
                fileParameters = withMemory;
            }
            NSError *fileError = signFile(url, fileParameters);
""",
        "SecuritySigner apply guest memory only to main executable",
        "fileParameters = baseParameters",
    )

    old_app_signer = """ + (NSProgress *)signWithAppURL:(NSURL *)appURL key:(NSData *)key pass:(NSString *)pass completionHandler:(void (^)(BOOL, NSError *))completionHandler {
    NSProgress *progress = [NSProgress progressWithTotalUnitCount:1];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *error;
        NSArray<NSURL *> *files = nestedMachOFiles(appURL, &error);
        if (!files.count) {
            completionHandler(NO, error ?: securityError(errSecCSNoMainExecutable, @"No Mach-O executables found"));
            return;
        }
        signFiles(files, key, pass, progress, completionHandler);
    });
    return progress;
}
"""
    old_app_signer = old_app_signer.lstrip()
    new_app_signer = """ + (NSProgress *)signWithAppURL:(NSURL *)appURL key:(NSData *)key pass:(NSString *)pass completionHandler:(void (^)(BOOL, NSError *))completionHandler {
    return [self signWithAppURL:appURL key:key pass:pass increasedMemory:NO completionHandler:completionHandler];
}

+ (NSProgress *)signWithAppURL:(NSURL *)appURL key:(NSData *)key pass:(NSString *)pass increasedMemory:(BOOL)increasedMemory completionHandler:(void (^)(BOOL, NSError *))completionHandler {
    NSProgress *progress = [NSProgress progressWithTotalUnitCount:1];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *error;
        NSArray<NSURL *> *files = nestedMachOFiles(appURL, &error);
        if (!files.count) {
            completionHandler(NO, error ?: securityError(errSecCSNoMainExecutable, @"No Mach-O executables found"));
            return;
        }
        NSDictionary *infoPlist = [NSDictionary dictionaryWithContentsOfURL:[appURL URLByAppendingPathComponent:@"Info.plist"]];
        NSString *executable = [infoPlist[@"CFBundleExecutable"] isKindOfClass:NSString.class] ? infoPlist[@"CFBundleExecutable"] : nil;
        NSURL *mainExecutableURL = executable.length ? [appURL URLByAppendingPathComponent:executable] : nil;
        signFiles(files, key, pass, progress, mainExecutableURL, increasedMemory, completionHandler);
    });
    return progress;
}
"""
    new_app_signer = new_app_signer.lstrip()
    replace_once(
        signer_m,
        old_app_signer,
        new_app_signer,
        "SecuritySigner app bundle signing overload",
        "increasedMemory:NO completionHandler:completionHandler",
    )

    replace_once(
        signer_m,
        "        signFiles(fileURLs, key, pass, progress, completionHandler);\n",
        "        signFiles(fileURLs, key, pass, progress, nil, NO, completionHandler);\n",
        "SecuritySigner file signing call",
        "signFiles(fileURLs, key, pass, progress, nil, NO, completionHandler)",
    )

    print("[guest-memory] preserved Increased Memory entitlement through LC guest re-signing")


if __name__ == "__main__":
    try:
        patch()
    except Exception as exc:
        print(f"[guest-memory] ERROR: {exc}", file=sys.stderr)
        raise
