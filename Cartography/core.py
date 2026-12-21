import errno
import json
import os
import re
import shutil
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from cartography_utils import CARTOGRAPHY_UTILS_DIRECTORY
from environment_presets import normalize_environment_presets
from northstar_paths import find_northstar_mods_dir


IS_FROZEN = getattr(sys, "frozen", False)
APP_DIR = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN else Path(__file__).resolve().parent
)
PROJECT_DIR = APP_DIR
if not IS_FROZEN and os.environ.get("MC2NS_PROJECT_DIR"):
    PROJECT_DIR = Path(os.environ["MC2NS_PROJECT_DIR"]).resolve()


def runtime_directory(project_dir=None):
    base = Path(project_dir) if project_dir is not None else PROJECT_DIR
    runtime = base / "runtime"
    return runtime if runtime.is_dir() else base


def resources_directory(project_dir=None):
    base = Path(project_dir) if project_dir is not None else PROJECT_DIR
    resources = base / "resources"
    return resources if resources.is_dir() else base


REPO_DIR = runtime_directory()
CONVERTER = (
    REPO_DIR / "tools" / "respawn" / "build_minecraft_ports_optimized.py"
)
MODE_OPTIONS = tuple(sorted((
    ("Skirmish", "tdm"),
    ("Pilots vs. Pilots", "ps"),
    ("Live Fire", "speedball"),
    ("Marked for Death", "mfd"),
    ("Free-for-All", "ffa"),
    ("Last Titan Standing", "lts"),
    ("Titan Brawl", "ttdm"),
    ("Capture the Flag", "ctf"),
    ("Amped Hardpoint", "cp"),
    ("Attrition", "aitdm"),
    ("Bounty Hunt", "at"),
    ("Gun Game", "gg"),
    ("One in the Chamber", "chamber"),
    ("Sticks and Stones", "sns"),
    ("Titan Tag", "tt"),
    ("Infection", "inf"),
    ("Amped Killrace", "kr"),
    ("Competitive CTF", "ctf_comp"),
    ("Free Agents", "fra"),
    ("Aegis Titan Brawl", "attdm"),
    ("Turbo Titan Brawl", "turbo_ttdm"),
    ("Rocket Arena Live Fire", "rocket_lf"),
    ("Holopilot Live Fire", "holopilot_lf"),
    ("Titan Free-for-All", "tffa"),
    ("Aegis LTS", "alts"),
    ("Turbo Last Titan Standing", "turbo_lts"),
    ("Frontier Defense - Easy", "fd_easy"),
    ("Frontier Defense - Normal", "fd_normal"),
    ("Frontier Defense - Hard", "fd_hard"),
    ("Frontier Defense - Master", "fd_master"),
    ("Frontier Defense - Insane", "fd_insane"),
    ("Coliseum", "arena"),
    ("Hide and Seek", "hs"),
    ("Sandbox", "sbox"),
    ("The Hidden", "hidden"),
), key=lambda option: option[0].casefold()))
ALL_MODES = [mode for _, mode in MODE_OPTIONS]
HIDDEN_MODE_ALIASES = frozenset({"sbox"})
FD_MODE_ALIASES = frozenset({
    "fd_easy", "fd_normal", "fd_hard", "fd_master", "fd_insane",
})
LTS_MODE_ALIASES = frozenset({"lts", "alts", "turbo_lts"})
BATTERY_MODE_ALIASES = frozenset({*LTS_MODE_ALIASES, "fra"})
CREATION_MODE_GROUPS = (
    (
        "NON-AI Vanilla",
        (
            ("Amped Hardpoint", ("cp",)),
            ("Capture the Flag", ("ctf",)),
            ("Last Titan Standing", ("lts",)),
            ("Live Fire", ("speedball",)),
            ("Marked for Death", ("mfd",)),
            ("Pilots vs. Pilots", ("ps",)),
            ("Skirmish", ("tdm",)),
            ("Titan Brawl", ("ttdm",)),
        ),
    ),
    (
        "AI Vanilla",
        (
            ("Amped Hardpoint (Attrition spawns)", ("cp",)),
            ("Attrition", ("aitdm",)),
            ("Bounty Hunt", ("at",)),
            ("Frontier Defense", tuple(sorted(FD_MODE_ALIASES))),
        ),
    ),
    (
        "Northstar game modes",
        (
            ("Aegis Titan Brawl", ("attdm",)),
            ("Aegis LTS", ("alts",)),
            ("Coliseum", ("arena",)),
            ("Competitive CTF", ("ctf_comp",)),
            ("Free Agents", ("fra",)),
            ("Free-for-All", ("ffa",)),
            ("Gun Game", ("gg",)),
            ("Hide and Seek", ("hs",)),
            ("Holopilot Live Fire", ("holopilot_lf",)),
            ("Infection", ("inf",)),
            ("Amped Killrace", ("kr",)),
            ("One in the Chamber", ("chamber",)),
            ("Rocket Arena Live Fire", ("rocket_lf",)),
            ("Sticks and Stones", ("sns",)),
            ("The Hidden", ("hidden",)),
            ("Titan Free-for-All", ("tffa",)),
            ("Titan Tag", ("tt",)),
            ("Turbo Last Titan Standing", ("turbo_lts",)),
            ("Turbo Titan Brawl", ("turbo_ttdm",)),
        ),
    ),
)
DEFAULT_MODES = list(ALL_MODES)
AI_NAV_MODES = frozenset({"aitdm", "at", *FD_MODE_ALIASES})
def prepared_mode_aliases(navmesh_generated=False):
    return [
        mode for mode in ALL_MODES
        if navmesh_generated or mode not in AI_NAV_MODES
    ]


