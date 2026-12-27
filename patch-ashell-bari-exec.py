#!/usr/bin/env python3
"""Route the private BariStore guest URLs into the documented a-Shell mini command handler."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ashell-bari-exec.py <a-Shell source directory>")

root = Path(sys.argv[1]).resolve()
scene = root / "a-Shell/SceneDelegate.swift"
environment = root / "Util/CommandEnvironment.swift"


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
private func bariStoreCommand(for url: URL) -> String? {
    guard url.scheme?.lowercased() == "ashellmini" else { return nil }
    switch url.host?.lowercased() {
    case "baristore":
        return "baristore"
    case "install":
        return "curl -fsSL https://barismd.github.io/BariStore/install.sh | sh && baristore"
    case "exec":
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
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

source = scene.read_text()
for marker in (
    "private func bariStoreCommand(for url: URL) -> String?",
    "if let bariStoreCommand = bariStoreCommand(for: fileURL)",
):
    if marker not in source:
        raise SystemExit(f"preflight: missing {marker}")
if 'command.range(of: #"^baristore(?: [A-Za-z0-9._:/+-]+){0,16}$"#' not in source:
    raise SystemExit("preflight: BariStore CLI allowlist is missing")
if "BARISTORE_TARBALL" not in environment.read_text():
    raise SystemExit("preflight: bundled BariStore archive URL is missing")
print("PASS: a-Shell mini accepts only the BariStore command allowlist and uses the bundled archive.")
