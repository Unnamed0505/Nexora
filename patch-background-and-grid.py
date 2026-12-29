#!/usr/bin/env python3
"""Preserve the active guest across host background transitions and make the home grid truly adaptive."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-background-and-grid.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}: {path.relative_to(root)}")


# 1. Port Strata's optional background audio keep-alive.
# The audio session belongs to the in-process guest. A zero-volume, mixable audio
# stream keeps that process eligible for the iOS background audio execution mode
# while preserving the guest's own category/mode/options for restoration.
bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    '#import "StrataProcessMemory.h"\n',
    '#import "StrataProcessMemory.h"\n@import AVFoundation;\n',
    "import AVFoundation for guest background keep-alive"
)

keep_alive_functions = r"""
// Optional background keep-alive, matching Strata's proven in-process guest path.
// The silent stream is mixable and zero-volume, so guest audio remains audible.
static AVAudioPlayer *strataKeepAlivePlayer;
static AVAudioSessionCategory strataSavedCategory;
static AVAudioSessionMode strataSavedMode;
static AVAudioSessionCategoryOptions strataSavedOptions;
static BOOL strataKeepAliveSessionActive = NO;

static NSData *StrataSilentWAV(void) {
    const uint32_t rate = 8000, samples = 8000, dataSize = samples * 2;
    NSMutableData *data = [NSMutableData dataWithCapacity:44 + dataSize];
    uint32_t chunk = 36 + dataSize, fmtSize = 16, byteRate = rate * 2;
    uint16_t pcm = 1, channels = 1, align = 2, bits = 16;
    [data appendBytes:"RIFF" length:4];
    [data appendBytes:&chunk length:4];
    [data appendBytes:"WAVEfmt " length:8];
    [data appendBytes:&fmtSize length:4];
    [data appendBytes:&pcm length:2];
    [data appendBytes:&channels length:2];
    [data appendBytes:&rate length:4];
    [data appendBytes:&byteRate length:4];
    [data appendBytes:&align length:2];
    [data appendBytes:&bits length:2];
    [data appendBytes:"data" length:4];
    [data appendBytes:&dataSize length:4];
    [data increaseLengthBy:dataSize];
    return data;
}

static void StrataKeepAliveRestoreAudioSession(void) {
    if (!strataKeepAliveSessionActive) return;
    AVAudioSession *session = AVAudioSession.sharedInstance;
    NSError *restoreError = nil;
    if (![session setCategory:strataSavedCategory
                        mode:(strataSavedMode ?: AVAudioSessionModeDefault)
                     options:strataSavedOptions
                       error:&restoreError]) {
        NSLog(@"[LCBackgroundAudio] failed to restore guest audio session: %@", restoreError);
    }
    strataKeepAliveSessionActive = NO;
}

static void StrataKeepAliveStart(void) {
    if (strataKeepAlivePlayer || ![lcSharedDefaults boolForKey:@"StrataKeepGuestAlive"]) return;

    AVAudioSession *session = AVAudioSession.sharedInstance;
    strataSavedCategory = session.category;
    strataSavedMode = session.mode;
    strataSavedOptions = session.categoryOptions;

    NSError *error = nil;
    if (![session setCategory:AVAudioSessionCategoryPlayback
                         mode:AVAudioSessionModeDefault
                      options:AVAudioSessionCategoryOptionMixWithOthers
                        error:&error] ||
        ![session setActive:YES error:&error]) {
        NSLog(@"[LCBackgroundAudio] could not activate keep-alive audio session: %@", error);
        return;
    }
    strataKeepAliveSessionActive = YES;

    strataKeepAlivePlayer = [[AVAudioPlayer alloc] initWithData:StrataSilentWAV() error:&error];
    strataKeepAlivePlayer.numberOfLoops = -1;
    strataKeepAlivePlayer.volume = 0.0;
    if (!strataKeepAlivePlayer || ![strataKeepAlivePlayer play]) {
        NSLog(@"[LCBackgroundAudio] silent keep-alive playback failed: %@", error);
        [strataKeepAlivePlayer stop];
        strataKeepAlivePlayer = nil;
        StrataKeepAliveRestoreAudioSession();
        return;
    }

    NSLog(@"[LCBackgroundAudio] silent mixable keep-alive started");
}

