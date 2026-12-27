#!/usr/bin/env python3
"""Request and persist BariStore's Apple Increased Memory capability for apps handed to LiveContainer.

The profile capability is per App ID. It does not change the memory budget of the
LiveContainer/LiveProcess host process; that process uses LiveContainer's own
entitlements. The UI therefore describes the saved Apple capability separately.
"""
from pathlib import Path
import json
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-bari-store-memory.py <BariStore source directory>")

root = Path(sys.argv[1]).resolve()
app = root / "baristore/app.py"
web = root / "baristore/web.py"
store_js = root / "baristore/page/store.js"
modules_js = root / "baristore/page/modules.js"
mine_js = root / "baristore/page/mine.js"
update_py = root / "baristore/update.py"
ru = root / "baristore/lang/ru.json"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count} in {path}")
    path.write_text(source.replace(old, new, 1))
    print(f"Patched {label}")


memory_methods = r'''
    def _lc_memory_grants(self):
        value = state.read_json(state.path("livecontainer-memory-grants.json"), keep=False)
        return value if isinstance(value, dict) else {}

    def _has_lc_memory_grant(self, bundle_id, team_id):
        row = self._lc_memory_grants().get(str(bundle_id or "").lower())
        teams = row.get("teams") if isinstance(row, dict) else None
        item = teams.get(str(team_id or "")) if isinstance(teams, dict) else None
        expected_id = install.new_identifier(str(bundle_id or ""), str(team_id or ""))
        return (
            isinstance(item, dict)
            and item.get("granted") is True
            and item.get("app_id") == expected_id
            and isinstance(item.get("profile_expires"), int)
            and item["profile_expires"] > int(time.time())
        )

    def request_lc_memory(self, bundle_id, name):
        """Ask Apple for Increased Memory on this guest App ID and verify its new profile.

        This records Apple's capability grant for the guest bundle ID. It does
        not claim that a guest running inside LiveContainer receives a separate
        process memory budget.
        """
        bundle_id = str(bundle_id or "").strip()
        if not bundle_id or "." not in bundle_id or any(not part for part in bundle_id.split(".")):
            raise TaskError("The app has no valid bundle identifier for Increased Memory Limit.")
        if not self.signed_in():
            raise TaskError("Sign in to Apple first (Options › Apple ID) to request Increased Memory Limit.")

        try:
            apple = self.apple()
            team = self.team_checked(apple)
            portal = portal_mod.Portal(apple[0], apple[1])
            identifier = install.new_identifier(bundle_id, team.id)
            app_id = next((item for item in portal.app_ids(team.id) if item.identifier == identifier), None)
            if app_id is None:
                title = install.app_id_name(bundle_id, identifier, identifier, name or bundle_id, team.id)
                app_id = portal.add_app_id(team.id, identifier, title)

            portal.add_increased_memory(team.id, app_id)
            profile = portal.profile(team.id, app_id)
            profile_data = install.bundle.profile_plist(profile)
            entitlements = profile_data.get("Entitlements")
            expected_application_id = team.id + "." + identifier
            expiration = profile_data.get("ExpirationDate")
            expires = install.der.unix(expiration)
            if (not isinstance(entitlements, dict)
                    or entitlements.get(install.INCREASED_MEMORY) is not True
                    or entitlements.get("application-identifier") != expected_application_id
                    or expires <= int(time.time())):
                raise TaskError("Apple did not return a valid, current Increased Memory provisioning profile for this guest App ID.")
            grants = self._lc_memory_grants()
            key = bundle_id.lower()
            row = grants.get(key)
            if not isinstance(row, dict):
                row = {"bundle_id": bundle_id, "teams": {}}
            teams = row.get("teams")
            if not isinstance(teams, dict):
                teams = {}
            teams[team.id] = {
                "app_id": identifier,
                "granted": True,
                "profile_expires": expires,
                "verified_at": int(time.time()),
            }
            row["teams"] = teams
            grants[key] = row
            state.write_private(
                state.path("livecontainer-memory-grants.json"),
                json.dumps(grants, ensure_ascii=False, indent=2),
            )
            log("livecontainer memory: Apple's profile grant verified for %s (%s); LiveContainer keeps its own process memory budget"
                % (bundle_id, identifier))
            return identifier
        except TaskError:
            raise
        except (portal_mod.PortalError, portal_mod.SessionEnded, portal_mod.HeadersUnavailable,
                install.bundle.BundleError, OSError, ValueError, TypeError) as error:
            raise TaskError("Apple could not grant or verify Increased Memory Limit for %s: %s"
                            % (bundle_id, error)) from error

    def try_request_lc_memory(self, bundle_id, name):
        """An optional Apple capability failure must not stop IPA handoff."""
        try:
            self.request_lc_memory(bundle_id, name)
            return ""
        except Exception as error:
            log("livecontainer memory: %s; continuing the IPA handoff" % error)
            return "Apple could not grant Increased Memory for this guest App ID; LiveContainer will still receive the IPA."

    def _lc_memory_attempt(self, bundle_id, name, requested=False):
        if requested:
            return self.try_request_lc_memory(bundle_id, name)
        if not self.signed_in():
            return ""
        try:
            apple = self.apple()
            team = self.team_checked(apple)
        except Exception as error:
            log("livecontainer memory: could not check the current Apple Team for %s: %s"
                % (bundle_id, type(error).__name__))
            return ""
        if self._has_lc_memory_grant(bundle_id, team.id):
            return self.try_request_lc_memory(bundle_id, name)
        return ""

    @staticmethod
    def _lc_memory_result(result, notice):
        return result + (" " + texts.tr(notice) if notice else "")

'''
replace_once(
    app,
    '''    def lc_install(self, key, index, expected=None, review=None):''',
    memory_methods + '''    def lc_install(self, key, index, expected=None, review=None, increased_memory=False):''',
    "add Apple-backed LiveContainer guest memory grant and persistence",
)

