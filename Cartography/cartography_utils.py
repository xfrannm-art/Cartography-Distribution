import hashlib
import json
import re
import shutil
import stat
import sys
import uuid
import zipfile
from pathlib import Path, PurePosixPath


CARTOGRAPHY_UTILS_DIRECTORY = "Cartography.Utils"
CARTOGRAPHY_UTILS_NAME = "Cartography.Utils"
CARTOGRAPHY_UTILS_VERSION = "1.1.0"
CARTOGRAPHY_UTILS_LOAD_PRIORITY = 199
CARTOGRAPHY_FD_RUNTIME_BUNDLE_VERSION = "1"
CARTOGRAPHY_FD_SCRIPT_MARKER = "// Cartography FD generated support v1"
_LEGACY_FD_DIRECTORY = "Cartography.FD"
_LEGACY_FD_NAME = "Cartography FD"
_FD_RUNTIME_ARCHIVE_NAME = "northstar_fd_runtime.zip"
_FD_RUNTIME_MANIFEST_NAME = "northstar_fd_mod.json"
_FD_RUNTIME_METADATA_FILES = {
    "NORTHSTAR_FD_LICENSE.txt",
    "NORTHSTAR_FD_README.md",
}
_OBSOLETE_MOD_MANIFESTS = (
    ("Broken FD", "Northstar.FD"),
    ("Northstar.FD", "Northstar.FD"),
    ("MRVN.CoordinateClipboard", "MRVN.CoordinateClipboard"),
)
_OBSOLETE_ENABLED_MOD_NAMES = (
    "Northstar.FD",
    "MRVN.CoordinateClipboard",
)
_MANIFEST_NAME = "mc2ns-cartography-utils.json"
_LEGACY_MANIFEST_NAME = "mc2ns-cartography-fd.json"
_MANIFEST_FORMAT = "cartography-utils"
_LEGACY_MANIFEST_FORMAT = "cartography-fd"
_OBSOLETE_COORDINATE_SCRIPT_MARKER = (
    "// Cartography.Utils coordinate clipboard v1"
)
_OBSOLETE_COORDINATE_SCRIPT_PATHS = (
    "mp/levels/cl_cartography_utils_coordinate_clipboard.nut",
    "ui/cartography_utils_coordinate_clipboard.nut",
)


