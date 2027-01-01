# ReX Allocator Adapter — evidence and safety contract

Status: first evidence-assessment component added to `nexora-compatibility-layer`. It is not a runtime adapter and does not modify guest binaries.

## Purpose

Identify IPA Mach-O images that expose both recognizable ReX allocator internals and process-wide C/C++ allocator definitions. This narrows investigation of allocator ownership conflicts such as the reported Wolverine/Asura invalid-free signature.

## Evidence model

`tools/compatibility/rex_allocator_assessment.py` recognizes these ReX roles by defined symbol names:

- AllocBlock
- DeleteBlock
- NewBlock
- HostAlloc
- HostFree
- GetHostStats

It separately records visible process-wide allocator definitions such as malloc/free and C++ new/delete (including common aligned and sized variants).

Assessment outcomes:

- `rex_allocator_candidate`: visible ReX core and process allocator definitions; requires implementation and runtime validation.
- `partial_rex_allocator_evidence`: incomplete ReX symbol set.
- `process_allocator_override_only`: global allocator symbols without recognizable ReX core.
- `no_allocator_override_detected`: no recognized symbols; stripped binaries may conceal them.

## Hard safety rules

- Symbol presence is not proof of allocator mismatch.
- A matching crash trace increases confidence in the investigation, but does not prove a specific patch is safe.
- `automatic_patch_allowed` is always false in this stage.
- No generic byte patch, symbol interposition, global malloc hook, or allocator replacement is performed.
- A future adapter must match a versioned binary/ABI profile, validate all allocation and deallocation variants, and run positive and negative device tests.
- Unknown or incomplete binaries remain diagnostic-only.

## Wolverine Fix3 / Asura next gate

Before implementing a reusable ReX adapter, obtain the actual original and fixed Mach-O binaries and independently verify:
1. exact SHA-256, UUID, architecture and slice layout;
2. all changed file offsets and instruction boundaries;
3. branch destinations and register liveness around AllocBlock/DeleteBlock;
4. scalar, array, aligned, sized and nothrow wrapper pairing;
5. HostAlloc/HostFree raw ownership and HostStats;
6. code-signature and IPA integrity after patching.

Only then define a narrowly versioned adapter profile. Do not treat matching UUID or a small diff as sufficient identity.

## Non-regression

The adapter must be per-guest and must not alter PiP, background audio, multitasking, SideStore, StikJIT, Strata, home-screen UI, or the default launch path.