def ai_navmeshes_ready(entry):
    if not entry.get("navmesh_generated"):
        return False

    map_path = Path(entry.get("mod_path", "")) / "mod" / "maps"
    try:
        for hull in ("small", "med_short", "medium", "large"):
            navmesh = (
                map_path / "navmesh"
                / f"{entry.get('map_name', '')}_{hull}.nm"
            )
            if not navmesh.is_file() or navmesh.stat().st_size == 0:
                return False
    except OSError:
        return False
    return True


def find_ai_graph(entry):
    map_name = entry.get("map_name", "")
    mod_path = Path(entry.get("mod_path", ""))
    candidates = [
        mod_path / "mod" / "maps" / "graphs" / f"{map_name}.ain",
        mod_path.parent.parent.parent
        / "r2" / "maps" / "graphs" / f"{map_name}.ain",
    ]
    for graph in candidates:
        try:
            if graph.is_file() and graph.stat().st_size > 0:
                return graph
        except OSError:
            continue
    return None


def ai_graph_ready(entry):
    return find_ai_graph(entry) is not None


def ai_navigation_ready(entry):
    return ai_navmeshes_ready(entry) and ai_graph_ready(entry)


def ai_modes_enabled(entry):
    selected_modes = (
        set(entry.get("modes", ())) | set(entry.get("pending_ai_modes", ()))
    ) & AI_NAV_MODES
    return bool(selected_modes) and ai_navigation_ready(entry)


MANIFEST_NAME = "mc2ns-map.json"
COMMUNITY_INSTALL_MARKER = "mc2ns-community-installed.json"
MAX_MAP_ID_LENGTH = 15
LOCAL_APP_DATA_DIR = Path(
    os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
)
LEGACY_STATE_DIR = LOCAL_APP_DATA_DIR / "mc2ns_v2"
STATE_DIR = LOCAL_APP_DATA_DIR / "Cartography"
SETTINGS_FILE = STATE_DIR / "settings.json"
BACKUP_DIR = STATE_DIR / "backups"
MAP_ID_REGISTRY_FILE = STATE_DIR / "map_ids.json"
MAP_ID_FILE = "mc2ns-map-id.json"
DEFAULT_MAP_SCALE_PERCENT = 100
MIN_MAP_SCALE_PERCENT = 25
MAX_MAP_SCALE_PERCENT = 200
MAP_SCALE_FORMAT_VERSION = 2
PREVIOUS_MAP_SCALE_REFERENCE_PERCENT = 79


