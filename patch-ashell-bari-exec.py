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
patch_liveprocess = root / "Resources_mini/patch-bari-liveprocess-memory.py"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


def disable_unused_mini_extensions() -> None:
    """Do not build worker/Intent extensions that this hidden host strips and never uses."""
    source = project.read_text()
    target_marker = '229D2471257931E4004A78AC /* a-Shell-mini */ = {'
    start = source.find(target_marker)
    if start < 0:
        raise SystemExit("a-Shell mini extension pruning: target anchor is missing")
    end_marker = "\n\t\t};"
    end = source.find(end_marker, start)
    if end < 0:
        raise SystemExit("a-Shell mini extension pruning: target block is unterminated")
    end += len(end_marker)
    block = source[start:end]

    worker_dependencies = (
        "E119072ED69DB93517DB130D", "AD01960A41E12D8546D60344",
        "31A01BF362BE8594C88A7461", "42442DC659794242C4C4F078",
        "0AAC31F15A0DCCDD78983016", "A635836C211C3AB5C85C00A7",
        "26F687795555A5D88B96304D", "BB6767147D3C4FEA4C3C952B",
        "C07B3F85C9AAEB628033EA61", "88F36AC8C5832103CAA7195E",
    )
    unused_intent_dependencies = (
        "22178F0B257BBBA6008EB2B4", "22178F0E257BBBA6008EB2B4",
    )
    for dependency in worker_dependencies + unused_intent_dependencies:
        line = f"\t\t\t\t{dependency} /* PBXTargetDependency */,"
        if block.count(line) != 1:
            raise SystemExit(
                "a-Shell mini extension pruning: expected one dependency "
                f"{dependency} in the mini target"
            )
        block = block.replace(line, "", 1)

    for phase in (
        "612A319DA4E81CC5CF4B62F3 /* Embed Shell Workers */,",
        "22178EEF257BBB6E008EB2B4 /* Embed App Extensions */,",
    ):
        if block.count(phase) != 1:
            raise SystemExit(f"a-Shell mini extension pruning: missing build phase {phase}")
        block = block.replace(phase, "", 1)

    # Removing dependency entries leaves blank lines in Xcode's tab-indented array.
    # Normalize whitespace-only lines so git diff --check remains clean.
    block = "\n".join(line.rstrip(" \t") for line in block.split("\n"))

    if any(dependency in block for dependency in worker_dependencies + unused_intent_dependencies):
        raise SystemExit("a-Shell mini extension pruning: an unused extension dependency remains")
    if "Embed Shell Workers" in block or "Embed App Extensions" in block:
        raise SystemExit("a-Shell mini extension pruning: an unused extension phase remains")

    project.write_text(source[:start] + block + source[end:])
    print("Removed unused ShellWorker and Intent build dependencies from a-Shell mini.")


