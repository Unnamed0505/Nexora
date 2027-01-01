#!/usr/bin/env python3
"""Evidence-only ReX allocator compatibility assessment.

This module deliberately does not patch Mach-O files. Symbol names can identify
an allocator family, but cannot prove call-site ownership or ABI compatibility.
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

REX_ROLE_TOKENS = {
    "alloc_block": ("AllocBlock",),
    "delete_block": ("DeleteBlock",),
    "new_block": ("NewBlock",),
    "host_alloc": ("HostAlloc",),
    "host_free": ("HostFree",),
    "host_stats": ("GetHostStats",),
}

@dataclass(frozen=True)
class AllocatorAssessment:
    status: str
    confidence: str
    defined_process_allocator_symbols: list[str]
    rex_role_evidence: dict[str, list[str]]
    missing_rex_roles: list[str]
    runtime_trace_required: bool
    automatic_patch_allowed: bool
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def _rex_symbol_name(symbol: str) -> bool:
    # Mach-O nlist names include one leading underscore before Itanium ABI
    # mangling. Accept both spellings because reports may normalize it.
    return "ZN3rex6memory" in symbol and any(
        token in symbol for tokens in REX_ROLE_TOKENS.values() for token in tokens
    )


def assess_rex_allocator_candidate(
    defined_symbols: Iterable[str],
    *,
    matching_runtime_trace: bool = False,
) -> AllocatorAssessment:
    """Classify symbol evidence; never authorize binary mutation.

    matching_runtime_trace means a device crash/trace has independently
    associated the allocator boundary with the failing guest. It still does
    not establish that a particular binary patch is ABI-safe.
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

    if not rex_evidence and not process_symbols:
        status = "no_allocator_override_detected"
        confidence = "low"
        reason = "No recognized defined allocator or ReX symbols were found; stripped symbols may hide them."
    elif rex_evidence and process_symbols and not missing:
        status = "rex_allocator_candidate"
        confidence = "moderate" if matching_runtime_trace else "low"
        reason = (
            "ReX allocator core and process-wide allocator definitions are visible. "
            "This is a candidate only; inspect implementation, ABI and ownership paths."
        )
    elif rex_evidence:
        status = "partial_rex_allocator_evidence"
        confidence = "low"
        reason = "Some ReX allocator symbols are visible, but the required core symbol set is incomplete."
    else:
        status = "process_allocator_override_only"
        confidence = "low"
        reason = "Process-wide allocator definitions are visible without recognizable ReX allocator core symbols."

    return AllocatorAssessment(
        status=status,
        confidence=confidence,
        defined_process_allocator_symbols=process_symbols,
        rex_role_evidence=rex_evidence,
        missing_rex_roles=missing,
        runtime_trace_required=not matching_runtime_trace,
        automatic_patch_allowed=False,
        reason=reason,
    )
