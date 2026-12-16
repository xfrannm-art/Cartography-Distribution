import json
import os
import random
import re
import shutil
import struct
import sys
import tempfile
import time
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path

from cartography_utils import (
    cartography_utils_mod_installed,
    enable_cartography_utils_mod,
    has_cartography_utils_map_script,
    write_cartography_utils_map_script,
)
from core import (
    AI_NAV_MODES,
    ALL_MODES,
    BACKUP_DIR,
    BATTERY_MODE_ALIASES,
    FD_MODE_ALIASES,
    LTS_MODE_ALIASES,
    MANIFEST_NAME,
    REPO_DIR,
    discard_temporary_backup,
    find_ai_graph,
    identity_for_name,
)

PRIVATE_MATCH_VANILLA_MODE_ORDER = (
    "aitdm",
    "tdm",
    "cp",
    "at",
    "ctf",
    "lts",
    "ps",
    "speedball",
    "mfd",
    "ttdm",
    "fd_easy",
    "fd_normal",
    "fd_hard",
    "fd_master",
    "fd_insane",
)
FD_TITAN_BUILD_TIME_SECONDS = 450
from environment_presets import (
    environment_entity_payload,
)

RESPAWN_TOOLS = REPO_DIR / "tools" / "respawn"
if str(RESPAWN_TOOLS) not in sys.path:
    sys.path.insert(0, str(RESPAWN_TOOLS))

from minecraft_spawnpoints import (
    BATTERY_MAX_COUNT,
    UNREGISTERED_POWERUP_ITEM_REFS,
    battery_capacity,
    choose_battery_sites,
    frontier_defense_map_script,
    frontier_defense_plan,
    frontier_defense_wave_plan,
    lts_battery_plan,
    parse_manual_ctf_flag_spawns,
    parse_manual_locations,
    spawn_entity_payload,
)
from minecraft_map_scripts import (
    add_lts_map_script_support,
    set_frontier_defense_map_script,
    write_frontier_defense_localization,
    write_minimap_debug_support,
)
from pack_vpk import pack_files


MAP_CACHE_NAME = "mc2ns-spawn-cache.json"
SPAWN_ENTITY_PREFIXES = {
    "ctf": ("mrvn_ctf_flag_", "mrvn_ctf_spawn_"),
    "hardpoints": ("mrvn_hardpoint_", "mrvn_cp_spawn_"),
    "banks": ("mrvn_bounty_bank_",),
    "batteries": ("mrvn_battery_",),
    "live_fire": ("mrvn_speedball_flag",),
    "initial_spawns": (
        "mrvn_pilot_start_",
        "mrvn_titan_start_",
        "mrvn_pilot_dropship_start_",
        "mrvn_ffa_spawn_",
        "mrvn_ffa_start_",
    ),
    "respawn_zones": (
        "mrvn_pilot_respawn_zone_",
        "mrvn_titan_respawn_zone_",
    ),
}


class SettingsUpdateCancelled(Exception):
    pass


def merge_spawn_entity_payload(
    existing_payload,
    generated_payload,
    categories,
):
    categories = set(categories)
    prefixes = tuple(
        prefix
        for category in categories
        for prefix in SPAWN_ENTITY_PREFIXES[category]
    )

    def fields_for(entity):
        return {
            key.decode("ascii"): value.decode("ascii")
            for key, value in re.findall(
                rb'"([^"]+)"\s+"([^"]*)"', entity
            )
        }

    def is_managed(entity, legacy_pilot_start_origins=()):
        fields = fields_for(entity)
        targetname = fields.get("targetname", "")
        if targetname.startswith(prefixes):
            return True
        if "initial_spawns" not in categories or targetname:
            return False
        classname = fields.get("classname")
        team = fields.get("teamnum")
        if team not in {"2", "3"}:
            return False
        if classname == "info_spawnpoint_human_start":
            return (
                fields.get("gamemode_ffa") == "0"
                and fields.get("gamemode_tffa") == "0"
            )
        if classname == "info_spawnpoint_titan_start":
            is_generated_titan_start = any(
                mode in fields
                for mode in ("gamemode_ttdm", "gamemode_lts", "gamemode_turbo_lts")
            )
            return not (
                fields.get("gamemode_aitdm") == "1"
                or fields.get("gamemode_at") == "1"
            ) and is_generated_titan_start
        if classname == "info_spawnpoint_dropship_start":
            try:
                x, y, z = (
                    float(value) for value in fields.get("origin", "").split()
                )
            except (TypeError, ValueError):
                return False
            return any(
                abs(x - pilot_x) < 0.1
                and abs(y - pilot_y) < 0.1
                and abs(z - pilot_z - 512) < 1
                for pilot_x, pilot_y, pilot_z in legacy_pilot_start_origins
            )
        return False

    def entities_from(payload):
        if not payload:
            return []
        text = payload.split(b"\0", 1)[0]
        if not text.startswith(b"ENTITIES01"):
            raise ValueError("The map spawn entity payload has an invalid header.")
        return [
            match.group(0)
            for match in re.finditer(rb"\{[^{}]*\}", text, re.DOTALL)
        ]

    existing = entities_from(existing_payload)
    generated = entities_from(generated_payload)
    legacy_pilot_start_origins = []
    if "initial_spawns" in categories:
        for entity in existing:
            fields = fields_for(entity)
            if (
                fields.get("classname") == "info_spawnpoint_human_start"
                and not fields.get("targetname")
                and fields.get("gamemode_ffa") == "0"
                and fields.get("gamemode_tffa") == "0"
            ):
                try:
                    origin = tuple(
                        float(value)
                        for value in fields.get("origin", "").split()
                    )
                except ValueError:
                    continue
                if len(origin) == 3:
                    legacy_pilot_start_origins.append(origin)
    retained = [
        entity for entity in existing
        if not is_managed(entity, legacy_pilot_start_origins)
    ]
    replacements = [entity for entity in generated if is_managed(entity)]
    return (
        b"ENTITIES01\n"
        + b"".join(entity + b"\n" for entity in (*retained, *replacements))
        + b"\0"
    )


def _read_cstring(data, offset, limit):
    end = data.find(b"\0", offset, limit)
    if end < 0:
        raise ValueError("The VPK directory contains an unterminated string.")
    return data[offset:end].decode("latin-1"), end + 1