def _remove_directory_if_empty(directory):
    try:
        directory.rmdir()
    except FileNotFoundError:
        return
    except OSError as error:
        if (
            error.errno != errno.ENOTEMPTY
            and getattr(error, "winerror", None) != 145
        ):
            raise


def _move_legacy_state_contents(source_directory, destination_directory):
    for source in source_directory.iterdir():
        if source == LEGACY_STATE_DIR / "backups":
            shutil.rmtree(source)
            continue

        destination = destination_directory / source.name
        if not destination.exists():
            source.replace(destination)
        elif source.is_dir() and destination.is_dir():
            _move_legacy_state_contents(source, destination)
            _remove_directory_if_empty(source)


def migrate_legacy_state_directory():
    if not LEGACY_STATE_DIR.is_dir():
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _move_legacy_state_contents(LEGACY_STATE_DIR, STATE_DIR)
    _remove_directory_if_empty(LEGACY_STATE_DIR)


def discard_temporary_backup(backup_path):
    shutil.rmtree(backup_path)
    _remove_directory_if_empty(backup_path.parent)


def load_settings():
    if not SETTINGS_FILE.is_file():
        return {}
    with SETTINGS_FILE.open(encoding="utf-8") as file:
        settings = json.load(file)
    if not isinstance(settings, dict):
        raise ValueError("The application settings file must contain an object.")
    return settings


def save_settings(settings):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = SETTINGS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(SETTINGS_FILE)


def load_map_id_registry():
    if not MAP_ID_REGISTRY_FILE.is_file():
        return {"next_id": 1, "ids": {}}
    with MAP_ID_REGISTRY_FILE.open(encoding="utf-8") as file:
        registry = json.load(file)
    if (
        not isinstance(registry, dict)
        or not isinstance(registry.get("next_id"), int)
        or registry["next_id"] < 1
        or not isinstance(registry.get("ids"), dict)
        or any(
            not isinstance(name, str)
            or not isinstance(value, int)
            or value < 1
            for name, value in registry["ids"].items()
        )
    ):
        raise ValueError("The map ID registry is invalid.")
    return registry


def save_map_id_registry(registry):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = MAP_ID_REGISTRY_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    temporary.replace(MAP_ID_REGISTRY_FILE)


def reserve_map_numeric_id(mod_name):
    registry = load_map_id_registry()
    existing = registry["ids"].get(mod_name)
    if existing is not None:
        return existing
    numeric_id = max(
        registry["next_id"],
        max(registry["ids"].values(), default=0) + 1,
    )
    registry["ids"][mod_name] = numeric_id
    registry["next_id"] = numeric_id + 1
    save_map_id_registry(registry)
    return numeric_id


