#!/usr/bin/env bash
set -euo pipefail

ROOT="$CM_BUILD_DIR"
SOURCE_DIR="$ROOT/source"
PATCH_FILE="$ROOT/patches/native-home-paging.patch"
ARCHIVE_URL="https://github.com/kamilovnazar3-ui/LiveContainer-Home-Build-/releases/download/home-v35/LiveContainer-Home-v35-source-patch.zip"
EXPECTED_SHA256="ab055c8530f4c754ed66af644037e9230ccf7d958767229d111e898cd59a0804"
SOURCE_REF="${SOURCE_REF:-main}"
SCHEME="LiveContainer"

cd "$ROOT"
test -f "$PATCH_FILE"

echo "==> Checkout LiveContainer source ref: $SOURCE_REF"
git clone --recurse-submodules https://github.com/LiveContainer/LiveContainer.git "$SOURCE_DIR"
git -C "$SOURCE_DIR" checkout "$SOURCE_REF"
git -C "$SOURCE_DIR" submodule update --init --recursive

echo "==> Download and verify Home v35 source snapshot"
curl -L --fail --retry 3 -o "$ROOT/home-v35.zip" "$ARCHIVE_URL"
ACTUAL_SHA256="$(shasum -a 256 "$ROOT/home-v35.zip" | awk '{print $1}')"
echo "Home v35 SHA256: $ACTUAL_SHA256"
test "$ACTUAL_SHA256" = "$EXPECTED_SHA256"
mkdir -p "$ROOT/home-v35"
unzip -q "$ROOT/home-v35.zip" -d "$ROOT/home-v35"
PATCH_ROOT="$ROOT/home-v35/LiveContainer-nightly"
test -f "$PATCH_ROOT/LiveContainer.xcodeproj/project.pbxproj"
test -f "$PATCH_ROOT/.github/build_github.sh"
rsync -a --delete --exclude='.git/' --exclude='.gitmodules' --exclude='Dependencies/' --exclude='litehook/' "$PATCH_ROOT/" "$SOURCE_DIR/"

echo "==> Apply the same v35 compatibility fixes as the GitHub workflow"
python3 - <<'PY'
from pathlib import Path
import re

root = Path("source")
p = root / "LiveContainerSwiftUI/MultitaskSupport/MultitaskDockView.swift"
s = p.read_text()
fixed = s.replace(r'\\.isKeyWindow', r'\.isKeyWindow')
if fixed == s:
    raise SystemExit("Expected doubled-backslash key path not found; refusing silent patch")
p.write_text(fixed)
print("Fixed escaped Swift key path in MultitaskDockView.swift")

patched = 0
for swift_file in root.rglob("*.swift"):
    text = swift_file.read_text()
    updated = text.replace("homePresentationController = home", "self.homePresentationController = home")
    if updated != text:
        swift_file.write_text(updated)
        patched += 1
        print(f"Added explicit self in {swift_file}")
print(f"Explicit-self fixes applied: {patched}")

home = root / "LiveContainerSwiftUI/MultitaskSupport/LiveContainerHomeView.swift"
hs = home.read_text()
anchor = '    @AppStorage("LCHomeGestureDistance", store: LCUtils.appGroupUserDefault) private var gestureDistance = 80.0'
props = anchor + '''
    @AppStorage("LCHomeFavoriteBundleIDs", store: LCUtils.appGroupUserDefault) private var favoriteBundleIDs = ""
    @AppStorage("LCHomeAppOrder", store: LCUtils.appGroupUserDefault) private var appOrder = ""
    @AppStorage("LCHomeFolders", store: LCUtils.appGroupUserDefault) private var foldersData = "[]"'''
if hs.count(anchor) != 2:
    raise SystemExit(f"Expected two gestureDistance declarations; found {hs.count(anchor)}")
before, after = hs.split("private struct LiveContainerHomeCustomizationView: View", 1)
if "private var favoriteBundleIDs" not in after:
    after = after.replace(anchor, props, 1)
hs = before + "private struct LiveContainerHomeCustomizationView: View" + after
hs = hs.replace('''Slider(value: $iconScale, in: 0.75...1.4) {
                              Text("Icon size")
                          }''', 'Slider(value: $iconScale, in: 0.75...1.4)')
hs = hs.replace('''Slider(value: $cornerRadius, in: 8...30) {
                              Text("Corner radius")
                          }''', 'Slider(value: $cornerRadius, in: 8...30)')
