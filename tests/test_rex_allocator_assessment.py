import importlib.util
import os
import sys
import unittest

MODULE_PATH = os.path.join(os.path.dirname(__file__), "..", "tools", "compatibility", "rex_allocator_assessment.py")
SPEC = importlib.util.spec_from_file_location("rex_allocator_assessment", MODULE_PATH)
assessment = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = assessment
SPEC.loader.exec_module(assessment)


class ReXAllocatorAssessmentTests(unittest.TestCase):
    def test_complete_rex_and_global_allocator_symbols_are_candidate_only(self):
        symbols = [
            "__ZN3rex6memory12_GLOBAL__N_110AllocBlockEmmNS0_6detail9AllocTypeE",
            "__ZN3rex6memory6detail11DeleteBlockEPvmNS1_9AllocTypeE",
            "__ZN3rex6memory6detail8NewBlockEmmNS1_9AllocTypeEb",
            "__ZN3rex6memory9HostAllocEmm",
            "__ZN3rex6memory8HostFreeEPvmm",
            "__Znwm", "__Znam", "__ZdlPv", "__ZdaPv",
        ]
        result = assessment.assess_rex_allocator_candidate(symbols)
        self.assertEqual(result.status, "rex_allocator_boundary_conflict_candidate")
        self.assertEqual(result.issue_fingerprint, assessment.REX_ALLOCATOR_BOUNDARY_FINGERPRINT)
        self.assertFalse(result.automatic_patch_allowed)
        self.assertTrue(result.runtime_trace_required)
        self.assertEqual(result.missing_rex_roles, [])

    def test_fingerprint_groups_different_mangled_builds_by_semantic_roles(self):
        first = [
            "__ZN3rex6memory12_GLOBAL__N_110AllocBlockEmmNS0_6detail9AllocTypeE",
            "__ZN3rex6memory6detail11DeleteBlockEPvmNS1_9AllocTypeE",
            "__ZN3rex6memory6detail8NewBlockEmmNS1_9AllocTypeEb",
            "__ZN3rex6memory9HostAllocEmm", "__ZN3rex6memory8HostFreeEPvmm",
            "__Znwm", "__ZdlPv",
        ]
        second = [
            "__ZN3rex6memory12_GLOBAL__N_110AllocBlockEjjNS0_6detail9AllocTypeE",
            "__ZN3rex6memory6detail11DeleteBlockEPvjNS1_9AllocTypeE",
            "__ZN3rex6memory6detail8NewBlockEjjNS1_9AllocTypeEb",
            "__ZN3rex6memory9HostAllocEjj", "__ZN3rex6memory8HostFreeEPvjj",
            "__Znwm", "__ZdlPv",
        ]
        a = assessment.assess_rex_allocator_candidate(first)
        b = assessment.assess_rex_allocator_candidate(second)
        self.assertEqual(a.issue_fingerprint, b.issue_fingerprint)
        self.assertEqual(a.candidate_issue, b.candidate_issue)
        self.assertFalse(b.automatic_patch_allowed)

    def test_partial_rex_symbols_never_authorize_patch(self):
        result = assessment.assess_rex_allocator_candidate([
            "__ZN3rex6memory9HostAllocEmm", "__Znwm"
        ], matching_runtime_trace=True)
        self.assertEqual(result.status, "partial_rex_allocator_evidence")
        self.assertFalse(result.automatic_patch_allowed)
        self.assertIn("delete_block", result.missing_rex_roles)

    def test_global_new_delete_without_rex_is_not_rex_candidate(self):
        result = assessment.assess_rex_allocator_candidate(["__Znwm", "__ZdlPv"])
        self.assertEqual(result.status, "process_allocator_override_only")
        self.assertIsNone(result.issue_fingerprint)
        self.assertFalse(result.automatic_patch_allowed)

    def test_stripped_or_unrecognized_binary_is_unknown_not_safe(self):
        result = assessment.assess_rex_allocator_candidate([])
        self.assertEqual(result.status, "no_allocator_override_detected")
        self.assertEqual(result.confidence, "low")
        self.assertFalse(result.automatic_patch_allowed)


if __name__ == "__main__":
    unittest.main()
