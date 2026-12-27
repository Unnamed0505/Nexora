#!/usr/bin/env bash
set -euo pipefail

ROOT="$CM_BUILD_DIR"
LC_SOURCE="$ROOT/LiveContainer"
BARI_DIR="$ROOT/baristore-source"
ASHELL_DIR="$ROOT/ashell-source"
WORK="$ROOT/output/baristore-host"
RESOURCES="$LC_SOURCE/Resources"

BARI_SHA="435d1963d97401891d337fa59de9188ab06c837b"
ASHELL_SHA="65fd19ed689262ebae83abc4cfe86492a6d2c590"

mkdir -p "$WORK" "$RESOURCES"

echo "Fetching BariStore at $BARI_SHA"
git clone --no-checkout https://github.com/barismd/BariStore.git "$BARI_DIR"
git -C "$BARI_DIR" checkout --detach "$BARI_SHA"
python3 "$ROOT/patch-bari-store-source.py" "$BARI_DIR"
python3 "$ROOT/patch-bari-store-memory.py" "$BARI_DIR"
python3 "$ROOT/patch-bari-liveprocess-memory.py" "$BARI_DIR"

run_check() {
  local label="$1"
  shift
  echo "[CHECK] $label"
  if "$@"; then
    echo "[PASS] $label"
  else
    local status=$?
    echo "[FAIL] $label (exit $status)" >&2
    exit "$status"
  fi
}

run_check "BariStore source validator" python3 "$BARI_DIR/baristore/validate.py"
run_check "BariStore options.js syntax" node --check "$BARI_DIR/baristore/page/options.js"
run_check "BariStore store.js syntax" node --check "$BARI_DIR/baristore/page/store.js"
run_check "BariStore modules.js syntax" node --check "$BARI_DIR/baristore/page/modules.js"
run_check "BariStore mine.js syntax" node --check "$BARI_DIR/baristore/page/mine.js"
run_check "state.py Increased Memory default" grep -q '"increased_memory": True' "$BARI_DIR/baristore/state.py"
run_check "guest memory grant persistence" grep -q "livecontainer-memory-grants.json" "$BARI_DIR/baristore/app.py"
run_check "guest application identifier validation" grep -q "application-identifier.*expected_application_id" "$BARI_DIR/baristore/app.py"
run_check "guest grant verification method" grep -q 'def _has_lc_memory_grant(self, bundle_id, team_id):' "$BARI_DIR/baristore/app.py"
run_check "guest profile expiry validation" grep -Fq 'item["profile_expires"] > int(time.time())' "$BARI_DIR/baristore/app.py"
run_check "catalog handoff memory option" grep -q 'increased_memory:!!page.opts?.increased_memory && !!S.setup.signed_in' "$BARI_DIR/baristore/page/modules.js"
run_check "installed app update memory option" grep -q 'increased_memory: !!S.settings.increased_memory && !!S.setup.signed_in' "$BARI_DIR/baristore/page/mine.js"
run_check "store memory availability gate" grep -q 'memoryAvailable' "$BARI_DIR/baristore/page/store.js"
run_check "LiveProcess profile selection" grep -q 'if opts.increased_memory and (b.dir == main.dir or b.dir.endswith(LIVEPROCESS_SUFFIX)):' "$BARI_DIR/baristore/install.py"
run_check "Apple Increased Memory capability request" grep -q 'portal.add_increased_memory(team, app_id)' "$BARI_DIR/baristore/install.py"
run_check "main profile memory verification" grep -Fq 'increased_memory = profiles[main.dir][2].get(INCREASED_MEMORY) is True and liveprocess_memory' "$BARI_DIR/baristore/install.py"
run_check "required memory grant enforcement" grep -q 'if opts.increased_memory and not increased_memory:' "$BARI_DIR/baristore/install.py"
run_check "profile entitlement preservation" grep -q 'wanted_entitlements(opts, entitlements)' "$BARI_DIR/baristore/install.py"
run_check "LiveProcess suffix declaration" grep -q 'LIVEPROCESS_SUFFIX = "LiveProcess.appex"' "$BARI_DIR/baristore/install.py"
run_check "LiveProcess memory state" grep -q 'liveprocess_memory =' "$BARI_DIR/baristore/install.py"
run_check "LiveProcess profile ID persistence" grep -q 'memory_ids.update(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX))' "$BARI_DIR/baristore/install.py"
node --check "$BARI_DIR/baristore/page/options.js"
node --check "$BARI_DIR/baristore/page/store.js"
node --check "$BARI_DIR/baristore/page/modules.js"
node --check "$BARI_DIR/baristore/page/mine.js"
grep -q '"increased_memory": True' "$BARI_DIR/baristore/state.py"
grep -q "livecontainer-memory-grants.json" "$BARI_DIR/baristore/app.py"
grep -q "application-identifier.*expected_application_id" "$BARI_DIR/baristore/app.py"
grep -q 'def _has_lc_memory_grant(self, bundle_id, team_id):' "$BARI_DIR/baristore/app.py"
grep -Fq 'item["profile_expires"] > int(time.time())' "$BARI_DIR/baristore/app.py" || { echo "FAIL: BariStore guest memory grant expiry validation is missing" >&2; exit 1; }
grep -q 'increased_memory:!!page.opts?.increased_memory && !!S.setup.signed_in' "$BARI_DIR/baristore/page/modules.js"
grep -q 'increased_memory: !!S.settings.increased_memory && !!S.setup.signed_in' "$BARI_DIR/baristore/page/mine.js"
grep -q 'memoryAvailable' "$BARI_DIR/baristore/page/store.js"
grep -q 'if opts.increased_memory and (b.dir == main.dir or b.dir.endswith(LIVEPROCESS_SUFFIX)):' "$BARI_DIR/baristore/install.py"
grep -q 'portal.add_increased_memory(team, app_id)' "$BARI_DIR/baristore/install.py"
grep -Fq 'increased_memory = profiles[main.dir][2].get(INCREASED_MEMORY) is True and liveprocess_memory' "$BARI_DIR/baristore/install.py"
grep -q 'if opts.increased_memory and not increased_memory:' "$BARI_DIR/baristore/install.py"
grep -q 'wanted_entitlements(opts, entitlements)' "$BARI_DIR/baristore/install.py"
grep -q 'LIVEPROCESS_SUFFIX = "LiveProcess.appex"' "$BARI_DIR/baristore/install.py"
grep -q 'b.dir.endswith(LIVEPROCESS_SUFFIX)' "$BARI_DIR/baristore/install.py"
grep -q 'liveprocess_memory =' "$BARI_DIR/baristore/install.py"
grep -q 'memory_ids.update(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX))' "$BARI_DIR/baristore/install.py"

