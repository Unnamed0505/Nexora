# ReX Allocator Adapter — evidence, registry and runtime safety contract

Status: exact-match profile engine and fail-closed guest pre-sign runtime gate are implemented on `nexora-compatibility-layer`. The registry now contains the first byte-verified profile: the Asura ReX allocator binary is transformed to the Wolverine Fix3 reference implementation only when its complete binary identity matches.

## First verified reference profile

The archive `ReX-Reference-Binaries.zip` was extracted and both files were independently inspected as thin little-endian ARM64 Mach-O dylibs.

| Property | Asura source | Wolverine Fix3 reference |
|---|---|---|
| File | `Asura/librexbase.dylib` | `Wolverine-Fix3/librexbase.dylib` |
| Size | 2,155,704 bytes | 2,155,704 bytes |
| SHA-256 | `d981154402be138a2da4bec74f30dfc0e36e57b71e4e27ed487e7ceb37a8157a` | `f2248cfdb40d6dc3a5cdb0f0518e0210b046797e6d89310a19a952f74fd8bf69` |
| LC_UUID | `F50D2407-F73C-3A53-9ACD-8B7BD32EB2C2` | same |

The files differ in exactly 62 bytes across 9 minimal differing runs. For instruction-boundary safety, the registry groups those changes into four aligned replacement ranges:

- `0x1A6A0`: route the allocation-header path through the reference helper.
- `0x1A93C`: make `HostFree` explicitly pass the raw allocation type.
- `0x1A954`: make `DeleteBlock` branch on the allocation type rather than pointer alignment.
- `0x160940`: populate the 56-byte helper in the executable `__TEXT` segment's RX tail and branch back to the existing allocator path.

The unchanged `HostAlloc` entry already passes raw type 2 in both files. The registered profile checks the complete source SHA-256, file size, ARM64 architecture, LC_UUID, every expected byte range and the final output SHA-256. Applying its four ranges to the Asura source reproduces the Wolverine Fix3 reference file byte-for-byte, including the target SHA-256 above.

This verifies the binary transformation and its correspondence to the supplied Fix3 reference. It does **not** yet prove that the profile fixes every ReX title or that it has passed an on-device launch test.

## What exists

- `rex_allocator_assessment.py` identifies visible ReX allocator roles and process-wide allocator exports. Symbols are evidence only.
- `rex_allocator_adapter.py` validates thin ARM64 Mach-O identity (architecture, LC_UUID, file size and SHA-256), patch bounds and non-overlap, every expected byte sequence, and applies a profile transactionally in memory.
- `rex_allocator_profiles.json` is the versioned registry. Its first profile is restricted to the exact Asura source dylib hash above; it does not match Wolverine Fix3 itself or unknown ReX builds.
- `patch-rex-allocator-adapters.py` injects the runtime gate into `LCAppInfo.m` before LiveContainer's ordinary executable patch and signing. It scans the guest executable, dylibs and nested framework/app-extension binaries; only one exact matching profile may apply. If a profile changes a binary, the existing signing path is forced to run.
- Tests cover exact matching, hash/UUID mismatch, patch precondition failure, overlapping/out-of-range writes, output hash verification, unsupported Mach-O layouts and runtime patch insertion.

## Adapter profile contract

Each profile specifies a unique `profile_id`, schema version, architecture, Mach-O UUID, exact source file size and SHA-256, plus one or more equal-length expected/replacement byte ranges. An optional output SHA-256 verifies the final result. A profile is rejected if any identity, bounds, overlap, byte precondition or output hash check fails.

The current engine supports thin little-endian ARM64 Mach-O only. Fat/universal files, unknown UUIDs, modified binaries and missing UUIDs fail closed. It does not search for approximate byte patterns, relocate code, infer branch targets or patch stripped/unknown binaries.

## Why this is a registry, not a universal blind patch

The compatibility layer is generic; each binary adapter remains version-specific and evidence-backed. This first profile covers one exact `librexbase.dylib` build. Other games or ReX versions require their own original/reference pair and a separately verified profile. Matching by filename, symbols, UUID alone, or approximate offsets is never sufficient.

## Runtime behavior and signing

The runtime gate is per guest and runs before LiveContainer's ordinary executable patch. It is enabled only when the host certificate is available and the guest is not configured as `dontSign`; a successful adapter application forces the existing signing path to re-sign the modified guest bundle. It does not modify the host executable, host allocator, entitlements or process-wide hooks. If no exact profile matches, the guest binary remains unchanged and diagnostic-only.

No automatic patch is allowed unless exactly one registered profile matches the complete binary identity and all byte preconditions. Unknown, ambiguous or incomplete binaries remain unchanged. PiP, background audio, multitasking, SideStore, StikJIT, Strata, home-screen UI and the default launch path are outside this adapter.
