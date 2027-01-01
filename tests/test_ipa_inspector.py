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

def make_macho():
    # Minimal ARM64 Mach-O with LC_BUILD_VERSION and an @rpath dependency.
    commands = bytearray()
    version = struct.pack("<IIIIII", 0x32, 24, 2, 0x00120000, 0x001B0000, 0)
    name = b"@rpath/libExample.dylib\0"
    dylib = struct.pack("<IIIIII", 0x0C, 24 + len(name), 24, 0, 0, 0) + name
    dylib += b"\0" * ((8 - (len(dylib) % 8)) % 8)
    commands += version + dylib
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2, len(commands), 0, 0)
    return header + commands

class InspectorTests(unittest.TestCase):
    def make_ipa(self, path):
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
            archive.writestr("Payload/Example.app/Example", make_macho())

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

    def test_rejects_archive_without_app(self):
        with tempfile.TemporaryDirectory() as directory:
            ipa = os.path.join(directory, "bad.ipa")
            with zipfile.ZipFile(ipa, "w") as archive:
                archive.writestr("Payload/readme.txt", "no app")
            with self.assertRaises(ValueError):
                inspector.inspect_ipa(ipa)

if __name__ == "__main__":
    unittest.main()
