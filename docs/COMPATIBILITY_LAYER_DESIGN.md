# Nexora Compatibility Layer

Status: design and audit phase. This document does not change the guest runtime.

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