def ensure_map_numeric_ids(entries):
    registry = load_map_id_registry()
    ids = registry["ids"]
    used = {
        numeric_id: mod_name
        for mod_name, numeric_id in ids.items()
    }
    assigned = {}
    missing = []

    for entry in entries:
        mod_name = entry["mod_name"]
        numeric_id = ids.get(mod_name)
        if numeric_id is None:
            numeric_id = entry.get("numeric_id")
        if not isinstance(numeric_id, int) or numeric_id < 1:
            sidecar = Path(entry["mod_path"]) / MAP_ID_FILE
            if sidecar.is_file():
                data = json.loads(sidecar.read_text(encoding="utf-8"))
                numeric_id = data.get("numeric_id") if isinstance(data, dict) else None
        if isinstance(numeric_id, int) and numeric_id > 0:
            owner = used.get(numeric_id)
            if owner is None or owner == mod_name:
                assigned[mod_name] = numeric_id
                used[numeric_id] = mod_name
                continue
        missing.append(entry)

    next_id = max(
        registry["next_id"],
        max(used, default=0) + 1,
    )
    def natural_map_key(entry):
        return tuple(
            int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", entry["map_name"])
        )

    for entry in sorted(missing, key=natural_map_key):
        mod_name = entry["mod_name"]
        while next_id in used:
            next_id += 1
        assigned[mod_name] = next_id
        used[next_id] = mod_name
        next_id += 1

    for entry in entries:
        numeric_id = assigned[entry["mod_name"]]
        entry["numeric_id"] = numeric_id
        ids[entry["mod_name"]] = numeric_id
        mod_path = Path(entry["mod_path"])
        if entry.get("community_map"):
            continue
        if entry.get("legacy"):
            sidecar = mod_path / MAP_ID_FILE
            current_id = None
            if sidecar.is_file():
                data = json.loads(sidecar.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    current_id = data.get("numeric_id")
            if current_id != numeric_id:
                sidecar.write_text(
                    json.dumps({"numeric_id": numeric_id}, indent=2),
                    encoding="utf-8",
                )
        else:
            manifest_path = mod_path / MANIFEST_NAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("numeric_id") != numeric_id:
                manifest["numeric_id"] = numeric_id
                temporary = manifest_path.with_suffix(".tmp")
                temporary.write_text(
                    json.dumps(manifest, indent=2), encoding="utf-8"
                )
                temporary.replace(manifest_path)

    registry["next_id"] = next_id
    if registry != load_map_id_registry():
        save_map_id_registry(registry)
    return entries


def validate_mods_dir(path):
    mods_dir = Path(path)
    return (
        mods_dir.is_dir()
        and mods_dir.name.casefold() == "mods"
        and mods_dir.parent.name.casefold() == "r2northstar"
    )


def format_launch_command(map_name, mode):
    if (
        not isinstance(map_name, str)
        or len(map_name) > MAX_MAP_ID_LENGTH
        or not re.fullmatch(r"mp_[a-z0-9_]+", map_name)
    ):
        raise ValueError("The map identifier is not valid.")
    if mode not in ALL_MODES:
        raise ValueError(f"Unsupported game mode: {mode}")
    return f"mp_gamemode {mode}; map {map_name}"


def identity_for_name(display_name):
    display_name = display_name.strip()
    if not display_name or len(display_name) > 64:
        raise ValueError("Map names must contain between 1 and 64 characters.")
    if any(ord(char) < 32 or char in '<>:"/\\|?*' for char in display_name):
        raise ValueError("Map names cannot contain Windows path or control characters.")

    ascii_name = unicodedata.normalize("NFKD", display_name)
    ascii_name = ascii_name.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name).strip("_") or "map"
    map_name = f"mp_{_short_map_slug(slug)}"
    mod_name = "Cartography." + slug.title().replace("_", "")
    return {
        "display_name": display_name,
        "slug": slug,
        "map_name": map_name,
        "mod_name": mod_name,
    }


def _short_map_slug(slug, suffix=None):
    suffix_text = f"_{suffix}" if suffix is not None else ""
    max_length = MAX_MAP_ID_LENGTH - len("mp_") - len(suffix_text)
    if max_length < 1:
        raise ValueError(
            f"Could not derive a unique {MAX_MAP_ID_LENGTH}-character map identifier."
        )

    parts = []
    length = 0
    for word in slug.split("_"):
        separator = "_" if parts else ""
        if length + len(separator) + len(word) <= max_length:
            parts.append(word)
            length += len(separator) + len(word)
            continue
        if not parts:
            parts.append(word[:max_length])
        break

    base = "_".join(parts) or "m"
    return f"{base[:max_length]}{suffix_text}"


