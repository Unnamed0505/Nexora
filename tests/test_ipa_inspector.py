import importlib.util
import os
import plistlib
import struct
import tempfile
import unittest
import sys
import zipfile

MODULE_PATH = os.path.join(os.path.dirname(__file__), "..", "tools", "compatibility", "ipa_inspector.py")
SPEC = importlib.util.spec_from_file_location("ipa_inspector", MODULE_PATH)
inspector = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = inspector
SPEC.loader.exec_module(inspector)

def make_macho_with_symbols(symbols):
    commands = bytearray()
    version = struct.pack("<IIIIII", 0x32, 24, 2, 0x00120000, 0x001B0000, 0)
    name = b"@rpath/libExample.dylib\0"
    dylib_size = (24 + len(name) + 7) & ~7
    dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0) + name
    dylib += b"\0" * (dylib_size - len(dylib))
    commands += version + dylib
    strings = bytearray(b"\0")
    entries = bytearray()
    for symbol in symbols:
        index = len(strings)
        strings.extend(symbol.encode("utf-8") + b"\0")
        entries.extend(struct.pack("<IBBHQ", index, 0x0F, 1, 0, 0))
    symoff = 32 + len(commands) + 24
    stroff = symoff + len(entries)
    commands += struct.pack("<IIIIII", 0x02, 24, symoff, len(symbols), stroff, len(strings))
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 3, 3, len(commands), 0, 0)
    return header + commands + entries + strings


def make_macho(with_allocator=False):
    # Minimal ARM64 Mach-O with LC_BUILD_VERSION and an @rpath dependency.
    commands = bytearray()
    version = struct.pack("<IIIIII", 0x32, 24, 2, 0x00120000, 0x001B0000, 0)
    name = b"@rpath/libExample.dylib\0"
    dylib_size = (24 + len(name) + 7) & ~7
    dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0) + name
    dylib += b"\0" * (dylib_size - len(dylib))
    commands += version + dylib
    if with_allocator:
        symoff = 32 + len(commands) + 24
        stroff = symoff + 16
        strings = b"\0__Znwm\0"
        symtab = struct.pack("<IIIIII", 0x02, 24, symoff, 1, stroff, len(strings))
        commands += symtab
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 3, 3, len(commands), 0, 0)
        nlist = struct.pack("<IBBHQ", 1, 0x0F, 1, 0, 0)
        return header + commands + nlist + strings
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2, len(commands), 0, 0)
    return header + commands