replace_once(
    scene,
    'private let appGroupID = (Bundle.main.infoDictionary?["AppGroupIdentifier"] as? String) ?? "group.AsheKube.a-Shell"\n',
    r'''private let appGroupID = (Bundle.main.infoDictionary?["AppGroupIdentifier"] as? String) ?? "group.AsheKube.a-Shell"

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

private func bariStoreInstallCommand() -> String? {
    guard let rawPath = getenv("BARISTORE_INSTALLER") else { return nil }
    let installerPath = String(cString: rawPath)
    guard installerPath.hasPrefix("/"),
          FileManager.default.isReadableFile(atPath: installerPath) else { return nil }

    // ios_system dispatches this URL command directly; it does not expand shell
    // variables or interpret &&. Explicitly start dash so shell syntax is parsed there.
    let shellScript = "sh " + bariStoreShellQuote(installerPath) + " && baristore"
    return "sh -c " + bariStoreShellQuote(shellScript)
}

private func bariStoreValidatedCommand(_ words: [String]) -> String? {
    let installer = bariStoreInstallCommand()
    if words == ["install"] { return installer }
    guard !words.isEmpty, words.count <= 20, words[0] == "baristore" else { return nil }

    let installedCLI = NSHomeDirectory() + "/Documents/bin/baristore"
    let isInstalled = FileManager.default.isExecutableFile(atPath: installedCLI)
    if words.count == 1 {
        return isInstalled ? "baristore" : installer
    }
    if words == ["baristore", "install"] { return installer }

    let verb = words[1]
    switch verb {
    case "module":
        guard words.count == 3 || words.count == 4 else { return nil }
    case "action":
        guard words.count == 3 else { return nil }
    case "refresh":
        guard words.count >= 2, words.count <= 6 else { return nil }
    case "expiry":
        guard words.count == 2 || (words.count == 3 && words[2] == "--json") else { return nil }
    case "update", "log", "--version", "-V":
        guard words.count == 2 else { return nil }
    case "openjit":
        guard words.count == 3 || words.count == 4 || words.count == 5 else { return nil }
        if words.count > 2 && words[2] == "lc" {
            guard words.count == 4 || words.count == 5 else { return nil }
        } else {
            guard words.count == 3 || words.count == 4 else { return nil }
        }
    case "open":
        guard words.count >= 3 else { return nil }
        let kind = words[2]
        if kind == "sidestore" {
            guard (words.count == 6 || words.count == 7),
                  words[3] == "certificate" || words[3] == "pairing",
                  words[4].range(of: #"^[0-9a-f]{16}$"#, options: .regularExpression) != nil,
                  let dataMarker = words[5].range(of: "data=", options: .backwards) else {
                return nil
            }
            let sidestoreData = String(words[5][dataMarker.upperBound...])
            // BariStore links.py defines HANDED_MOST = 1 << 16 and validates
            // this Base64 before it uses the SideStore certificate/pairing data.
            guard !sidestoreData.isEmpty,
                  sidestoreData.utf8.count <= 65536,
                  let decodedSideStoreData = Data(base64Encoded: sidestoreData),
                  !decodedSideStoreData.isEmpty else {
                return nil
            }
        } else {
            let expectedParts = [
                "module": 2, "action": 1, "source": 1, "app": 1, "sourceapp": 2,
                "ipa": 1, "certificate": 2, "jit": 1, "lcjit": 1
            ]
            let kindParts = kind.split(separator: ".", omittingEmptySubsequences: false)
            guard let kindName = kindParts.first,
                  let count = expectedParts[String(kindName)] else { return nil }
            if kindParts.count > 1 {
                guard words.count == 3, kindParts.count == count + 1,
                      kindParts.dropFirst().allSatisfy({
                          bariStoreBase64URLPartIsValid(String($0))
                      }) else { return nil }
            } else {
                guard words.count == 3 + count else { return nil }
            }
        }
    default:
        return nil
    }

    // Shell-quote every reconstructed token. This keeps URL punctuation and
    // JSON payloads inside one argument when ios_system parses the command.
    return words.map(bariStoreShellQuote).joined(separator: " ")
}

private func bariStoreCommand(for url: URL) -> String? {
    guard url.scheme?.lowercased() == "ashellmini" else { return nil }
    // Consume malformed ashellmini URLs as a no-op; never fall through to a-Shell's
    // generic URL-to-shell command handler.
    guard url.user == nil, url.password == nil, url.port == nil,
          url.fragment == nil else { return "" }

    let prefix = "ashellmini:"
    let absolute = url.absoluteString
    guard absolute.lowercased().hasPrefix(prefix) else { return "" }
    var encodedPayload = String(absolute.dropFirst(prefix.count))
    if encodedPayload.hasPrefix("//") { encodedPayload.removeFirst(2) }

    // Shortcuts emitted by BariStore use URL-safe Base64 in one cmd query item.
    if encodedPayload.lowercased().hasPrefix("exec?") {
        guard let components = URLComponents(string: absolute),
              components.host?.lowercased() == "exec",
              components.path.isEmpty,
              components.fragment == nil,
              let items = components.queryItems,
              items.count == 1,
              items[0].name == "cmd",
              let encoded = items[0].value,
              encoded.utf8.count <= 8192,
              let data = Data(base64Encoded: encoded),
              let command = String(data: data, encoding: .utf8),
              command.utf8.count <= 4096,
              !command.unicodeScalars.contains(where: {
                  $0.value == 0 || $0.value == 10 || $0.value == 13
              }),
              let words = bariStoreWords(command),
              let safe = bariStoreValidatedCommand(words) else {
            return ""
        }
        return safe
    }

    guard let payload = encodedPayload.removingPercentEncoding,
          payload.utf8.count <= 131072,
          !payload.unicodeScalars.contains(where: {
              $0.value == 0 || $0.value == 10 || $0.value == 13
          }),
          let words = bariStoreWords(payload),
          let safe = bariStoreValidatedCommand(words) else {
        return ""
    }
    return safe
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
                    if let url = URL(string: commandSent), let bariStoreCommand = bariStoreCommand(for: url) {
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
    '''                            if let url = URL(string: commandSent), let bariStoreCommand = bariStoreCommand(for: url) {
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
    '''                    var command = fileURL.absoluteString
                    if let bariStoreCommand = bariStoreCommand(for: fileURL) {
                        command = bariStoreCommand
                    } else {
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
    let bariStorePatchLiveProcess = URL(fileURLWithPath: resourcePath).appendingPathComponent("patch-bari-liveprocess-memory.py")
    if FileManager.default.isReadableFile(atPath: bariStorePatchSource.path),
       FileManager.default.isReadableFile(atPath: bariStorePatchMemory.path),
       FileManager.default.isReadableFile(atPath: bariStorePatchLiveProcess.path) {
        setenv("BARISTORE_PATCH_SOURCE", bariStorePatchSource.path, 1)
        setenv("BARISTORE_PATCH_MEMORY", bariStorePatchMemory.path, 1)
        setenv("BARISTORE_PATCH_LIVEPROCESS", bariStorePatchLiveProcess.path, 1)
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
        A11B570E0000000000000009 /* patch-bari-liveprocess-memory.py in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E000000000000000A /* patch-bari-liveprocess-memory.py */; };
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
        A11B570E000000000000000A /* patch-bari-liveprocess-memory.py */ = {isa = PBXFileReference; lastKnownFileType = text.script.python; name = "patch-bari-liveprocess-memory.py"; path = "Resources_mini/patch-bari-liveprocess-memory.py"; sourceTree = SOURCE_ROOT; };
/* End PBXFileReference section */''',
    "add BariStore archive resource file reference"
)

replace_once(
    project,
    '''\t\t\t\t229D25C12579369A004A78AC /* bin */,
\t\t\t);
\t\t\tname = Resources_mini;''',
    '''\t\t\t\t229D25C12579369A004A78AC /* bin */,
\t\t\t\tA11B570E0000000000000002 /* BariStore-source.tar.gz */,
\t\t\t\tA11B570E0000000000000004 /* BariStore-install.sh */,
\t\t\t\tA11B570E0000000000000006 /* patch-bari-store-source.py */,
\t\t\t\tA11B570E0000000000000008 /* patch-bari-store-memory.py */,
\t\t\t\tA11B570E000000000000000A /* patch-bari-liveprocess-memory.py */,
\t\t\t);
\t\t\tname = Resources_mini;''',
    "add all BariStore runtime resources to the Resources_mini group"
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
\t\t\t\tA11B570E0000000000000007 /* patch-bari-store-memory.py in Resources */,
\t\t\t\tA11B570E0000000000000009 /* patch-bari-liveprocess-memory.py in Resources */,''',
    "copy BariStore source archive into the a-Shell mini app bundle"
)

disable_unused_mini_extensions()

if not archive.is_file() or archive.stat().st_size == 0:
    raise SystemExit(f"preflight: pinned BariStore source archive is missing: {archive}")
if not installer.is_file() or installer.stat().st_size == 0:
    raise SystemExit(f"preflight: pinned BariStore installer is missing: {installer}")
for patcher in (patch_source, patch_memory, patch_liveprocess):
    if not patcher.is_file() or patcher.stat().st_size == 0:
        raise SystemExit(f"preflight: BariStore self-update patcher is missing: {patcher}")

source = scene.read_text()
if "private func bariStoreCommand(for url: URL) -> String?" not in source:
    raise SystemExit("preflight: BariStore URL router was not installed")
if source.count("bariStoreCommand(for: url)") != 2 or source.count("bariStoreCommand(for: fileURL)") != 2:
    raise SystemExit("preflight: all a-Shell URL entry points must route through the allowlist")
if "private func bariStoreWords" not in source or "private func bariStoreBase64URLPartIsValid" not in source:
    raise SystemExit("preflight: BariStore readable/compact URL parser is missing")
if 'character == "\\\\"' not in source:
    raise SystemExit("preflight: Swift command parser lost its escaped-backslash character literals")
if "private func bariStoreValidatedCommand" not in source or "bariStoreValidatedCommand(words)" not in source:
    raise SystemExit("preflight: canonical links and Shortcuts do not share the safe command validator.")
if 'items[0].name == "cmd"' not in source or "items.count == 1" not in source:
    raise SystemExit("preflight: Shortcuts must contain exactly one Base64 command parameter.")
if "payload.utf8.count <= 131072" not in source:
    raise SystemExit("preflight: SideStore certificate/pairing callback limit is too small.")
if "words.count == 6 || words.count == 7" not in source:
    raise SystemExit("preflight: SideStore callback with optional password is missing")
if "sidestoreData.utf8.count <= 65536" not in source or "Data(base64Encoded: sidestoreData)" not in source:
    raise SystemExit("preflight: SideStore Base64 and its 64 KiB handoff limit are not validated")
if "Consume malformed ashellmini URLs as a no-op" not in source:
    raise SystemExit("preflight: malformed private URLs can still reach the shell handler")
if "if let url = URL(string: command)" in source:
    raise SystemExit("preflight: cold-launch URL router reads an uninitialized command variable")
if "var command = fileURL.absoluteString\n                    if let bariStoreCommand = bariStoreCommand(for: fileURL)" not in source:
    raise SystemExit("preflight: iPhone cold-launch URL router must initialize its command before routing")
if any(marker not in environment.read_text() for marker in ("BARISTORE_TARBALL", "BARISTORE_INSTALLER", "BARISTORE_PATCH_SOURCE", "BARISTORE_PATCH_MEMORY", "BARISTORE_PATCH_LIVEPROCESS")):
    raise SystemExit("preflight: bundled BariStore archive, installer or self-update patcher path is missing")
if "Documents/bin/baristore" not in source:
    raise SystemExit("preflight: first-run BariStore bootstrap is missing")
project_source = project.read_text()
mini_target_start = project_source.find('229D2471257931E4004A78AC /* a-Shell-mini */ = {')
mini_target_end = project_source.find("\n\t\t};", mini_target_start)
if mini_target_start < 0 or mini_target_end < 0:
    raise SystemExit("preflight: a-Shell mini target block is missing")
mini_target = project_source[mini_target_start:mini_target_end]
for marker in ("ShellWorker", "Embed Shell Workers", "Embed App Extensions",
               "22178F0B257BBBA6008EB2B4", "22178F0E257BBBA6008EB2B4"):
    if marker in mini_target:
        raise SystemExit(f"preflight: unused mini extension build entry remains: {marker}")
for marker in ("BariStore-source.tar.gz in Resources", "Resources_mini/BariStore-source.tar.gz", "BariStore-install.sh in Resources", "Resources_mini/BariStore-install.sh", "patch-bari-store-source.py in Resources", "Resources_mini/patch-bari-store-source.py", "patch-bari-store-memory.py in Resources", "Resources_mini/patch-bari-store-memory.py", "patch-bari-liveprocess-memory.py in Resources", "Resources_mini/patch-bari-liveprocess-memory.py"):
    if marker not in project_source:
        raise SystemExit(f"preflight: a-Shell mini project is missing {marker}")
print("PASS: BariStore URLs use the allowlist; pinned source, installer and self-update patchers are bundled.")
