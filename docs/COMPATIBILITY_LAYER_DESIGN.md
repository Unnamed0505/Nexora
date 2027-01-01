# Nexora Compatibility Layer

Status: diagnostic implementation, evidence-only ReX assessment, exact-match profile engine, and a fail-closed guest pre-sign adapter gate are committed on `nexora-compatibility-layer`. The runtime registry is empty, so this build applies no guest binary changes until a verified profile is added.

## Goals

Improve compatibility for legally obtained iOS IPA files that are otherwise compatible with the device and iOS version, but fail inside LiveContainer because of container/runtime assumptions.

The compatibility layer must diagnose first, apply only evidence-based adaptations, and never pretend that host entitlements can be granted to a guest.

## Current runtime findings (pinned upstream)

Nexora currently builds on LiveContainer commit `8db91242de6e8aba139bbb97dcd897dc7ea6294b`.

The existing runtime already does substantial compatibility work:

- `LCBootstrap.m` resolves the guest bundle and per-app data container, reads `LCAppInfo.plist`, and can map the guest bundle identifier to the host application identifier when `doUseLCBundleId` is enabled.
- It rewrites the process executable path and `@executable_path`, redirects `HOME` and `CFFIXED_USER_HOME`, creates expected data directories, and handles the guest temporary directory and Inbox.
- It initializes guest hooks for UserDefaults, file-manager, URL-scheme and extension behavior.
- It can bypass dyld library validation when JIT is available. iOS 26+ has a separate JITLess requirement.
- `LCMachOUtils.m` already parses Mach-O images and embedded code-signature entitlement blobs, checks code-signature/library-validation state, and performs ARM64e slice fixups.
- `LCSharedUtils.m` discovers the host's available App Group and manages container routing.
- `LCAppModel.runApp` signs the app before launch, selects the data container, and routes JIT / LiveProcess / classic launch paths.

Therefore, the first step is not to blindly copy system frameworks or inject more entitlements. Much of the common loader and filesystem compatibility machinery already exists.

## Confirmed signing behavior in the pinned LiveContainer source

The pinned source confirms a concrete compatibility boundary:

- IPA import extracts the app bundle and calls `LCAppInfo.patchExecAndSignIfNeed`.
- The executable is patched for container loading before the bundle is signed.
- When a signing identity is configured, `CodeSigner.m` signs every nested Mach-O using the host certificate identity and the host bundle identifier.
- The `SecCodeSignerCreate` parameters currently include the signing identity and identifier, but do not include the guest's original `kSecCodeSignerEntitlements`. As a result, original guest entitlement metadata is not carried into the replacement Mach-O signatures.
- The guest runs inside the host-controlled process. Adding a key to the guest's Info.plist or to a guest dylib signature cannot grant a process entitlement that the host executable itself does not possess.

This is stronger evidence than the initial assumption that the IPA merely needs extra frameworks. It explains why applications that depend on their original signing identity or entitlement metadata may behave differently inside the container. It does not prove that every failing paid-certificate IPA fails for this reason.

### Implemented diagnostic groundwork

- `tools/compatibility/ipa_inspector.py`: read-only IPA archive, bundle, Mach-O, rpath, linked-library, signature-entitlement and provisioning-profile inspector, with separate classifications for host-capability requirements, signing/profile mismatches and runtime-only unknowns. It now also parses Mach-O `LC_SYMTAB` entries for externally defined process-wide allocator symbols (`malloc/free`, C++ `new/delete`) and reports them as a runtime-boundary risk, not as proof of a crash cause.
- `tools/compatibility/rex_allocator_assessment.py`: evidence-only classifier for visible ReX allocator roles (`AllocBlock`, `DeleteBlock`, `NewBlock`, `HostAlloc`, `HostFree`, `GetHostStats`) and process-wide allocator definitions. The IPA report now includes `allocator_assessment`; even a complete symbol match is only a candidate and `automatic_patch_allowed` remains false.
- `tools/compatibility/rex_allocator_adapter.py` and `rex_allocator_profiles.json`: versioned exact-match adapter engine and registry. Profiles require thin ARM64 Mach-O identity (UUID, file size, SHA-256), non-overlapping expected/replacement byte ranges, and optional output SHA-256. The registry is deliberately empty until the Wolverine Fix3/Asura binary diff is independently verified.
- `patch-rex-allocator-adapters.py`: injects an app-scoped runtime gate into `LCAppInfo.m` before LiveContainer's normal executable patch and signing. It considers the guest executable, dylibs and framework binaries, applies only one exact matching profile, then forces the existing normal signing path. Unknown, changed, ambiguous or incomplete binaries are left untouched. With the current empty registry it only logs that no guest binaries were modified.
- `tests/test_rex_allocator_adapter.py` and `tests/test_rex_allocator_runtime_patch.py`: cover exact identity matching, byte preconditions, safe rejection, and injection order. Codemagic compiles and runs them.
- `tests/test_rex_allocator_assessment.py` and an IPA-level integration test cover complete, partial, process-only and no-symbol cases. Codemagic compiles the new module/tests and runs them through the existing unittest discovery step.
- `tests/test_ipa_inspector.py`: synthetic IPA and classification-boundary tests run in Codemagic.
- `tests/test_compatibility_patch.py`: applies the diagnostic patch to the exact pinned upstream `LCAppInfo.m` in CI and verifies that signing APIs and entitlement claims remain untouched.
- `patch-compatibility-diagnostics.py`: adds a pre-mutation guest/host entitlement comparison and signing-stage events to `Documents/NexoraCompatibility.log`. It records the guest bundle ID, executable, patch/sign decision, skip reason and signing result; it never records certificate passwords, provisioning contents or entitlement values.
- `tests/test_compatibility_patch.py`: verifies that the patch injects diagnostics without changing the signing API or adding entitlement claims.
- The Codemagic workflow compiles the tools, runs all compatibility unit tests, applies the diagnostic patch and includes the changed `LCAppInfo.m` in the reviewed source-file allowlist.
- The Python inspector is currently a CI/development utility; it is not yet exposed as an in-app report screen. The installed app currently gets only the pre-signing guest/host entitlement-key diagnostics.

