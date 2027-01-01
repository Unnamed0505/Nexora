#!/usr/bin/env python3
"""Fail-closed, exact-match ReX allocator adapter profile engine.

This module validates versioned patch profiles and applies them in memory only.
It has no active production profiles and never guesses offsets or patches an
unknown/stripped/different binary.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

MACHO_MAGIC_64 = 0xFEEDFACF
LC_UUID = 0x1B
CPU_TYPE_ARM64 = 0x0100000C
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_UUID = re.compile(r"^[0-9a-f]{32}$")


class AdapterProfileError(ValueError):
    """Invalid or unsafe adapter profile."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inspect_thin_arm64_identity(data: bytes) -> dict[str, Any]:
    """Read identity from a thin little-endian ARM64 Mach-O; reject other layouts."""
    if len(data) < 32:
        raise AdapterProfileError("Mach-O is truncated")
    magic, cpu_type = struct.unpack_from("<Ii", data, 0)
    if magic != MACHO_MAGIC_64:
        raise AdapterProfileError("only thin little-endian 64-bit Mach-O is supported")
    if cpu_type != CPU_TYPE_ARM64:
        raise AdapterProfileError("Mach-O architecture is not ARM64")
    _, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<iiIIIII", data, 4)
    commands_end = 32 + sizeofcmds
    if commands_end > len(data):
        raise AdapterProfileError("Mach-O load commands exceed file size")
    cursor = 32
    found_uuid = None
    for _ in range(ncmds):
        if cursor + 8 > commands_end:
            raise AdapterProfileError("truncated Mach-O load command")
        command, command_size = struct.unpack_from("<II", data, cursor)
        if command_size < 8 or cursor + command_size > commands_end:
            raise AdapterProfileError("invalid Mach-O load-command size")
        if command == LC_UUID:
            if command_size != 24:
                raise AdapterProfileError("unexpected LC_UUID command size")
            if found_uuid is not None:
                raise AdapterProfileError("duplicate LC_UUID commands")
            found_uuid = data[cursor + 8:cursor + 24].hex()
        cursor += command_size
    if found_uuid is None:
        raise AdapterProfileError("Mach-O has no LC_UUID; refusing profile matching")
    return {
        "architecture": "arm64",
        "macho_uuid": found_uuid,
        "binary_size": len(data),
        "binary_sha256": sha256_hex(data),
    }


def validate_profile(profile: dict[str, Any]) -> None:
    if not isinstance(profile, dict):
        raise AdapterProfileError("profile must be an object")
    required = ("profile_id", "schema_version", "architecture", "macho_uuid",
                "binary_size", "binary_sha256", "patches")
    missing = [key for key in required if key not in profile]
    if missing:
        raise AdapterProfileError("profile missing fields: " + ", ".join(missing))
    if profile["schema_version"] != 1:
        raise AdapterProfileError("unsupported adapter profile schema")
    if not isinstance(profile["profile_id"], str) or not profile["profile_id"].strip():
        raise AdapterProfileError("profile_id must be a non-empty string")
    if profile["architecture"] != "arm64":
        raise AdapterProfileError("only ARM64 profiles are currently supported")
    uuid = str(profile["macho_uuid"]).replace("-", "").lower()
    if not _UUID.fullmatch(uuid):
        raise AdapterProfileError("macho_uuid must be a 16-byte UUID")
    if not isinstance(profile["binary_size"], int) or profile["binary_size"] <= 0:
        raise AdapterProfileError("binary_size must be a positive integer")
    if not isinstance(profile["binary_sha256"], str) or not _HEX_64.fullmatch(profile["binary_sha256"]):
        raise AdapterProfileError("binary_sha256 must be lowercase SHA-256 hex")
    patches = profile["patches"]
    if not isinstance(patches, list) or not patches:
        raise AdapterProfileError("profile must contain at least one patch")
    occupied: list[tuple[int, int]] = []
    for index, patch in enumerate(patches):
        if not isinstance(patch, dict):
            raise AdapterProfileError(f"patch {index} must be an object")
        offset = patch.get("offset")
        if not isinstance(offset, int) or offset < 0:
            raise AdapterProfileError(f"patch {index} has invalid offset")
        try:
            expected = bytes.fromhex(patch.get("expected_hex", ""))
            replacement = bytes.fromhex(patch.get("replacement_hex", ""))
        except (TypeError, ValueError) as exc:
            raise AdapterProfileError(f"patch {index} contains invalid hex") from exc
        if not expected or len(expected) != len(replacement):
            raise AdapterProfileError(f"patch {index} must replace a non-empty equal-length byte range")
        end = offset + len(expected)
        if end > profile["binary_size"]:
            raise AdapterProfileError(f"patch {index} exceeds binary bounds")
        if any(offset < prior_end and prior_start < end for prior_start, prior_end in occupied):
            raise AdapterProfileError("patch ranges overlap")
        occupied.append((offset, end))
    output_hash = profile.get("output_sha256")
    if output_hash is not None and (not isinstance(output_hash, str) or not _HEX_64.fullmatch(output_hash)):
        raise AdapterProfileError("output_sha256 must be lowercase SHA-256 hex")


