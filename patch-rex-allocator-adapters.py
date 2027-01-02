#!/usr/bin/env python3
"""Inject the exact-match ReX adapter registry into the guest pre-sign path."""
from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return source.replace(old, new, 1)


OBJC_HELPER = r'''
#include <string.h>
#include <CommonCrypto/CommonDigest.h>
#include <mach-o/loader.h>
#include <mach/machine.h>
static NSDictionary *LCNexoraReXAdapterRegistry(void) {
    static NSDictionary *registry = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        NSData *encoded = [[NSData alloc] initWithBase64EncodedString:@"__REGISTRY_BASE64__" options:0];
        id value = encoded ? [NSJSONSerialization JSONObjectWithData:encoded options:0 error:nil] : nil;
        if ([value isKindOfClass:NSDictionary.class] && [value[@"schema_version"] integerValue] == 1 &&
            [value[@"profiles"] isKindOfClass:NSArray.class]) {
            registry = value;
        }
    });
    return registry;
}

static NSData *LCNexoraDecodeHex(NSString *hex) {
    if (![hex isKindOfClass:NSString.class] || hex.length == 0 || (hex.length & 1)) return nil;
    NSMutableData *data = [NSMutableData dataWithLength:hex.length / 2];
    unsigned char *bytes = data.mutableBytes;
    for (NSUInteger i = 0; i < hex.length; i += 2) {
        unsigned int value = 0;
        NSString *pair = [hex substringWithRange:NSMakeRange(i, 2)];
        NSScanner *scanner = [NSScanner scannerWithString:pair];
        if (![scanner scanHexInt:&value] || !scanner.isAtEnd) return nil;
        bytes[i / 2] = (unsigned char)value;
    }
    return data;
}

static NSString *LCNexoraSHA256(NSData *data) {
    if (!data || data.length > 256 * 1024 * 1024) return nil;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data.bytes, (CC_LONG)data.length, digest);
    NSMutableString *hex = [NSMutableString stringWithCapacity:CC_SHA256_DIGEST_LENGTH * 2];
    for (NSUInteger i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) [hex appendFormat:@"%02x", digest[i]];
    return hex;
}

static NSString *LCNexoraMachOUUID(NSData *data) {
    if (data.length < sizeof(struct mach_header_64)) return nil;
    const struct mach_header_64 *header = (const struct mach_header_64 *)data.bytes;
    if (header->magic != MH_MAGIC_64 || header->cputype != CPU_TYPE_ARM64) return nil;
    uint64_t commandsEnd = sizeof(struct mach_header_64) + (uint64_t)header->sizeofcmds;
    if (commandsEnd > data.length) return nil;
    const struct load_command *command = (const struct load_command *)(header + 1);
    NSString *found = nil;
    for (uint32_t i = 0; i < header->ncmds; i++) {
        if ((const uint8_t *)command + sizeof(struct load_command) > (const uint8_t *)data.bytes + commandsEnd ||
            command->cmdsize < sizeof(struct load_command) ||
            (const uint8_t *)command + command->cmdsize > (const uint8_t *)data.bytes + commandsEnd) return nil;
        if (command->cmd == LC_UUID) {
            if (command->cmdsize != sizeof(struct uuid_command) || found) return nil;
            const struct uuid_command *uuidCommand = (const struct uuid_command *)command;
            NSMutableString *hex = [NSMutableString stringWithCapacity:32];
            for (NSUInteger j = 0; j < sizeof(uuidCommand->uuid); j++) [hex appendFormat:@"%02x", uuidCommand->uuid[j]];
            found = hex;
        }
        command = (const struct load_command *)((const uint8_t *)command + command->cmdsize);
    }
    return found;
}

static BOOL LCNexoraProfileMatches(NSData *data, NSDictionary *profile) {
    if (![profile isKindOfClass:NSDictionary.class] ||
        ![profile[@"architecture"] isEqual:@"arm64"] ||
        [profile[@"binary_size"] unsignedLongLongValue] != data.length) return NO;
    NSString *expectedUUID = [[profile[@"macho_uuid"] description] stringByReplacingOccurrencesOfString:@"-" withString:@""].lowercaseString;
    if (!expectedUUID.length || ![LCNexoraMachOUUID(data) isEqualToString:expectedUUID]) return NO;
    if (![LCNexoraSHA256(data) isEqualToString:profile[@"binary_sha256"]]) return NO;
    NSArray *patches = profile[@"patches"];
    if (![patches isKindOfClass:NSArray.class] || patches.count == 0) return NO;

    NSMutableArray<NSValue *> *ranges = [NSMutableArray array];
    for (NSDictionary *patch in patches) {
        if (![patch isKindOfClass:NSDictionary.class]) return NO;
        NSNumber *offsetValue = patch[@"offset"];
        NSData *expected = LCNexoraDecodeHex(patch[@"expected_hex"]);
        NSData *replacement = LCNexoraDecodeHex(patch[@"replacement_hex"]);
        if (![offsetValue isKindOfClass:NSNumber.class] || !expected || !replacement ||
            expected.length != replacement.length) return NO;
        NSUInteger offset = offsetValue.unsignedIntegerValue;
        if (offset > data.length || expected.length > data.length - offset) return NO;
        NSRange range = NSMakeRange(offset, expected.length);
        for (NSValue *prior in ranges) if (NSIntersectionRange(range, prior.rangeValue).length) return NO;
        [ranges addObject:[NSValue valueWithRange:range]];
        if (memcmp((const uint8_t *)data.bytes + offset, expected.bytes, expected.length) != 0) return NO;
    }
    return YES;
}

static BOOL LCNexoraApplyProfileToFile(NSString *path, NSDictionary *profile) {
    NSError *error = nil;
    NSDictionary *attributes = [NSFileManager.defaultManager attributesOfItemAtPath:path error:&error];
    if (!attributes || [attributes[NSFileType] isEqualToString:NSFileTypeDirectory]) return NO;
    NSData *source = [NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:&error];
    if (!source || !LCNexoraProfileMatches(source, profile)) return NO;

    NSMutableData *patched = [source mutableCopy];
    for (NSDictionary *patch in profile[@"patches"]) {
        NSUInteger offset = [patch[@"offset"] unsignedIntegerValue];
        NSData *replacement = LCNexoraDecodeHex(patch[@"replacement_hex"]);
        [patched replaceBytesInRange:NSMakeRange(offset, replacement.length)
                           withBytes:replacement.bytes length:replacement.length];
    }
    NSString *outputHash = profile[@"output_sha256"];
    if ([outputHash isKindOfClass:NSString.class] && outputHash.length &&
        ![LCNexoraSHA256(patched) isEqualToString:outputHash]) return NO;

    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *temporaryPath = [path stringByAppendingFormat:@".nexora-adapter-%@", NSUUID.UUID.UUIDString];
    if (![patched writeToFile:temporaryPath options:NSDataWritingAtomic error:&error]) return NO;
    NSNumber *permissions = attributes[NSFilePosixPermissions];
    if (permissions && ![fm setAttributes:@{NSFilePosixPermissions: permissions} ofItemAtPath:temporaryPath error:&error]) {
        [fm removeItemAtPath:temporaryPath error:nil];
        return NO;
    }
    BOOL replaced = [fm replaceItemAtURL:[NSURL fileURLWithPath:path]
                             withItemAtURL:[NSURL fileURLWithPath:temporaryPath]
                            backupItemName:nil options:0 resultingItemURL:nil error:&error];
    if (!replaced) {
        [fm removeItemAtPath:temporaryPath error:nil];
        return NO;
    }
    return YES;
}

static BOOL LCNexoraApplyRegisteredReXAdapters(NSString *appPath, NSString *mainExecutablePath) {
    NSArray *profiles = LCNexoraReXAdapterRegistry()[@"profiles"];
    if (![profiles isKindOfClass:NSArray.class] || profiles.count == 0) {
        LCNexoraAppendCompatibilityLog(@"[ReXAdapter] registry empty; no guest binaries modified");
        return NO;
    }

    NSFileManager *fm = NSFileManager.defaultManager;
    NSMutableOrderedSet<NSString *> *candidates = [NSMutableOrderedSet orderedSet];
    if (mainExecutablePath.length) [candidates addObject:mainExecutablePath];
    NSDirectoryEnumerator *enumerator = [fm enumeratorAtURL:[NSURL fileURLWithPath:appPath]
                                 includingPropertiesForKeys:nil
                                                    options:NSDirectoryEnumerationSkipsHiddenFiles
                                               errorHandler:nil];
    for (NSURL *url in enumerator) {
        if ([url.pathExtension.lowercaseString isEqualToString:@"dylib"]) {
            [candidates addObject:url.path];
        } else if ([@[@"framework", @"appex", @"app", @"xpc"] containsObject:url.pathExtension.lowercaseString]) {
            NSDictionary *bundleInfo = [NSDictionary dictionaryWithContentsOfURL:[url URLByAppendingPathComponent:@"Info.plist"]];
            NSString *executable = bundleInfo[@"CFBundleExecutable"];
            if (executable.length) [candidates addObject:[url.path stringByAppendingPathComponent:executable]];
        }
    }

    BOOL changedAny = NO;
    for (NSString *path in candidates) {
        NSDictionary *attributes = [fm attributesOfItemAtPath:path error:nil];
        if ([attributes[NSFileSize] unsignedLongLongValue] > 256 * 1024 * 1024) continue;
        NSData *data = [NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:nil];
        if (!data) continue;
        NSMutableArray<NSDictionary *> *matches = [NSMutableArray array];
        for (NSDictionary *profile in profiles) if (LCNexoraProfileMatches(data, profile)) [matches addObject:profile];
        if (matches.count > 1) {
            LCNexoraAppendCompatibilityLog([NSString stringWithFormat:@"[ReXAdapter] ambiguous exact profiles for %@", path.lastPathComponent]);
            continue;
        }
        if (matches.count == 1) {
            NSDictionary *profile = matches.firstObject;
            if (LCNexoraApplyProfileToFile(path, profile)) {
                changedAny = YES;
                LCNexoraAppendCompatibilityLog([NSString stringWithFormat:@"[ReXAdapter] applied profile=%@ file=%@",
                    profile[@"profile_id"] ?: @"unknown", path.lastPathComponent]);
            } else {
                LCNexoraAppendCompatibilityLog([NSString stringWithFormat:@"[ReXAdapter] apply failed profile=%@ file=%@",
                    profile[@"profile_id"] ?: @"unknown", path.lastPathComponent]);
            }
        }
    }
    return changedAny;
}
'''


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: patch-rex-allocator-adapters.py <LiveContainer-source> <adapter-registry.json>")
    root = Path(sys.argv[1])
    registry_path = Path(sys.argv[2])
    module_path = Path(__file__).parent / "tools/compatibility/rex_allocator_adapter.py"
    spec = importlib.util.spec_from_file_location("nexora_rex_allocator_adapter", module_path)
    if spec is None or spec.loader is None:
        raise SystemExit("cannot load ReX adapter profile validator")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    profiles = module.load_registry(registry_path)
    registry_bytes = registry_path.read_bytes()
    registry_base64 = base64.b64encode(registry_bytes).decode("ascii")

    path = root / "LiveContainerSwiftUI/Models/LCAppInfo.m"
    source = path.read_text()
    helper = OBJC_HELPER.replace("__REGISTRY_BASE64__", registry_base64)
    source = replace_once(source, "@implementation LCAppInfo\n", helper + "\n@implementation LCAppInfo\n",
                          "ReX adapter runtime helper")
    anchor = '''    NSString *execPath = [NSString stringWithFormat:@"%@/%@", appPath, _infoPlist[@"CFBundleExecutable"]];
    
    // Update patch
'''
    replacement = '''    NSString *execPath = [NSString stringWithFormat:@"%@/%@", appPath, _infoPlist[@"CFBundleExecutable"]];

    // Apply only an exact, versioned per-guest adapter before LiveContainer's
    // normal executable patch and signing. Unknown binaries remain untouched.
    BOOL nexoraReXAdapterApplied = NO;
    if (LCSharedUtils.certificatePassword && LCUtils.certificateData && !self.dontSign) {
        nexoraReXAdapterApplied = LCNexoraApplyRegisteredReXAdapters(appPath, execPath);
        if (nexoraReXAdapterApplied) forceSign = YES;
    }

    // Update patch
'''
    source = replace_once(source, anchor, replacement, "pre-patch ReX adapter invocation")
    if "LCNexoraApplyRegisteredReXAdapters(appPath, execPath)" not in source:
        raise SystemExit("ReX adapter invocation was not inserted")
    path.write_text(source)
    print(f"PASS: ReX adapter runtime gate injected; {len(profiles)} verified profile(s) registered.")


if __name__ == "__main__":
    main()
