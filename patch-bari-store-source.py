#!/usr/bin/env python3
"""Replace a-Shell Shortcuts actions with the built-in Open URL action to the BariStore guest."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-bari-store-source.py <BariStore source directory>")

root = Path(sys.argv[1]).resolve()
options = root / "baristore/page/options.js"


def replace_once(old: str, new: str, label: str) -> None:
    source = options.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {options}")
    options.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


replace_once(
    '''  // a-Shell's action and its setting are in English (a-Shell is); Show More is iOS's.
  const run = (command, open) => step(`<b>Execute Command</b> <span style="white-space:nowrap">(${APP})</span>`, `${cmd(command)}${t("Show More")} › Open the app: <b>${open}</b>`);
  // In the background as long as it takes (iOS 27; BariStore reports its progress): Execute Command there gives up
  // after 10 s (owner, 1.4.1: "The operation took too long").
  // Before iOS 27 there is no such action: a-Shell opens and does it.
  const long = !pairsByFile();
  const runLong = (command) => !long ? run(command, "Yes") : step(`<b>Execute Long Command</b> <span style="white-space:nowrap">(${APP})</span>`, cmd(command));''',
    '''  // LiveContainer runs a-Shell mini as a hidden guest. Use Apple's built-in Open URL action instead
  // of a-Shell's app-specific Intents, because LiveContainer does not install guest app extensions.
  const commandURL = (command) => {
    const bytes = new TextEncoder().encode(command);
    let binary = "";
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return "ashellmini://exec?cmd=" + encodeURIComponent(btoa(binary));
  };
  const run = (command) => step("<b>Open URL</b>", cmd(commandURL(command)) + t("Copy this URL, then use an Open URL action in Shortcuts and paste it into the URL field."));
  const long = false;
  const runLong = (command) => run(command);''',
    "replace a-Shell Execute Command and Execute Long Command Shortcuts with Open URL"
)

replace_once(
    '''    ${card("refresh", t("Refresh all"), long ? t("Renews every app for 7 more days, in the background.") : t("Renews every app for 7 more days."),
      `${vpn()}${runLong("baristore refresh")}${long ? step(t("Show Notification"), t("With the result of Execute Long Command: BariStore's answer.")) : ""}`,
      long ? t("A question only you can answer waits for BariStore's page.") : "")}''',
    '''    ${card("refresh", t("Refresh all"), t("Renews every app for 7 more days."),
      `${vpn()}${runLong("baristore refresh")}`,
      t("The URL opens the hidden BariStore guest. Keep its page available until the task finishes; longer tasks can use BariStore's Picture in Picture option."))}''',
    "describe refresh Shortcuts without promising unavailable worker notifications"
)

replace_once(
    '''    ${card("auto", t("Refresh by itself"), t("Runs Refresh all every day. Make Refresh all first."),
      `${step(t("Automation › New Automation"), t("Time of Day, Daily (or When Charger Is Connected), Run Immediately."))}
      ${step(t("Run Shortcut: Refresh all"))}`, long ? t("Needs Wi-Fi with the loopback VPN; off Wi-Fi, the notification says so.")
        : t("Needs the device unlocked, on Wi-Fi with the loopback VPN."))}''',
    '''    ${card("auto", t("Refresh by itself"), t("Runs Refresh all every day. Make Refresh all first."),
      `${step(t("Automation › New Automation"), t("Time of Day, Daily (or When Charger Is Connected), Run Immediately."))}
      ${step(t("Run Shortcut: Refresh all"))}`,
      t("The automation opens LiveContainer and the BariStore guest. iOS may require device unlock and manual confirmation; the VPN must already be connected."))}''',
    "describe Open URL automation behavior accurately"
)


replace_once(
    "t(\"More memory for emulators and LiveContainer, where the device supports it.\")",
    "t(\"Enabled by default for supported apps. BariStore requests the App ID capability and remembers whether Apple granted it for future updates.\")",
    "explain automatic Increased Memory Limit requests"
)

store_page = root / "baristore/page/store.js"
store_source = store_page.read_text()
if store_source.count("t(\"More memory for emulators and LiveContainer, where the device supports it.\")") != 1:
    raise SystemExit("BariStore per-app memory explanation anchor changed.")
store_page.write_text(store_source.replace(
    "t(\"More memory for emulators and LiveContainer, where the device supports it.\")",
    "t(\"Enabled by default for supported apps. BariStore requests the App ID capability and remembers whether Apple granted it for future updates.\")",
    1
))

state_path = root / "baristore/state.py"
state_source = state_path.read_text()
old_memory_default = '"increased_memory": False'
new_memory_default = '"increased_memory": True'
if state_source.count(old_memory_default) != 1:
    raise SystemExit("BariStore Increased Memory default anchor changed.")
state_path.write_text(state_source.replace(old_memory_default, new_memory_default, 1))
print("Enabled Increased Memory Limit by default for supported new installs; existing saved preferences are preserved.")

source = options.read_text()
for marker in (
    "const commandURL = (command) => {",
    "ashellmini://exec?cmd=",
    "const runLong = (command) => run(command);",
    "Enabled by default for supported apps.",
    "Copy this URL, then use an Open URL action in Shortcuts",
    "The URL opens the hidden BariStore guest.",
):
    if marker not in source:
        raise SystemExit(f"preflight: missing {marker}")
if "Execute Long Command" in source or "Execute Command</b>" in source:
    raise SystemExit("preflight: legacy a-Shell Intent action remains in the shortcuts page")
print("PASS: BariStore Shortcuts use system Open URL actions and no stripped guest extensions.")
