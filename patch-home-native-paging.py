#!/usr/bin/env python3
"""Make native horizontal paging the outer Home container.

Each page owns its vertical scroll view. The outer vertical ScrollView is removed,
so it cannot compete with the native page-style TabView gesture.
"""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-home-native-paging.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
source = app_list.read_text()


def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one source match, found {count}")
    source = source.replace(old, new, 1)
    print(f"Patched {label}")


replace_once(
    """            ScrollView {
                NavigationLink(""",
    """            VStack(alignment: .leading, spacing: 0) {
                NavigationLink(""",
    "remove the outer vertical ScrollView"
)
replace_once(
    """                                LazyVGrid(columns: appGridColumns, alignment: .leading, spacing: 3) {""",
    """                                ScrollView {
                                    LazyVGrid(columns: appGridColumns, alignment: .leading, spacing: 3) {""",
    "give each horizontal page its own vertical ScrollView"
)
replace_once(
    """                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)""",
    """                                .frame(maxWidth: .infinity, alignment: .topLeading)""",
    "remove the unbounded grid height inside each page ScrollView"
)
replace_once(
    """                                .contentShape(Rectangle())
                                .tag(pageIndex)""",
    """                                .contentShape(Rectangle())
                                }
                                .scrollIndicators(.hidden)
                                .frame(maxWidth: .infinity, maxHeight: .infinity)
                                .tag(pageIndex)""",
    "close and size the per-page ScrollView"
)
replace_once(
    """            .navigationBarProgressBar(show:$installprogressVisible, progress: $installProgressPercentage)""",
    """            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .navigationBarProgressBar(show:$installprogressVisible, progress: $installProgressPercentage)""",
    "keep the Home content pinned to the measured viewport"
)

if "            ScrollView {\n                NavigationLink(" in source:
    raise SystemExit("Outer Home ScrollView remains.")
page_scroll = "ScrollView {\n                                    LazyVGrid"
if source.count(page_scroll) != 1:
    raise SystemExit("Expected exactly one vertical ScrollView around the app grid.")
tab_index = source.find("TabView(selection: $homePage)")
scroll_index = source.find(page_scroll)
if tab_index < 0 or scroll_index < tab_index:
    raise SystemExit("Per-page ScrollView must be nested inside the native page TabView.")
if ".tabViewStyle(.page(indexDisplayMode: .never))" not in source:
    raise SystemExit("Native page-style TabView is missing.")
if ".overlay(alignment: .bottom)" not in source:
    raise SystemExit("Pinned Add Page / page-indicator overlay was lost.")
if ".onDrag {" not in source or ".onDrop(" not in source:
    raise SystemExit("App-grid drag-and-drop reordering handlers were lost.")
if 'Text("lc.appList.hiddenApps".loc)' in source or "LCStrictHiding" in source[source.find("var body: some View"):source.find(".navigationBarProgressBar")]:
    raise SystemExit("Hidden Apps UI or unlock surface must not be present on Home.")
app_list.write_text(source)
print("PASS: native TabView owns horizontal paging; its page owns vertical scrolling; page controls and drag/drop remain; Hidden Apps UI absent.")
