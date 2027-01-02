# ReX Allocator Compatibility — cross-IPA detection and verified repair

Status: the experimental branch contains a cross-build semantic detector, an exact-match adapter engine, and a runtime pre-sign adapter gate. The detector is broader than the first repair profile; repair remains deliberately fail-closed.

## What is detected across different IPA builds

The inspector groups binaries under the diagnostic fingerprint:

`rex-allocator-boundary-v1:rex-core+host-raw-alloc-free+cpp-new-delete`

It requires visible definitions for:
- the ReX allocator core: `AllocBlock`, `DeleteBlock`, and `NewBlock`;
- both ReX host allocation roles: `HostAlloc` and `HostFree`;
- process-wide C++ allocation and deallocation overrides: at least one recognized `operator new` and one `operator delete`.

The fingerprint does not depend on Mach-O UUID, file size, code offsets, or C++ parameter mangling. Different IPA builds exposing the same roles can therefore be identified as the same *candidate risk family*.

Important: symbol-role similarity is not proof that the binaries contain identical machine code, that the ownership contract is identical, or that this caused a particular crash. Stripped binaries may hide the evidence. A runtime trace and binary-level validation are still required before authorizing a new repair profile.

## First byte-verified reference repair

The supplied Asura and Wolverine Fix3 `librexbase.dylib` files are thin little-endian ARM64 Mach-O dylibs.

| Property | Asura source | Wolverine Fix3 reference |
|---|---|---|
| Size | 2,155,704 bytes | 2,155,704 bytes |
| SHA-256 | `d981154402be138a2da4bec74f30dfc0e36e57b71e4e27ed487e7ceb37a8157a` | `f2248cfdb40d6dc3a5cdb0f0518e0210b046797e6d89310a19a952f74fd8bf69` |
| LC_UUID | `F50D2407-F73C-3A53-9ACD-8B7BD32EB2C2` | same |

The files differ in 62 bytes across 9 minimal runs. The registered profile groups those changes into four instruction-aligned ranges. Applying the profile to the Asura source reproduces the Wolverine Fix3 reference SHA-256 exactly.

The runtime scans the guest executable, dylibs, and nested framework/app-extension binaries. It applies the profile in any IPA that contains that exact Asura source binary, regardless of the app's bundle identifier. A different binary with the same diagnostic fingerprint is detected by the inspector, but is **not yet patched** by this first profile.

## Why detection and repair are separate

The detector answers: "Does this binary expose the same allocator-role risk pattern?"

The adapter engine answers a stricter question: "Is this exact binary build one for which we have verified the transformation, all preconditions, and the expected output?"

Only the second answer can authorize mutation. The current profile checks architecture, LC_UUID, file size, full source SHA-256, every expected byte range, non-overlap, and final output SHA-256. Unknown, ambiguous, stripped, or changed binaries remain untouched.

To extend automatic repair to another build in this same detected family, add a verified source/reference pair, establish the allocator ownership semantics and call-site changes, and register a separate tested profile. The goal is automatic family detection and profile selection across IPA packages; it is not safe to reuse Asura offsets or Wolverine replacement bytes blindly.

## Runtime and isolation

The adapter runs per guest before LiveContainer's normal executable patch/signing path. A changed binary forces the existing signing path to re-sign it. The adapter does not alter host entitlements, install process-wide allocator hooks, or modify PiP, background audio, multitasking, SideStore, StikJIT, Strata, home-screen UI, or the default launch path.
