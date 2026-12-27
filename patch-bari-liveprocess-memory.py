#!/usr/bin/env python3
"""BariStore integration: request Increased Memory for LiveProcess separately.

BariStore normally treats the main app profile as sufficient when
main_profile is enabled. LiveContainer's LiveProcess extension is a distinct
App ID and must receive the capability on its own provisioning profile.
"""
from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
INSTALL = ROOT / "baristore" / "install.py"
SUFFIX = "LiveProcess.appex"


def replace_once(old: str, new: str, label: str, marker: str | None = None) -> None:
    source = INSTALL.read_text()
    if marker and marker in source:
        return
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one anchor in {INSTALL}, found {count}")
    INSTALL.write_text(source.replace(old, new, 1))


def patch() -> None:
    if not INSTALL.is_file():
        raise RuntimeError(f"Missing BariStore installer: {INSTALL}")

    replace_once(
        'INCREASED_MEMORY = "com.apple.developer.kernel.increased-memory-limit"\n',
        'INCREASED_MEMORY = "com.apple.developer.kernel.increased-memory-limit"\nLIVEPROCESS_SUFFIX = "LiveProcess.appex"\n',
        "LiveProcess suffix constant",
        "LIVEPROCESS_SUFFIX =",
    )

    replace_once(
        "    own = [b for b in apps if b.dir == main.dir or not opts.main_profile or for_watch(b)]\n",
        "    own = [b for b in apps if b.dir == main.dir or not opts.main_profile or for_watch(b) or b.dir.endswith(LIVEPROCESS_SUFFIX)]\n",
        "include LiveProcess as its own App ID",
        "b.dir.endswith(LIVEPROCESS_SUFFIX)]",
    )

    replace_once(
        "        if opts.increased_memory and b.dir == main.dir:\n",
        "        if opts.increased_memory and (b.dir == main.dir or b.dir.endswith(LIVEPROCESS_SUFFIX)):\n",
        "request memory for main app and LiveProcess",
        "b.dir.endswith(LIVEPROCESS_SUFFIX)):\n",
    )

    replace_once(
        "    increased_memory = profiles[main.dir][2].get(INCREASED_MEMORY) is True\n",
        """    liveprocess = next((b for b in own if b.dir.endswith(LIVEPROCESS_SUFFIX)), None)
    liveprocess_memory = profiles[liveprocess.dir][2].get(INCREASED_MEMORY) is True if liveprocess is not None else True
    increased_memory = profiles[main.dir][2].get(INCREASED_MEMORY) is True and liveprocess_memory
    if opts.increased_memory and not increased_memory:
        log("install: Increased Memory was not granted to every required App ID")
""",
        "verify both profiles granted memory",
        "liveprocess_memory =",
    )

    replace_once(
        "        wanted_ids = [e.bundle_id] if e.options.main_profile else list(e.ids.values()) or [e.bundle_id]\n",
        """        wanted_ids = [e.bundle_id] if e.options.main_profile else list(e.ids.values()) or [e.bundle_id]
        if e.options.main_profile:
            wanted_ids.extend(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX) and app_id not in wanted_ids)
""",
        "refresh LiveProcess profile when main profile is shared",
        "path.endswith(LIVEPROCESS_SUFFIX) and app_id not in wanted_ids",
    )

    replace_once(
        "            required[a.id] = (e.profile_groups.get(i, []), i == e.bundle_id and e.increased_memory)\n",
        """            memory_ids = {e.bundle_id}
            memory_ids.update(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX))
            keep_memory = e.options.increased_memory or e.increased_memory
            required[a.id] = (e.profile_groups.get(i, []), i in memory_ids and keep_memory)
""",
        "retain memory capability requirement for LiveProcess",
        "memory_ids.update(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX))",
    )

    replace_once(
        "        ids = [e.bundle_id] if e.options.main_profile else list(e.ids.values()) or [e.bundle_id]\n",
        """        ids = [e.bundle_id] if e.options.main_profile else list(e.ids.values()) or [e.bundle_id]
        if e.options.main_profile:
            ids.extend(app_id for path, app_id in e.ids.items() if path.endswith(LIVEPROCESS_SUFFIX) and app_id not in ids)
""",
        "include LiveProcess in profile expiry checks",
        "path.endswith(LIVEPROCESS_SUFFIX) and app_id not in ids",
    )

    print("[BariStore] LiveProcess receives its own Increased Memory App ID/profile")


if __name__ == "__main__":
    try:
        patch()
    except Exception as exc:
        print(f"[BariStore] ERROR: {exc}", file=sys.stderr)
        raise
