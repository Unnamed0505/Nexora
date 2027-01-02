import hashlib
import os
import struct
import unittest

MODULE_PATH = os.path.join(os.path.dirname(__file__), "..", "tools", "compatibility", "rex_allocator_adapter.py")
import importlib.util
SPEC = importlib.util.spec_from_file_location("rex_allocator_adapter", MODULE_PATH)
adapter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adapter)


def make_macho(payload=b"\x11\x22\x33\x44", uuid=bytes.fromhex("f50d2407f73c3a539acd8b7bd32eb2c2")):
    command = struct.pack("<II", 0x1B, 24) + uuid
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 1, len(command), 0, 0)
    return header + command + payload


def make_profile(binary, expected=b"\x11\x22", replacement=b"\xaa\xbb", offset=56):
    identity = adapter.inspect_thin_arm64_identity(binary)
    return {
        "profile_id": "test-rex-arm64-v1",
        "schema_version": 1,
        "architecture": identity["architecture"],
        "macho_uuid": identity["macho_uuid"],
        "binary_size": identity["binary_size"],
        "binary_sha256": identity["binary_sha256"],
        "patches": [{
            "offset": offset,
            "expected_hex": expected.hex(),
            "replacement_hex": replacement.hex(),
        }],
    }


class ReXAllocatorAdapterTests(unittest.TestCase):
    def test_exact_profile_match_and_transactional_patch(self):
        source = make_macho()
        profile = make_profile(source)
        selected = adapter.select_profile(source, [profile])
        self.assertEqual(selected["status"], "exact_profile_match")
        patched = adapter.apply_profile(source, profile)
        self.assertEqual(patched[56:58], b"\xaa\xbb")
        self.assertEqual(source[56:58], b"\x11\x22")
        self.assertEqual(len(patched), len(source))

    def test_wrong_hash_or_uuid_never_matches(self):
        source = make_macho()
        profile = make_profile(source)
        changed = bytearray(source)
        changed[-1] ^= 0x01
        self.assertEqual(adapter.select_profile(bytes(changed), [profile])["status"], "no_exact_profile")
        other_uuid = make_macho(uuid=bytes.fromhex("00000000000000000000000000000001"))
        self.assertEqual(adapter.select_profile(other_uuid, [profile])["status"], "no_exact_profile")

    def test_patch_precondition_mismatch_fails_closed(self):
        source = make_macho()
        profile = make_profile(source, expected=b"\x99\x98")
        self.assertEqual(adapter.select_profile(source, [profile])["status"], "patch_precondition_mismatch")
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.apply_profile(source, profile)

    def test_overlapping_and_out_of_bounds_patches_are_rejected(self):
        source = make_macho()
        profile = make_profile(source)
        profile["patches"].append({
            "offset": 57, "expected_hex": "2233", "replacement_hex": "aabb"
        })
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.validate_profile(profile)
        profile = make_profile(source, offset=len(source) - 1)
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.validate_profile(profile)

    def test_bad_output_hash_rejects_result(self):
        source = make_macho()
        profile = make_profile(source)
        profile["output_sha256"] = hashlib.sha256(b"not-the-output").hexdigest()
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.apply_profile(source, profile)


    def test_registered_asura_reference_profile_is_valid_and_exactly_scoped(self):
        registry_path = os.path.join(
            os.path.dirname(__file__), "..", "tools", "compatibility", "rex_allocator_profiles.json"
        )
        profiles = adapter.load_registry(registry_path)
        self.assertEqual(len(profiles), 1)
        profile = profiles[0]
        adapter.validate_profile(profile)
        self.assertEqual(profile["profile_id"], "rexbase-asura-to-wolverine-fix3-allocator-v1")
        self.assertEqual(profile["binary_size"], 2155704)
        self.assertEqual(profile["binary_sha256"], "d981154402be138a2da4bec74f30dfc0e36e57b71e4e27ed487e7ceb37a8157a")
        self.assertEqual(profile["output_sha256"], "f2248cfdb40d6dc3a5cdb0f0518e0210b046797e6d89310a19a952f74fd8bf69")
        self.assertEqual([patch["offset"] for patch in profile["patches"]], [108192, 108860, 108884, 1444160])

    def test_unknown_macho_layout_is_rejected(self):
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.inspect_thin_arm64_identity(b"not a Mach-O")
        with self.assertRaises(adapter.AdapterProfileError):
            adapter.inspect_thin_arm64_identity(make_macho()[:40])


if __name__ == "__main__":
    unittest.main()
