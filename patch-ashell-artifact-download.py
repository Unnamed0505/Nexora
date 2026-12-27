#!/usr/bin/env python3
"""Harden a-Shell's pinned XCFramework artifact downloader for CI."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-ashell-artifact-download.py <a-Shell source>")

root = Path(sys.argv[1]).resolve()
path = root / "ci/build-app.py"
if not path.is_file():
    raise SystemExit(f"Missing pinned a-Shell downloader: {path}")

text = path.read_text()

def replace_once(old: str, new: str, label: str) -> None:
    global text
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count} in {path}")
    text = text.replace(old, new, 1)
    print(f"Patched {label}")

# nightly.link uses a shared GitHub API quota unless its GitHub App is
# installed on the artifact-producing repository. Limit simultaneous requests
# and allow transient 5xx responses more time to recover.
replace_once(
    "        ThreadPoolExecutor(4) as pool,",
    "        ThreadPoolExecutor(2) as pool,",
    "reduce parallel nightly.link artifact downloads",
)
replace_once(
    "            deadline = time.monotonic() + 300",
    "            deadline = time.monotonic() + 900",
    "extend artifact fallback deadline",
)
replace_once(
    '                    "2",\n                    # curl only checks the retry clock before an attempt; the\n'
    '                    # last 90-second attempt can extend the 210-second window.\n'
    '                    "--retry-max-time",\n'
    '                    "210",\n',
    '                    "6",\n'
    '                    # The pinned a-Shell manifest uses nightly.link for\n'
    '                    # Actions artifacts. Its shared API quota can return\n'
    '                    # transient 5xx responses; retry with a longer window.\n'
    '                    "--retry-max-time",\n'
    '                    "720",\n',
    "increase retry budget for transient 5xx download failures",
)
replace_once(
    '                    "90",\n                    "--write-out",',
    '                    "120",\n                    "--write-out",',
    "allow more time for larger pinned framework archives",
)

old_fallback = '''                    with incoming.open("wb") as stream:
                        subprocess.run(
                            ["gh", "api", "--hostname", "github.com", endpoint],
                            stdout=stream,
                            stderr=subprocess.DEVNULL,
                            timeout=min(90, remaining),
                            check=True,
                        )
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ArchiveError(f"{error}, GitHub API download failed") from exc
'''
new_fallback = '''                    with incoming.open("wb") as stream:
                        fallback = subprocess.run(
                            ["gh", "api", "--hostname", "github.com", endpoint],
                            stdout=stream,
                            stderr=subprocess.PIPE,
                            text=True,
                            timeout=min(120, remaining),
                            check=False,
                        )
                    if fallback.returncode:
                        details = (fallback.stderr or "").strip().splitlines()
                        detail = details[-1] if details else f"exit {fallback.returncode}"
                        if not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
                            detail += " (GH_TOKEN/GITHUB_TOKEN is not configured in this build)"
                        raise ArchiveError(f"{error}; GitHub API fallback failed: {detail}")
                except ArchiveError:
                    raise
                except (OSError, subprocess.SubprocessError) as exc:
                    detail = getattr(exc, "stderr", None)
                    detail = detail.strip() if isinstance(detail, str) else str(exc)
                    raise ArchiveError(f"{error}; GitHub API fallback failed: {detail}") from exc
'''
replace_once(old_fallback, new_fallback, "retain GitHub API fallback diagnostics")

path.write_text(text)
print("Pinned a-Shell XCFramework artifact downloader hardening completed.")
