# ReX Allocator Adapter — evidence, registry and safety contract

Status: the exact-match adapter engine and versioned registry format are implemented on `nexora-compatibility-layer`. The registry is intentionally empty: no production patch profile is enabled yet.

## What exists

- `rex_allocator_assessment.py` identifies visible ReX allocator roles and process-wide allocator exports. Symbols are evidence only.
- `rex_allocator_adapter.py` validates thin ARM64 Mach-O identity (architecture, LC_UUID, file size and SHA-256), validates patch bounds and non-overlap, checks every expected byte sequence before writing, and applies a profile transactionally in memory.
- `rex_allocator_profiles.json` is the versioned profile registry. It currently contains no active profiles.
- Tests cover exact matching, hash/UUID mismatch, patch precondition failure, overlapping/out-of-range writes, output hash verification and unsupported Mach-O layouts.

## Adapter profile contract

Each profile must specify a unique `profile_id`, schema version, architecture, Mach-O UUID, exact source file size and SHA-256, plus one or more equal-length expected/replacement byte ranges. An optional output SHA-256 verifies the final result. A profile is rejected if any identity, bounds, overlap, byte precondition or output hash check fails.

The current engine supports thin little-endian ARM64 Mach-O only. Fat/universal files, unknown UUIDs, modified binaries and missing UUIDs fail closed. It does not search for approximate byte patterns, relocate code, infer branch targets or patch stripped/unknown binaries.

## Why the registry is empty

The reported Asura/Wolverine Fix3 comparison is a lead, not yet a safe patch specification. The available report contains inconsistencies in some offset/range descriptions, and the original/fixed `librexbase.dylib` bytes have not been independently re-read in this implementation step. Therefore no offsets or replacement instructions are being guessed and no Asura profile is enabled.

To create the first real profile, the original and Fix3 dylibs must be compared directly: verify their hashes, UUID, exact changed ranges, ARM64 instruction boundaries, branch destinations, register liveness, allocation/deallocation type pairing, aligned/sized/nothrow wrappers, raw HostAlloc/HostFree ownership and HostStats behavior. Then test the profile on a copy and verify the output hash.

## Runtime integration boundary

This commit is a developer-side profile engine, not yet wired into Nexora's guest import/signing path. It does not modify an IPA or sign code. The eventual in-container integration must run per guest before Nexora's normal executable patch/sign stage, then use the existing signing path. It must not alter host-wide malloc/free, entitlements, PiP, background audio, multitasking, SideStore, StikJIT, Strata, home-screen UI or the default launch path.

No automatic patch is allowed unless exactly one registered profile matches the complete binary identity and all byte preconditions. Unknown or incomplete binaries remain unchanged and diagnostic-only.