def read_vpk_members(directory_path, archive_path):
    directory_path = Path(directory_path)
    archive_path = Path(archive_path)
    directory = directory_path.read_bytes()
    if len(directory) < 16:
        raise ValueError("The VPK directory header is truncated.")
    signature, major, minor, tree_size, _ = struct.unpack_from("<IHHII", directory)
    if signature != 0x55AA1234 or (major, minor) != (2, 3):
        raise ValueError("Only this converter's uncompressed VPK 2.3 files are supported.")
    tree_start = 16
    tree_end = tree_start + tree_size
    if tree_end > len(directory):
        raise ValueError("The VPK directory tree is truncated.")
    archive = archive_path.read_bytes()
    members = {}
    offset = tree_start

    extension, offset = _read_cstring(directory, offset, tree_end)
    while extension:
        folder, offset = _read_cstring(directory, offset, tree_end)
        while folder:
            filename, offset = _read_cstring(directory, offset, tree_end)
            while filename:
                if offset + 8 > tree_end:
                    raise ValueError("A VPK file entry is truncated.")
                checksum, preload_size, _archive_index = struct.unpack_from(
                    "<IHH", directory, offset
                )
                offset += 8
                preload_end = offset + preload_size
                if preload_end > tree_end:
                    raise ValueError("A VPK preload section is truncated.")
                payload = bytearray(directory[offset:preload_end])
                offset = preload_end
                last_chunk = False
                while not last_chunk:
                    if offset + 32 > tree_end:
                        raise ValueError("A VPK chunk entry is truncated.")
                    _flags, archive_index, chunk_offset, packed_size, raw_size = (
                        struct.unpack_from("<IHQQQ", directory, offset)
                    )
                    offset += 30
                    (terminator,) = struct.unpack_from("<H", directory, offset)
                    offset += 2
                    if archive_index != 0 or packed_size != raw_size:
                        raise ValueError(
                            "Compressed or multi-archive VPK chunks are unsupported."
                        )
                    chunk_end = chunk_offset + packed_size
                    if chunk_end > len(archive):
                        raise ValueError("A VPK chunk points outside its archive.")
                    payload.extend(archive[chunk_offset:chunk_end])
                    last_chunk = terminator == 0xFFFF
                    if terminator not in (0, 0xFFFF):
                        raise ValueError("A VPK chunk has an invalid terminator.")
                if zlib.crc32(payload) & 0xFFFFFFFF != checksum:
                    raise ValueError("A VPK member failed its CRC check.")
                member = (
                    f"{folder}/{filename}.{extension}"
                    if folder != " "
                    else f"{filename}.{extension}"
                )
                if member.casefold() in {key.casefold() for key in members}:
                    raise ValueError(f"The VPK contains a duplicate member: {member}")
                members[member] = bytes(payload)
                filename, offset = _read_cstring(directory, offset, tree_end)
            folder, offset = _read_cstring(directory, offset, tree_end)
        extension, offset = _read_cstring(directory, offset, tree_end)
    if not members:
        raise ValueError("The VPK directory contains no files.")
    return members


def _replace_vpk_member(mod_path, map_name, member_name, payload):
    vpk_dir = Path(mod_path) / "vpk"
    package_name = f"client_{map_name}.bsp.pak000"
    directory_path = vpk_dir / f"english{package_name}_dir.vpk"
    archive_path = vpk_dir / f"{package_name}_000.vpk"
    members = read_vpk_members(directory_path, archive_path)
    if member_name not in members:
        raise FileNotFoundError(f"The map package does not contain {member_name}.")
    members[member_name] = payload

    with tempfile.TemporaryDirectory(
        prefix=".mc2ns-vpk-", dir=str(Path(mod_path).parent)
    ) as temporary:
        pack_files(members, temporary, package_name)
        generated_archive = Path(temporary) / f"{package_name}_000.vpk"
        generated_directory = Path(temporary) / f"english{package_name}_dir.vpk"
        shutil.copyfile(generated_archive, archive_path)
        shutil.copyfile(generated_directory, directory_path)


def _upsert_vpk_member(mod_path, map_name, member_name, payload):
    vpk_dir = Path(mod_path) / "vpk"
    package_name = f"client_{map_name}.bsp.pak000"
    directory_path = vpk_dir / f"english{package_name}_dir.vpk"
    archive_path = vpk_dir / f"{package_name}_000.vpk"
    members = read_vpk_members(directory_path, archive_path)
    members[member_name] = payload

    with tempfile.TemporaryDirectory(
        prefix=".mc2ns-vpk-", dir=str(Path(mod_path).parent)
    ) as temporary:
        pack_files(members, temporary, package_name)
        generated_archive = Path(temporary) / f"{package_name}_000.vpk"
        generated_directory = Path(temporary) / f"english{package_name}_dir.vpk"
        shutil.copyfile(generated_archive, archive_path)
        shutil.copyfile(generated_directory, directory_path)


def _update_underwater_fog_setting(mod_path, map_name, enabled):
    script_path = (
        Path(mod_path)
        / "mod"
        / "scripts"
        / "vscripts"
        / "mp"
        / "levels"
        / f"cl_mc2ns_underwater_{map_name}.nut"
    )
    if not script_path.is_file():
        return

    script = script_path.read_text(encoding="utf-8")
    enabled_value = "true" if enabled else "false"
    declaration = f"bool mc2nsMapFogEnabled = {enabled_value}"
    declaration_pattern = r"(?m)^bool mc2nsMapFogEnabled = (?:true|false)$"
    if re.search(declaration_pattern, script):
        script = re.sub(
            declaration_pattern, declaration, script, count=1
        )
    else:
        old_init = "SetMapSetting_FogEnabled( false )"
        old_update = "SetMapSetting_FogEnabled( underwater )"
        if old_init not in script or old_update not in script:
            raise ValueError(
                f"Cannot update fog in {script_path.name}; rebuild the map "
                "to regenerate its underwater script."
            )
        script = script.replace(
            old_init,
            "SetMapSetting_FogEnabled( mc2nsMapFogEnabled )",
            1,
        )
        script = script.replace(
            old_update,
            "SetMapSetting_FogEnabled( underwater || mc2nsMapFogEnabled )",
            1,
        )
        declaration_marker = re.search(
            r"(?m)^global function [^\r\n]+\r?\n", script
        )
        if declaration_marker is None:
            raise ValueError(
                f"Cannot update fog in {script_path.name}; its script "
                "header is not recognized."
            )
        script = (
            script[:declaration_marker.end()]
            + declaration
            + "\n"
            + script[declaration_marker.end():]
        )
    script_path.write_text(script, encoding="utf-8")