python3 - "$BARI_DIR" <<'PY'
from pathlib import Path
import subprocess
import sys
root = Path(sys.argv[1])
expected = {
    "baristore/page/options.js",
    "baristore/page/store.js",
    "baristore/state.py",
    "baristore/page/modules.js",
    "baristore/page/mine.js",
    "baristore/app.py",
    "baristore/web.py",
    "baristore/lang/ru.json",
    "baristore/update.py",
    "baristore/install.py",
}
status = subprocess.check_output(
    ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
    text=True
)
actual = {line[3:] for line in status.splitlines()}
if actual != expected:
    raise SystemExit(f"Unexpected BariStore source modifications: {sorted(actual)}")
PY

TARBALL_ROOT="$WORK/tar-root/BariStore-$BARI_SHA"
mkdir -p "$TARBALL_ROOT"
ditto "$BARI_DIR/baristore" "$TARBALL_ROOT/baristore"
cp "$BARI_DIR/LICENSE" "$TARBALL_ROOT/LICENSE"
tar -czf "$WORK/BariStore-source.tar.gz" -C "$WORK/tar-root" "BariStore-$BARI_SHA"
test -s "$WORK/BariStore-source.tar.gz"
tar -tzf "$WORK/BariStore-source.tar.gz" | grep "BariStore-$BARI_SHA/baristore/validate.py" >/dev/null
tar -tzf "$WORK/BariStore-source.tar.gz" | grep "BariStore-$BARI_SHA/baristore/crypto.py" >/dev/null