class InspectorTests(unittest.TestCase):
    def make_ipa(self, path, with_allocator=False):
        plist = {
            "CFBundleIdentifier": "example.test",
            "CFBundleExecutable": "Example",
            "CFBundleName": "Example",
            "MinimumOSVersion": "18.0",
            "UIBackgroundModes": ["audio"],
            "UIRequiredDeviceCapabilities": ["arm64"],
            "CFBundleURLTypes": [{"CFBundleURLSchemes": ["example"]}],
        }
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Payload/Example.app/Info.plist", plistlib.dumps(plist))
            archive.writestr("Payload/Example.app/Example", make_macho(with_allocator=with_allocator))

    def test_reads_bundle_and_macho_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "test.ipa")
            self.make_ipa(ipa)
            report = inspector.inspect_ipa(ipa)
            self.assertEqual(report["main_bundle"]["bundle_id"], "example.test")
            self.assertEqual(report["main_bundle"]["minimum_os"], "18.0")
            self.assertEqual(report["macho_images"][0]["architectures"], ["arm64"])
            self.assertIn("@rpath/libExample.dylib", report["macho_images"][0]["linked_libraries"])
            self.assertEqual(report["classification"]["automatic_adaptation"], "not_attempted")

    def test_detects_defined_process_wide_cpp_allocator_override(self):
        parsed = inspector._parse_macho(make_macho(with_allocator=True), "Payload/Example.app/Example")
        self.assertEqual(parsed[0].defined_allocator_symbols, ["__Znwm"])
        finding = inspector.Finding(
            "PROCESS_WIDE_ALLOCATOR_OVERRIDE", "runtime", "warning",
            "needs_device_or_macos_validation", "allocator boundary needs validation"
        )
        result = inspector.classify_findings([finding])
        self.assertEqual(result["overall"], "device_runtime_validation_required")

    def test_inspector_reports_allocator_override_finding(self):
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "allocator.ipa")
            self.make_ipa(ipa, with_allocator=True)
            report = inspector.inspect_ipa(ipa)
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("PROCESS_WIDE_ALLOCATOR_OVERRIDE", codes)
            self.assertEqual(report["macho_images"][0]["defined_allocator_symbols"], ["__Znwm"])

    def test_inspector_emits_rex_allocator_assessment(self):
        symbols = [
            "__ZN3rex6memory12_GLOBAL__N_110AllocBlockEmmNS0_6detail9AllocTypeE",
            "__ZN3rex6memory6detail11DeleteBlockEPvmNS1_9AllocTypeE",
            "__ZN3rex6memory6detail8NewBlockEmmNS1_9AllocTypeEb",
            "__Znwm", "__Znam", "__ZdlPv", "__ZdaPv",
        ]
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "rex.ipa")
            plist = {"CFBundleIdentifier": "example.rex", "CFBundleExecutable": "Example"}
            with zipfile.ZipFile(ipa, "w") as archive:
                archive.writestr("Payload/Example.app/Info.plist", plistlib.dumps(plist))
                archive.writestr("Payload/Example.app/Example", make_macho_with_symbols(symbols))
            report = inspector.inspect_ipa(ipa)
            self.assertEqual(report["allocator_assessment"]["status"], "rex_allocator_candidate")
            self.assertFalse(report["allocator_assessment"]["automatic_patch_allowed"])
            self.assertTrue(report["macho_images"][0]["defined_rex_allocator_symbols"])

    def test_does_not_combine_allocator_symbols_from_separate_macho_images(self):
        rex_symbols = [
            "__ZN3rex6memory12_GLOBAL__N_110AllocBlockEmmNS0_6detail9AllocTypeE",
            "__ZN3rex6memory6detail11DeleteBlockEPvmNS1_9AllocTypeE",
            "__ZN3rex6memory6detail8NewBlockEmmNS1_9AllocTypeEb",
            "__ZN3rex6memory9HostAllocEmm",
            "__ZN3rex6memory8HostFreeEPvmm",
        ]
        cpp_symbols = ["__Znwm", "__ZdlPv"]
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "split-allocator-evidence.ipa")
            plist = {"CFBundleIdentifier": "example.split", "CFBundleExecutable": "Example"}
            with zipfile.ZipFile(ipa, "w") as archive:
                archive.writestr("Payload/Example.app/Info.plist", plistlib.dumps(plist))
                archive.writestr("Payload/Example.app/Example", make_macho_with_symbols(rex_symbols))
                archive.writestr("Payload/Example.app/Frameworks/libOther.dylib", make_macho_with_symbols(cpp_symbols))
            report = inspector.inspect_ipa(ipa)
            self.assertEqual(len(report["allocator_assessments"]), 2)
            self.assertNotEqual(
                report["allocator_assessment"]["status"],
                "rex_allocator_boundary_conflict_candidate",
            )
            self.assertIsNone(report["allocator_assessment"]["issue_fingerprint"])

    def test_classifies_host_entitlement_requirement_separately(self):
        findings = [
            inspector.Finding(
                "ENTITLEMENT_APP_GROUPS", "app_groups", "warning",
                "host_capability_check", "requires host validation"
            )
        ]
        result = inspector.classify_findings(findings)
        self.assertEqual(result["overall"], "host_capability_validation_required")
        self.assertEqual(result["host_capability_categories"], ["app_groups"])
        self.assertEqual(result["automatic_adaptation"], "not_attempted")

    def test_missing_profile_is_not_a_hard_blocker(self):
        findings = [
            inspector.Finding(
                "PROFILE_NOT_EMBEDDED", "signing", "info", "unknown",
                "App Store-style IPA without embedded profile"
            )
        ]
        result = inspector.classify_findings(findings)
        self.assertEqual(result["overall"], "no_static_blocker_detected_runtime_unverified")

    def test_profile_mismatch_is_not_mislabeled_as_host_capability(self):
        findings = [
            inspector.Finding(
                "PROFILE_ENTITLEMENT_MISMATCH", "signing", "warning",
                "signature_or_profile_mismatch", "not authorized"
            )
        ]
        result = inspector.classify_findings(findings)
        self.assertEqual(result["overall"], "possible_signing_or_profile_mismatch")
        self.assertEqual(result["host_capability_categories"], [])

    def test_rejects_archive_without_app(self):
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "bad.ipa")
            with zipfile.ZipFile(ipa, "w") as archive:
                archive.writestr("Payload/readme.txt", "no app")
            with self.assertRaises(ValueError):
                inspector.inspect_ipa(ipa)

if __name__ == "__main__":
    unittest.main()
