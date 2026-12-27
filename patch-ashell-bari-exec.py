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
private func bariStoreWords(_ text: String) -> [String]? {
    var words: [String] = []
    var current = ""
    var quote: Character? = nil
    var escaped = false
    var started = false
    for character in text {
        if escaped {
            current.append(character)
            escaped = false
            started = true
            continue
        }
        if let activeQuote = quote {
            if character == activeQuote {
                quote = nil
            } else if character == "\\" && activeQuote == "\"" {
                escaped = true
            } else {
                current.append(character)
            }
            started = true
            continue
        }
        if character == "\\" {
            escaped = true
            started = true
        } else if character == "'" || character == "\"" {
            quote = character
            started = true
        } else if character.isWhitespace {
            if started {
                words.append(current)
                current = ""
                started = false
            }
        } else {
            current.append(character)
            started = true
        }
    }
    guard quote == nil, !escaped else { return nil }
    if started { words.append(current) }
    return words
}

private func bariStoreShellQuote(_ value: String) -> String {
    let singleQuote = "'"
    let doubleQuote = String(UnicodeScalar(34)!)
    let escapedQuote = singleQuote + doubleQuote + singleQuote + doubleQuote + singleQuote
    return singleQuote + value.replacingOccurrences(of: singleQuote, with: escapedQuote) + singleQuote
}

private func bariStoreBase64URLPartIsValid(_ value: String) -> Bool {
    guard !value.isEmpty, value.utf8.count <= 4096,
          value.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-") }) else {
        return false
    }
    let base64 = value.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
    let padding = String(repeating: "=", count: (4 - base64.count % 4) % 4)
    guard let data = Data(base64Encoded: base64 + padding),
          String(data: data, encoding: .utf8) != nil else {
        return false
    }
    return true
}

private func bariStoreCommand(for url: URL) -> String? {
    guard url.scheme?.lowercased() == "ashellmini" else { return nil }
    // Consume malformed ashellmini URLs as a no-op; never fall through to a-Shell's general command parser.
    guard url.user == nil, url.password == nil, url.port == nil, url.fragment == nil else { return "" }

    let prefix = "ashellmini:"
    let absolute = url.absoluteString
    guard absolute.lowercased().hasPrefix(prefix) else { return "" }
    var encodedPayload = String(absolute.dropFirst(prefix.count))
    if encodedPayload.hasPrefix("//") {
        encodedPayload.removeFirst(2)
    }
    guard let payload = encodedPayload.removingPercentEncoding,
          payload.utf8.count <= 65536,
          !payload.unicodeScalars.contains(where: { $0.value == 0 || $0.value == 10 || $0.value == 13 }),
          let words = bariStoreWords(payload) else {
        return ""
    }

    let doubleQuote = String(UnicodeScalar(34)!)
    let bootstrap = "if [ -x " + doubleQuote + "$HOME/Documents/bin/baristore" + doubleQuote +
        " ]; then baristore; else sh " + doubleQuote + "$BARISTORE_INSTALLER" + doubleQuote + " && baristore; fi"

    if words == ["baristore"] { return bootstrap }
    if words == ["install"] || words == ["baristore", "install"] {
        return "sh " + doubleQuote + "$BARISTORE_INSTALLER" + doubleQuote + " && baristore"
    }

    // Compatibility for the earlier private URL bridge format.
    if encodedPayload.hasPrefix("exec?") {
        let components = URLComponents(string: "ashellmini://" + encodedPayload)
        guard let encoded = components?.queryItems?.first(where: { $0.name == "cmd" })?.value,
              let data = Data(base64Encoded: encoded),
              let command = String(data: data, encoding: .utf8),
              command.utf8.count <= 512,
              command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#,
                            options: .regularExpression) != nil else {
            return ""
        }
        return command
    }

    // BariStore Home Screen shortcuts use the direct module/action form.
    if words.count >= 2, words[0] == "baristore",
       words[1] == "module" || words[1] == "action" {
        if words[1] == "module" {
            guard words.count == 3 || words.count == 4 else { return "" }
        } else {
            guard words.count == 3 else { return "" }
        }
        return words.map(bariStoreShellQuote).joined(separator: " ")
    }

    guard words.count >= 3, words[0] == "baristore", words[1] == "open" else { return "" }
    let kind = words[2]

    // SideStore returns certificate/pairing data with an optional password. links.py pads a missing value.
    if kind == "sidestore" {
        guard words.count == 6 || words.count == 7,
              words[3] == "certificate" || words[3] == "pairing",
              words[4].range(of: #"^[0-9a-f]{16}$"#, options: .regularExpression) != nil,
              words[5].contains("data=") else {
            return ""
        }
        return words.map(bariStoreShellQuote).joined(separator: " ")
    }

    let expectedParts = [
        "module": 2, "action": 1, "source": 1, "app": 1, "sourceapp": 2,
        "ipa": 1, "certificate": 2, "jit": 1, "lcjit": 1
    ]
    let kindParts = kind.split(separator: ".", omittingEmptySubsequences: false)
    guard let kindName = kindParts.first, let count = expectedParts[String(kindName)] else { return "" }

    if kindParts.count > 1 {
        guard words.count == 3, kindParts.count == count + 1,
              kindParts.dropFirst().allSatisfy({ bariStoreBase64URLPartIsValid(String($0)) }) else {
            return ""
        }
    } else {
        guard words.count == 3 + count else { return "" }
    }
    return words.map(bariStoreShellQuote).joined(separator: " ")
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
if "private func bariStoreWords" not in source or "private func bariStoreBase64URLPartIsValid" not in source:
    raise SystemExit("preflight: BariStore readable/compact URL parser is missing")
if "words.count == 6 || words.count == 7" not in source:
    raise SystemExit("preflight: SideStore callback with optional password is missing")
if "Consume malformed ashellmini URLs as a no-op" not in source:
    raise SystemExit("preflight: malformed private URLs can still reach the shell handler")
if any(marker not in environment.read_text() for marker in ("BARISTORE_TARBALL", "BARISTORE_INSTALLER", "BARISTORE_PATCH_SOURCE", "BARISTORE_PATCH_MEMORY")):
    raise SystemExit("preflight: bundled BariStore archive, installer or self-update patcher path is missing")
if "Documents/bin/baristore" not in source:
    raise SystemExit("preflight: first-run BariStore bootstrap is missing")
project_source = project.read_text()
for marker in ("BariStore-source.tar.gz in Resources", "Resources_mini/BariStore-source.tar.gz", "BariStore-install.sh in Resources", "Resources_mini/BariStore-install.sh", "patch-bari-store-source.py in Resources", "Resources_mini/patch-bari-store-source.py", "patch-bari-store-memory.py in Resources", "Resources_mini/patch-bari-store-memory.py"):
    if marker not in project_source:
        raise SystemExit(f"preflight: a-Shell mini project is missing {marker}")
print("PASS: BariStore URLs use the allowlist; pinned source, installer and self-update patchers are bundled.")