def apply_environment_preset(mod_path, map_name, preset):
    env_name = f"{map_name}_env.ent"
    env_path = Path(mod_path) / "mod" / "maps" / env_name
    member_name = f"maps/{env_name}"
    if env_path.is_file():
        payload = env_path.read_bytes()
    else:
        vpk_dir = Path(mod_path) / "vpk"
        package_name = f"client_{map_name}.bsp.pak000"
        members = read_vpk_members(
            vpk_dir / f"english{package_name}_dir.vpk",
            vpk_dir / f"{package_name}_000.vpk",
        )
        try:
            payload = members[member_name]
        except KeyError as error:
            raise FileNotFoundError(
                f"The map package does not contain {member_name}."
            ) from error
    updated_payload = environment_entity_payload(payload, preset)
    if env_path.is_file():
        env_path.write_bytes(updated_payload)
    _upsert_vpk_member(mod_path, map_name, member_name, updated_payload)
    _update_underwater_fog_setting(
        mod_path, map_name, preset["fog_enabled"]
    )


def write_spawn_entities(
    mod_path,
    map_name,
    cache,
    pilot_seed=None,
    titan_seed=None,
    battery_seed=None,
    battery_count=0,
    modes=(),
    ctf_seed=None,
    cp_seed=None,
    npc_seed=None,
    bank_seed=None,
    manual_ctf_flag_spawns=None,
    manual_locations=None,
):
    payload = spawn_entity_payload(
        cache,
        pilot_seed,
        titan_seed,
        battery_seed,
        battery_count,
        modes,
        ctf_seed,
        cp_seed,
        npc_seed,
        bank_seed,
        manual_ctf_flag_spawns=manual_ctf_flag_spawns,
        manual_locations=manual_locations,
    )
    spawn_name = f"{map_name}_spawn.ent"
    loose_spawn = Path(mod_path) / "mod" / "maps" / spawn_name
    if not loose_spawn.is_file():
        raise FileNotFoundError(
            f"The map is missing its spawn entity file: {spawn_name}"
        )
    loose_spawn.write_bytes(payload)
    _replace_vpk_member(
        mod_path,
        map_name,
        f"maps/{spawn_name}",
        payload,
    )
    return payload