def _identity_matches(data: bytes, profile: dict[str, Any]) -> bool:
    identity = inspect_thin_arm64_identity(data)
    expected_uuid = str(profile["macho_uuid"]).replace("-", "").lower()
    return (
        identity["architecture"] == profile["architecture"]
        and identity["macho_uuid"] == expected_uuid
        and identity["binary_size"] == profile["binary_size"]
        and identity["binary_sha256"] == profile["binary_sha256"]
    )


def _patch_preconditions_match(data: bytes, profile: dict[str, Any]) -> bool:
    for patch in profile["patches"]:
        expected = bytes.fromhex(patch["expected_hex"])
        offset = patch["offset"]
        if data[offset:offset + len(expected)] != expected:
            return False
    return True


def select_profile(data: bytes, profiles: list[dict[str, Any]]) -> dict[str, Any]:
    """Select exactly one profile or fail closed; never infer a near match."""
    matches = []
    precondition_failures = []
    for profile in profiles:
        validate_profile(profile)
        try:
            identity_matches = _identity_matches(data, profile)
        except AdapterProfileError:
            identity_matches = False
        if not identity_matches:
            continue
        if _patch_preconditions_match(data, profile):
            matches.append(profile)
        else:
            precondition_failures.append(profile["profile_id"])
    if len(matches) > 1:
        return {"status": "ambiguous_profile_match", "profile": None, "profile_ids": sorted(p["profile_id"] for p in matches)}
    if len(matches) == 1:
        return {"status": "exact_profile_match", "profile": matches[0], "profile_ids": [matches[0]["profile_id"]]}
    if precondition_failures:
        return {"status": "patch_precondition_mismatch", "profile": None, "profile_ids": sorted(precondition_failures)}
    return {"status": "no_exact_profile", "profile": None, "profile_ids": []}


def apply_profile(data: bytes, profile: dict[str, Any]) -> bytes:
    """Apply a fully validated exact-match profile to a copy of the input bytes."""
    validate_profile(profile)
    if not _identity_matches(data, profile):
        raise AdapterProfileError("binary identity does not exactly match profile")
    if not _patch_preconditions_match(data, profile):
        raise AdapterProfileError("one or more patch preconditions do not match")
    patched = bytearray(data)
    for patch in profile["patches"]:
        offset = patch["offset"]
        expected = bytes.fromhex(patch["expected_hex"])
        replacement = bytes.fromhex(patch["replacement_hex"])
        # All preconditions were checked before the first write: application is transactional.
        if patched[offset:offset + len(expected)] != expected:
            raise AdapterProfileError("patch input changed during application")
        patched[offset:offset + len(expected)] = replacement
    result = bytes(patched)
    output_hash = profile.get("output_sha256")
    if output_hash is not None and sha256_hex(result) != output_hash:
        raise AdapterProfileError("patched output SHA-256 does not match profile")
    return result


def load_registry(path: str | Path) -> list[dict[str, Any]]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AdapterProfileError(f"cannot read adapter registry: {exc}") from exc
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise AdapterProfileError("unsupported adapter registry schema")
    profiles = document.get("profiles")
    if not isinstance(profiles, list):
        raise AdapterProfileError("registry profiles must be a list")
    seen = set()
    for profile in profiles:
        validate_profile(profile)
        if profile["profile_id"] in seen:
            raise AdapterProfileError("duplicate profile_id in registry")
        seen.add(profile["profile_id"])
    return profiles
