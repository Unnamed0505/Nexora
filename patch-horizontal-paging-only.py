#!/usr/bin/env python3
"""Remove only the implicit animation that interferes with native horizontal page swiping."""
from pathlib import Path
import re
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-horizontal-paging-only.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
if not app_list.is_file():
    raise SystemExit(f"Missing home-screen source: {app_list}")

source = app_list.read_text()
required = (
    "TabView(selection: $homePage)",
    ".tabViewStyle(.page(indexDisplayMode: .never))",
)
for marker in required:
    if marker not in source:
        raise SystemExit(f"Native horizontal paging preflight failed: missing {marker}")

# Remove at most one implicit animation attached to the homePage state.
# SwiftUI's page-style TabView already tracks the drag continuously and performs
# its native release/settling behavior. An outer animation on homePage overrides
# that interaction. Explicit tap animations for Add Page and page dots are kept.
pattern = re.compile(
    r"(?m)^[ \t]*\.animation\([^\n]*\bvalue:\s*homePage\s*\)\s*\n?"
)
matches = list(pattern.finditer(source))
if len(matches) > 1:
    raise SystemExit(
        "Found multiple implicit homePage animations; refusing to alter ambiguous UI."
    )

before_tap_animations = source.count("withAnimation(")
if matches:
    source = pattern.sub("", source, count=1)
    app_list.write_text(source)
    print("Removed the single implicit homePage animation from the native page container.")
else:
    print("No implicit homePage animation is present; native paging is already direct.")

if re.search(r"(?m)^\s*\.animation\([^\n]*\bvalue:\s*homePage\s*\)", source):
    raise SystemExit("Paging preflight failed: an implicit homePage animation remains.")
if source.count("withAnimation(") != before_tap_animations:
    raise SystemExit("Paging preflight failed: explicit tap animations were changed.")
if ".tabViewStyle(.page(indexDisplayMode: .never))" not in source:
    raise SystemExit("Paging preflight failed: native page-style TabView was changed.")

print(
    "PASS: horizontal swipes use native finger-tracking and native release settling; "
    "Add Page and page-dot tap animations remain unchanged."
)