def _read_enabled_mods(enabled_mods_path):
    if not enabled_mods_path.is_file():
        return None
    data = json.loads(enabled_mods_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Northstar enabledmods.json must contain an object.")
    return data


def _write_text_atomic(path, content):
    temporary_path = path.with_name(
        f".{path.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_text(content, encoding="utf-8")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _write_bytes_atomic(path, content):
    temporary_path = path.with_name(
        f".{path.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _write_json_atomic(path, data):
    _write_text_atomic(path, json.dumps(data, indent=2))


def _migrate_legacy_enabled_entry(enabled_mods):
    if _LEGACY_FD_NAME not in enabled_mods:
        return False
    legacy_versions = enabled_mods.pop(_LEGACY_FD_NAME)
    if not isinstance(legacy_versions, (dict, bool)):
        raise ValueError(
            "The legacy Cartography FD entry in enabledmods.json is invalid."
        )
    current_versions = enabled_mods.get(CARTOGRAPHY_UTILS_NAME)
    if current_versions is None:
        enabled_mods[CARTOGRAPHY_UTILS_NAME] = legacy_versions
    elif isinstance(current_versions, dict) and isinstance(
        legacy_versions, dict
    ):
        for version, enabled in legacy_versions.items():
            current_versions.setdefault(version, enabled)
    return True


def _enable_new_version(enabled_mods_path):
    enabled_mods = _read_enabled_mods(enabled_mods_path)
    if enabled_mods is None:
        return

    changed = _migrate_legacy_enabled_entry(enabled_mods)
    versions = enabled_mods.get(CARTOGRAPHY_UTILS_NAME)
    if versions is None:
        enabled_mods[CARTOGRAPHY_UTILS_NAME] = {
            CARTOGRAPHY_UTILS_VERSION: True,
        }
        changed = True
    elif isinstance(versions, dict):
        if versions.get(CARTOGRAPHY_UTILS_VERSION) is not True:
            versions[CARTOGRAPHY_UTILS_VERSION] = True
            changed = True
    elif isinstance(versions, bool):
        if not versions:
            enabled_mods[CARTOGRAPHY_UTILS_NAME] = True
            changed = True
    elif not isinstance(versions, bool):
        raise ValueError(
            "The Cartography.Utils entry in enabledmods.json is invalid."
        )
    for obsolete_name in _OBSOLETE_ENABLED_MOD_NAMES:
        if obsolete_name in enabled_mods:
            del enabled_mods[obsolete_name]
            changed = True
    if changed:
        _write_json_atomic(enabled_mods_path, enabled_mods)


def cartography_utils_mod_installed(mods_dir):
    mods_path = Path(mods_dir).expanduser()
    if not mods_path.is_dir():
        return False
    mods_path = mods_path.resolve(strict=True)
    mod_path = mods_path / CARTOGRAPHY_UTILS_DIRECTORY
    metadata_path = mod_path / "mod.json"
    if (
        mod_path.is_symlink()
        or not mod_path.is_dir()
        or metadata_path.is_symlink()
        or not metadata_path.is_file()
    ):
        return False
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if (
        not isinstance(metadata, dict)
        or metadata.get("Name") != CARTOGRAPHY_UTILS_NAME
    ):
        return False
    return True


def cartography_utils_mod_enabled(mods_dir):
    if not cartography_utils_mod_installed(mods_dir):
        return False
    mods_path = Path(mods_dir).expanduser().resolve(strict=True)
    enabled_mods = _read_enabled_mods(
        mods_path.parent / "enabledmods.json"
    )
    if enabled_mods is None:
        return True
    versions = enabled_mods.get(CARTOGRAPHY_UTILS_NAME)
    if isinstance(versions, bool):
        return versions
    if not isinstance(versions, dict):
        return False
    return versions.get(CARTOGRAPHY_UTILS_VERSION) is True


def enable_cartography_utils_mod(mods_dir):
    if not cartography_utils_mod_installed(mods_dir):
        return False
    mods_path = Path(mods_dir).expanduser().resolve(strict=True)
    _enable_new_version(mods_path.parent / "enabledmods.json")
    return cartography_utils_mod_enabled(mods_path)


def _map_script_registration(map_name):
    return {
        "Path": f"mp/levels/{map_name}_fd.nut",
        "RunOn": f"SERVER && MP && MAP_{map_name}",
    }


def _map_script_path(mod_path, map_name, create_parent=False):
    directory = mod_path
    for part in ("mod", "scripts", "vscripts", "mp", "levels"):
        directory = directory / part
        if directory.is_symlink():
            raise ValueError(
                f"Refusing to use a symlink in the Cartography.Utils path: "
                f"{directory}"
            )
        if directory.exists() and not directory.is_dir():
            raise ValueError(
                f"The Cartography.Utils script path is not a folder: "
                f"{directory}"
            )
        if create_parent:
            directory.mkdir(exist_ok=True)
        elif not directory.exists():
            return None
    return directory / f"{map_name}_fd.nut"


def _read_mod_metadata(mod_path):
    metadata_path = mod_path / "mod.json"
    if metadata_path.is_symlink() or not metadata_path.is_file():
        raise ValueError("The Cartography.Utils mod.json is missing or unsafe.")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError(
            "The Cartography.Utils mod.json must contain an object."
        )
    scripts = metadata.setdefault("Scripts", [])
    if not isinstance(scripts, list):
        raise ValueError(
            "The Cartography.Utils Scripts entry must be an array."
        )
    return metadata


def _write_mod_metadata(mod_path, metadata):
    _write_json_atomic(mod_path / "mod.json", metadata)


def has_cartography_utils_map_script(mods_dir, map_name):
    if not isinstance(map_name, str) or not re.fullmatch(
        r"mp_[a-z0-9_]+", map_name
    ):
        raise ValueError("Invalid map identifier for Cartography.Utils support.")
    mods_path = Path(mods_dir).expanduser().resolve(strict=True)
    script_path = (
        mods_path / CARTOGRAPHY_UTILS_DIRECTORY / "mod" / "scripts"
        / "vscripts" / "mp" / "levels" / f"{map_name}_fd.nut"
    )
    if script_path.is_symlink() or not script_path.is_file():
        return False
    if CARTOGRAPHY_FD_SCRIPT_MARKER not in script_path.read_text(
        encoding="utf-8"
    ):
        return False

    mod_path = mods_path / CARTOGRAPHY_UTILS_DIRECTORY
    metadata = _read_mod_metadata(mod_path)
    registration = _map_script_registration(map_name)
    return any(
        isinstance(item, dict)
        and item.get("Path") == registration["Path"]
        and item.get("RunOn") == registration["RunOn"]
        for item in metadata["Scripts"]
    )


def _upgrade_managed_marker(mod_path):
    marker_path = mod_path / _MANIFEST_NAME
    legacy_marker_path = mod_path / _LEGACY_MANIFEST_NAME
    if marker_path.exists() and legacy_marker_path.exists():
        raise ValueError(
            "The Cartography.Utils folder contains conflicting markers."
        )
    existing_marker_path = (
        marker_path if marker_path.exists() else legacy_marker_path
    )
    if (
        existing_marker_path.is_symlink()
        or not existing_marker_path.is_file()
    ):
        raise ValueError(
            f"A folder named {mod_path.name} is not managed by Cartography."
        )
    marker = json.loads(
        existing_marker_path.read_text(encoding="utf-8")
    )
    if (
        not isinstance(marker, dict)
        or marker.get("format")
        not in {_MANIFEST_FORMAT, _LEGACY_MANIFEST_FORMAT}
    ):
        raise ValueError("The existing Cartography.Utils marker is invalid.")
    marker["format"] = _MANIFEST_FORMAT
    marker.setdefault("schema_version", 1)
    if existing_marker_path != marker_path:
        _write_json_atomic(marker_path, marker)
        existing_marker_path.unlink()
    elif marker_path.read_text(encoding="utf-8") != json.dumps(
        marker, indent=2
    ):
        _write_json_atomic(marker_path, marker)


def _fd_runtime_archive_path():
    bundle_root = Path(
        getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
    )
    return bundle_root / "assets" / _FD_RUNTIME_ARCHIVE_NAME


def _fd_runtime_bundle_metadata(archive):
    try:
        metadata = json.loads(archive.read(_FD_RUNTIME_MANIFEST_NAME))
    except (KeyError, json.JSONDecodeError) as error:
        raise ValueError(
            "The bundled Frontier Defense mod manifest is missing or invalid."
        ) from error
    if not isinstance(metadata, dict):
        raise ValueError(
            "The bundled Frontier Defense mod manifest must contain an object."
        )
    for key in ("Scripts", "ConVars"):
        if not isinstance(metadata.get(key, []), list):
            raise ValueError(
                f"The bundled Frontier Defense {key} entry must be an array."
            )
    return metadata


def _install_fd_runtime_files(mod_path, archive, marker):
    managed_files = marker.get("frontier_defense_files", {})
    if not isinstance(managed_files, dict):
        raise ValueError(
            "The Cartography.Utils Frontier Defense file marker is invalid."
        )
    installed_files = {}
    allowed_roots = {"mod", "keyvalues"}
    for info in archive.infolist():
        if info.is_dir() or info.filename == _FD_RUNTIME_MANIFEST_NAME:
            continue
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError(
                "The bundled Frontier Defense archive contains a symlink."
            )
        member = info.filename
        if member in _FD_RUNTIME_METADATA_FILES:
            relative_path = PurePosixPath(member)
        else:
            if "\\" in member:
                raise ValueError(
                    "The bundled Frontier Defense archive contains an "
                    "unsafe path."
                )
            relative_path = PurePosixPath(member)
            if (
                relative_path.is_absolute()
                or not relative_path.parts
                or ".." in relative_path.parts
                or relative_path.parts[0] not in allowed_roots
            ):
                raise ValueError(
                    "The bundled Frontier Defense archive contains an "
                    f"unexpected path: {member}"
                )

        destination = mod_path
        for part in relative_path.parts[:-1]:
            destination = destination / part
            if destination.is_symlink():
                raise ValueError(
                    "A bundled Frontier Defense destination is a symlink: "
                    f"{destination}"
                )
            if destination.exists() and not destination.is_dir():
                raise ValueError(
                    "A bundled Frontier Defense destination is not a folder: "
                    f"{destination}"
                )
            destination.mkdir(exist_ok=True)
        destination = destination / relative_path.name
        if destination.is_symlink() or (
            destination.exists() and not destination.is_file()
        ):
            raise ValueError(
                "A bundled Frontier Defense destination is not a regular "
                f"file: {destination}"
            )

        content = archive.read(info)
        relative_name = relative_path.as_posix()
        content_hash = hashlib.sha256(content).hexdigest()
        if destination.is_file():
            existing_hash = hashlib.sha256(
                destination.read_bytes()
            ).hexdigest()
            if existing_hash != content_hash:
                previous_hash = managed_files.get(relative_name)
                if previous_hash != existing_hash:
                    raise ValueError(
                        "Refusing to overwrite an unmanaged file while "
                        f"installing Frontier Defense: {destination}"
                    )
                _write_bytes_atomic(destination, content)
        else:
            _write_bytes_atomic(destination, content)
        installed_files[relative_name] = content_hash

    for relative_name, previous_hash in managed_files.items():
        if relative_name in installed_files:
            continue
        relative_path = PurePosixPath(relative_name)
        if (
            relative_path.is_absolute()
            or not relative_path.parts
            or ".." in relative_path.parts
            or relative_path.parts[0]
            not in allowed_roots | _FD_RUNTIME_METADATA_FILES
        ):
            raise ValueError(
                "The Cartography.Utils Frontier Defense file marker "
                "contains an unsafe path."
            )
        obsolete_path = mod_path
        for part in relative_path.parts[:-1]:
            obsolete_path = obsolete_path / part
            if obsolete_path.is_symlink():
                raise ValueError(
                    "A managed Frontier Defense directory was replaced by "
                    f"a symlink: {obsolete_path}"
                )
        obsolete_path = obsolete_path / relative_path.name
        if obsolete_path.is_symlink():
            raise ValueError(
                "A managed Frontier Defense file was replaced by a symlink: "
                f"{obsolete_path}"
            )
        if obsolete_path.is_file():
            existing_hash = hashlib.sha256(
                obsolete_path.read_bytes()
            ).hexdigest()
            if existing_hash == previous_hash:
                obsolete_path.unlink()

    marker["frontier_defense_files"] = installed_files
    marker["frontier_defense_bundle_version"] = (
        CARTOGRAPHY_FD_RUNTIME_BUNDLE_VERSION
    )


def _merge_runtime_metadata(metadata, runtime_metadata):
    for key, identity_key in (("Scripts", "Path"), ("ConVars", "Name")):
        runtime_entries = runtime_metadata.get(key, [])
        entries = metadata.setdefault(key, [])
        if not isinstance(entries, list):
            raise ValueError(
                f"The Cartography.Utils {key} entry must be an array."
            )
        runtime_identities = {
            entry.get(identity_key)
            for entry in runtime_entries
            if isinstance(entry, dict)
            and isinstance(entry.get(identity_key), str)
        }
        entries[:] = [
            entry for entry in entries
            if not (
                isinstance(entry, dict)
                and entry.get(identity_key) in runtime_identities
            )
        ]
        entries.extend(runtime_entries)


def _obsolete_mod_paths(mods_path):
    obsolete_paths = []
    for directory_name, expected_name in _OBSOLETE_MOD_MANIFESTS:
        mod_path = mods_path / directory_name
        if not mod_path.exists() and not mod_path.is_symlink():
            continue
        if mod_path.is_symlink() or not mod_path.is_dir():
            raise ValueError(
                f"The obsolete mod path is not a regular folder: {mod_path}"
            )
        manifest_path = mod_path / "mod.json"
        if manifest_path.is_symlink():
            raise ValueError(
                f"Cannot safely identify the obsolete mod at {mod_path}."
            )
        if not manifest_path.is_file():
            continue
        try:
            metadata = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(
                f"Cannot safely identify the obsolete mod at {mod_path}."
            ) from error
        if isinstance(metadata, dict) and metadata.get("Name") == expected_name:
            obsolete_paths.append(mod_path)
    return obsolete_paths


def _remove_obsolete_coordinate_scripts(mod_path):
    for relative_name in _OBSOLETE_COORDINATE_SCRIPT_PATHS:
        relative_path = PurePosixPath(
            "mod/scripts/vscripts",
            *PurePosixPath(relative_name).parts,
        )
        parent = mod_path
        for part in relative_path.parts[:-1]:
            parent = parent / part
            if parent.is_symlink() or not parent.is_dir():
                break
        else:
            script_path = parent / relative_path.name
            if script_path.is_symlink() or not script_path.is_file():
                continue
            existing = script_path.read_text(encoding="utf-8")
            if _OBSOLETE_COORDINATE_SCRIPT_MARKER in existing:
                script_path.unlink()


def ensure_cartography_utils_mod(mods_dir):
    mods_path = Path(mods_dir).expanduser().resolve(strict=True)
    if not mods_path.is_dir():
        raise ValueError("The configured Northstar mods folder does not exist.")
    _read_enabled_mods(mods_path.parent / "enabledmods.json")
    obsolete_paths = _obsolete_mod_paths(mods_path)

    mod_path = mods_path / CARTOGRAPHY_UTILS_DIRECTORY
    legacy_mod_path = mods_path / _LEGACY_FD_DIRECTORY
    if legacy_mod_path.is_symlink():
        raise ValueError(
            f"The legacy Cartography FD output path is not a regular folder: "
            f"{legacy_mod_path}"
        )
    if mod_path.is_symlink():
        raise ValueError(
            f"The Cartography.Utils output path is not a regular folder: "
            f"{mod_path}"
        )
    if mod_path.exists() and legacy_mod_path.exists():
        raise ValueError(
            "Both Cartography.FD and Cartography.Utils folders exist; "
            "refusing to merge them automatically."
        )
    if legacy_mod_path.exists():
        if not legacy_mod_path.is_dir():
            raise ValueError(
                f"The legacy Cartography FD output path is not a regular "
                f"folder: {legacy_mod_path}"
            )
        _upgrade_managed_marker(legacy_mod_path)
        legacy_mod_path.rename(mod_path)

    marker_path = mod_path / _MANIFEST_NAME
    if mod_path.exists():
        if not mod_path.is_dir():
            raise ValueError(
                f"The Cartography.Utils output path is not a regular folder: "
                f"{mod_path}"
            )
        _upgrade_managed_marker(mod_path)
    else:
        mod_path.mkdir()
        marker_path.write_text(
            json.dumps({
                "format": _MANIFEST_FORMAT,
                "schema_version": 1,
            }, indent=2),
            encoding="utf-8",
        )

    marker_path = mod_path / _MANIFEST_NAME
    try:
        with zipfile.ZipFile(_fd_runtime_archive_path()) as archive:
            runtime_metadata = _fd_runtime_bundle_metadata(archive)
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            if not isinstance(marker, dict):
                raise ValueError(
                    "The Cartography.Utils marker must contain an object."
                )
            if (
                marker.get("frontier_defense_bundle_version")
                != CARTOGRAPHY_FD_RUNTIME_BUNDLE_VERSION
            ):
                _install_fd_runtime_files(mod_path, archive, marker)
                _write_json_atomic(marker_path, marker)
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError(
            "The bundled Frontier Defense runtime could not be opened."
        ) from error

    metadata = (
        _read_mod_metadata(mod_path)
        if (mod_path / "mod.json").exists()
        else {"Scripts": []}
    )
    _merge_runtime_metadata(metadata, runtime_metadata)
    metadata.update({
        "Name": CARTOGRAPHY_UTILS_NAME,
        "Version": CARTOGRAPHY_UTILS_VERSION,
        "LoadPriority": CARTOGRAPHY_UTILS_LOAD_PRIORITY,
        "RequiredOnClient": False,
        "Description": (
            "Shared Cartography utilities, including Frontier Defense map "
            "support."
        ),
    })
    scripts = metadata["Scripts"]
    obsolete_coordinate_paths = set(_OBSOLETE_COORDINATE_SCRIPT_PATHS)
    scripts[:] = [
        registration for registration in scripts
        if not (
            isinstance(registration, dict)
            and registration.get("Path") in obsolete_coordinate_paths
        )
    ]
    _write_mod_metadata(mod_path, metadata)
    _remove_obsolete_coordinate_scripts(mod_path)
    for obsolete_path in obsolete_paths:
        shutil.rmtree(obsolete_path)
    _enable_new_version(mods_path.parent / "enabledmods.json")
    return mod_path


def write_cartography_utils_map_script(mods_dir, map_name, script):
    if not isinstance(map_name, str) or not re.fullmatch(
        r"mp_[a-z0-9_]+", map_name
    ):
        raise ValueError("Invalid map identifier for Cartography.Utils support.")
    if script is not None and (
        not isinstance(script, str)
        or not script.startswith(CARTOGRAPHY_FD_SCRIPT_MARKER)
    ):
        raise ValueError(
            "The generated Cartography.Utils FD script is incomplete."
        )

    mods_path = Path(mods_dir).expanduser().resolve(strict=True)
    if not cartography_utils_mod_installed(mods_path):
        return None
    if not enable_cartography_utils_mod(mods_path):
        return None
    support_mod_path = mods_path / CARTOGRAPHY_UTILS_DIRECTORY

    if script is None:
        destination = _map_script_path(support_mod_path, map_name)
        metadata = _read_mod_metadata(support_mod_path)
        scripts = metadata["Scripts"]
        registration_path = _map_script_registration(map_name)["Path"]
        metadata["Scripts"] = [
            item for item in scripts
            if not (
                isinstance(item, dict)
                and item.get("Path") == registration_path
            )
        ]
        if destination is not None and destination.exists():
            if destination.is_symlink() or not destination.is_file():
                raise ValueError(
                    f"Refusing to remove a non-file Frontier Defense script: "
                    f"{destination}"
                )
            existing = destination.read_text(encoding="utf-8")
            if CARTOGRAPHY_FD_SCRIPT_MARKER not in existing:
                raise ValueError(
                    f"Refusing to remove unrelated Frontier Defense script "
                    f"{destination.name}."
                )
        if metadata["Scripts"] != scripts:
            _write_mod_metadata(support_mod_path, metadata)
        if destination is not None and destination.exists():
            destination.unlink()
        return None

    destination = _map_script_path(
        support_mod_path,
        map_name,
        create_parent=True,
    )
    if destination.exists():
        if destination.is_symlink() or not destination.is_file():
            raise ValueError(
                f"Refusing to overwrite a non-file Frontier Defense script: "
                f"{destination}"
            )
        existing = destination.read_text(encoding="utf-8")
        if CARTOGRAPHY_FD_SCRIPT_MARKER not in existing:
            raise ValueError(
                f"Refusing to overwrite unrelated Frontier Defense script "
                f"{destination.name}."
            )

    temporary_path = destination.with_name(
        f".{destination.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_text(script, encoding="utf-8")
        temporary_path.replace(destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    metadata = _read_mod_metadata(support_mod_path)
    registration = _map_script_registration(map_name)
    metadata["Scripts"] = [
        item for item in metadata["Scripts"]
        if not (
            isinstance(item, dict)
            and item.get("Path") == registration["Path"]
        )
    ]
    metadata["Scripts"].append(registration)
    _write_mod_metadata(support_mod_path, metadata)
    return destination
