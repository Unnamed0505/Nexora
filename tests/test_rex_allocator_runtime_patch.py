import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patch-rex-allocator-adapters.py"
PATCH_DIAGNOSTICS = ROOT / "patch-compatibility-diagnostics.py"

FIXTURE = r'''#import "../../LiveContainer/LCSharedUtils.h"
static void LCNexoraAppendCompatibilityLog(NSString *message) {}
@implementation LCAppInfo
- (void)patchExecAndSignIfNeed {
    NSString *execPath = [NSString stringWithFormat:@"%@/%@", appPath, _infoPlist[@"CFBundleExecutable"]];
    
    // Update patch
    int currentPatchRev = 7;
    bool needPatch = [info[@"LCPatchRevision"] intValue] < currentPatchRev;
}
@end
'''

class ReXRuntimePatchTests(unittest.TestCase):
    def test_injects_fail_closed_adapter_before_container_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "LiveContainerSwiftUI/Models/LCAppInfo.m"
            target.parent.mkdir(parents=True)
            upstream_path = os.environ.get("NEXORA_UPSTREAM_LCAPPINFO")
            target.write_text(Path(upstream_path).read_text() if upstream_path else FIXTURE)
            if upstream_path:
                subprocess.run([sys.executable, str(PATCH_DIAGNOSTICS), str(root)], check=True, capture_output=True, text=True)
            registry = root / "profiles.json"
            registry.write_text('{"schema_version":1,"profiles":[]}')
            result = subprocess.run(
                [sys.executable, str(PATCH), str(root), str(registry)],
                check=True, capture_output=True, text=True
            )
            source = target.read_text()
            self.assertIn("PASS:", result.stdout)
            self.assertIn("LCNexoraApplyRegisteredReXAdapters(appPath, execPath)", source)
            self.assertIn("nexoraReXAdapterApplied) forceSign = YES", source)
            self.assertIn("registry empty; no guest binaries modified", source)
            self.assertLess(source.index("LCNexoraApplyRegisteredReXAdapters(appPath, execPath)"),
                            source.index("// Update patch"))
            self.assertIn("LCNexoraProfileMatches", source)
            self.assertIn("binary_sha256", source)
            self.assertIn("LC_UUID", source)
            self.assertIn("LCNexoraAppendCompatibilityLog", source)
            self.assertIn("replaceItemAtURL", source)
            self.assertIn("#include <CommonCrypto/CommonDigest.h>", source)
            self.assertIn("#include <mach-o/loader.h>", source)
            self.assertIn("BOOL replaced = [fm replaceItemAtURL:", source)
            self.assertNotIn("NSURL *result = [fm replaceItemAtURL:", source)
            self.assertNotIn("malloc_hook", source)
            self.assertNotIn("kSecCodeSignerEntitlements", source)

    def test_requires_exactly_one_insertion_anchor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "LiveContainerSwiftUI/Models/LCAppInfo.m"
            target.parent.mkdir(parents=True)
            target.write_text(FIXTURE.replace("// Update patch", "// missing anchor"))
            registry = root / "profiles.json"
            registry.write_text('{"schema_version":1,"profiles":[]}')
            result = subprocess.run(
                [sys.executable, str(PATCH), str(root), str(registry)],
                capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected exactly one anchor", result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