def map_identity_in_use(identity, mods_dir, exclude_mod_name=None):
    target_mod = identity["mod_name"].casefold()
    target_map = identity["map_name"]
    for folder in Path(mods_dir).iterdir():
        if not folder.is_dir():
            continue
        if (
            exclude_mod_name is not None
            and folder.name.casefold() == exclude_mod_name.casefold()
        ):
            continue
        if folder.name.casefold() == target_mod:
            return True
        if (
            (folder / "mod" / "maps" / f"{target_map}.bsp").is_file()
            or (
                folder / "mod" / "scripts" / "vscripts" / "mp"
                / "levels" / f"{target_map}.nut"
            ).is_file()
        ):
            return True
        manifest_path = folder / MANIFEST_NAME
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError) as error:
                raise ValueError(
                    f"Could not check the existing map record {manifest_path}: {error}"
                ) from error
            if manifest.get("map_name") == target_map:
                return True
    return False


def unique_map_identity(display_name, mods_dir, exclude_mod_name=None):
    base = identity_for_name(display_name)
    identity = base
    suffix = 2
    while map_identity_in_use(identity, mods_dir, exclude_mod_name):
        identity = identity_for_name(f"{base['display_name']} ({suffix})")
        identity["map_name"] = f"mp_{_short_map_slug(base['slug'], suffix)}"
        suffix += 1
    return identity


def delete_map_mod(entry, mods_dir):
    mod_path = Path(entry["mod_path"])
    resolved_mods = Path(mods_dir).resolve(strict=True)
    resolved_mod = mod_path.resolve(strict=True)
    if (
        mod_path.is_symlink()
        or resolved_mod.parent != resolved_mods
        or resolved_mod.name != entry["mod_name"]
        or not (resolved_mod / "mod.json").is_file()
    ):
        raise ValueError(
            "The selected mod path failed validation; nothing was deleted."
        )
    shutil.rmtree(resolved_mod)


def last_modified_timestamp(folder, manifest=None):
    recorded = None
    if manifest:
        value = manifest.get("updated_at")
        if isinstance(value, str):
            try:
                recorded = datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                ).timestamp()
            except ValueError:
                pass
    try:
        filesystem_time = max(
            (
                path.stat().st_mtime for path in folder.rglob("*")
                if path.is_file()
                and path.name not in {MANIFEST_NAME, MAP_ID_FILE}
            ),
            default=folder.stat().st_mtime,
        )
    except OSError:
        filesystem_time = folder.stat().st_mtime
    return max(recorded, filesystem_time) if recorded is not None else filesystem_time


