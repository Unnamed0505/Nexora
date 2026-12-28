#!/usr/bin/env python3
"""Remove user-visible SideStore launch entry points from the pinned LiveContainer baseline."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-remove-sidestore-entrypoints.py <LiveContainer source directory>")
root = Path(sys.argv[1]).resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print("Patched " + label)

app_list = root / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
replace_once(
    app_list,
    """        if UserDefaults.sideStoreExist() {
            left.append(makeSideStoreItem())
        } else {
            left.append(UIBarButtonItem(image: UIImage(systemName: "questionmark"), primaryAction: UIAction(title: "lc.helpView.title".loc) { [weak self] _ in
                self?.showHelp()
            }))
        }""",
    """        left.append(UIBarButtonItem(image: UIImage(systemName: "questionmark"), primaryAction: UIAction(title: "lc.helpView.title".loc) { [weak self] _ in
            self?.showHelp()
        }))""",
    "remove SideStore app-list button and preserve Help"
)
source = app_list.read_text()
start = source.find("    private func makeSideStoreItem() -> UIBarButtonItem {")
end = source.find("    func editLayoutAction() -> UIAction {", start)
if start < 0 or end < 0 or source.find("    private func makeSideStoreItem() -> UIBarButtonItem {", start + 1) >= 0:
    raise SystemExit("Could not uniquely locate makeSideStoreItem()")
app_list.write_text(source[:start] + source[end:])
print("Removed SideStore-only app-list button implementation")

ops = root / "LiveContainerSwiftUI/Views/AppList/LCAppListOperations.swift"
replace_once(
    ops,
    """        if appFound == nil && bundleId == "builtinSideStore" {
            appFound = LCAppModel(appInfo: BuiltInSideStoreAppInfo.shared, delegate: self)
        }

""",
    "",
    "remove built-in SideStore bundle resolver"
)
replace_once(
    ops,
    """        if url.scheme == "sidestore" && UserDefaults.sideStoreExist() {
            UserDefaults.standard.setValue(url.absoluteString, forKey: "launchAppUrlScheme")
            LCUtils.openSideStore(delegate: self)
            return
        }

""",
    "",
    "remove sidestore URL dispatch"
)

main = root / "LiveProcess/main.m"
replace_once(
    main,
    """    bool access = false;
    NSArray* bookmarks = appInfo[@"bookmarks"];
    NSMutableArray<NSURL *>* bookmarkedUrls = [NSMutableArray array];
    for(int i = 0; i < bookmarks.count; i++) {
        bool isStale = false;
        NSError* error = nil;
        bookmarkedUrls[i] = [NSURL URLByResolvingBookmarkData:bookmarks[i] options:0 relativeToURL:nil bookmarkDataIsStale:&isStale error:&error];
        access = [bookmarkedUrls[i] startAccessingSecurityScopedResource];
    }
    
""",
    "",
    "remove SideStore-only security-scoped bookmark handoff"
)
replace_once(
    main,
    '#import "../SideStoreSupport/XPCServer.h"\n',
    "",
    "remove SideStore XPC header from LiveProcess"
)
replace_once(
    main,
    """    if ([appInfo[@"selected"] isEqualToString:@"builtinSideStore"]) {
        if(access && bookmarkedUrls.count > 0) {
            [lcUserDefaults setObject:bookmarkedUrls.firstObject.path forKey:@"specifiedSideStoreContainerPath"];
        }
        NSXPCListenerEndpoint* endpoint = appInfo[@"endpoint"];

        NSXPCConnection* connection = [[NSXPCConnection alloc] initWithListenerEndpoint:endpoint];
        connection.remoteObjectInterface = [NSXPCInterface interfaceWithProtocol:@protocol(RefreshServer)];
        connection.interruptionHandler = ^{
            NSLog(@"interrupted!!!");
        };

        [connection activate];

        NSObject<RefreshServer>* proxy = [connection remoteObjectProxy];
        LiveProcessSideStoreHandler.shared.server = proxy;
        LiveProcessSideStoreHandler.shared.connection = connection;

    }

