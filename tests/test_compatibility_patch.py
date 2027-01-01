import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patch-compatibility-diagnostics.py"

FIXTURE = r'''#import "../../LiveContainer/LCSharedUtils.h"
@implementation LCAppInfo
- (void)patchExecAndSignIfNeed {
    if (needPatch || forceSign) {
        // copy-delete-move to avoid EXC_BAD_ACCESS (SIGKILL - CODESIGNING)
    }
    if (!LCSharedUtils.certificatePassword || self.is32bit || self.dontSign) {
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];
    }
    if(!forceSign) {
        if(signatureValid) {
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];
        }
    }
    if (!LCUtils.certificateData) {
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];
    }
    NSProgress *progress = [LCUtils signAppBundleWithURL:appPathURL completionHandler:^(BOOL success, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [NSUserDefaults.standardUserDefaults removeObjectForKey:@"SigningInProgress"];
        });
    }];
}
@end
'''

class CompatibilityPatchTests(unittest.TestCase):
    def test_patch_adds_signing_diagnostics_without_entitlement_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            source_root = Path(directory)
            target = source_root / "LiveContainerSwiftUI/Models/LCAppInfo.m"
            target.parent.mkdir(parents=True)
            upstream_path = os.environ.get("NEXORA_UPSTREAM_LCAPPINFO")
            source_text = Path(upstream_path).read_text() if upstream_path else FIXTURE
            target.write_text(source_text)

            result = subprocess.run(
                [sys.executable, str(PATCH), str(source_root)],
                check=True, capture_output=True, text=True
            )
            patched = target.read_text()

            self.assertIn("PASS:", result.stdout)
            self.assertIn("NexoraCompatibility.log", patched)
            self.assertIn("[Sign] begin guest_bundle=", patched)
            self.assertIn("[Sign] skipped certificate_present=", patched)
            self.assertIn("[Sign] certificate signing started", patched)
            self.assertIn("[Sign] certificate signing completed success=", patched)
            self.assertIn("missing_from_host=%@", patched)
            self.assertNotIn("kSecCodeSignerEntitlements", patched)
            self.assertNotIn("SecCodeSignerCreate", patched)

if __name__ == "__main__":
    unittest.main()
