#!/usr/bin/env python3
"""Route the private BariStore guest URLs into the documented a-Shell mini command handler."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ashell-bari-exec.py <a-Shell source directory>")

root = Path(sys.argv[1]).resolve()
scene = root / "a-Shell/SceneDelegate.swift"
environment = root / "Util/CommandEnvironment.swift"
project = root / "a-Shell.xcodeproj/project.pbxproj"
archive = root / "Resources_mini/BariStore-source.tar.gz"
installer = root / "Resources_mini/BariStore-install.sh"
patch_source = root / "Resources_mini/patch-bari-store-source.py"
patch_memory = root / "Resources_mini/patch-bari-store-memory.py"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


replace_once(
    scene,
    'private let appGroupID = (Bundle.main.infoDictionary?["AppGroupIdentifier"] as? String) ?? "group.AsheKube.a-Shell"\n',
    '''private let appGroupID = (Bundle.main.infoDictionary?["AppGroupIdentifier"] as? String) ?? "group.AsheKube.a-Shell"

// LiveContainer opens the hidden a-Shell mini guest through its own registered URL scheme.
// The URL can request only BariStore commands; arbitrary shell text is never accepted.
private func bariStoreCommand(for url: URL) -> String? {
    guard url.scheme?.lowercased() == "ashellmini",
          url.user == nil, url.password == nil, url.port == nil,
          url.fragment == nil,
          let host = url.host?.lowercased(),
          ["baristore", "install", "exec"].contains(host),
          let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
        return nil
    }
    switch host {
    case "baristore":
        guard (components.queryItems ?? []).isEmpty, url.path.isEmpty else { return nil }
        return "if [ -x \\"$HOME/Documents/bin/baristore\\" ]; then baristore; else sh $BARISTORE_INSTALLER && baristore; fi"
    case "install":
        guard (components.queryItems ?? []).isEmpty, url.path.isEmpty else { return nil }
        return "sh $BARISTORE_INSTALLER && baristore"
    case "exec":
        guard components.queryItems?.count == 1,
              let encoded = components.queryItems?.first(where: { $0.name == "cmd" })?.value,
              let data = Data(base64Encoded: encoded),
              let command = String(data: data, encoding: .utf8),
              command.utf8.count <= 512,
              command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#,
                            options: .regularExpression) != nil else {
            return nil
        }
        return command
    default:
        return nil
    }
}
''',
    "add constrained BariStore URL command router"
)

# Old-style Siri Shortcuts user activity (still supported for imports from old BariStore installs).
replace_once(
    scene,
    '''                if var commandSent = fileURL.absoluteString {
                    let prefix = fileURL.scheme ?? ""
                    commandSent.removeFirst(prefix.count + 1)
                    if (commandSent.hasPrefix("//")) {
                        commandSent.removeFirst("//".count)
                    }
                    commandSent = commandSent.removingPercentEncoding!
                    // Set working directory to a safer place (also used by URL calls and extension shortcuts):''',
    '''                if var commandSent = fileURL.absoluteString {
                    if let url = URL(string: fileURL.absoluteString), let bariStoreCommand = bariStoreCommand(for: url) {
                        commandSent = bariStoreCommand
                    } else {
                        let prefix = fileURL.scheme ?? ""
                        commandSent.removeFirst(prefix.count + 1)
                        if (commandSent.hasPrefix("//")) {
                            commandSent.removeFirst("//".count)
                        }
                        commandSent = commandSent.removingPercentEncoding!
                    }
                    // Set working directory to a safer place (also used by URL calls and extension shortcuts):''',
    "route existing user-activity commands through the allowlist"
)

# iPad cold-launch Shortcut activity created from scene(openURLContexts).
replace_once(
    scene,
    '''                            commandSent.removeFirst((fileURL.scheme ?? "").count + 1)
                            if (commandSent.hasPrefix("//")) {
                                commandSent.removeFirst("//".count)
                            }
                            commandSent = commandSent.removingPercentEncoding!
                            closeAfterCommandTerminates = false''',
    '''                            if let url = URL(string: fileURL.absoluteString), let bariStoreCommand = bariStoreCommand(for: url) {
                                commandSent = bariStoreCommand
                            } else {
                                commandSent.removeFirst((fileURL.scheme ?? "").count + 1)
                                if (commandSent.hasPrefix("//")) {
                                    commandSent.removeFirst("//".count)
                                }
                                commandSent = commandSent.removingPercentEncoding!
                            }
                            closeAfterCommandTerminates = false''',
    "route iPad cold-launch shortcut activity through the allowlist"
)

# iPhone cold-launch path (scene willConnectTo).
replace_once(
    scene,
    '''                    var command = fileURL.absoluteString
                    command.removeFirst((fileURL.scheme ?? "").count + 1)
                    if (command.hasPrefix("//")) { // either ashell://command or ashell:command
                        command.removeFirst("//".count)
                    }
                    command = command.removingPercentEncoding!
                    closeAfterCommandTerminates = false''',
    '''                    var command: String
                    if let url = URL(string: fileURL.absoluteString), let bariStoreCommand = bariStoreCommand(for: url) {
                        command = bariStoreCommand
                    } else {
                        command = fileURL.absoluteString
                        command.removeFirst((fileURL.scheme ?? "").count + 1)
                        if (command.hasPrefix("//")) {
                            command.removeFirst("//".count)
                        }
                        command = command.removingPercentEncoding!
                    }
                    closeAfterCommandTerminates = false''',
    "route iPhone cold-launch URLs through the allowlist"
)

# iPhone warm-launch path (scene openURLContexts).
replace_once(
    scene,
    '''                    var command = fileURL.absoluteString
                    command.removeFirst((fileURL.scheme ?? "").count + 1)
                    if (command.hasPrefix("//")) {
                        command.removeFirst("//".count)
                    }
                    command = command.removingPercentEncoding!
                    commandQueue.async {''',
    '''                    var command: String
                    if let bariStoreCommand = bariStoreCommand(for: fileURL) {
                        command = bariStoreCommand
                    } else {
                        command = fileURL.absoluteString
                        command.removeFirst((fileURL.scheme ?? "").count + 1)
                        if (command.hasPrefix("//")) {
                            command.removeFirst("//".count)
                        }
                        command = command.removingPercentEncoding!
                    }
                    commandQueue.async {''',
    "route iPhone warm-launch URLs through the allowlist"
)

replace_once(
    environment,
    '''    setenv("TERM_PROGRAM", "a-Shell", 1) // let's inform users of who we are
    setenv("COLORTERM", "truecolor", 1) // tell programs that we can display 16-bit colors (required by Python package rich).''',
    '''    setenv("TERM_PROGRAM", "a-Shell", 1) // BariStore intentionally supports both a-Shell and a-Shell mini.
    let bariStoreArchive = URL(fileURLWithPath: resourcePath).appendingPathComponent("BariStore-source.tar.gz")
    if FileManager.default.isReadableFile(atPath: bariStoreArchive.path) {
        setenv("BARISTORE_TARBALL", bariStoreArchive.absoluteString, 1)
    }
    let bariStoreInstaller = URL(fileURLWithPath: resourcePath).appendingPathComponent("BariStore-install.sh")
    if FileManager.default.isReadableFile(atPath: bariStoreInstaller.path) {
        setenv("BARISTORE_INSTALLER", bariStoreInstaller.path, 1)
    }
    let bariStorePatchSource = URL(fileURLWithPath: resourcePath).appendingPathComponent("patch-bari-store-source.py")
    let bariStorePatchMemory = URL(fileURLWithPath: resourcePath).appendingPathComponent("patch-bari-store-memory.py")
    if FileManager.default.isReadableFile(atPath: bariStorePatchSource.path),
       FileManager.default.isReadableFile(atPath: bariStorePatchMemory.path) {
        setenv("BARISTORE_PATCH_SOURCE", bariStorePatchSource.path, 1)
        setenv("BARISTORE_PATCH_MEMORY", bariStorePatchMemory.path, 1)
    }
    setenv("COLORTERM", "truecolor", 1) // tell programs that we can display 16-bit colors (required by Python package rich).''',
    "point the BariStore installer at the bundled pinned source archive"
)

# Make the pinned BariStore source archive a real a-Shell mini bundle resource.
replace_once(
    project,
    "/* End PBXBuildFile section */",
    '''\t\tA11B570E0000000000000001 /* BariStore-source.tar.gz in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E0000000000000002 /* BariStore-source.tar.gz */; };
        A11B570E0000000000000003 /* BariStore-install.sh in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E0000000000000004 /* BariStore-install.sh */; };
        A11B570E0000000000000005 /* patch-bari-store-source.py in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E0000000000000006 /* patch-bari-store-source.py */; };
        A11B570E0000000000000007 /* patch-bari-store-memory.py in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E0000000000000008 /* patch-bari-store-memory.py */; };
/* End PBXBuildFile section */''',
    "add BariStore archive resource build-file entry"
)

replace_once(
    project,
    "/* End PBXFileReference section */",
    '''\t\tA11B570E0000000000000002 /* BariStore-source.tar.gz */ = {isa = PBXFileReference; lastKnownFileType = archive.gzip; name = "BariStore-source.tar.gz"; path = "Resources_mini/BariStore-source.tar.gz"; sourceTree = SOURCE_ROOT; };
        A11B570E0000000000000004 /* BariStore-install.sh */ = {isa = PBXFileReference; lastKnownFileType = text.script.sh; name = "BariStore-install.sh"; path = "Resources_mini/BariStore-install.sh"; sourceTree = SOURCE_ROOT; };
        A11B570E0000000000000006 /* patch-bari-store-source.py */ = {isa = PBXFileReference; lastKnownFileType = text.script.python; name = "patch-bari-store-source.py"; path = "Resources_mini/patch-bari-store-source.py"; sourceTree = SOURCE_ROOT; };
        A11B570E0000000000000008 /* patch-bari-store-memory.py */ = {isa = PBXFileReference; lastKnownFileType = text.script.python; name = "patch-bari-store-memory.py"; path = "Resources_mini/patch-bari-store-memory.py"; sourceTree = SOURCE_ROOT; };
/* End PBXFileReference section */''',
    "add BariStore archive resource file reference"
)

replace_once(
    project,
    '''\t\t\t\t229D25C12579369A004A78AC /* bin */,
\t\t\t\tA11B570E0000000000000002 /* BariStore-source.tar.gz */,
\t\t\t\tA11B570E0000000000000004 /* BariStore-install.sh */,
\t\t\t);
\t\t\tname = Resources_mini;''',
    '''\t\t\t\t229D25C12579369A004A78AC /* bin */,
\t\t\t\tA11B570E0000000000000002 /* BariStore-source.tar.gz */,
\t\t\t\tA11B570E0000000000000006 /* patch-bari-store-source.py */,
\t\t\t\tA11B570E0000000000000008 /* patch-bari-store-memory.py */,
\t\t\t);
\t\t\tname = Resources_mini;''',
    "add BariStore archive to the Resources_mini group"
)

replace_once(
    project,
    '''\t\t229D2488257931E4004A78AC /* Resources */ = {
\t\t\tisa = PBXResourcesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t\t2D38E053FCDE4311A49EFF55 /* Localizable.xcstrings in Resources */,
\t\t\t\t731431410000000000000004 /* sshStockCommands.plist in Resources */,''',
    '''\t\t229D2488257931E4004A78AC /* Resources */ = {
\t\t\tisa = PBXResourcesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t\t2D38E053FCDE4311A49EFF55 /* Localizable.xcstrings in Resources */,
\t\t\t\t731431410000000000000004 /* sshStockCommands.plist in Resources */,
\t\t\t\tA11B570E0000000000000001 /* BariStore-source.tar.gz in Resources */,
\t\t\t\tA11B570E0000000000000003 /* BariStore-install.sh in Resources */,
\t\t\t\tA11B570E0000000000000005 /* patch-bari-store-source.py in Resources */,
\t\t\t\tA11B570E0000000000000007 /* patch-bari-store-memory.py in Resources */,''',
    "copy BariStore source archive into the a-Shell mini app bundle"
)

if not archive.is_file() or archive.stat().st_size == 0:
    raise SystemExit(f"preflight: pinned BariStore source archive is missing: {archive}")
if not installer.is_file() or installer.stat().st_size == 0:
    raise SystemExit(f"preflight: pinned BariStore installer is missing: {installer}")
for patcher in (patch_source, patch_memory):
    if not patcher.is_file() or patcher.stat().st_size == 0:
        raise SystemExit(f"preflight: BariStore self-update patcher is missing: {patcher}")

source = scene.read_text()
if "private func bariStoreCommand(for url: URL) -> String?" not in source:
    raise SystemExit("preflight: BariStore URL router was not installed")
if source.count("bariStoreCommand(for: url)") < 3 or source.count("bariStoreCommand(for: fileURL)") != 1:
    raise SystemExit("preflight: all a-Shell URL entry points must route through the allowlist")
if 'command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#' not in source:
    raise SystemExit("preflight: BariStore CLI allowlist is missing")
if any(marker not in environment.read_text() for marker in ("BARISTORE_TARBALL", "BARISTORE_INSTALLER", "BARISTORE_PATCH_SOURCE", "BARISTORE_PATCH_MEMORY")):
    raise SystemExit("preflight: bundled BariStore archive, installer or self-update patcher path is missing")
if "Documents/bin/baristore" not in source:
    raise SystemExit("preflight: first-run BariStore bootstrap is missing")
project_source = project.read_text()
for marker in ("BariStore-source.tar.gz in Resources", "Resources_mini/BariStore-source.tar.gz", "BariStore-install.sh in Resources", "Resources_mini/BariStore-install.sh", "patch-bari-store-source.py in Resources", "Resources_mini/patch-bari-store-source.py", "patch-bari-store-memory.py in Resources", "Resources_mini/patch-bari-store-memory.py"):
    if marker not in project_source:
        raise SystemExit(f"preflight: a-Shell mini project is missing {marker}")
print("PASS: BariStore URLs use the allowlist; pinned source, installer and self-update patchers are bundled.")