replace_once(
    app,
    '''        if plan:
            # LiveContainer gets the changed IPA from BariStore: the one its source has is not it.
            return self.lc_send(modules.for_elsewhere(self, plan, self.fetch(modules.release_of(plan, v))))
        source = next((s for s in store.sources() if s["url"] == v["source_url"]), None)''',
    '''        if plan:
            # LiveContainer gets the changed IPA from BariStore: the one its source has is not it.
            path = modules.for_elsewhere(self, plan, self.fetch(modules.release_of(plan, v)))
            target_id = bundle.peek(path).id
            module_memory = bool(plan.get("changes", {}).get("increased_memory"))
            notice = self._lc_memory_attempt(target_id, app["name"], increased_memory or module_memory)
            return self._lc_memory_result(self.lc_send(path), notice)
        notice = self._lc_memory_attempt(app["bundle_id"], app["name"], increased_memory)
        source = next((s for s in store.sources() if s["url"] == v["source_url"]), None)''',
    "request and revalidate the capability for catalog handoffs",
)

replace_once(
    app,
    '''            return "LiveContainer has %s in its Sources now and shows its apps: tap %s there to install it." % (
                source["name"], app["name"])
        self.step("Opening LiveContainer")
        self.open_livecontainer("livecontainer://install?url=" + urllib.parse.quote(v["url"], safe=""))
        return "LiveContainer downloads and installs %s." % app["name"]''',
    '''            result = "LiveContainer has %s in its Sources now and shows its apps: tap %s there to install it." % (
                source["name"], app["name"])
            return self._lc_memory_result(result, notice)
        self.step("Opening LiveContainer")
        self.open_livecontainer("livecontainer://install?url=" + urllib.parse.quote(v["url"], safe=""))
        return self._lc_memory_result("LiveContainer downloads and installs %s." % app["name"], notice)''',
    "show the Apple capability result for catalog handoffs",
)