echo "Fetching a-Shell mini at $ASHELL_SHA"
git clone --no-checkout https://github.com/holzschu/a-shell.git "$ASHELL_DIR"
git -C "$ASHELL_DIR" checkout --detach "$ASHELL_SHA"
git -C "$ASHELL_DIR" submodule update --init -- SwiftTerm
mkdir -p "$ASHELL_DIR/Resources_mini"
cp "$WORK/BariStore-source.tar.gz" "$ASHELL_DIR/Resources_mini/BariStore-source.tar.gz"
cp "$BARI_DIR/docs/install.sh" "$ASHELL_DIR/Resources_mini/BariStore-install.sh"
cp "$ROOT/patch-bari-store-source.py" "$ASHELL_DIR/Resources_mini/patch-bari-store-source.py"
cp "$ROOT/patch-bari-store-memory.py" "$ASHELL_DIR/Resources_mini/patch-bari-store-memory.py"
cp "$ROOT/patch-bari-liveprocess-memory.py" "$ASHELL_DIR/Resources_mini/patch-bari-liveprocess-memory.py"
sh -n "$ASHELL_DIR/Resources_mini/BariStore-install.sh"
python3 "$ROOT/patch-ashell-artifact-download.py" "$ASHELL_DIR"
python3 "$ROOT/patch-ashell-ios27.py" "$ASHELL_DIR"
python3 "$ROOT/patch-ashell-bari-exec.py" "$ASHELL_DIR"
grep -q 'payload.utf8.count <= 131072' "$ASHELL_DIR/a-Shell/SceneDelegate.swift"
grep -q 'sidestoreData.utf8.count <= 65536' "$ASHELL_DIR/a-Shell/SceneDelegate.swift"
grep -q 'Data(base64Encoded: sidestoreData)' "$ASHELL_DIR/a-Shell/SceneDelegate.swift"
grep -q 'BARISTORE_PATCH_LIVEPROCESS' "$ASHELL_DIR/Util/CommandEnvironment.swift"

python3 - "$ASHELL_DIR" <<'PY'
from pathlib import Path
import subprocess
import sys
root = Path(sys.argv[1])
expected = {
    "a-Shell/SceneDelegate.swift",
    "Util/CommandEnvironment.swift",
    "a-Shell.xcodeproj/project.pbxproj",
    "Resources_mini/BariStore-source.tar.gz",
    "Resources_mini/BariStore-install.sh",
    "Resources_mini/patch-bari-store-source.py",
    "Resources_mini/patch-bari-store-memory.py",
    "Resources_mini/patch-bari-liveprocess-memory.py",
    "ci/build-app.py",
}
status = subprocess.check_output(
    ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
    text=True
)
actual = {line[3:] for line in status.splitlines()}
if actual != expected:
    raise SystemExit(f"Unexpected a-Shell source modifications: {sorted(actual)}")
PY

cd "$ASHELL_DIR"

# Xcode 26+ ships Metal as an optional component. SwiftTerm contains a Metal
# shader target, so install the component in the currently selected Xcode before
# invoking the a-Shell build.
#
# On Xcode 27.2, xcrun --find metal may return the XcodeDefault stub even after
# the component is downloaded. The real compiler is mounted from Apple's
# MetalToolchain MobileAsset cryptex under /var/run/com.apple.security.cryptexd.
echo "Selected Xcode:"
xcodebuild -version
echo "Selected developer directory:"
xcode-select -p