def legacy_map_display_name(folder, map_name):
    fallback = (
        map_name.removeprefix("mp_minecraft_")
        .removeprefix("mp_")
        .replace("_", " ")
        .title()
    )
    mod_json = folder / "mod.json"
    try:
        mod_data = json.loads(mod_json.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return fallback

    localization_files = mod_data.get("Localisation", [])
    if not isinstance(localization_files, list):
        return fallback
    for relative_path in localization_files:
        if not isinstance(relative_path, str):
            continue
        path = folder / "mod" / relative_path.replace("%language%", "english")
        try:
            content = path.read_bytes()
        except OSError:
            continue
        try:
            text = content.decode("utf-16")
        except UnicodeError:
            text = content.decode("utf-8-sig", errors="replace")
        match = re.search(
            rf'"{re.escape(map_name)}"\s+"([^"]*)"',
            text,
        )
        if match:
            return match.group(1)
    return fallback


def default_mods_dir():
    try:
        old_settings = json.loads(
            (PROJECT_DIR / "Minecraft-to-Northstar" / "settings.json")
            .read_text(encoding="utf-8")
        )
        titanfall_path = (
            old_settings.get("titanfall_path")
            if isinstance(old_settings, dict) else None
        )
        if isinstance(titanfall_path, str) and titanfall_path.strip():
            legacy_candidate = (
                Path(titanfall_path) / "R2Northstar" / "mods"
            )
            if validate_mods_dir(legacy_candidate):
                return legacy_candidate
    except (OSError, ValueError, TypeError):
        pass

    return find_northstar_mods_dir()


def discover_maps(mods_dir):
    entries = []
    warnings = []
    if not mods_dir or not Path(mods_dir).is_dir():
        return entries, warnings

    for folder in sorted(Path(mods_dir).iterdir(), key=lambda path: path.name.casefold()):
        if not folder.is_dir():
            continue
        if folder.name == CARTOGRAPHY_UTILS_DIRECTORY:
            continue
        is_community_map = (folder / COMMUNITY_INSTALL_MARKER).is_file()

        manifest_path = folder / MANIFEST_NAME
        if manifest_path.is_file():
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                map_name = data.get("map_name")
                modes = data.get("modes", ALL_MODES)
                display_name = data.get("display_name", map_name)
                map_scale_percent = data.get(
                    "map_scale_percent", DEFAULT_MAP_SCALE_PERCENT
                )
                map_scale_version = data.get("map_scale_version", 1)
                environment_presets, active_environment_preset = (
                    normalize_environment_presets(
                        data.get("environment_presets"),
                        data.get("active_environment_preset"),
                    )
                )
                if (
                    not isinstance(map_name, str)
                    or not re.fullmatch(r"mp_[a-z0-9_]+", map_name)
                    or not isinstance(modes, list)
                    or any(mode not in ALL_MODES for mode in modes)
                    or not isinstance(display_name, str)
                    or (
                        type(map_scale_percent) is not int
                        or not MIN_MAP_SCALE_PERCENT
                        <= map_scale_percent
                        <= MAX_MAP_SCALE_PERCENT
                    )
                    or (
                        type(map_scale_version) is not int
                        or map_scale_version not in (1, MAP_SCALE_FORMAT_VERSION)
                    )
                    or (
                        data.get("numeric_id") is not None
                        and (
                            not isinstance(data["numeric_id"], int)
                            or data["numeric_id"] < 1
                        )
                    )
                ):
                    warnings.append(f"Skipped invalid map record: {manifest_path}")
                    continue
                if (
                    map_scale_version == 1
                    and map_scale_percent
                    == PREVIOUS_MAP_SCALE_REFERENCE_PERCENT
                ):
                    map_scale_percent = DEFAULT_MAP_SCALE_PERCENT
                entries.append({
                    **data,
                    "display_name": display_name,
                    "modes": modes,
                    "numeric_id": data.get("numeric_id"),
                    "map_scale_percent": map_scale_percent,
                    "environment_presets": environment_presets,
                    "active_environment_preset": active_environment_preset,
                    "mod_name": folder.name,
                    "mod_path": str(folder),
                    "source_world_path": str(data.get("source_world_path") or ""),
                    "interactions_enabled": bool(
                        data.get("interactions_enabled", True)
                    ),
                    "last_modified": last_modified_timestamp(folder, data),
                    "legacy": False,
                    "community_map": is_community_map,
                })
                continue
            except (OSError, ValueError, TypeError) as error:
                warnings.append(f"Could not read {manifest_path}: {error}")
                continue

        if not folder.name.startswith(("MRVN.Minecraft", "Cartography.")):
            continue

        level_files = list(
            (folder / "mod" / "scripts" / "vscripts" / "mp" / "levels")
            .glob("mp_*.nut")
        )
        if not level_files:
            level_files = list((folder / "mod" / "maps").glob("mp_*.bsp"))
        if not level_files:
            continue

        map_name = level_files[0].stem
        display_name = legacy_map_display_name(folder, map_name)

        entries.append({
            "display_name": display_name,
            "map_name": map_name,
            "numeric_id": None,
            "mod_name": folder.name,
            "mod_path": str(folder),
            "source_world_path": "",
            "modes": list(ALL_MODES),
            "map_scale_percent": DEFAULT_MAP_SCALE_PERCENT,
            "environment_presets": normalize_environment_presets(None)[0],
            "active_environment_preset": "daylight",
            "interactions_enabled": True,
            "pilot_spawn_seed": None,
            "titan_spawn_seed": None,
            "last_modified": last_modified_timestamp(folder),
            "legacy": True,
            "community_map": is_community_map,
        })

    entries.sort(key=lambda entry: entry["display_name"].casefold())
    return entries, warnings