replace_once(
    app,
    '''    def lc_install_local(self, path, review=None):''',
    '''    def lc_install_local(self, path, review=None, increased_memory=False):''',
    "accept the local IPA memory option",
)
replace_once(
    app,
    '''        plan = modules.approved(self.modules, review, bundle.peek(path).id)
        return self.lc_send(modules.for_elsewhere(self, plan, path) if plan else path)''',
    '''        plan = modules.approved(self.modules, review, bundle.peek(path).id)
        prepared_path = modules.for_elsewhere(self, plan, path) if plan else path
        target_id = bundle.peek(prepared_path).id
        module_memory = bool(plan and plan.get("changes", {}).get("increased_memory"))
        notice = self._lc_memory_attempt(
            target_id, bundle.peek(prepared_path).name, increased_memory or module_memory
        )
        return self._lc_memory_result(self.lc_send(prepared_path), notice)''',
    "request and revalidate the capability for added IPA handoffs",
)

replace_once(
    web,
    '''        if name == "lc_install":
            key, index = _s(r, "key"), _int(r, "version")
            return started("%s to LiveContainer" % _s(r, "name"), lambda a: a.lc_install(key, index, _s(r, "offer"), **reviewed))
        if name == "lc_install_local":
            path = _s(r, "path")
            return started("%s to LiveContainer" % _s(r, "name"), lambda a: a.lc_install_local(path, **reviewed))''',
    '''        if name == "lc_install":
            key, index = _s(r, "key"), _int(r, "version")
            increased_memory = r.get("increased_memory") is True
            return started("%s to LiveContainer" % _s(r, "name"),
                           lambda a: a.lc_install(key, index, _s(r, "offer"),
                                                  increased_memory=increased_memory, **reviewed))
        if name == "lc_install_local":
            path = _s(r, "path")
            increased_memory = r.get("increased_memory") is True
            return started("%s to LiveContainer" % _s(r, "name"),
                           lambda a: a.lc_install_local(path, increased_memory=increased_memory, **reviewed))''',
    "pass the memory request to both LiveContainer install actions",
)

replace_once(
    store_js,
    '''      ${toggleRow("opt:increased_memory",t("Increased Memory Limit"),t("Enabled by default for supported apps. BariStore requests the App ID capability and remembers whether Apple granted it for future updates."),
        o.increased_memory, !S.setup.signed_in && !S.setup.enterprise.some(c=>c.memory && c.expires*1000>Date.now()) && !o.increased_memory, sq("cpu",COLOURS.orange))}''',
    '''      ${toggleRow("opt:increased_memory",t("Increased Memory Limit"),t("Request and save Apple's Increased Memory capability for this app ID. LiveContainer still uses its own process memory limit."),
        o.increased_memory, !S.setup.signed_in && !S.setup.enterprise.some(c=>c.memory && c.expires*1000>Date.now()) && !o.increased_memory, sq("cpu",COLOURS.orange))}''',
    "make the guest memory capability and LiveContainer process limit explicit",
)

replace_once(
    store_js,
    "function freshOpts() {\n  return { remove_extensions: !!S.settings.remove_extensions, increased_memory: !!S.settings.increased_memory,\n           main_profile: mainProfileOn(), watch_app: !!S.settings.watch_app, keep_id: S.settings.keep_id !== false, reuse_id: null, reuse_extensions: false,\n           custom_id: \"\", icon: \"\",\n           icon_url: \"\" };\n}",
    "function freshOpts() {\n  const memoryAvailable = !!S.setup.signed_in || S.setup.enterprise.some(c => c.memory && c.expires * 1000 > Date.now());\n  return { remove_extensions: !!S.settings.remove_extensions, increased_memory: !!S.settings.increased_memory && memoryAvailable,\n           main_profile: mainProfileOn(), watch_app: !!S.settings.watch_app, keep_id: S.settings.keep_id !== false, reuse_id: null, reuse_extensions: false,\n           custom_id: \"\", icon: \"\",\n           icon_url: \"\" };\n}",
    "gate the default memory request on an available Apple or enterprise signer"
)

