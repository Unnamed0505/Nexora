#!/usr/bin/env python3
"""Add read-only guest-vs-host entitlement diagnostics before LiveContainer signing."""
from pathlib import Path
import sys

def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return text.replace(old, new, 1)

def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch-compatibility-diagnostics.py <LiveContainer-source>")
    root = Path(sys.argv[1])
    path = root / "LiveContainerSwiftUI/Models/LCAppInfo.m"
    source = path.read_text()

    source = replace_once(
        source,
        '#import "../../LiveContainer/LCSharedUtils.h"\n',
        '#import "../../LiveContainer/LCSharedUtils.h"\n#import "../../LiveContainer/LCMachOUtils.h"\n',
        "Mach-O entitlement reader import"
    )

    helper = r'''
static void LCNexoraAppendCompatibilityLog(NSString *message) {
    NSURL *documents = [NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory
                                                             inDomains:NSUserDomainMask].firstObject;
    if (!documents) return;
    NSURL *logURL = [documents URLByAppendingPathComponent:@"NexoraCompatibility.log"];
    NSData *line = [[NSString stringWithFormat:@"%@ %@\n", NSDate.date, message]
                    dataUsingEncoding:NSUTF8StringEncoding];
    if (!line) return;
    @synchronized (NSFileHandle.class) {
        if (![NSFileManager.defaultManager fileExistsAtPath:logURL.path]) {
            [line writeToURL:logURL options:NSDataWritingAtomic error:nil];
            return;
        }
        NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:logURL.path];
        if (!handle) return;
        @try {
            [handle seekToEndOfFile];
            [handle writeData:line];
        } @catch (__unused NSException *exception) {
        }
        [handle closeFile];
    }
}

static NSDictionary *LCNexoraReadEntitlements(NSString *executablePath) {
    if (!executablePath.length) return nil;
    NSString *xml = getExecutableEntitlementXML(executablePath);
    if (![xml isKindOfClass:NSString.class] || xml.length == 0) return nil;
    NSData *data = [xml dataUsingEncoding:NSUTF8StringEncoding];
    if (!data) return nil;
    id value = [NSPropertyListSerialization propertyListWithData:data
                                                         options:NSPropertyListImmutable
                                                          format:nil
                                                           error:nil];
    return [value isKindOfClass:NSDictionary.class] ? value : nil;
}

static void LCNexoraLogEntitlementCompatibility(NSString *guestExecutablePath) {
    NSDictionary *guest = LCNexoraReadEntitlements(guestExecutablePath);
    NSDictionary *host = LCNexoraReadEntitlements(NSBundle.mainBundle.executablePath);
    if (!guest) {
        LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
            @"[Entitlements] guest signature has no readable entitlement blob; executable=%@",
            guestExecutablePath.lastPathComponent ?: @"unknown"]);
        return;
    }
    if (!host) {
        LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
            @"[Entitlements] host signature entitlements unavailable; guest_keys=%lu",
            (unsigned long)guest.count]);
        return;
    }

    NSMutableArray<NSString *> *missing = [NSMutableArray array];
    NSMutableArray<NSString *> *different = [NSMutableArray array];
    for (id key in guest) {
        if (![key isKindOfClass:NSString.class]) continue;
        id hostValue = host[key];
        if (!hostValue) {
            [missing addObject:key];
        } else if (![hostValue isEqual:guest[key]]) {
            [different addObject:key];
        }
    }
    [missing sortUsingSelector:@selector(compare:)];
    [different sortUsingSelector:@selector(compare:)];
    LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
        @"[Entitlements] guest_keys=%lu host_keys=%lu missing_from_host=%@ value_mismatch=%@",
        (unsigned long)guest.count, (unsigned long)host.count, missing, different]);
}
'''

    source = replace_once(source, "@implementation LCAppInfo\n", helper + "\n@implementation LCAppInfo\n",
                          "compatibility diagnostics helper")
    anchor = '''    if (needPatch || forceSign) {
        // copy-delete-move to avoid EXC_BAD_ACCESS (SIGKILL - CODESIGNING)
'''
    replacement = '''    LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
        @"[Sign] begin guest_bundle=%@ executable=%@ patch_needed=%d force_sign=%d",
        infoPlist[@"CFBundleIdentifier"] ?: @"unknown",
        _infoPlist[@"CFBundleExecutable"] ?: @"unknown", needPatch, forceSign]);
    LCNexoraLogEntitlementCompatibility(execPath);

    if (needPatch || forceSign) {
        // copy-delete-move to avoid EXC_BAD_ACCESS (SIGKILL - CODESIGNING)
'''
    source = replace_once(source, anchor, replacement, "pre-sign entitlement diagnostic")

    source = replace_once(
        source,
        '''    if (!LCSharedUtils.certificatePassword || self.is32bit || self.dontSign) {
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        '''    if (!LCSharedUtils.certificatePassword || self.is32bit || self.dontSign) {
        LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
            @"[Sign] skipped certificate_present=%d is32bit=%d dontSign=%d",
            LCSharedUtils.certificatePassword != nil, self.is32bit, self.dontSign]);
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        "signing skip reason"
    )
    source = replace_once(
        source,
        '''        if(signatureValid) {
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        '''        if(signatureValid) {
            LCNexoraAppendCompatibilityLog(@"[Sign] skipped because existing guest executable signature is valid");
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        "valid signature skip reason"
    )
    source = replace_once(
        source,
        '''    if (!LCUtils.certificateData) {
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        '''    if (!LCUtils.certificateData) {
        LCNexoraAppendCompatibilityLog(@"[Sign] failed: certificate data unavailable");
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        "missing signing certificate"
    )
    source = replace_once(
        source,
        '''    NSProgress *progress = [LCUtils signAppBundleWithURL:appPathURL completionHandler:^(BOOL success, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        '''    LCNexoraAppendCompatibilityLog(@"[Sign] certificate signing started");
    NSProgress *progress = [LCUtils signAppBundleWithURL:appPathURL completionHandler:^(BOOL success, NSError *error) {
        LCNexoraAppendCompatibilityLog([NSString stringWithFormat:
            @"[Sign] certificate signing completed success=%d error=%@",
            success, error.localizedDescription ?: @"none"]);
        dispatch_async(dispatch_get_main_queue(), ^{
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];''',
        "signing completion"
    )
    path.write_text(source)
    print("PASS: app-scoped guest/host entitlement diagnostics added without changing signing behavior.")

if __name__ == "__main__":
    main()