find_real_metal_compiler() {
  local candidate
  local candidates=(
    /var/run/com.apple.security.cryptexd/mnt/com.apple.MobileAsset.MetalToolchain-*/Metal.xctoolchain/usr/bin/metal
    "$(xcode-select -p)/Toolchains/Metal.xctoolchain/usr/bin/metal"
  )
  for candidate in "${candidates[@]}"; do
    if [ -x "$candidate" ] && [[ "$candidate" == */Metal.xctoolchain/usr/bin/metal ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

METAL_COMPILER=""
if ! METAL_COMPILER="$(find_real_metal_compiler)" || ! "$METAL_COMPILER" --version >/dev/null 2>&1; then
  echo "Real Metal Toolchain compiler is not mounted; downloading the Xcode component."
  xcodebuild -downloadComponent metalToolchain
  if ! METAL_COMPILER="$(find_real_metal_compiler)"; then
    echo "ERROR: MetalToolchain was downloaded but its cryptex compiler was not found." >&2
    echo "Mounted MetalToolchain entries:" >&2
    find /var/run/com.apple.security.cryptexd/mnt -maxdepth 5 -path '*/Metal.xctoolchain/usr/bin/metal' -print 2>&1 | head -n 20 >&2 || true
    exit 1
  fi
fi

echo "Verifying the real compiler from the mounted Metal.xctoolchain:"
echo "Metal compiler path: $METAL_COMPILER"
"$METAL_COMPILER" --version

echo "Building a-Shell mini for iOS device with its pinned Python and cryptography frameworks"
ASHELL_BUILD_LOG="$WORK/a-shell-mini-xcodebuild.log"
rm -f "$ASHELL_BUILD_LOG"

# Keep the verbose Xcode output available for diagnosis, but do not force the
# user to inspect thousands of lines in Codemagic. On failure, print only the
# first real compiler diagnostics with nearby source context.
set +e
uv run ci/build-app.py build a-Shell-mini device >"$ASHELL_BUILD_LOG" 2>&1
ASHELL_BUILD_STATUS=$?
set -e

if [ "$ASHELL_BUILD_STATUS" -ne 0 ]; then
  echo "a-Shell mini build failed (exit $ASHELL_BUILD_STATUS). Extracting compiler diagnostics:"
  python3 - "$ASHELL_BUILD_LOG" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
lines = path.read_text(errors="replace").splitlines()
patterns = [
    re.compile(r"SwiftCompile|SwiftEmitModule|SwiftDriver", re.IGNORECASE),
    re.compile(r"BUILD FAILED|returned non-zero exit status", re.IGNORECASE),
]
hits = [i for i, line in enumerate(lines) if "error:" in line.lower()]
if hits:
    # Show each first-level diagnostic with a small amount of surrounding
    # context. Merge overlapping windows and cap output for readable logs.
    windows = []
    for hit in hits[:12]:
        start, end = max(0, hit - 5), min(len(lines), hit + 9)
        if windows and start <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((start, end))
    emitted = 0
    for start, end in windows:
        if emitted >= 180:
            break
        print(f"--- Xcode diagnostic lines {start + 1}-{end} ---")
        for number in range(start, min(end, start + 180 - emitted)):
            print(f"{number + 1}: {lines[number]}")
            emitted += 1
else:
    # Some Swift driver failures omit a source-level 'error:' line. In that
    # case retain the driver/compile failure summary and the final traceback.
    relevant = [i for i, line in enumerate(lines) if patterns[0].search(line) or patterns[1].search(line)]
    selected = relevant[:30] + list(range(max(0, len(lines) - 35), len(lines)))
    selected = sorted(set(selected))
    for number in selected[:100]:
        print(f"{number + 1}: {lines[number]}")

print(f"Full Xcode log retained at: {path}")
PY
  exit "$ASHELL_BUILD_STATUS"
fi

echo "a-Shell mini Xcode build completed successfully."

MINI_APP="$ASHELL_DIR/.build/app/a-Shell-mini-device/Build/Products/Debug-iphoneos/a-Shell-mini.app"

require_file() {
  local label="$1"
  local path="$2"
  if [ -s "$path" ]; then
    echo "[PASS] $label"
  else
    echo "[FAIL] $label — missing or empty: $path" >&2
    echo "Available app-bundle entries near the expected path:" >&2
    ls -la "$(dirname "$path")" 2>&1 | head -n 40 >&2 || true
    exit 1
  fi
}

require_file "a-Shell mini executable" "$MINI_APP/a-Shell-mini"
require_file "BariStore source archive resource" "$MINI_APP/BariStore-source.tar.gz"
require_file "BariStore installer resource" "$MINI_APP/BariStore-install.sh"
require_file "BariStore source self-update patcher" "$MINI_APP/patch-bari-store-source.py"
require_file "BariStore memory self-update patcher" "$MINI_APP/patch-bari-store-memory.py"
require_file "BariStore LiveProcess self-update patcher" "$MINI_APP/patch-bari-liveprocess-memory.py"
require_file "ios_system framework executable" "$MINI_APP/Frameworks/ios_system.framework/ios_system"
require_file "CPython framework executable" "$MINI_APP/Frameworks/Python.framework/Python"
require_file "CPython cffi backend executable" "$MINI_APP/Frameworks/Python-_cffi_backend.framework/Python-_cffi_backend"
require_file "CPython cryptography OpenSSL binding" "$MINI_APP/Frameworks/Python-cryptography.hazmat.bindings._openssl.framework/Python-cryptography.hazmat.bindings._openssl"
require_file "CPython cryptography padding binding" "$MINI_APP/Frameworks/Python-cryptography.hazmat.bindings._padding.framework/Python-cryptography.hazmat.bindings._padding"
require_file "PythonA interpreter executable" "$MINI_APP/Frameworks/pythonA.framework/pythonA"
require_file "PythonA cffi backend executable" "$MINI_APP/Frameworks/PythonA_cffi_backend.framework/PythonA_cffi_backend"
require_file "PythonA cryptography OpenSSL binding" "$MINI_APP/Frameworks/PythonAcryptography.hazmat.bindings._openssl.framework/PythonAcryptography.hazmat.bindings._openssl"
require_file "PythonA cryptography padding binding" "$MINI_APP/Frameworks/PythonAcryptography.hazmat.bindings._padding.framework/PythonAcryptography.hazmat.bindings._padding"

# The upstream manifest's .tar.gz files are build inputs; build-app.py unpacks them into the resource tree before Xcode copies it.
# Resources_mini/Library into the app bundle. The resulting app must contain the
# live package tree, not the input .tar.gz files.
MINI_PYTHON_LIB="$MINI_APP/Library/lib/python3.13"
require_file "CPython standard-library encodings package" "$MINI_PYTHON_LIB/encodings/__init__.py"
require_file "CPython iOS sysconfig data" "$MINI_PYTHON_LIB/_sysconfigdata__ios_arm64-iphoneos.py"
require_file "BariStore cryptography Python package" "$MINI_PYTHON_LIB/site-packages/cryptography/__init__.py"
run_check "CPython standard-library packaging check" sh "$ASHELL_DIR/scripts/python-stdlib-tests.sh" --check "$MINI_APP"
run_check "CPython bytecode packaging check" sh "$ASHELL_DIR/scripts/python-bytecode.sh" --check "$MINI_APP"

# The tarball lives in the guest bundle, so BariStore's existing installer can fetch it by file://.
cp "$WORK/BariStore-source.tar.gz" "$MINI_APP/BariStore-source.tar.gz"

python3 - "$MINI_APP/Info.plist" <<'PY'
from pathlib import Path
import plistlib
import sys

path = Path(sys.argv[1])
data = plistlib.loads(path.read_bytes())
data["CFBundleIdentifier"] = "com.barismd.baristorehost"
# LiveContainer signs guests with its permitted shared groups, not a-Shell's standalone group.
data["AppGroupIdentifier"] = "group.com.SideStore.SideStore"
data["ShellWorkerCount"] = 0
data.pop("INIntentsSupported", None)
schemes = {
    scheme
    for item in data.get("CFBundleURLTypes", [])
    for scheme in item.get("CFBundleURLSchemes", [])
}
if "ashellmini" not in schemes:
    raise SystemExit("a-Shell mini does not register its ashellmini URL scheme")
path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=False))
PY

# LiveContainer removes guest PlugIns. The embedded host uses a strict URL command route
# and Shortcuts' system Open URL action instead of a-Shell Intent/Worker extensions.
if [ -d "$MINI_APP/PlugIns" ]; then
  rm -rf "$MINI_APP/PlugIns"
fi
test ! -d "$MINI_APP/PlugIns"
# The Xcode helper deliberately builds unsigned. Keep nested frameworks launchable before LC's
# guest signer runs (it may not have a user certificate imported yet).
codesign --force --deep --sign - --timestamp=none "$MINI_APP"
codesign --verify --deep --strict --verbose=2 "$MINI_APP"
/usr/libexec/PlistBuddy -c 'Print :ShellWorkerCount' "$MINI_APP/Info.plist" | grep -qx '0'
/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$MINI_APP/Info.plist" | grep -qx 'com.barismd.baristorehost'

cat > "$WORK/A-Shell-THIRD-PARTY-NOTICES.md" <<'EOF'
# Embedded a-Shell mini notices

This hidden service guest is built from holzschu/a-shell revision
65fd19ed689262ebae83abc4cfe86492a6d2c590. The a-Shell source license is
included as A-Shell-LICENSE.txt (BSD 3-Clause).

The mini runtime includes CPython 3.13 and the native extension frameworks
pinned by the a-Shell xcfs/frameworks.json manifest at that revision.
BariStore's own THIRD_PARTY_NOTICES.md identifies the a-Shell cryptography
dependency as Apache-2.0 OR BSD-3-Clause. The corresponding upstream source
and framework pins remain in the a-Shell repository and its manifest; this
notice does not replace the licenses of those individual components.

Upstream source: https://github.com/holzschu/a-shell
CPython: https://github.com/holzschu/cpython
Cryptography: https://github.com/pyca/cryptography
EOF

cp "$BARI_DIR/LICENSE" "$RESOURCES/BariStore-LICENSE.txt"
cp "$ASHELL_DIR/LICENSE" "$RESOURCES/A-Shell-LICENSE.txt"
cp "$BARI_DIR/THIRD_PARTY_NOTICES.md" "$RESOURCES/BariStore-THIRD-PARTY-NOTICES.md"
cp "$WORK/A-Shell-THIRD-PARTY-NOTICES.md" "$RESOURCES/A-Shell-THIRD-PARTY-NOTICES.md"

rm -rf "$WORK/ipa"
mkdir -p "$WORK/ipa/Payload"
ditto "$MINI_APP" "$WORK/ipa/Payload/a-Shell-mini.app"
(
  cd "$WORK/ipa"
  /usr/bin/zip -qry "$WORK/BariStoreHost.ipa" Payload
)
test -s "$WORK/BariStoreHost.ipa"
cp "$WORK/BariStoreHost.ipa" "$RESOURCES/BariStoreHost.ipa"

python3 - "$WORK/BariStoreHost.ipa" <<'PY'
import io
import plistlib
import tarfile
import sys
import zipfile

ipa = sys.argv[1]
required = [
    "Payload/a-Shell-mini.app/a-Shell-mini",
    "Payload/a-Shell-mini.app/BariStore-source.tar.gz",
    "Payload/a-Shell-mini.app/BariStore-install.sh",
    "Payload/a-Shell-mini.app/patch-bari-store-source.py",
    "Payload/a-Shell-mini.app/patch-bari-store-memory.py",
    "Payload/a-Shell-mini.app/patch-bari-liveprocess-memory.py",
    "Payload/a-Shell-mini.app/Frameworks/ios_system.framework/ios_system",
    "Payload/a-Shell-mini.app/Frameworks/Python.framework/Python",
    "Payload/a-Shell-mini.app/Frameworks/Python-_cffi_backend.framework/Python-_cffi_backend",
    "Payload/a-Shell-mini.app/Frameworks/Python-cryptography.hazmat.bindings._openssl.framework/Python-cryptography.hazmat.bindings._openssl",
    "Payload/a-Shell-mini.app/Frameworks/Python-cryptography.hazmat.bindings._padding.framework/Python-cryptography.hazmat.bindings._padding",
    "Payload/a-Shell-mini.app/Frameworks/pythonA.framework/pythonA",
    "Payload/a-Shell-mini.app/Frameworks/PythonA_cffi_backend.framework/PythonA_cffi_backend",
    "Payload/a-Shell-mini.app/Frameworks/PythonAcryptography.hazmat.bindings._openssl.framework/PythonAcryptography.hazmat.bindings._openssl",
    "Payload/a-Shell-mini.app/Frameworks/PythonAcryptography.hazmat.bindings._padding.framework/PythonAcryptography.hazmat.bindings._padding",
]
with zipfile.ZipFile(ipa) as outer:
    bad = outer.testzip()
    if bad:
        raise SystemExit(f"Nested BariStore host IPA CRC failure: {bad}")
    names = set(outer.namelist())
    missing = [item for item in required if item not in names]
    if missing:
        raise SystemExit("Nested host IPA is incomplete: " + ", ".join(missing))
    info = plistlib.loads(outer.read("Payload/a-Shell-mini.app/Info.plist"))
    assert info["CFBundleIdentifier"] == "com.barismd.baristorehost"
    assert info["ShellWorkerCount"] == 0
    assert "INIntentsSupported" not in info
    schemes = {s for row in info.get("CFBundleURLTypes", []) for s in row.get("CFBundleURLSchemes", [])}
    assert "ashellmini" in schemes
    assert not any(n.startswith("Payload/a-Shell-mini.app/PlugIns/") for n in names)
    data = outer.read("Payload/a-Shell-mini.app/BariStore-source.tar.gz")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        members = set(source.getnames())
        assert any(n.endswith("/baristore/validate.py") for n in members)
        assert any(n.endswith("/baristore/crypto.py") for n in members)
print("PASS: hidden a-Shell mini IPA contains both Python interpreters, both cffi backends, both cryptography native-extension sets, ios_system and the pinned BariStore source archive.")
PY

echo "BariStore host IPA: $WORK/BariStoreHost.ipa"
echo "a-Shell mini runtime build and nested IPA verification completed."
