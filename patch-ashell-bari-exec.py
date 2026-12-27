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
// Only a-Shell's small BariStore command vocabulary is accepted; external URLs cannot run shell text.
private func bariStoreShellQuote(_ value: String) -> String {
    let singleQuote = "'"
    let doubleQuote = String(UnicodeScalar(34)!)
    let escapedQuote = singleQuote + doubleQuote + singleQuote + doubleQuote + singleQuote
    return singleQuote + value.replacingOccurrences(of: singleQuote, with: escapedQuote) + singleQuote
}

private func bariStoreCommand(for url: URL) -> String? {
    guard url.scheme?.lowercased() == "ashellmini",
          url.user == nil, url.password == nil, url.port == nil,
          url.fragment == nil else { return nil }
    let prefix = "ashellmini://"
    let absolute = url.absoluteString
    guard absolute.lowercased().hasPrefix(prefix) else { return nil }
    let raw = String(absolute.dropFirst(prefix.count))
    let quote = String(UnicodeScalar(34)!)
    let bootstrap = "if [ -x " + quote + "$HOME/Documents/bin/baristore" + quote +
        " ]; then baristore; else curl -fsSL https://barismd.github.io/BariStore/install.sh | sh && baristore; fi"

    if raw == "baristore" {
        return bootstrap
    }
    if raw == "install" {
        return "curl -fsSL https://barismd.github.io/BariStore/install.sh | sh && baristore"
    }
    if raw.hasPrefix("exec?") {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.queryItems?.count == 1,
              let encoded = components.queryItems?.first(where: { $0.name == "cmd" })?.value,
              let data = Data(base64Encoded: encoded),
              let command = String(data: data, encoding: .utf8),
              command.utf8.count <= 512,
              command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#,
                            options: .regularExpression) != nil else {
            return nil
        }
        return command.split(separator: " ").map(String.init).map(bariStoreShellQuote).joined(separator: " ")
    }
    guard let command = raw.removingPercentEncoding,
          command.utf8.count <= 8192,
          !command.unicodeScalars.contains(where: { $0.value == 0 || $0.value == 10 || $0.value == 13 }) else {
        return nil
    }
    let words = command.split(separator: " ").map(String.init)
    guard words.first == "baristore" else { return nil }
    if words.count == 1 {
        return bootstrap
    }
    guard words.count >= 3, words[1] == "open" else { return nil }
    let requiredParts: [String: Int] = [
        "module": 2, "action": 1, "source": 1, "app": 1, "sourceapp": 2,
        "ipa": 1, "certificate": 2, "jit": 1, "lcjit": 1, "sidestore": 4
    ]
    guard let count = requiredParts[words[2]], words.count == count + 3 else {
        return nil
    }
    // links.py performs final URL, identifier, Base64 and type validation.
    return words.map(bariStoreShellQuote).joined(separator: " ")
}
''',
    "add constrained BariStore URL command router"
)

replace_once(
    scene,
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
    "route iPhone ashellmini commands without exposing a shell endpoint"
)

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
    "route iPad user-activity commands through the same constrained handler"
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
    setenv("COLORTERM", "truecolor", 1) // tell programs that we can display 16-bit colors (required by Python package rich).''',
    "point the BariStore installer at the bundled pinned source archive"
)


# Make the pinned BariStore source archive a real a-Shell mini bundle resource.
# PBXGroup and PBXResourcesBuildPhase must both reference it; otherwise it is
# present in the checkout but absent from the installed guest's resourcePath.
replace_once(
    project,
    "/* End PBXBuildFile section */",
    '''\t\tA11B570E0000000000000001 /* BariStore-source.tar.gz in Resources */ = {isa = PBXBuildFile; fileRef = A11B570E0000000000000002 /* BariStore-source.tar.gz */; };
/* End PBXBuildFile section */''',
    "add BariStore archive resource build-file entry"
)

replace_once(
    project,
    "/* End PBXFileReference section */",
    '''\t\tA11B570E0000000000000002 /* BariStore-source.tar.gz */ = {isa = PBXFileReference; lastKnownFileType = archive.gzip; name = "BariStore-source.tar.gz"; path = "Resources_mini/BariStore-source.tar.gz"; sourceTree = SOURCE_ROOT; };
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
\t\t\t\tA11B570E0000000000000001 /* BariStore-source.tar.gz in Resources */,''',
    "copy BariStore source archive into the a-Shell mini app bundle"
)

if not archive.is_file() or archive.stat().st_size == 0:
    raise SystemExit(f"preflight: pinned BariStore source archive is missing: {archive}")

source = scene.read_text()
for marker in (
    "private func bariStoreCommand(for url: URL) -> String?",
    "if let bariStoreCommand = bariStoreCommand(for: fileURL)",
    "func scene(_ scene: UIScene, openURLContexts: Set<UIOpenURLContext>)",
):
    if marker not in source:
        raise SystemExit(f"preflight: missing {marker}")
if 'command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#' not in source:
    raise SystemExit("preflight: BariStore CLI allowlist is missing")
if "BARISTORE_TARBALL" not in environment.read_text():
    raise SystemExit("preflight: bundled BariStore archive URL is missing")
if "Documents/bin/baristore" not in source:
    raise SystemExit("preflight: first-run BariStore bootstrap is missing")
if "bariStoreShellQuote" not in source or '"sidestore": 4' not in source:
    raise SystemExit("preflight: native BariStore deep links are not safely routed")
if source.count("if let bariStoreCommand = bariStoreCommand(for: fileURL)") != 2:
    raise SystemExit("preflight: both cold and warm iPhone URL callbacks must use the allowlist")
project_source = project.read_text()
for marker in ("BariStore-source.tar.gz in Resources", "Resources_mini/BariStore-source.tar.gz"):
    if marker not in project_source:
        raise SystemExit(f"preflight: a-Shell mini project is missing {marker}")
print("PASS: a-Shell mini accepts only the BariStore command allowlist and embeds the pinned source archive.")