replace_once(
    mine_js,
    '''  const send = ({ key, version, offer }) => actShown("lc_install", { key, version, offer, name });''',
    '''  const send = ({ key, version, offer }) => actShown("lc_install", {
    key, version, offer, name, increased_memory: !!S.settings.increased_memory
  });''',
    "preserve the default Increased Memory request on LiveContainer guest updates",
)

replace_once(
    modules_js,
    '''function reviewShared(app,then){
  const o={processors:installSelection(cur())};
  askWhere(app,()=>reviewModules(app,o,()=>then(o.processors.length?o:{})));
}''',
    '''function reviewShared(app,then){
  const page=cur();
  const o={processors:installSelection(page),increased_memory:!!page.opts?.increased_memory && !!S.setup.signed_in};
  askWhere(app,()=>reviewModules(app,o,()=>{
    o.increased_memory=!!(o.increased_memory || o.approval?.changes?.increased_memory);
    then(o.processors.length || o.increased_memory ? o : {});
  }));
}''',
    "wire page and module Increased Memory requests into LiveContainer handoff review",
)

updater_helper = r'''
def apply_livecontainer_patches(new):
    """Reapply the bundled LiveContainer integration to each upstream BariStore update."""
    source = os.environ.get("BARISTORE_PATCH_SOURCE", "")
    memory = os.environ.get("BARISTORE_PATCH_MEMORY", "")
    if not source or not memory or not os.path.isfile(source) or not os.path.isfile(memory):
        raise RuntimeError("The LiveContainer BariStore patch resources are missing; install an updated LiveContainer build.")
    previous_argv = sys.argv[:]
    try:
        for patcher in (source, memory):
            sys.argv = [patcher, new]
            try:
                runpy.run_path(patcher, run_name="__main__")
            except SystemExit as error:
                raise RuntimeError("The LiveContainer BariStore update patch failed: %s" % error) from error
    except Exception as error:
        raise RuntimeError("The LiveContainer BariStore update patch failed: %s" % error) from error
    finally:
        sys.argv = previous_argv

'''
replace_once(
    update_py,
    '''import shutil
import tarfile''',
    '''import shutil
import tarfile
import runpy
import sys''',
    "import the runtime needed to reapply integration patches after self-update",
)
replace_once(
    update_py,
    '''def key(version):''',
    updater_helper + '''def key(version):''',
    "add a safe patch hook to BariStore's self-updater",
)
replace_once(
    update_py,
    '''        unpack(data, new)
        with open(os.path.join(new, "baristore", "__init__.py"), encoding="utf-8") as f:''',
    '''        unpack(data, new)
        apply_livecontainer_patches(new)
        with open(os.path.join(new, "baristore", "__init__.py"), encoding="utf-8") as f:''',
    "reapply LiveContainer patches before validating and installing an upstream update",
)
import json as json_module
ru_data = json_module.loads(ru.read_text())
ru_data["Request and save Apple's Increased Memory capability for this app ID. LiveContainer still uses its own process memory limit."] = (
    "Запросить и сохранить у Apple Increased Memory для App ID этого приложения. Это подтверждает возможность для App ID, "
    "но не увеличивает лимит памяти процесса LiveContainer."
)
ru_data["Apple could not grant Increased Memory for this guest App ID; LiveContainer will still receive the IPA."] = (
    "Apple не смогла выдать Increased Memory для App ID этого приложения. IPA всё равно будет передан в LiveContainer."
)
ru.write_text(json_module.dumps(ru_data, ensure_ascii=False, indent=2) + "\n")
print("PASS: BariStore now requests, profile-verifies and persists the Apple memory capability for LiveContainer handoffs.")
