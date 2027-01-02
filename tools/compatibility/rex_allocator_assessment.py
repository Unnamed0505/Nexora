#!/usr/bin/env python3
"""Evidence-only ReX allocator compatibility assessment.

The detector fingerprints a known allocator-boundary risk across different IPA
binaries. A fingerprint is diagnostic evidence, never proof of a crash cause
and never authorization to modify an unknown Mach-O.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

PROCESS_ALLOCATOR_SYMBOLS = {
    "_malloc", "_free", "_calloc", "_realloc",
    "__Znwm", "__Znam", "__ZdlPv", "__ZdaPv",
    "__ZnwmSt11align_val_t", "__ZnamSt11align_val_t",
    "__ZdlPvSt11align_val_t", "__ZdaPvSt11align_val_t",
    "__ZdlPvm", "__ZdaPvm",
    "__ZnwmRKSt9nothrow_t", "__ZnamRKSt9nothrow_t",
}
CPP_NEW_SYMBOLS = {
    "__Znwm", "__Znam", "__Znwj", "__Znaj",
    "__ZnwmSt11align_val_t", "__ZnamSt11align_val_t",
    "__ZnwmRKSt9nothrow_t", "__ZnamRKSt9nothrow_t",
}
CPP_DELETE_SYMBOLS = {
    "__ZdlPv", "__ZdaPv", "__ZdlPvj", "__ZdaPvj",
    "__ZdlPvSt11align_val_t", "__ZdaPvSt11align_val_t",
    "__ZdlPvm", "__ZdaPvm",
}

REX_ROLE_TOKENS = {
    "alloc_block": ("AllocBlock",),
    "delete_block": ("DeleteBlock",),
    "new_block": ("NewBlock",),
    "host_alloc": ("HostAlloc",),
    "host_free": ("HostFree",),
    "host_stats": ("GetHostStats",),
}

# Stable across builds: describes a semantic evidence pattern, not a binary hash.
REX_ALLOCATOR_BOUNDARY_FINGERPRINT = (
    "rex-allocator-boundary-v1:rex-core+host-raw-alloc-free+cpp-new-delete"
)


@dataclass(frozen=True)
class AllocatorAssessment:
    status: str
    confidence: str
    defined_process_allocator_symbols: list[str]
    rex_role_evidence: dict[str, list[str]]
    missing_rex_roles: list[str]
    candidate_issue: str | None
    issue_fingerprint: str | None
    fingerprint_scope: str
    matching_runtime_trace: bool
    runtime_trace_required: bool
    automatic_patch_allowed: bool
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def _rex_symbol_name(symbol: str) -> bool:
    return "ZN3rex6memory" in symbol and any(
        token in symbol for tokens in REX_ROLE_TOKENS.values() for token in tokens
    )


def assess_rex_allocator_candidate(
    defined_symbols: Iterable[str],
    *,
    matching_runtime_trace: bool = False,
) -> AllocatorAssessment:
    """Fingerprint a ReX/global-allocator boundary candidate without patching.

    The fingerprint is intentionally independent of Mach-O UUID, file offsets,
    and symbol parameter mangling. It can therefore group different IPA builds
    that expose the same allocator roles. It does not establish identical code
    or prove that the candidate caused a particular crash.
    """
    symbols = sorted(set(str(item) for item in defined_symbols))
    process_symbols = sorted(set(symbols) & PROCESS_ALLOCATOR_SYMBOLS)
    rex_evidence = {
        role: sorted(symbol for symbol in symbols
                     if "ZN3rex6memory" in symbol and any(t in symbol for t in tokens))
        for role, tokens in REX_ROLE_TOKENS.items()
    }
    rex_evidence = {role: matches for role, matches in rex_evidence.items() if matches}
    required = {"alloc_block", "delete_block", "new_block"}
    missing = sorted(required - set(rex_evidence))

    has_cpp_new = bool(set(symbols) & CPP_NEW_SYMBOLS)
    has_cpp_delete = bool(set(symbols) & CPP_DELETE_SYMBOLS)
    has_host_pair = "host_alloc" in rex_evidence and "host_free" in rex_evidence
    has_rex_core = not missing
    boundary_candidate = has_rex_core and has_host_pair and has_cpp_new and has_cpp_delete

    if boundary_candidate:
        status = "rex_allocator_boundary_conflict_candidate"
        confidence = "moderate" if matching_runtime_trace else "low"
        candidate_issue = "possible_rex_host_allocator_vs_process_cpp_allocator_boundary"
        fingerprint = REX_ALLOCATOR_BOUNDARY_FINGERPRINT
        reason = (
            "The binary exposes the ReX allocator core, raw host allocation/free roles, "
            "and process-wide C++ new/delete overrides. This cross-build fingerprint "
            "matches the investigated risk pattern, but does not prove runtime ownership "
            "or establish that the allocator boundary caused a crash."
        )
    elif not rex_evidence and not process_symbols:
        status = "no_allocator_override_detected"
        confidence = "low"
        candidate_issue = None
        fingerprint = None
        reason = "No recognized defined allocator or ReX symbols were found; stripped symbols may hide them."
    elif rex_evidence and process_symbols and not missing:
        status = "rex_allocator_candidate"
        confidence = "moderate" if matching_runtime_trace else "low"
        candidate_issue = None
        fingerprint = None
        reason = (
            "ReX allocator core and process-wide allocator definitions are visible, "
            "but the complete host allocation/free plus C++ new/delete fingerprint is absent."
        )
    elif rex_evidence:
        status = "partial_rex_allocator_evidence"
        confidence = "low"
        candidate_issue = None
        fingerprint = None
        reason = "Some ReX allocator symbols are visible, but the required core symbol set is incomplete."
    else:
        status = "process_allocator_override_only"
        confidence = "low"
        candidate_issue = None
        fingerprint = None
        reason = "Process-wide allocator definitions are visible without recognizable ReX allocator core symbols."

    return AllocatorAssessment(
        status=status,
        confidence=confidence,
        defined_process_allocator_symbols=process_symbols,
        rex_role_evidence=rex_evidence,
        missing_rex_roles=missing,
        candidate_issue=candidate_issue,
        issue_fingerprint=fingerprint,
        fingerprint_scope="semantic_symbol_roles_only_not_binary_identity",
        matching_runtime_trace=matching_runtime_trace,
        runtime_trace_required=not matching_runtime_trace,
        automatic_patch_allowed=False,
        reason=reason,
    )