static void StrataKeepAliveStop(void) {
    if (strataKeepAlivePlayer) {
        [strataKeepAlivePlayer stop];
        strataKeepAlivePlayer = nil;
    }
    StrataKeepAliveRestoreAudioSession();
    NSLog(@"[LCBackgroundAudio] keep-alive stopped; guest audio session restored");
}
"""

replace_once(
    bootstrap,
    "\nint LiveContainerMain(int argc, char *argv[]) {",
    "\n" + keep_alive_functions + "\nint LiveContainerMain(int argc, char *argv[]) {",
    "add Strata silent audio keep-alive implementation"
)

replace_once(
    bootstrap,
    """    NSSetUncaughtExceptionHandler(&exceptionHandler);
    if (selectedApp || isSideStore) {""",
    """    NSSetUncaughtExceptionHandler(&exceptionHandler);

    // In-process guests share LiveContainer's audio session. Keep them eligible
    // for background audio execution while the host is away, then restore their
    // original audio category when LiveContainer returns. LiveProcess guests use
    // their own process-level audio session and the extension's audio background mode.
    if (!isLiveProcess && selectedApp && !isSideStore) {
        [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationDidEnterBackgroundNotification
                                                         object:nil
                                                          queue:nil
                                                     usingBlock:^(NSNotification *note) {
            StrataKeepAliveStart();
        }];
        [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationWillEnterForegroundNotification
                                                         object:nil
                                                          queue:nil
                                                     usingBlock:^(NSNotification *note) {
            StrataKeepAliveStop();
        }];
    }

    if (selectedApp || isSideStore) {""",
    "start and stop keep-alive with host background transitions"
)

# Expose the same opt-in as Strata. It is disabled by default and can be enabled
# in Settings; the original Strata build uses the same default.
settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
replace_once(
    settings,
    "                multitaskSettingsSection\n",
    "                multitaskSettingsSection\n                LCBackgroundKeepAliveSettingsSection()\n",
    "add the background audio keep-alive Settings section"
)
if "private struct LCBackgroundKeepAliveSettingsSection: View" in settings.read_text():
    raise SystemExit("Background audio Settings helper already exists; refusing duplicate append.")
settings.write_text(settings.read_text() + r"""

private struct LCBackgroundKeepAliveSettingsSection: View {
    @AppStorage("StrataKeepGuestAlive", store: LCUtils.appGroupUserDefault)
    private var keepGuestAlive = false

    var body: some View {
        Section {
            Toggle("Keep running app alive in the background", isOn: $keepGuestAlive)
        } footer: {
            Text("Uses silent, mixed background audio to keep an in-process guest running while LiveContainer is away. This uses more battery. iOS may still terminate an app under memory pressure.")
        }
    }
}
""" + "\n")

# The host app and LiveProcess extension both need the audio background mode.
for plist in (
    root / "LiveContainer/Info.plist",
    root / "LiveProcess/Info.plist",
):
    plist_text = plist.read_text()
    if "<key>UIBackgroundModes</key>" not in plist_text or "<string>audio</string>" not in plist_text:
        raise SystemExit(f"Background audio preflight: audio UIBackgroundMode is missing from {plist}")

# 2. Derive row count from the measured viewport and actual tile height.
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    '    @Environment(\\.verticalSizeClass) private var verticalSizeClass\n',
    '    @Environment(\\.verticalSizeClass) private var verticalSizeClass\n    @State private var measuredGridRowCount = 6\n',
    "store the measured number of visible desktop rows"
)

replace_once(
    app_list,
    """    private var appGridRowCount: Int {
        verticalSizeClass == .compact ? 3 : 6
    }""",
    """    private var appGridRowCount: Int {
        min(max(measuredGridRowCount, 1), 12)
    }

    private func updateGridRowCount(for viewportHeight: CGFloat) {
        guard viewportHeight > 0 else { return }

        let rowHeight = LCAppBannerRootView.bannerHeight
        let rowSpacing: CGFloat = 3
        let minimumRows = verticalSizeClass == .compact ? 2 : 3
        let isSearching = !searchContext.debouncedQuery.isEmpty
        let itemCount = isSearching ? filteredApps.count : sortedApps.count
        var candidateRows = 12
        var lowestCandidate = candidateRows

        // Page controls alter the usable height, and the page count depends on
        // the row count. Solve locally so SwiftUI receives one stable row count.
        for _ in 0..<8 {
            let candidateCapacity = max(1, appGridColumnCount * candidateRows)
            let requiredPages = max(1, (itemCount + candidateCapacity - 1) / candidateCapacity)
            let pageCount = isSearching ? requiredPages : max(savedHomePageCount, requiredPages)
            // Reserve the same control area on every page. Tying the grid's
            // measured height to homePage makes the viewport resize as soon as
            // TabView crosses its selection threshold during an active swipe.
            let reservesAddPage = !isSearching
            let reservesDeletePage = !isSearching && savedHomePageCount > requiredPages
            let controlsHeight: CGFloat = (reservesAddPage ? 38 : 0)
                + (pageCount > 1 ? 26 : 0)
                + (reservesDeletePage ? 28 : 0)
            let usableHeight = max(0, viewportHeight - controlsHeight - 4)
            let fittedRows = Int(floor((usableHeight + rowSpacing) / (rowHeight + rowSpacing)))
            let nextRows = min(max(fittedRows, minimumRows), 12)
            lowestCandidate = min(lowestCandidate, nextRows)

            if nextRows == candidateRows {
                lowestCandidate = nextRows
                break
            }
            candidateRows = nextRows
        }

        if lowestCandidate != measuredGridRowCount {
            measuredGridRowCount = lowestCandidate
        }
    }""",
    "calculate rows from the true viewport and scaled banner height"
)

# Keep the native interactive pager free of a second, state-driven animation.
# The page gesture itself owns the finger-following motion; an implicit spring
# keyed to homePage can restart that motion when SwiftUI commits the selection.

replace_once(
    app_list,
    """                        .onChange(of: searchContext.debouncedQuery) { _ in homePage = 0 }
                        .onChange(of: savedGridColumnCount) { _ in homePage = 0 }
                        .onChange(of: verticalSizeClass) { _ in homePage = 0 }
                        .onChange(of: homePageCount) { newCount in
                            homePage = min(homePage, max(0, newCount - 1))
                        }""",
    """                        .onAppear {
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: viewport.size.height) { newHeight in
                            updateGridRowCount(for: newHeight)
                        }
                        .onChange(of: searchContext.debouncedQuery) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: savedGridColumnCount) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: savedGridIconScale) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: verticalSizeClass) { _ in
                            homePage = 0
                            updateGridRowCount(for: viewport.size.height)
                        }
                        .onChange(of: homePageCount) { newCount in
                            homePage = min(homePage, max(0, newCount - 1))
                        }""",
    "recalculate desktop capacity when size, orientation, or icon scale changes"
)

# The app-page viewport must not change height when homePage changes. Reserve
# the controls' vertical space on every page; the controls themselves remain
# visible only on the last page. This keeps the finger-tracking coordinate space
# and page width/height stable for the entire interactive gesture.
replace_once(
    app_list,
    ".frame(height: max(0, viewport.size.height - (homePage == homePageCount - 1 ? 38 + (searchContext.debouncedQuery.isEmpty && savedHomePageCount > minimumHomePageCount ? 28 : 0) : 0) - (homePageCount > 1 ? 26 : 0)))",
    ".frame(height: max(0, viewport.size.height - (searchContext.debouncedQuery.isEmpty ? 38 + (savedHomePageCount > minimumHomePageCount ? 28 : 0) : 0) - (homePageCount > 1 ? 26 : 0)))",
    "keep the page viewport height stable while swiping"
)

# Keep the enclosing stack's total height stable when last-page controls hide.
replace_once(
    app_list,
    """                                .buttonStyle(.plain)
                            }
                        }

                        if homePageCount > 1 {""",
    """                                .buttonStyle(.plain)
                            }
                        } else {
                            // Reserve the same Add/Delete control slot on every page.
                            Color.clear.frame(height: searchContext.debouncedQuery.isEmpty
                                ? 38 + (savedHomePageCount > minimumHomePageCount ? 28 : 0)
                                : 0)
                        }

                        if homePageCount > 1 {""",
    "preserve total page-stack height on non-final pages"
)

# Move the empty-area drop target into a full-size background layer. Cell drop
# delegates remain on top, while the transparent background catches lower blank rows.
replace_once(
    app_list,
    """                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                                .contentShape(Rectangle())
                                .onDrop(
                                    of: [.text],
                                    delegate: AppGridReorderDelegate(
                                        targetIndex: min(pageIndex * appPageCapacity + pageApps.count, sharedAppSortManager.sortedApps.count),
                                        isEnabled: searchContext.debouncedQuery.isEmpty,
                                        draggedAppID: $draggedAppID,
                                        sortManager: sharedAppSortManager
                                    )
                                )""",
    """                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                                .background {
                                    Color.clear
                                        .contentShape(Rectangle())
                                        .onDrop(
                                            of: [.text],
                                            delegate: AppGridReorderDelegate(
                                                targetIndex: min(pageIndex * appPageCapacity + pageApps.count, sharedAppSortManager.sortedApps.count),
                                                isEnabled: searchContext.debouncedQuery.isEmpty,
                                                draggedAppID: $draggedAppID,
                                                sortManager: sharedAppSortManager
                                            )
                                        )
                                }
                                .contentShape(Rectangle())""",
    "attach empty-area drop handling to the full page-sized grid background"
)

# 3. Scale actual cell height with the icon-size setting so extra vertical rows
# become physically available; the icon itself already uses the same scale transform.
banner = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
replace_once(
    banner,
    "    static let bannerHeight: CGFloat = 92",
    """    static var bannerHeight: CGFloat {
        let storedScale = LCUtils.appGroupUserDefault.double(forKey: "LCNativeGridIconScale")
        let scale = storedScale == 0 ? 1.0 : min(max(storedScale, 0.70), 1.35)
        return 92 * CGFloat(scale)
    }""",
    "make each app tile height follow the icon-size control"
)

controller = root / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerViewController.swift"
replace_once(
    controller,
    """        configuration = LCAppBannerConfiguration(
            model: model,
            dynamicColors: dynamicColors,
            darkModeIcon: darkModeIcon
        )
        refreshView()""",
    """        configuration = LCAppBannerConfiguration(
            model: model,
            dynamicColors: dynamicColors,
            darkModeIcon: darkModeIcon
        )
        preferredContentSize = CGSize(width: 0, height: LCAppBannerRootView.bannerHeight)
        bannerView.invalidateIntrinsicContentSize()
        bannerView.setNeedsLayout()
        refreshView()""",
    "refresh UIKit tile height when the user changes icon scale"
)

# 4. Final preflight guards.
final_list = app_list.read_text()
if "verticalSizeClass == .compact ? 3 : 6" in final_list:
    raise SystemExit("Final preflight: fixed three/six-row desktop capacity remains.")
if "private func updateGridRowCount(for viewportHeight: CGFloat)" not in final_list:
    raise SystemExit("Final preflight: measured row-count calculation is missing.")
if ".animation(.spring(response: 0.34, dampingFraction: 0.92), value: homePage)" in final_list:
    raise SystemExit("Final preflight: implicit page-selection spring can interfere with the interactive swipe.")
if ".onChange(of: homePage)" in final_list:
    raise SystemExit("Final preflight: page selection must not trigger grid-height recalculation.")
if "viewport.size.height - (homePage == homePageCount - 1 ?" in final_list:
    raise SystemExit("Final preflight: page viewport height still depends on the selected page.")
if ".animation(searchContext.isTyping ? nil : .easeInOut, value: filteredApps)" in final_list:
    raise SystemExit("Final preflight: heavy whole-grid data animation has returned.")
if ".background {" not in final_list or "targetIndex: min(pageIndex * appPageCapacity + pageApps.count" not in final_list:
    raise SystemExit("Final preflight: full-size lower-page drop target is missing.")
if "static var bannerHeight: CGFloat" not in banner.read_text():
    raise SystemExit("Final preflight: tile height is not linked to icon scale.")

bootstrap_text = bootstrap.read_text()
for marker in (
    "AVAudioSessionCategoryPlayback",
    "AVAudioSessionCategoryOptionMixWithOthers",
    "strataKeepAlivePlayer.volume = 0.0",
    "StrataKeepAliveStart();",
    "StrataKeepAliveStop();",
    "StrataKeepGuestAlive",
    "UIApplicationDidEnterBackgroundNotification",
    "UIApplicationWillEnterForegroundNotification",
):
    if marker not in bootstrap_text:
        raise SystemExit(f"Background audio preflight: keep-alive implementation is missing: {marker}")

settings_text = settings.read_text()
if settings_text.count("private struct LCBackgroundKeepAliveSettingsSection: View") != 1:
    raise SystemExit("Background audio preflight: Settings control is missing or duplicated.")
if settings_text.count("LCBackgroundKeepAliveSettingsSection()") != 1:
    raise SystemExit("Background audio preflight: Settings control is not wired into the main Form.")

for relative in ("LiveContainer/Info.plist", "LiveProcess/Info.plist"):
    plist_text = (root / relative).read_text()
    if "<key>UIBackgroundModes</key>" not in plist_text or "<string>audio</string>" not in plist_text:
        raise SystemExit(f"Background audio preflight: {relative} does not declare the audio background mode.")

print("PASS: Strata audio keep-alive, guest audio-session restoration, smooth page selection, adaptive rows, scaled tiles, and full-area drops.")