home.write_text(hs)

settings = root / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
ss = settings.read_text()
marker = "hostJITStatus = LCHostJITProbe.status()"
if marker not in ss:
    raise SystemExit("Settings onAppear marker not found")
if "reloadJITHistory()" not in ss[ss.index(marker):ss.index(marker) + 180]:
    ss = ss.replace(marker, marker + "\n            reloadJITHistory()", 1)
ss, removed = re.subn(r"(?m)^[ \t]*\.onAppear\(perform: reloadJITHistory\)[ \t]*\n", "", ss)
print(f"Removed misplaced reloadJITHistory modifiers: {removed}")
settings.write_text(ss)

shared = root / "LiveContainerSwiftUI/Utilities/Shared.swift"
sh = shared.read_text()
enum_anchor = "public enum LCTabIdentifier: Hashable {\n"
if enum_anchor not in sh:
    raise SystemExit("LCTabIdentifier enum anchor not found")
enum_start = sh.index(enum_anchor)
enum_end = sh.index("\n}", enum_start)
enum_body = sh[enum_start:enum_end]
if "case home" not in enum_body:
    sh = sh[:enum_end] + "\n    case home" + sh[enum_end:]
sh = sh.replace("@Published var selectedTab: LCTabIdentifier = .apps",
                "@Published var selectedTab: LCTabIdentifier = .home", 1)
shared.write_text(sh)

tabs = root / "LiveContainerSwiftUI/Views/LCTabView.swift"
ts = tabs.read_text()
tab_anchor = "        TabView(selection: $sharedModel.selectedTab) {\n"
home_tab = '''            if #available(iOS 16.0, *) {
                      LiveContainerHomeView()
                          .tabItem {
                              Label("Home", systemImage: "house.fill")
                          }
                          .tag(LCTabIdentifier.home)
                  }
          '''
if "LiveContainerHomeView()" not in ts:
    if tab_anchor not in ts:
        raise SystemExit("LCTabView TabView anchor not found")
    ts = ts.replace(tab_anchor, tab_anchor + home_tab, 1)
tabs.write_text(ts)
print("Applied v35 compatibility and Home navigation fixes")
PY

echo "==> Apply Native Home paging patch"
cd "$SOURCE_DIR"
git apply --check "$PATCH_FILE"
git apply "$PATCH_FILE"
grep -Fq 'tabViewStyle(.page(indexDisplayMode: .never))' LiveContainerSwiftUI/MultitaskSupport/LiveContainerHomeView.swift
echo "Native Home paging patch applied."

echo "==> Install build tools"
command -v xcbeautify >/dev/null 2>&1 || brew install xcbeautify
command -v ldid >/dev/null 2>&1 || brew install ldid
if ! command -v dylibify >/dev/null 2>&1; then
  curl -L --fail --retry 3 -o "$ROOT/dylibify" https://github.com/LiveContainer/dylibify/releases/download/1.0/dylibify
  chmod +x "$ROOT/dylibify"
  sudo mv "$ROOT/dylibify" /usr/local/bin/dylibify
fi

echo "==> Build unsigned IPA archive"
PROJECT="$(find . -maxdepth 2 \( -name '*.xcworkspace' -o -name '*.xcodeproj' \) -print -quit)"
if [ -z "$PROJECT" ]; then
  echo "No Xcode workspace or project found" >&2
  exit 1
fi
if [[ "$PROJECT" == *.xcworkspace ]]; then
  PROJECT_FLAG="-workspace"
else
  PROJECT_FLAG="-project"
fi
set -o pipefail
xcodebuild archive \
  "$PROJECT_FLAG" "$PROJECT" \
  -scheme "$SCHEME" \
  -archivePath archive.xcarchive \
  -sdk iphoneos \
  -configuration Release \
  -destination 'generic/platform=iOS' \
  IPHONEOS_DEPLOYMENT_TARGET=16.0 \
  SWIFT_VERSION=5.0 \
  CODE_SIGNING_ALLOWED=NO 2>&1 | tee build-xcodebuild.log | xcbeautify

echo "==> Package IPA"
export scheme="$SCHEME"
export archive_path="archive"
sh .github/build_github.sh

test -f LiveContainer.ipa
echo "Build finished: $SOURCE_DIR/LiveContainer.ipa"