""",
    "",
    "remove SideStore-only LiveProcess XPC startup"
)

plugin = root / "LiveProcess/LivePlugIn.m"
replace_once(
    plugin,
    '#import "../SideStoreSupport/XPCServer.h"\n',
    "",
    "remove SideStore XPC header from guest relay"
)

project = root / "LiveContainer.xcodeproj/project.pbxproj"
replace_once(
    project,
    '\t\t173545AF2E2C7913001B3B4C /* SideStoreSupport.framework in Embed Frameworks */ = {isa = PBXBuildFile; fileRef = 173545A82E2C7913001B3B4C /* SideStoreSupport.framework */; settings = {ATTRIBUTES = (CodeSignOnCopy, RemoveHeadersOnCopy, ); }; };\n',
    "",
    "remove SideStoreSupport framework embed build file"
)
replace_once(
    project,
    '\t\t\t\t173545AF2E2C7913001B3B4C /* SideStoreSupport.framework in Embed Frameworks */,\n',
    "",
    "remove SideStoreSupport from app Embed Frameworks phase"
)
replace_once(
    project,
    '\t\t\t\t173545AD2E2C7913001B3B4C /* PBXTargetDependency */,\n',
    "",
    "remove SideStoreSupport app target dependency"
)
proxy = """\t\t173545AC2E2C7913001B3B4C /* PBXContainerItemProxy */ = {
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = 17DCE9952C7067EC00731D42 /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = 173545A72E2C7913001B3B4C;
\t\t\tremoteInfo = SideStoreSupport;
\t\t};
"""
replace_once(project, proxy, "", "remove SideStoreSupport target proxy")
dependency = """\t\t173545AD2E2C7913001B3B4C /* PBXTargetDependency */ = {
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = 173545A72E2C7913001B3B4C /* SideStoreSupport */;
\t\t\ttargetProxy = 173545AC2E2C7913001B3B4C /* PBXContainerItemProxy */;
\t\t};
"""
replace_once(project, dependency, "", "remove SideStoreSupport PBXTargetDependency")
project_text = project.read_text()
if "SideStoreSupport.framework in Embed Frameworks" in project_text or "173545AD2E2C7913001B3B4C /* PBXTargetDependency */" in project_text:
    raise SystemExit("SideStoreSupport is still embedded or built as a LiveContainer target dependency")
print("PASS: SideStoreSupport is no longer an app embed or implicit build dependency")

bootstrap = root / "LiveContainer/LCBootstrap.m"
replace_once(
    bootstrap,
    """    if(sideStoreExist) {
        if (!isLiveProcess && (isSideStore || ![guestAppInfo[@"dontInjectTweakLoader"] boolValue])) {
            dlopen([lcMainBundle.bundlePath stringByAppendingPathComponent:@"Frameworks/SideStoreSupport.framework/SideStoreSupport"].UTF8String, RTLD_LAZY);
        } else if (isLiveProcess && isSideStore) {
            dlopen([lcMainBundle.bundlePath stringByAppendingPathComponent:@"../../Frameworks/SideStoreSupport.framework/SideStoreSupport"].UTF8String, RTLD_LAZY);
        }
    }

""",
    "",
    "remove SideStoreSupport runtime loading from guest bootstrap"
)
replace_once(
    bootstrap,
    """    if(sideStoreExist) {
        void* sideStoreHandle = dlopen("@executable_path/Frameworks/SideStoreSupport.framework/SideStoreSupport", RTLD_LAZY);
    }

""",
    "",
    "remove SideStoreSupport runtime loading from app bootstrap"
)

# The SideStore-only handler implementation is not used by LiveProcess after the XPC startup path is removed.
handler = root / "LiveProcess/SideStoreLiveProcessHandler.m"
if handler.exists():
    handler.unlink()
    print("Removed SideStore-only LiveProcess handler source")

# Validate no executable source still imports or invokes the removed XPC bridge.
for path in (main, plugin, bootstrap):
    text = path.read_text()
    if "SideStoreSupport" in text or "RefreshServer" in text or "LiveProcessSideStoreHandler" in text:
        raise SystemExit(f"SideStore XPC bridge reference remains in {path}")
print("PASS: SideStore-only XPC runtime entry points removed")