The ReX runtime gate is present but inactive with the empty registry. When a verified profile is added, it will modify only an exact-matching guest Mach-O before the existing LiveContainer patch/sign stage; it does not change host-wide allocators, entitlements, or the guest launch path.

## Newly identified runtime-boundary risk: allocator ownership

A public iOS porting project using the same REX/SDL3/Xenos library family documents a concrete LiveContainer incompatibility: its native-port runtime replaces global C++ `operator new/delete`; inside LiveContainer, the system C++ library can allocate/free across different allocator implementations. The project therefore excludes that native runtime from its emulator-only IPA. This is a credible mechanism for the invalid-free signature seen in the Asura crash, but it does **not** prove Asura exports the same symbols or that allocator mismatch is the only fault. See the upstream project's [LiveContainer notes](https://github.com/ibuhs/Xenith#inside-livecontainer) and [edition boundary](https://github.com/ibuhs/Xenith/blob/9fabdc7e1865a8486296aa2258ff8310037befa2/ios-app/edition.h).

The Asura crash also shows UIKit trait/layout work during SDL event pumping. Treat that as a second lead, not as proof that `UISegmentedControl` caused the failure. A worker-thread invalid-free may be an earlier heap ownership bug surfacing during thread teardown. The new inspector checks visible global allocator definitions where an unstripped Mach-O symbol table is available; stripped binaries may not expose enough evidence.

Do not add a global allocator hook or replace guest allocation functions based only on this clue. A safe fix must preserve allocation/free pairing for every allocator family and be limited to the guest runtime that demonstrably owns those allocations.

## Fundamental boundary

A guest executes inside a host-controlled LiveContainer process/extension. Its code signature and provisioning profile do not become an independently installed iOS application identity. A guest cannot acquire arbitrary Apple-authorized entitlements merely because those keys appear in its original IPA or Info.plist.

The engine must distinguish:
1. Requirements that can be adapted in user space (paths, bundle metadata, supported library loading, resource lookup, selected API shims).
2. Requirements that can be mapped only when the host already possesses the corresponding authorized capability and the mapping is safe.
3. Requirements that need an independently signed/installed app identity, privileged Apple entitlement, external service configuration, or unsupported OS behavior. These must be reported as hard/conditional blockers, not bypassed.

## Planned architecture

### 1. IPA Inspector (read-only)

Analyze an imported IPA before launch:

- Validate ZIP structure and locate the main app.
- Parse all Info.plist files, nested frameworks, dylibs, app extensions, PlugIns, Watch apps and embedded provisioning profiles.
- Read executable architectures, minimum OS, Mach-O load commands, rpaths, linked dylibs and weak imports.
- Extract signed entitlements where present and compare them with the embedded provisioning profile's authorized entitlements when available.
- Detect URL schemes, document types, background modes, required device capabilities, Game Center / Push / App Groups / Keychain declarations and known anti-cheat/DRM indicators.
- Produce a deterministic report with evidence, confidence and severity. No binary mutation in this phase.

### 2. Compatibility classifier

Classify each finding as:
- Supported by current Nexora runtime.
- Adaptable by a narrowly scoped compatibility shim.
- Requires a host capability that must be verified.
- Not emulatable by the container / requires native installation or service-side support.
- Unknown; requires a real launch trace.

### 3. Runtime adapters (later, per proven issue)

Adapters are opt-in per app and isolated by bundle ID. Initial candidates only after evidence:
- resource and executable path normalization;
- framework/rpath resolution diagnostics;
- selected container and bundle identity compatibility;
- safe API behavior shims where the host process can legitimately provide the behavior.

No generic entitlement spoofing, no copying arbitrary private system frameworks, and no global hooks without a demonstrated failing test.

### 4. Launch diagnostics

Record structured, app-scoped stages and errors around bundle resolution, signing, Mach-O loading, dyld image loading, guest initialization and first-frame completion. Avoid logging secrets, provisioning contents, tokens or user data.

## Non-regression requirements

- Do not modify the working PiP/background-audio behavior.
- Do not change the multitasking enable/disable gate or switcher behavior.
- Do not remove or replace built-in SideStore, StikJIT, Strata, wallpaper or current home-screen behavior.
- Keep compatibility work behind a separate feature branch and app-scoped flags.
- Every runtime adapter needs a positive test and a negative control demonstrating it does not affect unrelated apps.

## First implementation milestones

1. Complete static IPA Inspector without modifying guest binaries.
2. Add a report view / exportable diagnostic report.
3. Test against at least one known-good IPA and one known-failing IPA.
4. Correlate inspector findings with a real device launch log.
5. Implement only the first proven compatibility fix, then run full Codemagic build and device regression tests.

## Required test input

For the first failing-game case, retain:
- the exact IPA that fails (or at minimum its app bundle and metadata);
- the Nexora version/build and iOS version;
- the exact launch behavior (instant exit, black screen, hang, crash after splash);
- the local crash report or Nexora launch diagnostic log.

Without a failing IPA or crash trace, a universal runtime patch would be guesswork.