def write_frontier_defense_map_script(
    mod_path,
    map_name,
    cache,
    modes,
    seed=None,
    manual_locations=None,
    runtime_mods_dir=None,
):
    if not re.fullmatch(r"mp_[a-z0-9_]+", str(map_name)):
        raise ValueError("Invalid map identifier for Frontier Defense support.")

    mod_path = Path(mod_path)
    script_path = (
        mod_path / "mod" / "scripts" / "vscripts" / "mp" / "levels"
        / f"{map_name}.nut"
    )
    script = script_path.read_text(encoding="utf-8")
    frontier_defense_enabled = bool(set(modes) & FD_MODE_ALIASES)
    runtime_mods_path = Path(runtime_mods_dir or mod_path.parent)
    support_mod_available = (
        cartography_utils_mod_installed(runtime_mods_path)
        and enable_cartography_utils_mod(runtime_mods_path)
    )
    warning = None
    wave_plan = None
    if frontier_defense_enabled:
        plan = frontier_defense_plan(
            cache, seed, manual_locations=manual_locations
        )
        wave_plan = frontier_defense_wave_plan(seed)
        warning = plan["warning"]
        if support_mod_available:
            generated_support = frontier_defense_map_script(
                cache,
                seed,
                plan=plan,
                manual_locations=manual_locations,
                wave_plan=wave_plan,
            )
        else:
            generated_support = None
            optional_mod_warning = (
                "Cartography.Utils is not installed. Frontier Defense "
                "gameplay will be unavailable until the optional mod is "
                "installed."
            )
            warning = (
                f"{warning} {optional_mod_warning}"
                if warning else optional_mod_warning
            )
    else:
        generated_support = None

    updated_script = set_frontier_defense_map_script(
        script, generated_support
    )
    helper_name = f"mc2ns_frontier_defense_{map_name}.nut"
    helper_script_name = f"mp/levels/{helper_name}"
    helper_script_path = script_path.parent / helper_name
    mod_json_path = mod_path / "mod.json"
    if not mod_json_path.is_file():
        raise FileNotFoundError(f"The map is missing {mod_json_path.name}.")
    mod_metadata = json.loads(mod_json_path.read_text(encoding="utf-8"))
    if not isinstance(mod_metadata, dict):
        raise ValueError("The map's mod.json content must be an object.")
    scripts = mod_metadata.setdefault("Scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("The map's mod.json Scripts entry must be an array.")

    if helper_script_path.is_file():
        helper_content = helper_script_path.read_text(encoding="utf-8")
        if "// MC2NS Frontier Defense generated support v1" not in helper_content:
            raise ValueError(
                f"Refusing to remove unrelated script {helper_name}."
            )
        helper_script_path.unlink()
    scripts[:] = [
        item for item in scripts
        if not (
            isinstance(item, dict)
            and item.get("Path") == helper_script_name
        )
    ]

    mod_json_path.write_text(
        json.dumps(mod_metadata, indent=2), encoding="utf-8"
    )
    script_path.write_text(
        updated_script,
        encoding="utf-8",
    )
    if frontier_defense_enabled:
        if support_mod_available:
            write_cartography_utils_map_script(
                runtime_mods_path,
                map_name,
                generated_support,
            )
        write_frontier_defense_localization(
            mod_path, map_name, wave_plan["wave_names"]
        )
    else:
        if support_mod_available:
            write_cartography_utils_map_script(
                runtime_mods_path, map_name, None
            )
    return warning


def map_battery_capacity(
    mod_path, titan_seed=None, battery_seed=None, modes=()
):
    cache_path = Path(mod_path) / MAP_CACHE_NAME
    if not cache_path.is_file():
        return None
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    return battery_capacity(cache, titan_seed, battery_seed, modes)


def set_interaction_state(script_path, enabled, prepared):
    script_path = Path(script_path)
    script = script_path.read_text(encoding="utf-8")
    if enabled and not prepared:
        raise ValueError(
            "This map was built without interactive block geometry. "
            "Use Rebuild from Minecraft once to add it."
        )

    declaration = re.compile(
        r"(?m)^(?P<indent>[ \t]*)bool mc2nsInteractionsEnabled = (?:true|false)$"
    )
    match = declaration.search(script)
    value = "true" if enabled else "false"
    if match:
        script = declaration.sub(
            lambda found: (
                f"{found.group('indent')}bool mc2nsInteractionsEnabled = {value}"
            ),
            script,
            count=1,
        )
    elif "thread RS_Init()" in script:
        script = re.sub(
            r"(?m)^(?P<indent>[ \t]*)thread RS_Init\(\)[ \t]*$",
            lambda found: (
                f"{found.group('indent')}bool mc2nsInteractionsEnabled = {value}\n"
                f"{found.group('indent')}if ( mc2nsInteractionsEnabled )\n"
                f"{found.group('indent')} thread RS_Init()"
            ),
            script,
            count=1,
        )
    elif enabled and "void function RS_Init()" in script:
        raise ValueError(
            "This map's interaction script cannot be toggled safely. "
            "Use Rebuild from Minecraft once to update it."
        )

    script_path.write_text(script, encoding="utf-8")


def has_e_interaction_handler(script):
    return (
        "void function RS_Init()" in script
        and "AddButtonPressedPlayerInputCallback" in script
        and "IN_USE" in script
    )


def write_private_match_support(mod_path, map_name, modes):
    if not re.fullmatch(r"mp_[a-z0-9_]+", str(map_name)):
        raise ValueError("The map identifier is not valid for private matches.")
    selected_modes = set(modes)
    unsupported_modes = selected_modes - set(ALL_MODES)
    if not selected_modes or unsupported_modes:
        raise ValueError(
            "Private match support requires at least one supported game mode."
        )

    scripts_dir = (
        Path(mod_path) / "mod" / "scripts" / "vscripts" / "lobby"
    )
    scripts_dir.mkdir(parents=True, exist_ok=True)
    function_name = f"MC2NS_RegisterPrivateMatchMap_{map_name}"
    script_file_name = f"mc2ns_private_match_map_{map_name}.nut"
    script_name = f"lobby/{script_file_name}"
    (scripts_dir / script_file_name).write_text(
        f"global function {function_name}\n"
        f"void function {function_name}()\n"
        "{\n"
        f'    AddPrivateMatchMap("{map_name}")\n'
        "}\n",
        encoding="utf-8",
    )

    mod_json_path = Path(mod_path) / "mod.json"
    if not mod_json_path.is_file():
        raise FileNotFoundError(f"The map is missing {mod_json_path.name}.")
    mod_metadata = json.loads(mod_json_path.read_text(encoding="utf-8"))
    mod_metadata["RequiredOnClient"] = False
    scripts = mod_metadata.setdefault("Scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("The map's mod.json Scripts entry must be an array.")
    registration = {
        "Path": script_name,
        "RunOn": "( SERVER || CLIENT ) && MP",
        "ClientCallback": {
            "After": function_name,
        },
        "ServerCallback": {
            "After": function_name,
        },
    }
    scripts[:] = [
        script for script in scripts
        if not (
            isinstance(script, dict)
            and script.get("Path") in {
                "lobby/mc2ns_private_match_map.nut",
                script_name,
            }
        )
    ]
    scripts.append(registration)
    mod_json_path.write_text(
        json.dumps(mod_metadata, indent=2), encoding="utf-8"
    )

    playlist_lines = ["playlists", "{"]
    if selected_modes & FD_MODE_ALIASES:
        playlist_lines.extend([
            "\tGamemodes",
            "\t{",
            "\t\tfd",
            "\t\t{",
            "\t\t\tvars",
            "\t\t\t{",
            "\t\t\t\tboost_store_mode fd",
            "\t\t\t\tboost_store_team_reserve 1",
            "\t\t\t\tfd_money_per_round 600",
            "\t\t\t\tfd_wave_buy_time 60.0",
            (
                "\t\t\t\ttitan_build_time "
                f"{FD_TITAN_BUILD_TIME_SECONDS}"
            ),
            (
                "\t\t\t\ttitan_rebuild_time "
                f"{FD_TITAN_BUILD_TIME_SECONDS}"
            ),
            "\t\t\t}",
            "\t\t\tmaps",
            "\t\t\t{",
            f"\t\t\t\t{map_name} 1",
            "\t\t\t}",
            "\t\t}",
            "\t}",
        ])
    playlist_lines.extend(["\tPlaylists", "\t{"])
    for playlist_name, mode in (
        ("ctf_comp", "ctf_comp"),
        ("turbo_lts", "lts"),
    ):
        if playlist_name not in selected_modes:
            continue
        playlist_lines.extend([
            f"\t\t{playlist_name}",
            "\t\t{",
            "\t\t\tgamemodes",
            "\t\t\t{",
            f"\t\t\t\t{mode}",
            "\t\t\t\t{",
            "\t\t\t\t\tmaps",
            "\t\t\t\t\t{",
            f"\t\t\t\t\t\t{map_name} 1",
            "\t\t\t\t\t}",
            "\t\t\t\t}",
            "\t\t\t}",
            "\t\t}",
        ])
    playlist_lines.extend([
        "\t\tprivate_match",
        "\t\t{",
        "\t\t\tgamemodes",
        "\t\t\t{",
    ])
    ordered_modes = [
        mode for mode in PRIVATE_MATCH_VANILLA_MODE_ORDER
        if mode in selected_modes
    ]
    ordered_modes.extend(
        mode for mode in ALL_MODES
        if mode in selected_modes
        and mode not in PRIVATE_MATCH_VANILLA_MODE_ORDER
    )
    for mode in ordered_modes:
        playlist_mode = "coliseum" if mode == "arena" else mode
        playlist_lines.extend([
            f"\t\t\t\t{playlist_mode}",
            "\t\t\t\t{",
        ])
        if mode in FD_MODE_ALIASES:
            playlist_lines.extend([
                "\t\t\t\t\tvars",
                "\t\t\t\t\t{",
                "\t\t\t\t\t\tboost_store_mode fd",
                "\t\t\t\t\t\tboost_store_team_reserve 1",
                "\t\t\t\t\t\tfd_money_per_round 600",
                "\t\t\t\t\t\tfd_wave_buy_time 60.0",
                (
                    "\t\t\t\t\t\ttitan_build_time "
                    f"{FD_TITAN_BUILD_TIME_SECONDS}"
                ),
                (
                    "\t\t\t\t\t\ttitan_rebuild_time "
                    f"{FD_TITAN_BUILD_TIME_SECONDS}"
                ),
                "\t\t\t\t\t}",
            ])
        playlist_lines.extend([
            "\t\t\t\t\tmaps",
            "\t\t\t\t\t{",
            f"\t\t\t\t\t\t{map_name} 1",
            "\t\t\t\t\t}",
            "\t\t\t\t}",
        ])
    playlist_lines.extend([
        "\t\t\t}",
        "\t\t}",
        "\t}",
        "}",
        "",
    ])
    keyvalues = Path(mod_path) / "keyvalues"
    keyvalues.mkdir(parents=True, exist_ok=True)
    (keyvalues / "playlists_v2.txt").write_text(
        "\n".join(playlist_lines), encoding="utf-8"
    )


def apply_map_settings(
    entry,
    mods_dir,
    modes,
    interactions_enabled,
    pilot_spawn_seed,
    titan_spawn_seed,
    regenerate_pilots,
    regenerate_titans,
    progress,
    regenerate_batteries=False,
    battery_count=None,
    battery_seed=None,
    regenerate_ctf_flags=False,
    regenerate_hardpoints=False,
    ctf_seed=None,
    cp_seed=None,
    loadscreen_rpak=None,
    loadscreen_image=None,
    thumbnail_image=None,
    reset_loadscreen=False,
    reset_thumbnail=False,
    regenerate_banks=False,
    npc_seed=None,
    bank_seed=None,
    regenerate_npc_droppods=False,
    create_backup=True,
    thumbnail_rpak=None,
    thumbnail_postload=False,
    pending_ai_modes=None,
    cancel_check=None,
    before_commit=None,
    regenerate_frontier_defense=False,
    frontier_defense_seed=None,
    frontier_defense_warning_sink=None,
    runtime_mods_dir=None,
    thumbnail_test_method=None,
    manual_ctf_flag_spawns=None,
    manual_locations=None,
    display_name=None,
    settings_mode=None,
):
    def check_cancelled():
        if cancel_check is not None:
            cancel_check()

    check_cancelled()
    mods_dir = Path(mods_dir).resolve(strict=True)
    runtime_mods_dir = Path(runtime_mods_dir or mods_dir)
    mod_path = Path(entry["mod_path"])
    resolved_mod = mod_path.resolve(strict=True)
    if (
        mod_path.is_symlink()
        or resolved_mod.parent != mods_dir
        or resolved_mod.name != entry["mod_name"]
    ):
        raise ValueError("The selected map folder failed validation.")

    manifest_path = resolved_mod / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ValueError(
            "This older map has no settings record. Use Rebuild from Minecraft "
            "once to enable incremental settings."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("map_name") != entry["map_name"]:
        raise ValueError("The selected map record does not match its mod folder.")
    existing_settings_mode = manifest.get("settings_mode", "easy")
    if not isinstance(existing_settings_mode, str) or existing_settings_mode not in {
        "easy", "advanced",
    }:
        raise ValueError("The map record contains an invalid settings mode.")
    if settings_mode is None:
        next_settings_mode = existing_settings_mode
    elif isinstance(settings_mode, str) and settings_mode in {
        "easy", "advanced",
    }:
        next_settings_mode = settings_mode
    else:
        raise ValueError("Settings mode must be Easy or Advanced.")
    updated_display_name = (
        identity_for_name(display_name)["display_name"]
        if display_name is not None
        else None
    )
    existing_manual_ctf_flag_spawns = parse_manual_ctf_flag_spawns(
        manifest.get("manual_ctf_flag_spawns", [])
    )
    manual_ctf_flag_spawns = parse_manual_ctf_flag_spawns(
        existing_manual_ctf_flag_spawns
        if manual_ctf_flag_spawns is None
        else manual_ctf_flag_spawns
    )
    manual_ctf_flag_spawns_changed = (
        manual_ctf_flag_spawns != existing_manual_ctf_flag_spawns
    )
    existing_manual_locations = parse_manual_locations(
        manifest.get("manual_locations", {})
    )
    manual_locations = parse_manual_locations(
        existing_manual_locations
        if manual_locations is None else manual_locations
    )
    changed_manual_locations = {
        key for key in manual_locations
        if manual_locations[key] != existing_manual_locations[key]
    }
    spawn_entity_path = (
        resolved_mod / "mod" / "maps" / f"{entry['map_name']}_spawn.ent"
    )
    existing_spawn_entities = (
        spawn_entity_path.read_bytes() if spawn_entity_path.is_file() else b""
    )
    unsupported_powerup_ref_found = any(
        f'"powerUpType" "{ref}"'.encode("ascii") in existing_spawn_entities
        for ref in UNREGISTERED_POWERUP_ITEM_REFS
    )

    pending_requested = set(
        manifest.get("pending_ai_modes", ())
        if pending_ai_modes is None else pending_ai_modes
    )
    if pending_requested - AI_NAV_MODES:
        raise ValueError(
            "Only Attrition, Bounty Hunt, and Frontier Defense may be pending."
        )
    registered_modes = list(dict.fromkeys([*modes, *sorted(pending_requested)]))
    prepared_modes = set(
        manifest.get("prepared_modes", manifest.get("modes", ()))
    )
    requested_modes = set(registered_modes)
    previous_modes = set(manifest.get("modes", ()))
    dynamic_modes = set(ALL_MODES)
    navmesh_generated = bool(manifest.get("navmesh_generated"))
    unsupported_modes = requested_modes - prepared_modes - dynamic_modes
    if unsupported_modes:
        raise ValueError(
            "This map was not built with these modes: "
            + ", ".join(sorted(unsupported_modes))
            + ". Use Rebuild from Minecraft once to add them."
        )
    if requested_modes & FD_MODE_ALIASES:
        if cartography_utils_mod_installed(runtime_mods_dir):
            enable_cartography_utils_mod(runtime_mods_dir)
    if requested_modes & AI_NAV_MODES:
        if not navmesh_generated:
            raise ValueError(
                "Attrition, Bounty Hunt, and Frontier Defense require generated "
                "Recast navmeshes. "
                "Use Rebuild from Minecraft with the Recast generator configured."
            )
        navmesh_dir = resolved_mod / "mod" / "maps" / "navmesh"
        missing_navmeshes = [
            f"{entry['map_name']}_{hull}.nm"
            for hull in ("small", "med_short", "medium", "large")
            if not (navmesh_dir / f"{entry['map_name']}_{hull}.nm").is_file()
        ]
        if missing_navmeshes:
            raise ValueError(
                "This map's Recast navmeshes are missing: "
                + ", ".join(missing_navmeshes)
                + ". Rebuild the map with the Recast generator configured."
            )
    graph_source = (
        find_ai_graph(entry) if requested_modes & AI_NAV_MODES else None
    )
    pending_modes = (
        requested_modes & AI_NAV_MODES
        if requested_modes & AI_NAV_MODES and graph_source is None
        else set()
    )
    active_modes = [
        mode for mode in registered_modes if mode not in pending_modes
    ]
    objective_modes_changed = bool(requested_modes ^ previous_modes)
    flag_modes = {
        "ctf", "ctf_comp", "speedball", "rocket_lf", "holopilot_lf",
    }
    battery_modes = BATTERY_MODE_ALIASES
    regenerate_ctf_flags = bool(
        regenerate_ctf_flags
        and requested_modes & flag_modes
        and not manual_ctf_flag_spawns
        and not manual_locations["live_fire_flag"]
    )
    regenerate_hardpoints = bool(
        regenerate_hardpoints
        and "cp" in requested_modes
        and not manual_locations["hardpoints"]
    )
    manual_initial_spawns = bool(
        manual_locations["initial_spawn_set_team_a"]
        or manual_locations["initial_spawn_set_team_b"]
    )
    regenerate_pilots = bool(regenerate_pilots and not manual_initial_spawns)
    regenerate_titans = bool(regenerate_titans and not manual_initial_spawns)

    prepared_interactions = bool(
        manifest.get(
            "prepared_interactions",
            manifest.get("interactions_enabled", False),
        )
    )
    if (
        prepared_interactions
        and not bool(manifest.get("interactions_enabled", False))
    ):
        # Older converters marked interactions prepared even when disabled.
        interaction_script_path = (
            resolved_mod / "mod" / "scripts" / "vscripts" / "mp" / "levels"
            / f"{entry['map_name']}.nut"
        )
        interaction_script = interaction_script_path.read_text(
            encoding="utf-8"
        )
        if not has_e_interaction_handler(interaction_script):
            prepared_interactions = False
    spawn_payload = None
    next_pilot_seed = manifest.get("pilot_spawn_seed", pilot_spawn_seed)
    next_titan_seed = manifest.get("titan_spawn_seed", titan_spawn_seed)
    next_battery_seed = manifest.get("battery_seed", battery_seed)
    next_ctf_seed = manifest.get("ctf_seed", ctf_seed)
    next_cp_seed = manifest.get("cp_seed", cp_seed)
    next_npc_seed = manifest.get("npc_seed", npc_seed)
    next_bank_seed = manifest.get("bank_seed", bank_seed)
    regenerate_banks = bool(
        regenerate_banks
        and "at" in requested_modes
        and not manual_locations["bounty_banks"]
    )
    regenerate_batteries = bool(
        regenerate_batteries
        and requested_modes & battery_modes
        and not manual_locations["lts_batteries"]
    )
    regenerate_npc_droppods = bool(
        regenerate_npc_droppods and requested_modes & {"aitdm", "at"}
    )
    regenerate_frontier_defense = bool(
        regenerate_frontier_defense
        and requested_modes & FD_MODE_ALIASES
        and not manual_locations["frontier_defense_harvester"]
        and not manual_locations["frontier_defense_bank"]
    )
    next_frontier_defense_seed = (
        manifest.get("frontier_defense_seed", frontier_defense_seed)
        if requested_modes & FD_MODE_ALIASES else None
    )
    if requested_modes & FD_MODE_ALIASES and next_frontier_defense_seed is None:
        next_frontier_defense_seed = (
            frontier_defense_seed
            if frontier_defense_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
        )
    if regenerate_frontier_defense:
        next_frontier_defense_seed = (
            frontier_defense_seed
            if frontier_defense_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
        )
    next_battery_count = (
        int(manifest.get("battery_count", 0))
        if requested_modes & battery_modes else 0
    )
    next_battery_max_count = int(manifest.get("battery_max_count", 0))
    if requested_modes & battery_modes and not previous_modes & battery_modes:
        next_battery_count = int(battery_count or 2)
        next_battery_seed = next_battery_seed or battery_seed or 0
    spawn_categories = set()
    if regenerate_ctf_flags or (
        manual_ctf_flag_spawns_changed
        and requested_modes & {"ctf", "ctf_comp"}
    ):
        spawn_categories.add("ctf")
    if regenerate_ctf_flags and requested_modes & {
        "speedball", "rocket_lf", "holopilot_lf",
    }:
        spawn_categories.add("live_fire")
    if "hardpoints" in changed_manual_locations and "cp" in requested_modes:
        spawn_categories.add("hardpoints")
    if regenerate_hardpoints:
        spawn_categories.add("hardpoints")
    if "bounty_banks" in changed_manual_locations and "at" in requested_modes:
        spawn_categories.add("banks")
    if regenerate_banks:
        spawn_categories.add("banks")
    if "lts_batteries" in changed_manual_locations and requested_modes & {
        "lts", "turbo_lts",
    }:
        spawn_categories.add("batteries")
    if regenerate_batteries:
        spawn_categories.add("batteries")
    if "live_fire_flag" in changed_manual_locations and requested_modes & {
        "speedball", "rocket_lf", "holopilot_lf",
    }:
        spawn_categories.add("live_fire")
    if changed_manual_locations & {
        "initial_spawn_set_team_a",
        "initial_spawn_set_team_b",
    } and requested_modes & {
        "tdm", "cp", "ctf", "ctf_comp", "speedball", "rocket_lf",
        "holopilot_lf", "mfd", "gg", "chamber", "sns", "tt", "inf",
        "kr", "ps", "aitdm", "at", "fd",
    }:
        spawn_categories.add("initial_spawns")
    if changed_manual_locations & {
        "pilot_respawn_zones",
        "titan_respawn_zones",
    }:
        spawn_categories.add("respawn_zones")

    full_spawn_regeneration = bool(
        regenerate_pilots
        or regenerate_titans
        or regenerate_npc_droppods
        or objective_modes_changed
        or unsupported_powerup_ref_found
    )
    frontier_defense_manual_changed = bool(
        changed_manual_locations
        & {"frontier_defense_harvester", "frontier_defense_bank"}
    )
    frontier_defense_script_update = bool(
        requested_modes & FD_MODE_ALIASES
        and (
            regenerate_frontier_defense
            or frontier_defense_manual_changed
            or full_spawn_regeneration
            or not has_cartography_utils_map_script(
                runtime_mods_dir,
                entry["map_name"],
            )
        )
    )
    need_spawn_payload = full_spawn_regeneration or bool(spawn_categories)
    if need_spawn_payload or frontier_defense_script_update:
        if unsupported_powerup_ref_found:
            progress.emit(
                "Repairing an unsupported power-up reference in map spawns..."
            )
        cache_path = resolved_mod / MAP_CACHE_NAME
        if not cache_path.is_file():
            raise ValueError(
                "This older map has no cached safe spawn locations. "
                "Use Rebuild from Minecraft once to enable spawn regeneration."
            )
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if regenerate_pilots:
            next_pilot_seed = pilot_spawn_seed
        if regenerate_titans:
            next_titan_seed = titan_spawn_seed
        if regenerate_batteries:
            next_battery_seed = battery_seed
            next_battery_count = (
                int(battery_count or 0)
                if requested_modes & battery_modes else 0
            )
        if regenerate_ctf_flags:
            next_ctf_seed = ctf_seed
        if regenerate_hardpoints:
            next_cp_seed = cp_seed
        if regenerate_banks:
            next_bank_seed = bank_seed
        if regenerate_npc_droppods:
            next_npc_seed = npc_seed
        if regenerate_frontier_defense:
            frontier_defense_seed = next_frontier_defense_seed
        if requested_modes & AI_NAV_MODES and next_npc_seed is None:
            next_npc_seed = random.SystemRandom().randint(0, 2**31 - 1)
        if "at" in requested_modes and next_bank_seed is None:
            next_bank_seed = random.SystemRandom().randint(0, 2**31 - 1)
        if requested_modes & flag_modes and next_ctf_seed is None:
            next_ctf_seed = random.SystemRandom().randint(0, 2**31 - 1)
        if need_spawn_payload:
            if not requested_modes & battery_modes:
                next_battery_count = 0
            lts_selected = bool(requested_modes & LTS_MODE_ALIASES)
            fra_selected = "fra" in requested_modes
            if lts_selected:
                next_battery_max_count, battery_sites = lts_battery_plan(
                    cache,
                    next_battery_count,
                    next_titan_seed,
                    next_battery_seed,
                )
            else:
                next_battery_max_count, battery_sites = 0, []
            if fra_selected:
                fra_max_count = len(
                    choose_battery_sites(
                        cache["candidates"],
                        BATTERY_MAX_COUNT,
                        next_battery_seed,
                    )
                )
                fra_sites = choose_battery_sites(
                    cache["candidates"],
                    next_battery_count,
                    next_battery_seed,
                )
                if lts_selected:
                    next_battery_max_count = min(
                        next_battery_max_count, fra_max_count
                    )
                    battery_sites = battery_sites[:len(fra_sites)]
                else:
                    next_battery_max_count = fra_max_count
                    battery_sites = fra_sites
            manual_batteries_active = bool(
                manual_locations["lts_batteries"] and lts_selected
            )
            requested_batteries = (
                len(manual_locations["lts_batteries"])
                if manual_batteries_active
                else (
                    int(battery_count or 0)
                    if regenerate_batteries
                    else next_battery_count
                )
            )
            if (
                not manual_batteries_active
                and len(battery_sites) < requested_batteries
            ):
                progress.emit(
                    f"Battery count limited to {len(battery_sites)}; "
                    f"this map supports up to "
                    f"{next_battery_max_count} valid sites."
                )
            next_battery_count = (
                requested_batteries
                if manual_batteries_active
                else len(battery_sites)
            )
            generated_payload = spawn_entity_payload(
                cache,
                next_pilot_seed,
                next_titan_seed,
                next_battery_seed,
                next_battery_count,
                requested_modes,
                next_ctf_seed,
                next_cp_seed,
                next_npc_seed,
                next_bank_seed,
                manual_ctf_flag_spawns=manual_ctf_flag_spawns,
                manual_locations=manual_locations,
            )
            spawn_payload = (
                generated_payload
                if full_spawn_regeneration
                else merge_spawn_entity_payload(
                    existing_spawn_entities,
                    generated_payload,
                    spawn_categories,
                )
            )

    stage = mods_dir / f".mc2ns-settings-{uuid.uuid4().hex}"
    previous = mods_dir / f".mc2ns-old-{uuid.uuid4().hex}"
    backup = None
    if create_backup:
        backup = BACKUP_DIR / (
            f"{resolved_mod.name}-{time.strftime('%Y%m%d-%H%M%S')}-"
            f"{uuid.uuid4().hex[:8]}"
        )
    try:
        progress.emit("Preparing an incremental settings update...")
        check_cancelled()
        shutil.copytree(resolved_mod, stage)
        check_cancelled()
        staged_script = (
            stage / "mod" / "scripts" / "vscripts" / "mp" / "levels"
            / f"{entry['map_name']}.nut"
        )
        staged_script.write_text(
            add_lts_map_script_support(
                staged_script.read_text(encoding="utf-8"),
                auto_build_ain=bool(requested_modes & AI_NAV_MODES),
            ),
            encoding="utf-8",
        )
        write_private_match_support(
            stage, entry["map_name"], registered_modes
        )
        write_minimap_debug_support(stage, entry["map_name"])
        set_interaction_state(
            staged_script,
            bool(interactions_enabled),
            prepared_interactions,
        )
        if frontier_defense_script_update:
            frontier_defense_warning = write_frontier_defense_map_script(
                stage,
                entry["map_name"],
                cache,
                requested_modes,
                next_frontier_defense_seed,
                manual_locations=manual_locations,
                runtime_mods_dir=runtime_mods_dir,
            )
            if (
                frontier_defense_warning
                and frontier_defense_warning_sink is not None
            ):
                frontier_defense_warning_sink.append(
                    frontier_defense_warning
                )
        elif not requested_modes & FD_MODE_ALIASES:
            write_frontier_defense_map_script(
                stage,
                entry["map_name"],
                None,
                requested_modes,
                runtime_mods_dir=runtime_mods_dir,
            )
        check_cancelled()

        artwork = manifest.get("artwork", {})
        if not isinstance(artwork, dict):
            raise ValueError("The map artwork record must be an object.")
        artwork = dict(artwork)
        if thumbnail_test_method is not None:
            if (
                type(thumbnail_test_method) is not int
                or thumbnail_test_method not in range(1, 6)
            ):
                raise ValueError(
                    "The thumbnail test method must be between 1 and 5."
                )
            if thumbnail_rpak is None:
                raise ValueError(
                    "A thumbnail test method requires a generated thumbnail RPAK."
                )
            artwork["preview_test_method"] = thumbnail_test_method
        artwork_dir = stage / "mc2ns-artwork"
        if loadscreen_image is not None:
            artwork_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(loadscreen_image, artwork_dir / "loadscreen.png")
            artwork["loadscreen"] = "mc2ns-artwork/loadscreen.png"
        elif reset_loadscreen:
            cached_loadscreen = artwork_dir / "loadscreen.png"
            if cached_loadscreen.is_file():
                cached_loadscreen.unlink()
            artwork["loadscreen"] = None
        if thumbnail_image is not None:
            artwork_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(thumbnail_image, artwork_dir / "thumbnail.png")
            artwork["thumbnail"] = "mc2ns-artwork/thumbnail.png"
        elif reset_thumbnail:
            cached_thumbnail = artwork_dir / "thumbnail.png"
            if cached_thumbnail.is_file():
                cached_thumbnail.unlink()
            artwork["thumbnail"] = None

        if loadscreen_rpak is not None or thumbnail_rpak is not None:
            paks_dir = stage / "paks"
            paks_dir.mkdir(parents=True, exist_ok=True)
            aliases_path = paks_dir / "rpak.json"
            if aliases_path.is_file():
                rpak_data = json.loads(aliases_path.read_text(encoding="utf-8"))
                if not isinstance(rpak_data, dict):
                    raise ValueError("The map's RPAK configuration must be an object.")
            else:
                rpak_data = {"Aliases": {}}
        if loadscreen_rpak is not None:
            loadscreen_source = Path(loadscreen_rpak)
            if not loadscreen_source.is_file():
                raise FileNotFoundError(
                    f"The generated loading-screen pak is missing: {loadscreen_source}"
                )
            loadscreen_name = f"{entry['map_name']}_loadscreen.rpak"
            shutil.copyfile(loadscreen_source, paks_dir / loadscreen_name)
            aliases = rpak_data.setdefault("Aliases", {})
            if not isinstance(aliases, dict):
                raise ValueError("The map's RPAK aliases entry must be an object.")
            aliases.pop(loadscreen_name, None)
        if thumbnail_rpak is not None:
            thumbnail_source = Path(thumbnail_rpak)
            if not thumbnail_source.is_file():
                raise FileNotFoundError(
                    f"The generated lobby thumbnail pak is missing: {thumbnail_source}"
                )
            thumbnail_name = f"{entry['map_name']}_lobby.rpak"
            shutil.copyfile(thumbnail_source, paks_dir / thumbnail_name)
            postload = rpak_data.get("Postload")
            if postload is not None and not isinstance(postload, dict):
                raise ValueError("The map's RPAK postload entry must be an object.")
            preload = rpak_data.get("Preload")
            if preload is not None and not isinstance(preload, dict):
                raise ValueError("The map's RPAK preload entry must be an object.")
            if thumbnail_postload:
                postload = rpak_data.setdefault("Postload", {})
                postload[thumbnail_name] = "common.rpak"
                if isinstance(preload, dict):
                    preload.pop(thumbnail_name, None)
                    if not preload:
                        rpak_data.pop("Preload", None)
            else:
                preload = rpak_data.setdefault("Preload", {})
                preload[thumbnail_name] = True
            if not thumbnail_postload and isinstance(postload, dict):
                postload.pop(thumbnail_name, None)
                if not postload:
                    rpak_data.pop("Postload", None)
        if loadscreen_rpak is not None or thumbnail_rpak is not None:
            aliases_path.write_text(
                json.dumps(rpak_data, indent=2), encoding="utf-8"
            )

        if spawn_payload is not None:
            check_cancelled()
            spawn_name = f"{entry['map_name']}_spawn.ent"
            loose_spawn = stage / "mod" / "maps" / spawn_name
            if not loose_spawn.is_file():
                raise FileNotFoundError(
                    f"The map is missing its spawn entity file: {spawn_name}"
                )
            loose_spawn.write_bytes(spawn_payload)
            progress.emit("Updating only the spawn entity package...")
            _replace_vpk_member(
                stage,
                entry["map_name"],
                f"maps/{spawn_name}",
                spawn_payload,
            )

        updated_manifest = {
            **manifest,
            "prepared_modes": sorted(prepared_modes | dynamic_modes),
            "prepared_interactions": prepared_interactions,
            "modes": active_modes,
            "settings_mode": next_settings_mode,
            "pending_ai_modes": [
                mode for mode in ALL_MODES if mode in pending_modes
            ],
            "interactions_enabled": bool(interactions_enabled),
            "pilot_spawn_seed": next_pilot_seed,
            "titan_spawn_seed": next_titan_seed,
            "battery_seed": next_battery_seed,
            "ctf_seed": next_ctf_seed,
            "manual_ctf_flag_spawns": manual_ctf_flag_spawns,
            "manual_locations": manual_locations,
            "cp_seed": next_cp_seed,
            "npc_seed": next_npc_seed,
            "bank_seed": next_bank_seed,
            "frontier_defense_seed": next_frontier_defense_seed,
            "battery_count": next_battery_count,
            "battery_max_count": next_battery_max_count,
            "artwork": artwork,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        if updated_display_name is not None:
            updated_manifest["display_name"] = updated_display_name
        if graph_source is not None:
            check_cancelled()
            local_graph = (
                stage / "mod" / "maps" / "graphs"
                / f"{entry['map_name']}.ain"
            )
            if graph_source.resolve() != (
                resolved_mod / "mod" / "maps" / "graphs"
                / f"{entry['map_name']}.ain"
            ).resolve():
                local_graph.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(graph_source, local_graph)
            updated_manifest["ain_generated"] = True
            updated_manifest.setdefault(
                "ain_graph_generated_at",
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
        (stage / MANIFEST_NAME).write_text(
            json.dumps(updated_manifest, indent=2), encoding="utf-8"
        )

        if create_backup:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            progress.emit(f"Backing up the current mod to {backup}...")
            check_cancelled()
            shutil.copytree(resolved_mod, backup)
            check_cancelled()
        else:
            progress.emit("Applying settings to the temporary map build...")
        check_cancelled()
        if before_commit is not None:
            before_commit()
        resolved_mod.replace(previous)
        try:
            stage.replace(resolved_mod)
        except Exception:
            previous.replace(resolved_mod)
            raise
        shutil.rmtree(previous)
        if backup is not None:
            try:
                discard_temporary_backup(backup)
            except OSError as error:
                progress.emit(
                    f"Could not remove temporary backup at {backup}: {error}"
                )
        progress.emit("Settings saved without rebuilding map geometry.")
        return str(resolved_mod)
    except Exception:
        if stage.exists():
            shutil.rmtree(stage)
        if previous.exists() and not resolved_mod.exists():
            previous.replace(resolved_mod)
        raise
