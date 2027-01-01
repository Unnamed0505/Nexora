# First IPA inspection: Asura's Wrath

Date: 2027-01-02
Branch: `nexora-compatibility-layer`
Input: user-provided `Asura’s Wrath.ipa`
Inspection type: static ZIP / Info.plist / Mach-O inspection only. No installation or runtime test was performed.

## Package identity

- App display name: Asura’s Wrath
- Bundle ID: `com.vsehblagovskiy.asura360`
- Version: `0.2.0` (build `2`)
- Executable: `Asura`
- Minimum iOS: `18.0`
- Device family: iPhone and iPad
- Main executable: ARM64 Mach-O
- Main executable size: 77,311,416 bytes
- IPA size: 29,640,351 bytes
- No app extensions or embedded.mobileprovision were found in the archive.
- No LC_CODE_SIGNATURE load command was found in the inspected main executable or bundled dylibs. This means the submitted archive does not carry an embedded Mach-O code-signature blob in those files; it does not tell us how Nexora's later signing step behaved.

## Runtime architecture

This is not a conventional native game binary. It is an app containing an Xbox 360 / Xenos-oriented runtime, SDL3, and a set of REX libraries.

Bundled dynamic libraries:

- `libSDL3.0.dylib`
- `librexbase.dylib`
- `librexppc.dylib`
- `librexapp.dylib`
- `librexkernel.dylib`
- `librexxam.dylib`
- `librexxbdm.dylib`
- `librexapu.dylib` and `librexapu-sdl3.dylib`
- `librexgpu.dylib` and `librexgpu-xenos-metal.dylib`
- `librexhid.dylib` and `librexhid-sdl3.dylib`
- `librexui.dylib` and `librexui-sdl3.dylib`
- `librexfilesystem.dylib`

The main executable links to Apple Foundation, UIKit, CoreGraphics, QuartzCore, Metal, GameController, AVFoundation, AudioToolbox, CoreFoundation, libc++, libSystem and Objective-C runtime. It declares `@executable_path/Frameworks` as an rpath, and its REX/SDL dependencies are referenced using `@rpath`.

The Metal GPU backend additionally links MetalKit, MetalFX, and the path `/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit`. This IOKit path is a high-priority item to validate on the actual iOS device/runtime: if the library is not present at that exact path or cannot be loaded in this process context, the Metal backend may fail. Static inspection alone does not establish that it is the cause.

## OS/build metadata

- Main executable and most bundled libraries declare iOS minimum 18.0 and SDK 27.2.
- `librexgpu-xenos-metal.dylib` declares iOS minimum 26.0 and SDK 27.3.
- The reported target device OS in the project context is iOS 27.0.1, which is above the declared minimum OS values. The SDK version is not itself a minimum-OS requirement.

## Useful diagnostic strings embedded in the app

The executable contains explicit startup diagnostics:

- `Metal view is not ready. The game has not started.`
- `Metal is unavailable. The game has not started.`
- `Metal surface unavailable`
- `Metal surface attached`
- `Asura: Metal pause not confirmed before timeout`
- `Cannot create the Metal cache. Check free space.`
- `Could not read Xbox360TOC.txt.`
- `Unsafe TOC cache.`
- `Asura-last-launch.txt`

These indicate that the app itself has a Metal surface / startup gate and writes a last-launch diagnostic file. The last-launch log is likely more useful than guessing at certificate dependencies.

## Data bundled with this IPA

The archive contains only a small subset of game-specific defaults, including Russian localization resources under `Defaults/LocalizationRU/BCGame/CookedXbox360`. No Xbox 360 disc image / ISO / XEX title executable or `Xbox360TOC.txt` was found in the IPA. This may be intentional if the app expects the user to import game data separately.

## Additional runtime evidence from the crash report

The device crash is not a dyld missing-library termination. The host process reaches SDL3 `SDLUIKitSceneDelegate postFinishLaunch` and `SDL_PumpEventsInternal`; the main thread is in UIKit trait/layout code while a worker thread terminates through `pthread_tsd_cleanup` and `malloc_report`, which reports that a pointer being freed was not allocated. This is consistent with heap corruption or allocator ownership mismatch, but the report does not identify the allocating/freeing module.

A separate public iOS project using the REX/SDL3/Xenos runtime explicitly documents a LiveContainer conflict: its native runtime replaces global C++ `operator new/delete`, and host/system C++ code can later free those allocations with a different allocator. That is a strong investigation lead because Asura bundles the same family of REX libraries; it is not proof that this exact Asura build exports those operators. Nexora's inspector is being extended to report externally defined allocator symbols when Mach-O symbol tables retain them. See [Xenith's LiveContainer compatibility notes](https://github.com/ibuhs/Xenith#inside-livecontainer) and [allocator boundary comment](https://github.com/ibuhs/Xenith/blob/9fabdc7e1865a8486296aa2258ff8310037befa2/ios-app/edition.h).

The UIKit `UISegmentedControl` / trait metadata frames may be where the main thread exposes a UIKit/layout issue or earlier memory corruption; they do not establish that the segmented control is the root cause.

## Preliminary compatibility hypotheses (not yet confirmed)

1. **Metal surface lifecycle / presentation:** the app has explicit checks that prevent game startup until its Metal view/surface is ready. A container lifecycle or scene/window transition could expose a timing issue.
2. **Metal backend dependency resolution:** verify the IOKit path and MetalKit/MetalFX availability using an on-device dyld error or launch log. Do not copy private system frameworks into Nexora as a speculative fix.
3. **Runtime launch environment:** check whether the app's SDL3/Metal initialization assumes a foreground active scene, a specific UIWindowScene, or a process-level application state that differs inside LiveContainer.
4. **External game data:** if the app launches but fails after selecting/starting the game, verify the expected imported game files and TOC separately. This is distinct from an IPA/container compatibility failure.

## Required next evidence

Obtain `Asura-last-launch.txt` from the app's Documents / Files location after one failed launch, plus the corresponding Nexora/device crash report if the process terminates. Record whether failure occurs:
- immediately on tapping the app icon;
- after the app UI appears but before the Metal surface attaches;
- after the Metal surface attaches;
- only after selecting the game / loading title data.

Do not implement an entitlement shim based on this static inspection. First correlate the failure stage with the app's own last-launch log and dyld / crash diagnostics.
