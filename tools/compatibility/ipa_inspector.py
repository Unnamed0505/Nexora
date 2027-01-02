#!/usr/bin/env python3
"""Read-only IPA compatibility inspector for Nexora.

This tool never modifies an IPA. It records package metadata, Mach-O loader
requirements, embedded code-signature entitlements, and provisioning-profile
metadata where the host platform can decode the CMS wrapper.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import plistlib
import re
import struct
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any

LC_REQ_DYLD = 0x80000000
LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x18 | LC_REQ_DYLD
LC_REEXPORT_DYLIB = 0x1F | LC_REQ_DYLD
LC_LOAD_UPWARD_DYLIB = 0x23 | LC_REQ_DYLD
LC_RPATH = 0x1C | LC_REQ_DYLD
LC_CODE_SIGNATURE = 0x1D
LC_SYMTAB = 0x02
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF
MH_MAGIC_64 = 0xFEEDFACF
CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_EMBEDDED_ENTITLEMENTS = 0xFADE7171
CSSLOT_ENTITLEMENTS = 5

CAPABILITY_ENTITLEMENTS = {
    "application-groups": "app_groups",
    "keychain-access-groups": "keychain",
    "aps-environment": "push_notifications",
    "com.apple.developer.icloud-container-identifiers": "icloud",
    "com.apple.developer.ubiquity-container-identifiers": "icloud",
    "com.apple.developer.associated-domains": "associated_domains",
    "com.apple.developer.game-center": "game_center",
    "com.apple.developer.networking.networkextension": "network_extension",
    "com.apple.developer.healthkit": "healthkit",
    "com.apple.developer.homekit": "homekit",
    "com.apple.developer.nfc.readersession.formats": "nfc",
}

@dataclass
class Finding:
    code: str
    category: str
    severity: str
    disposition: str
    evidence: str

@dataclass
class MachOInfo:
    path: str
    architectures: list[str] = field(default_factory=list)
    minimum_os: list[str] = field(default_factory=list)
    linked_libraries: list[str] = field(default_factory=list)
    weak_libraries: list[str] = field(default_factory=list)
    rpaths: list[str] = field(default_factory=list)
    entitlements: dict[str, Any] = field(default_factory=dict)
    defined_allocator_symbols: list[str] = field(default_factory=list)
    defined_rex_allocator_symbols: list[str] = field(default_factory=list)
    parse_error: str | None = None

@dataclass
class BundleInfo:
    path: str
    bundle_id: str | None
    bundle_type: str
    executable: str | None
    minimum_os: str | None
    capabilities: list[str]
    background_modes: list[str]
    url_schemes: list[str]
    profile_present: bool
    profile_entitlements: dict[str, Any] = field(default_factory=dict)
    profile_metadata: dict[str, Any] = field(default_factory=dict)
    profile_decode_error: str | None = None

def _safe_zip_path(name: str) -> bool:
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts

def _read_plist(zf: zipfile.ZipFile, path: str) -> dict[str, Any] | None:
    try:
        value = plistlib.loads(zf.read(path))
        return value if isinstance(value, dict) else None
    except Exception:
        return None

def _cstring(data: bytes, offset: int, limit: int) -> str:
    if offset < 0 or offset >= limit:
        return ""
    end = data.find(b"\0", offset, limit)
    if end < 0:
        end = limit
    return data[offset:end].decode("utf-8", "replace")

def _parse_entitlements_blob(blob: bytes) -> dict[str, Any]:
    if len(blob) < 8:
        return {}
    magic, length = struct.unpack_from(">II", blob, 0)
    if magic != CSMAGIC_EMBEDDED_ENTITLEMENTS or length < 8 or length > len(blob):
        return {}
    payload = blob[8:length]
    try:
        value = plistlib.loads(payload)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}

def _parse_thin_macho(data: bytes, path: str, arch: str) -> MachOInfo:
    info = MachOInfo(path=path, architectures=[arch])
    try:
        if len(data) < 32:
            raise ValueError("truncated Mach-O header")
        magic = struct.unpack_from("<I", data, 0)[0]
        if magic != MH_MAGIC_64:
            raise ValueError("unsupported or non-64-bit Mach-O slice")
        cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = struct.unpack_from("<iiIIIII", data, 4)
        cmd_offset = 32
        commands_end = min(len(data), cmd_offset + sizeofcmds)
        symtab: tuple[int, int, int, int] | None = None
        for _ in range(ncmds):
            if cmd_offset + 8 > commands_end:
                raise ValueError("truncated load command")
            cmd, cmdsize = struct.unpack_from("<II", data, cmd_offset)
            if cmdsize < 8 or cmd_offset + cmdsize > commands_end:
                raise ValueError("invalid load-command size")
            base_cmd = cmd & ~LC_REQ_DYLD
            if base_cmd in (LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_REEXPORT_DYLIB, LC_LOAD_UPWARD_DYLIB):
                name_offset = struct.unpack_from("<I", data, cmd_offset + 8)[0]
                name = _cstring(data, cmd_offset + name_offset, cmd_offset + cmdsize)
                if name:
                    if cmd == LC_LOAD_WEAK_DYLIB:
                        info.weak_libraries.append(name)
                    else:
                        info.linked_libraries.append(name)
            elif cmd == LC_RPATH:
                path_offset = struct.unpack_from("<I", data, cmd_offset + 8)[0]
                value = _cstring(data, cmd_offset + path_offset, cmd_offset + cmdsize)
                if value:
                    info.rpaths.append(value)
            elif cmd == 0x32 and cmdsize >= 24:  # LC_BUILD_VERSION
                platform, minos, sdk, ntools = struct.unpack_from("<IIII", data, cmd_offset + 8)
                info.minimum_os.append(f"{(minos >> 16) & 0xffff}.{(minos >> 8) & 0xff}.{minos & 0xff}")
            elif cmd == 0x24 and cmdsize >= 16:  # LC_VERSION_MIN_IPHONEOS
                version = struct.unpack_from("<I", data, cmd_offset + 8)[0]
                info.minimum_os.append(f"{(version >> 16) & 0xffff}.{(version >> 8) & 0xff}.{version & 0xff}")
            elif cmd == LC_CODE_SIGNATURE and cmdsize >= 16:
                dataoff, datasize = struct.unpack_from("<II", data, cmd_offset + 8)
                if dataoff + datasize <= len(data):
                    info.entitlements = _entitlements_from_superblob(data[dataoff:dataoff + datasize])
            elif cmd == LC_SYMTAB and cmdsize >= 24:
                symoff, nsyms, stroff, strsize = struct.unpack_from("<IIII", data, cmd_offset + 8)
                symtab = (symoff, nsyms, stroff, strsize)
            cmd_offset += cmdsize
        if symtab:
            symoff, nsyms, stroff, strsize = symtab
            symbols_end = symoff + min(nsyms, 1_000_000) * 16
            strings_end = stroff + strsize
            if symbols_end <= len(data) and strings_end <= len(data) and strsize:
                allocator_names = {
                    "_malloc", "_free", "_calloc", "_realloc",
                    "__Znwm", "__Znam", "__ZdlPv", "__ZdaPv",
                    "__Znwj", "__Znaj", "__ZdlPvj", "__ZdaPvj",
                    "__ZnwmSt11align_val_t", "__ZnamSt11align_val_t",
                    "__ZdlPvSt11align_val_t", "__ZdaPvSt11align_val_t",
                    "__ZdlPvm", "__ZdaPvm",
                    "__ZnwmRKSt9nothrow_t", "__ZnamRKSt9nothrow_t",
                }
                rex_allocator_tokens = (
                    "AllocBlock", "DeleteBlock", "NewBlock",
                    "HostAlloc", "HostFree", "GetHostStats",
                )
                for index in range(min(nsyms, 1_000_000)):
                    entry = symoff + index * 16
                    strx, n_type, n_sect, n_desc, n_value = struct.unpack_from("<IBBHQ", data, entry)
                    # Only externally visible, defined symbols can replace process-wide allocator APIs.
                    if (n_type & 0x01) == 0 or (n_type & 0x0E) == 0 or strx >= strsize:
                        continue
                    symbol = _cstring(data, stroff + strx, strings_end)
                    if symbol in allocator_names:
                        info.defined_allocator_symbols.append(symbol)
                    if "ZN3rex6memory" in symbol and any(token in symbol for token in rex_allocator_tokens):
                        info.defined_rex_allocator_symbols.append(symbol)
                info.defined_allocator_symbols = sorted(set(info.defined_allocator_symbols))
                info.defined_rex_allocator_symbols = sorted(set(info.defined_rex_allocator_symbols))
    except Exception as exc:
        info.parse_error = str(exc)
    return info

def _entitlements_from_superblob(signature: bytes) -> dict[str, Any]:
    if len(signature) < 12:
        return {}
    magic, length, count = struct.unpack_from(">III", signature, 0)
    if magic != CSMAGIC_EMBEDDED_SIGNATURE or length > len(signature) or count > 4096:
        return {}
    for i in range(count):
        index = 12 + i * 8
        if index + 8 > length:
            break
        slot, offset = struct.unpack_from(">II", signature, index)
        if slot == CSSLOT_ENTITLEMENTS and offset + 8 <= length:
            blob_magic, blob_length = struct.unpack_from(">II", signature, offset)
            if blob_magic == CSMAGIC_EMBEDDED_ENTITLEMENTS and offset + blob_length <= length:
                return _parse_entitlements_blob(signature[offset:offset + blob_length])
    return {}

def _parse_macho(data: bytes, path: str) -> list[MachOInfo]:
    if len(data) < 4:
        return []
    magic_be = struct.unpack_from(">I", data, 0)[0]
    if magic_be in (FAT_MAGIC, FAT_MAGIC_64):
        is64 = magic_be == FAT_MAGIC_64
        nfat = struct.unpack_from(">I", data, 4)[0]
        stride = 32 if is64 else 20
        results = []
        for i in range(min(nfat, 64)):
            off = 8 + i * stride
            if off + stride > len(data):
                break
            if is64:
                cputype, cpusubtype, offset, size, align, reserved = struct.unpack_from(">iiQQII", data, off)
            else:
                cputype, cpusubtype, offset, size, align = struct.unpack_from(">iiIII", data, off)
            if offset + size <= len(data):
                results.append(_parse_thin_macho(data[offset:offset + size], path, _arch_name(cputype)))
        return results
    return [_parse_thin_macho(data, path, _arch_name(struct.unpack_from("<i", data, 4)[0]))] if struct.unpack_from("<I", data, 0)[0] == MH_MAGIC_64 else []

def _arch_name(cpu: int) -> str:
    return {0x0100000C: "arm64", 0x01000007: "x86_64", 12: "arm", 7: "i386"}.get(cpu, f"cpu:{cpu}")

def _decode_profile(data: bytes) -> tuple[dict[str, Any], str | None]:
    # iOS provisioning profiles are CMS-wrapped plists. Decode only with the
    # platform tool; never treat an undecoded profile as proof of entitlements.
    if sys.platform != "darwin":
        return {}, "CMS profile decoding requires macOS security cms"
    import tempfile
    path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            handle.write(data)
            path = handle.name
        proc = subprocess.run(
            ["/usr/bin/security", "cms", "-D", "-i", path],
            check=True, capture_output=True, timeout=15
        )
        value = plistlib.loads(proc.stdout)
        return value if isinstance(value, dict) else {}, None
    except Exception as exc:
        return {}, f"profile CMS decode failed: {exc}"
    finally:
        if path and os.path.exists(path):
            os.unlink(path)

def _profile_allows(profile_value: Any, requested_value: Any) -> bool:
    if profile_value == requested_value:
        return True
    if isinstance(profile_value, str) and isinstance(requested_value, str):
        if profile_value.endswith("*"):
            return requested_value.startswith(profile_value[:-1])
    if isinstance(profile_value, list) and isinstance(requested_value, str):
        return any(_profile_allows(item, requested_value) for item in profile_value)
    if isinstance(profile_value, list) and isinstance(requested_value, list):
        return all(any(_profile_allows(item, wanted) for item in profile_value) for wanted in requested_value)
    if isinstance(profile_value, dict) and isinstance(requested_value, dict):
        return all(k in profile_value and _profile_allows(profile_value[k], v) for k, v in requested_value.items())
    return False

def classify_findings(findings: list[Finding]) -> dict[str, Any]:
    """Classify static evidence without claiming runtime compatibility."""
    host_capabilities = sorted({item.category for item in findings
                                if item.disposition == "host_capability_check"})
    signing_mismatches = sorted({item.code for item in findings
                                 if item.disposition == "signature_or_profile_mismatch"})
    runtime_checks = sorted({item.code for item in findings
                             if item.disposition == "needs_device_or_macos_validation"})
    unknowns = sorted({item.code for item in findings
                       if item.disposition == "unknown" and item.code != "PROFILE_NOT_EMBEDDED"})

    if signing_mismatches:
        overall = "possible_signing_or_profile_mismatch"
    elif host_capabilities:
        overall = "host_capability_validation_required"
    elif runtime_checks or unknowns:
        overall = "device_runtime_validation_required"
    else:
        overall = "no_static_blocker_detected_runtime_unverified"

    return {
        "overall": overall,
        "host_capability_categories": host_capabilities,
        "signing_mismatch_codes": signing_mismatches,
        "runtime_validation_codes": runtime_checks,
        "unknown_codes": unknowns,
        "automatic_adaptation": "not_attempted",
        "runtime_cause": "not_determined_by_static_inspection",
        "note": "Static IPA analysis cannot prove that the host process has the required capabilities or that the app will launch successfully."
    }


def inspect_ipa(ipa_path: str) -> dict[str, Any]:
    findings: list[Finding] = []
    bundles: list[BundleInfo] = []
    macho_infos: list[MachOInfo] = []
    with zipfile.ZipFile(ipa_path) as zf:
        names = zf.namelist()
        if any(not _safe_zip_path(name) for name in names):
            raise ValueError("IPA contains an unsafe archive path")
        bundle_info_paths = sorted(
            name for name in names
            if name.startswith("Payload/") and name.endswith((
                ".app/Info.plist", ".appex/Info.plist", ".framework/Info.plist", ".xpc/Info.plist"
            ))
        )
        app_roots = sorted(
            name[:-len("Info.plist")] for name in bundle_info_paths
            if name.endswith(".app/Info.plist")
        )
        if not app_roots:
            raise ValueError("Payload/*.app/Info.plist not found")
        main_root = app_roots[0]
        for info_path in bundle_info_paths:
            root = info_path[:-len("Info.plist")]
            plist = _read_plist(zf, info_path) or {}
            executable = plist.get("CFBundleExecutable")
            bundle_id = plist.get("CFBundleIdentifier")
            profile_path = root + "embedded.mobileprovision"
            profile_present = profile_path in names
            profile_entitlements: dict[str, Any] = {}
            profile_metadata: dict[str, Any] = {}
            profile_error = None
            if profile_present:
                profile_payload, profile_error = _decode_profile(zf.read(profile_path))
                profile_entitlements = profile_payload.get("Entitlements", {}) if isinstance(profile_payload, dict) else {}
                if isinstance(profile_payload, dict):
                    devices = profile_payload.get("ProvisionedDevices", [])
                    profile_metadata = {
                        "name": profile_payload.get("Name"),
                        "team_identifier": (profile_payload.get("TeamIdentifier") or [None])[0],
                        "expiration_date": str(profile_payload.get("ExpirationDate")) if profile_payload.get("ExpirationDate") else None,
                        "provisioned_device_count": len(devices) if isinstance(devices, list) else 0,
                        "provisions_all_devices": bool(profile_payload.get("ProvisionsAllDevices", False)),
                        "application_identifier": profile_entitlements.get("application-identifier"),
                        "get_task_allow": profile_entitlements.get("get-task-allow"),
                    }
                    if profile_metadata["provisions_all_devices"]:
                        profile_metadata["profile_kind"] = "all_devices_distribution"
                    elif profile_metadata["provisioned_device_count"]:
                        profile_metadata["profile_kind"] = "device_registered"
                    else:
                        profile_metadata["profile_kind"] = "no_device_list_or_app_store"
            capabilities = plist.get("UIRequiredDeviceCapabilities", [])
            if isinstance(capabilities, str):
                capabilities = [capabilities]
            modes = plist.get("UIBackgroundModes", [])
            schemes = []
            for item in plist.get("CFBundleURLTypes", []) or []:
                schemes.extend(item.get("CFBundleURLSchemes", []) if isinstance(item, dict) else [])
            if root == main_root:
                bundle_type = "main_app"
            elif root.endswith(".appex/"):
                bundle_type = "app_extension"
            elif root.endswith(".framework/"):
                bundle_type = "framework"
            elif root.endswith(".xpc/"):
                bundle_type = "xpc_service"
            else:
                bundle_type = "nested_app"
            bundles.append(BundleInfo(
                path=root.rstrip("/"), bundle_id=bundle_id, bundle_type=bundle_type,
                executable=executable, minimum_os=plist.get("MinimumOSVersion"),
                capabilities=sorted(str(x) for x in capabilities),
                background_modes=sorted(str(x) for x in modes),
                url_schemes=sorted(str(x) for x in schemes),
                profile_present=profile_present,
                profile_entitlements=profile_entitlements,
                profile_metadata=profile_metadata,
                profile_decode_error=profile_error,
            ))
        # Inspect every Mach-O-like file in the main app tree.
        for name in names:
            if not name.startswith(main_root) or name.endswith("/"):
                continue
            try:
                member = zf.getinfo(name)
                # Avoid loading an unexpectedly huge archive member into memory.
                if member.file_size > 256 * 1024 * 1024:
                    continue
                with zf.open(member) as stream:
                    head = stream.read()
                parsed = _parse_macho(head, name)
                macho_infos.extend(parsed)
            except Exception:
                continue

    main_bundle = next((b for b in bundles if b.path + "/" == main_root), bundles[0])
    if not main_bundle.profile_present:
        findings.append(Finding(
            "PROFILE_NOT_EMBEDDED", "signing", "info", "unknown",
            "No embedded.mobileprovision in the uploaded IPA. This is common for App Store-distributed apps and does not by itself indicate incompatibility."
        ))
    elif main_bundle.profile_decode_error:
        findings.append(Finding(
            "PROFILE_UNREADABLE", "signing", "info", "needs_device_or_macos_validation",
            main_bundle.profile_decode_error
        ))

    all_entitlements = {}
    for macho in macho_infos:
        all_entitlements.update(macho.entitlements)
    for key, category in CAPABILITY_ENTITLEMENTS.items():
        matching = [k for k in all_entitlements if k == key or k.endswith("." + key)]
        for entitlement_key in matching:
            findings.append(Finding(
                "ENTITLEMENT_" + re.sub(r"[^A-Z0-9]+", "_", entitlement_key.upper()),
                category, "warning", "host_capability_check",
                f"Signed Mach-O declares {entitlement_key}; Nexora must verify whether the host process can legitimately provide the required capability."
            ))
    if main_bundle.profile_entitlements and all_entitlements:
        for key, value in all_entitlements.items():
            if key in main_bundle.profile_entitlements and not _profile_allows(main_bundle.profile_entitlements[key], value):
                findings.append(Finding(
                    "PROFILE_ENTITLEMENT_MISMATCH", "signing", "warning", "signature_or_profile_mismatch",
                    f"Signed entitlement {key} is not authorized by the embedded profile value."
                ))
    allocator_overrides = [(macho.path, symbol) for macho in macho_infos
                           for symbol in macho.defined_allocator_symbols]
    if allocator_overrides:
        locations = "; ".join(f"{path}: {symbol}" for path, symbol in allocator_overrides)
        findings.append(Finding(
            "PROCESS_WIDE_ALLOCATOR_OVERRIDE", "runtime", "warning",
            "needs_device_or_macos_validation",
            "Guest Mach-O exports process-wide allocator symbols (" + locations + "). "
            "In a container, allocator ownership can cross guest/host C or C++ runtime boundaries; "
            "confirm allocation/free ownership before considering any adapter."
        ))
    for macho in macho_infos:
        for lib in macho.linked_libraries + macho.weak_libraries:
            if lib.startswith("/System/Library/") and any(token in lib for token in ("/IOKit.framework", "/PrivateFrameworks/")):
                findings.append(Finding(
                    "NONSTANDARD_SYSTEM_LIBRARY_PATH", "loader", "warning", "needs_device_or_macos_validation",
                    f"{macho.path} links {lib}; verify the exact path and availability on the target iOS version."
                ))
        if macho.parse_error:
            findings.append(Finding(
                "MACHO_PARSE_INCOMPLETE", "loader", "info", "unknown",
                f"{macho.path}: {macho.parse_error}"
            ))
    unique = {}
    for item in findings:
        unique[(item.code, item.evidence)] = item
    findings = sorted(unique.values(), key=lambda x: (x.severity, x.code, x.evidence))
    # Visible symbols identify candidates, never authorize binary mutation.
    assessment_path = os.path.join(os.path.dirname(__file__), "rex_allocator_assessment.py")
    assessment_spec = importlib.util.spec_from_file_location("nexora_rex_allocator_assessment", assessment_path)
    if assessment_spec is None or assessment_spec.loader is None:
        raise RuntimeError("ReX allocator assessment module is unavailable")
    assessment_module = importlib.util.module_from_spec(assessment_spec)
    sys.modules[assessment_spec.name] = assessment_module
    assessment_spec.loader.exec_module(assessment_module)
    # Assess each Mach-O independently. Combining symbols from unrelated
    # images could manufacture a false allocator-boundary fingerprint.
    allocator_assessments = []
    for macho in macho_infos:
        allocator_symbols = sorted(set(
            macho.defined_allocator_symbols + macho.defined_rex_allocator_symbols
        ))
        if not allocator_symbols:
            continue
        item = assessment_module.assess_rex_allocator_candidate(allocator_symbols).to_dict()
        item["macho_path"] = macho.path
        allocator_assessments.append(item)

    status_priority = {
        "rex_allocator_boundary_conflict_candidate": 4,
        "rex_allocator_candidate": 3,
        "partial_rex_allocator_evidence": 2,
        "process_allocator_override_only": 1,
        "no_allocator_override_detected": 0,
    }
    if allocator_assessments:
        allocator_assessment = max(
            allocator_assessments,
            key=lambda item: status_priority.get(item["status"], -1),
        )
    else:
        allocator_assessment = assessment_module.assess_rex_allocator_candidate([]).to_dict()
    allocator_assessment = dict(allocator_assessment)

    return {
        "schema_version": 2,
        "ipa": os.path.basename(ipa_path),
        "allocator_assessment": allocator_assessment,
        "allocator_assessments": allocator_assessments,
        "main_bundle": asdict(main_bundle),
        "bundles": [asdict(x) for x in bundles],
        "macho_images": [asdict(x) for x in macho_infos],
        "findings": [asdict(x) for x in findings],
        "classification": classify_findings(findings)
    }

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to an IPA archive")
    parser.add_argument("--output", "-o", help="Write JSON report to this path")
    args = parser.parse_args()
    try:
        report = inspect_ipa(args.ipa)
        output = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(output)
        else:
            sys.stdout.write(output)
        return 0
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        print(f"ipa-inspector: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
