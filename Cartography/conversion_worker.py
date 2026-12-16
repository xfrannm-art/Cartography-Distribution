import gzip
import hashlib
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from PySide6.QtCore import QThread, Signal

from analysis import (
    has_legacy_block_ids,
    make_world_zip,
    normalize_selection_bounds,
    uses_release_specific_assets,
)
from cartography_utils import cartography_utils_mod_enabled
from diagnostics import append_diagnostic_exception, append_diagnostic_log
from environment_presets import minecraft_time_from_ticks
from core import (
    AI_NAV_MODES,
    ALL_MODES,
    BACKUP_DIR,
    BATTERY_MODE_ALIASES,
    CONVERTER,
    FD_MODE_ALIASES,
    LTS_MODE_ALIASES,
    PROJECT_DIR,
    REPO_DIR,
    MANIFEST_NAME,
    DEFAULT_MAP_SCALE_PERCENT,
    MAX_MAP_SCALE_PERCENT,
    MAP_SCALE_FORMAT_VERSION,
    MIN_MAP_SCALE_PERCENT,
    MAX_MAP_ID_LENGTH,
    STATE_DIR,
    discard_temporary_backup,
    map_identity_in_use,
    prepared_mode_aliases,
    resources_directory,
    runtime_directory,
    reserve_map_numeric_id,
    unique_map_identity,
)
from northstar_navigation import build_navigation_meshes
from rpak import RPak
from settings_updater import (
    SettingsUpdateCancelled,
    apply_map_settings,
    set_interaction_state,
    write_frontier_defense_map_script,
    write_private_match_support,
    write_spawn_entities,
)
from minecraft_spawnpoints import choose_battery_sites, lts_battery_plan


MINECRAFT_JAR = PROJECT_DIR / "minecraft-1.20.6.jar"
MINECRAFT_CLIENT_CACHE_DIR = STATE_DIR / "minecraft-client-cache"
MINECRAFT_VERSION_MANIFEST = (
    "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
)
REMAP = runtime_directory(PROJECT_DIR) / "install" / "Release" / "remap.exe"
MATERIAL_TEMPLATES = resources_directory(PROJECT_DIR) / "material-templates"
MATERIAL_TEMPLATE = MATERIAL_TEMPLATES / "opaque_wld.json"
LOADSCREEN_SIZE = (1920, 1080)
DEFAULT_THUMBNAIL_IMAGE = (
    Path(getattr(sys, "_MEIPASS", PROJECT_DIR))
    / "assets"
    / "default_thumbnail.png"
)


def python_executable():
    bundled_python = runtime_directory(PROJECT_DIR) / "python" / "python.exe"
    if bundled_python.is_file():
        return str(bundled_python)

    if not getattr(sys, "frozen", False):
        return sys.executable

    for candidate in (
        os.environ.get("CARTOGRAPHY_PYTHON"),
        os.environ.get("MC2NS_PYTHON"),
        shutil.which("python"),
        shutil.which("python3"),
    ):
        if candidate and Path(candidate).is_file():
            return candidate

    raise RuntimeError(
        "Python 3.10 or later is required to run the converter. "
        "Install Python or set CARTOGRAPHY_PYTHON to its executable."
    )


def find_repak():
    executable = runtime_directory(PROJECT_DIR) / "tools" / "repak" / "repak.exe"
    return executable if executable.is_file() else None


def find_rpak_decoder():
    decoder = runtime_directory(PROJECT_DIR) / "decode-v7" / "decode_v7.exe"
    return decoder if decoder.is_file() else None


def parse_converter_progress(message):
    if not message.startswith("MC2NS_PROGRESS:"):
        return None
    parts = message.split(":", 2)
    if len(parts) != 3:
        return None
    try:
        value = int(parts[1])
    except ValueError:
        return None
    if not 0 <= value <= 100:
        return None
    return value, parts[2]


def create_test_loadscreen(destination, display_name):
    image = Image.new("RGB", LOADSCREEN_SIZE, (13, 22, 38))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 640, 1920, 1080), fill=(20, 42, 56))
    draw.rectangle((0, 900, 1920, 1080), fill=(31, 57, 57))

    skyline = (
        (110, 560, 330, 900),
        (390, 430, 620, 900),
        (710, 510, 940, 900),
        (1040, 370, 1280, 900),
        (1370, 485, 1590, 900),
        (1660, 405, 1840, 900),
    )
    for index, bounds in enumerate(skyline):
        color = (39 + index * 3, 73 + index * 2, 83 + index * 2)
        draw.rectangle(bounds, fill=color, outline=(84, 125, 131), width=4)
        for x in range(bounds[0] + 24, bounds[2] - 12, 44):
            for y in range(bounds[1] + 24, bounds[3] - 16, 48):
                draw.rectangle((x, y, x + 17, y + 20), fill=(104, 151, 145))

    font_path = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arialbd.ttf"
    font = (
        ImageFont.truetype(str(font_path), 72)
        if font_path.is_file()
        else ImageFont.load_default()
    )
    name = str(display_name).encode("ascii", "replace").decode("ascii")[:64]
    draw.text((112, 122), "CARTOGRAPHY TEST MAP", fill=(231, 240, 235), font=font)
    draw.text((116, 218), name, fill=(126, 212, 197), font=font)
    image.save(destination)


def create_test_thumbnail(destination, method_number):
    colors = (
        (19, 51, 72),
        (27, 67, 63),
        (68, 47, 76),
        (76, 52, 33),
        (47, 56, 76),
    )
    image = Image.new("RGB", (512, 288), colors[method_number - 1])
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, 503, 279), outline=(139, 198, 190), width=4)
    font_path = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arialbd.ttf"
    font = (
        ImageFont.truetype(str(font_path), 230)
        if font_path.is_file()
        else ImageFont.load_default()
    )
    label = str(method_number)
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font, stroke_width=3)
    position = (
        (512 - (right - left)) // 2 - left,
        (288 - (bottom - top)) // 2 - top,
    )
    draw.text(
        position,
        label,
        fill=(245, 248, 240),
        font=font,
        stroke_width=3,
        stroke_fill=(8, 18, 26),
    )
    image.save(destination)


def normalize_artwork_image(source, destination, size):
    with Image.open(source) as image:
        normalized = ImageOps.fit(
            image.convert("RGBA"),
            size,
            method=Image.Resampling.LANCZOS,
        )
        normalized.save(destination, format="PNG")


def recover_legacy_artwork(pak_path, destination, names):
    """Recover MC2NS's unstreamed, single-mip BC1 artwork before repackaging it."""
    pak = RPak(pak_path)
    recovered = {}
    for asset in pak.assets:
        if asset["type"] != "txtr":
            continue
        header = pak.address(asset["header"])
        if header is None:
            raise ValueError("A legacy artwork texture has no header.")
        name = pak.string(struct.unpack_from("<2I", pak.data, header + 8))
        kind = names.get(name)
        if kind is None:
            continue
        if kind in recovered:
            raise ValueError(f"The legacy artwork contains duplicate {kind} textures.")
        width, height, _, image_format = struct.unpack_from("<4H", pak.data, header + 16)
        size, compression, optional, arrays, _, _, mips, streamed = struct.unpack_from(
            "<I7B", pak.data, header + 24
        )
        expected = LOADSCREEN_SIZE if kind == "loadscreen" else (512, 288)
        if (
            asset["version"] != 8
            or (width, height) != expected
            or image_format != 1
            or compression != 0
            or optional != 0
            or arrays != 1
            or mips != 1
            or streamed != 0
        ):
            raise ValueError(f"The legacy {kind} texture has an unsupported format.")
        data_size = ((width + 3) // 4) * ((height + 3) // 4) * 8
        address = pak.address(asset["cpu"])
        page, offset = asset["cpu"]
        if (
            address is None
            or size < data_size
            or offset + data_size > pak.pages[page][1]
        ):
            raise ValueError(f"The legacy {kind} texture data is incomplete.")
        image = Image.frombytes(
            "RGBA", (width, height), pak.data[address:address + data_size], "bcn", 1
        )
        path = Path(destination) / f"recovered_{kind}.png"
        image.save(path)
        recovered[kind] = path
    return recovered


def prepare_loadscreen_template(mods_dir, temporary):
    mods_dir = Path(mods_dir).resolve(strict=True)
    game_root = mods_dir.parent.parent
    retail_pak = game_root / "r2" / "paks" / "Win64" / "mp_coliseum_loadscreen.rpak"
    decoder = find_rpak_decoder()
    if decoder is None:
        raise FileNotFoundError(
            "The local RPAK decompressor is missing: "
            f"{PROJECT_DIR / 'decode-v7' / 'decode_v7.exe'}"
        )
    if not retail_pak.is_file():
        raise FileNotFoundError(
            "The Titanfall 2 Coliseum loadscreen pak was not found: "
            f"{retail_pak}"
        )

    decompressed = Path(temporary) / "coliseum_loadscreen_decompressed.rpak"
    result = subprocess.run(
        [str(decoder), str(retail_pak), str(decompressed)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_console_options(),
    )
    if result.returncode:
        raise RuntimeError(
            "Could not read the local Coliseum loadscreen template:\n"
            + result.stdout[-2000:]
        )

    pak = RPak(decompressed)
    source_material = next(
        (
            asset
            for asset, name in pak.materials()
            if name == "loadscreens/mp_coliseum_widescreen"
        ),
        None,
    )
    if source_material is None:
        raise RuntimeError(
            "The local Coliseum loadscreen pak does not contain its widescreen material."
        )
    spec, uber = pak.material(source_material)
    spec["$textures"] = {}
    template = Path(temporary) / "loadscreen_template"
    template.with_suffix(".json").write_text(
        json.dumps(spec, indent=2), encoding="utf-8"
    )
    template.with_suffix(".uber").write_bytes(uber)
    return template


def missing_dependencies():
    required = {
        "Optimized Minecraft converter": CONVERTER,
        "Remap compiler": REMAP,
        "Opaque material template": MATERIAL_TEMPLATE,
        "Translucent material template": MATERIAL_TEMPLATES / "translucent_wld.json",
        "RePak": find_repak(),
        "RPAK loadscreen decompressor": find_rpak_decoder(),
    }
    return [
        name for name, path in required.items()
        if path is None or not path.is_file()
    ]


def detect_data_version(world_path):
    with zipfile.ZipFile(world_path) as archive:
        candidates = [
            name for name in archive.namelist()
            if name.endswith("/level.dat") or name == "level.dat"
        ]
        if not candidates:
            raise ValueError("The Minecraft archive does not contain level.dat.")
        name = min(candidates, key=len)
        from minecraft_world import read_nbt

        level = read_nbt(gzip.decompress(archive.read(name)))
        level_data = level.get("Data", level)
        version = level_data.get("Version", {})
        data_version = int(level_data.get("DataVersion", 0))
        return {
            "name": str(version.get("Name", "Unknown")),
            "data_version": data_version,
        }


def _minecraft_clock_from_payloads(level_payload, clocks_payload=None):
    from minecraft_world import read_nbt

    if clocks_payload is not None:
        clocks = read_nbt(gzip.decompress(clocks_payload))
        clock_data = clocks.get("data")
        if not isinstance(clock_data, dict):
            raise ValueError(
                "Minecraft world_clocks.dat has no clock data compound."
            )
        overworld_clock = clock_data.get("minecraft:overworld")
        if overworld_clock is None:
            return minecraft_time_from_ticks(0)
        if not isinstance(overworld_clock, dict):
            raise ValueError("Minecraft overworld clock data is invalid.")
        ticks = overworld_clock.get("total_ticks", 0)
        if type(ticks) is not int:
            raise ValueError("Minecraft overworld clock ticks are invalid.")
        return minecraft_time_from_ticks(ticks)

    level = read_nbt(gzip.decompress(level_payload))
    level_data = level.get("Data", level)
    ticks = level_data.get("DayTime")
    if type(ticks) is int:
        return minecraft_time_from_ticks(ticks)
    legacy_clock = level_data.get("world_clock")
    if isinstance(legacy_clock, dict):
        ticks = legacy_clock.get("total_ticks")
        if type(ticks) is int:
            return minecraft_time_from_ticks(ticks)
    data_version = level_data.get(
        "DataVersion", level.get("DataVersion", 0)
    )
    if type(data_version) is int and data_version >= 5023:
        return minecraft_time_from_ticks(0)
    ticks = level_data.get("Time")
    if type(ticks) is int:
        return minecraft_time_from_ticks(ticks)
    return None


def detect_minecraft_world_clock(world_path):
    world_path = Path(world_path)
    clock_relative_path = Path("data") / "minecraft" / "world_clocks.dat"
    if world_path.is_dir():
        level_path = world_path / "level.dat"
        if not level_path.is_file():
            return None
        clock_path = world_path / clock_relative_path
        clocks_payload = clock_path.read_bytes() if clock_path.is_file() else None
        return _minecraft_clock_from_payloads(
            level_path.read_bytes(), clocks_payload
        )

    with zipfile.ZipFile(world_path) as archive:
        names = archive.namelist()
        candidates = [
            name for name in names
            if name.endswith("/level.dat") or name == "level.dat"
        ]
        if not candidates:
            return None
        name = min(candidates, key=len)
        world_root = name.rpartition("/")[0]
        clock_name = (
            f"{world_root}/data/minecraft/world_clocks.dat"
            if world_root else clock_relative_path.as_posix()
        )
        clocks_payload = (
            archive.read(clock_name) if clock_name in names else None
        )
        return _minecraft_clock_from_payloads(
            archive.read(name), clocks_payload
        )


def _fetch_minecraft_json(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return json.loads(response.read())


def resolve_minecraft_client_jar(version, progress=None, check_cancelled=None):
    version_name = str(version.get("name", "Unknown"))
    data_version = int(version.get("data_version", 0))
    uses_release_assets = uses_release_specific_assets(
        version_name, data_version
    )
    if (
        not uses_release_assets
        and MINECRAFT_JAR.is_file()
        and zipfile.is_zipfile(MINECRAFT_JAR)
    ):
        return MINECRAFT_JAR

    if uses_release_assets:
        version_id = version_name.strip()
        if version_id.casefold().startswith("minecraft "):
            version_id = version_id[len("minecraft "):].strip()
    else:
        version_id = "1.20.6"

    if (
        not version_id
        or version_id.casefold() in {"unknown", "none", "null"}
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", version_id)
    ):
        raise ValueError(
            "The Minecraft release name is missing or invalid. Cartography "
            "cannot safely select official conversion data."
        )

    requested_version_id = version_id
    client_jar = MINECRAFT_CLIENT_CACHE_DIR / f"minecraft-{version_id}.jar"
    if client_jar.is_file() and zipfile.is_zipfile(client_jar):
        if progress:
            progress(
                f"Using cached Minecraft {version_id} conversion data."
            )
        return client_jar
    if client_jar.exists():
        client_jar.unlink()

    if check_cancelled:
        check_cancelled()
    if progress:
        progress(
            f"Finding official Minecraft {version_id} conversion data..."
        )
    manifest = _fetch_minecraft_json(MINECRAFT_VERSION_MANIFEST)
    versions = manifest.get("versions")
    if not isinstance(versions, list):
        raise ValueError("Mojang's Minecraft version manifest is invalid.")
    version_entry = next(
        (
            entry for entry in versions
            if isinstance(entry, dict) and entry.get("id") == version_id
        ),
        None,
    )
    if version_entry is None:
        release_alias = re.fullmatch(r"(\d+(?:\.\d+)*)\.0", version_id)
        if release_alias:
            alias_id = release_alias.group(1)
            version_entry = next(
                (
                    entry for entry in versions
                    if isinstance(entry, dict)
                    and entry.get("id") == alias_id
                    and entry.get("type") == "release"
                ),
                None,
            )
            if version_entry is not None:
                version_id = alias_id
                client_jar = (
                    MINECRAFT_CLIENT_CACHE_DIR
                    / f"minecraft-{version_id}.jar"
                )
                if client_jar.is_file() and zipfile.is_zipfile(client_jar):
                    if progress:
                        progress(
                            f"Using cached Minecraft {version_id} "
                            "conversion data."
                        )
                    return client_jar
                if client_jar.exists():
                    client_jar.unlink()
    if version_entry is None:
        raise ValueError(
            f"Mojang's version manifest does not contain Minecraft "
            f"{requested_version_id}; matching conversion data is unavailable."
        )
    metadata_url = version_entry.get("url")
    if not isinstance(metadata_url, str) or not metadata_url.startswith("https://"):
        raise ValueError(
            f"Mojang's metadata URL for Minecraft {version_id} is invalid."
        )

    metadata = _fetch_minecraft_json(metadata_url)
    downloads = metadata.get("downloads")
    client_download = (
        downloads.get("client") if isinstance(downloads, dict) else None
    )
    if not isinstance(client_download, dict):
        raise ValueError(
            f"Minecraft {version_id} has no official client conversion data."
        )
    download_url = client_download.get("url")
    expected_sha1 = str(client_download.get("sha1", "")).casefold()
    if (
        not isinstance(download_url, str)
        or not download_url.startswith("https://")
        or not re.fullmatch(r"[0-9a-f]{40}", expected_sha1)
    ):
        raise ValueError(
            f"Mojang's client download information for Minecraft "
            f"{version_id} is invalid."
        )

    if check_cancelled:
        check_cancelled()
    if progress:
        progress(f"Downloading Minecraft {version_id} conversion data...")
    MINECRAFT_CLIENT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".minecraft-{version_id}-",
        suffix=".part",
        dir=MINECRAFT_CLIENT_CACHE_DIR,
    )
    temporary_path = Path(temporary_name)
    digest = hashlib.sha1()
    try:
        with os.fdopen(descriptor, "wb") as output, urllib.request.urlopen(
            download_url, timeout=300
        ) as response:
            content_length = response.headers.get("Content-Length", "0")
            try:
                total_bytes = int(content_length)
            except (TypeError, ValueError):
                total_bytes = 0
            downloaded = 0
            while True:
                if check_cancelled:
                    check_cancelled()
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                if progress and total_bytes > 0:
                    percent = min(100, downloaded * 100 // total_bytes)
                    progress(
                        f"Downloading Minecraft {version_id} conversion "
                        f"data ({percent}%)."
                    )

        if digest.hexdigest() != expected_sha1:
            raise ValueError(
                f"The Minecraft {version_id} client download failed its "
                "SHA-1 integrity check."
            )
        if not zipfile.is_zipfile(temporary_path):
            raise ValueError(
                f"The Minecraft {version_id} client download is not a valid "
                "JAR archive."
            )
        if check_cancelled:
            check_cancelled()
        temporary_path.replace(client_jar)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    if progress:
        progress(
            f"Verified and cached Minecraft {version_id} conversion data."
        )
    return client_jar


def get_project_python_path():
    return os.pathsep.join([
        str(REPO_DIR),
        str(REPO_DIR / "tools" / "respawn"),
    ])


def hidden_console_options():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def upgrade_world_archive(
    interpreter,
    world_zip,
    upgraded_zip,
    *,
    progress=None,
    process_started=None,
    check_cancelled=None,
):
    upgrader = REPO_DIR / "tools" / "respawn" / "upgrade_minecraft_world.py"
    command = [
        interpreter,
        str(upgrader),
        "--world", str(world_zip),
        "--output", str(upgraded_zip),
        "--java", "java",
        "--cache", str(PROJECT_DIR / "minecraft-server-cache"),
        "--accept-eula",
    ]
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=str(REPO_DIR),
        **hidden_console_options(),
    )
    if process_started:
        process_started(process)
    lines = []
    try:
        for line in process.stdout:
            if check_cancelled:
                check_cancelled()
            message = line.rstrip()
            if message:
                lines.append(message)
                if progress:
                    progress(message)
        exit_code = process.wait()
        if check_cancelled:
            check_cancelled()
    finally:
        if process.poll() is None:
            process.wait()
        if process_started:
            process_started(None)
    if exit_code:
        raise RuntimeError(
            "The old world could not be upgraded:\n\n"
            + "\n".join(lines[-20:])
        )
    if not Path(upgraded_zip).is_file():
        raise RuntimeError("The upgrader did not create its output archive.")


class ConversionCancelled(Exception):
    pass


def install_mod(generated_mod, destination, progress, allow_update=True):
    mods_dir = destination.parent
    if destination.exists() and not allow_update:
        raise FileExistsError(
            f"The mod folder {destination.name} appeared during conversion; "
            "nothing was overwritten. Create the map again to use a numbered name."
        )
    staging = mods_dir / f".mc2ns-stage-{uuid.uuid4().hex}"
    try:
        progress.emit(f"Preparing mod files in {staging.name}...")
        shutil.copytree(generated_mod, staging)

        if not destination.exists():
            staging.replace(destination)
            progress.emit(f"Installed {destination.name}.")
            return

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backup = BACKUP_DIR / (
            f"{destination.name}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
        )
        progress.emit(f"Creating a backup at {backup}...")
        shutil.copytree(destination, backup)

        previous = mods_dir / f".mc2ns-old-{uuid.uuid4().hex}"
        destination.replace(previous)
        try:
            staging.replace(destination)
        except Exception:
            previous.replace(destination)
            raise

        shutil.rmtree(previous)
        try:
            discard_temporary_backup(backup)
        except OSError as error:
            progress.emit(
                f"Could not remove temporary backup at {backup}: {error}"
            )
        progress.emit(f"Updated {destination.name}.")
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise


class ConversionWorker(QThread):
    progress = Signal(str)
    progress_updated = Signal(int, str)
    completed = Signal(str, str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        world_path,
        mods_dir,
        modes,
        interactions_enabled,
        *,
        map_name=None,
        target_map_name=None,
        mod_name=None,
        display_name=None,
        pilot_spawn_seed=None,
        titan_spawn_seed=None,
        numeric_id=None,
        battery_count=2,
        battery_seed=None,
        ctf_seed=None,
        cp_seed=None,
        npc_seed=None,
        bank_seed=None,
        frontier_defense_seed=None,
        recast_executable=None,
        texture_pack_path=None,
        loadscreen_image=None,
        thumbnail_image=None,
        thumbnail_test_method=None,
        artwork_mods_dir=None,
        runtime_mods_dir=None,
        selection_bounds=None,
        selection_anchor=None,
        selection_spawns=None,
        selection_roofs=None,
        map_scale_percent=DEFAULT_MAP_SCALE_PERCENT,
        world_archive_path=None,
        diagnostic_log_path=None,
    ):
        super().__init__()
        self.world_path = Path(world_path)
        self.world_archive_path = (
            Path(world_archive_path) if world_archive_path else None
        )
        self.diagnostic_log_path = diagnostic_log_path
        self.mods_dir = Path(mods_dir)
        self.modes = list(modes)
        self.interactions_enabled = bool(interactions_enabled)
        if (
            type(map_scale_percent) is not int
            or not MIN_MAP_SCALE_PERCENT
            <= map_scale_percent
            <= MAX_MAP_SCALE_PERCENT
        ):
            raise ValueError(
                "Map scale must be a whole percentage between "
                f"{MIN_MAP_SCALE_PERCENT} and {MAX_MAP_SCALE_PERCENT}."
            )
        self.map_scale_percent = map_scale_percent
        self.selection_bounds = normalize_selection_bounds(selection_bounds)
        if self.selection_bounds is not None:
            try:
                self.selection_anchor = tuple(
                    int(str(value).strip(), 10) for value in selection_anchor
                )
                self.selection_spawns = tuple(
                    tuple(int(str(value).strip(), 10) for value in point)
                    for point in selection_spawns
                )
            except (TypeError, ValueError) as error:
                raise ValueError(
                    "Analyze the selected import range before conversion."
                ) from error
            if (
                len(self.selection_anchor) != 3
                or len(self.selection_spawns) != 2
                or any(len(point) != 2 for point in self.selection_spawns)
            ):
                raise ValueError(
                    "The analyzed import range has invalid map spawn coordinates."
                )
            if isinstance(selection_roofs, (str, bytes)):
                raise ValueError(
                    "The analyzed import range has invalid glass roof rules."
                )
            self.selection_roofs = list(selection_roofs or [])
            if any(not isinstance(rule, str) for rule in self.selection_roofs):
                raise ValueError("The analyzed import range has invalid glass roof rules.")
        else:
            self.selection_anchor = None
            self.selection_spawns = None
            self.selection_roofs = []
        self.map_name = map_name
        self.target_map_name = target_map_name
        self.mod_name = mod_name
        self.display_name = display_name or self.world_path.name
        self.pilot_spawn_seed = pilot_spawn_seed
        self.titan_spawn_seed = titan_spawn_seed
        self.numeric_id = numeric_id
        self.battery_count = (
            int(battery_count)
            if set(self.modes) & BATTERY_MODE_ALIASES else 0
        )
        self.battery_seed = (
            int(battery_seed)
            if battery_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
        )
        self.ctf_seed = (
            int(ctf_seed)
            if ctf_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
        )
        self.cp_seed = cp_seed
        self.npc_seed = (
            int(npc_seed)
            if npc_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
            if set(self.modes) & AI_NAV_MODES else None
        )
        self.frontier_defense_seed = (
            int(frontier_defense_seed)
            if frontier_defense_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
            if set(self.modes) & FD_MODE_ALIASES else None
        )
        self.frontier_defense_warning = None
        self.bank_seed = (
            int(bank_seed)
            if bank_seed is not None
            else random.SystemRandom().randint(0, 2**31 - 1)
            if "at" in self.modes else None
        )
        self.recast_executable = recast_executable
        self.texture_pack_path = (
            Path(texture_pack_path).expanduser().resolve()
            if texture_pack_path else None
        )
        if self.texture_pack_path is not None and not self.texture_pack_path.is_file():
            raise ValueError(
                f"The selected Minecraft texture pack does not exist: "
                f"{self.texture_pack_path}"
            )
        self.loadscreen_image = Path(loadscreen_image) if loadscreen_image else None
        self.thumbnail_image = Path(thumbnail_image) if thumbnail_image else None
        self.preserve_disabled_loadscreen = False
        self.preserve_disabled_minimap = False
        if self.map_name and self.mod_name:
            existing_mod = self.mods_dir / self.mod_name
            if self.loadscreen_image is None:
                self.preserve_disabled_loadscreen = (
                    existing_mod
                    / "paks"
                    / f"{self.map_name}_loadscreen.rpak.disabled"
                ).is_file()
            existing_manifest = existing_mod / "mod.json"
            if existing_manifest.is_file():
                try:
                    existing_metadata = json.loads(
                        existing_manifest.read_text(encoding="utf-8")
                    )
                except (OSError, UnicodeError, json.JSONDecodeError) as error:
                    raise ValueError(
                        f"Could not inspect the existing map manifest: "
                        f"{existing_manifest}"
                    ) from error
                if not isinstance(existing_metadata, dict):
                    raise ValueError(
                        f"The existing map manifest must be an object: "
                        f"{existing_manifest}"
                    )
                existing_scripts = existing_metadata.get("Scripts", [])
                if not isinstance(existing_scripts, list):
                    raise ValueError(
                        f"The existing map manifest Scripts entry must be "
                        f"an array: {existing_manifest}"
                    )
                minimap_script = (
                    f"mp/levels/cl_mc2ns_minimap_{self.map_name}.nut"
                )
                self.preserve_disabled_minimap = not any(
                    isinstance(script, dict)
                    and script.get("Path") == minimap_script
                    for script in existing_scripts
                )
        if thumbnail_test_method is not None:
            try:
                thumbnail_test_method = int(thumbnail_test_method)
            except (TypeError, ValueError) as error:
                raise ValueError("The map preview test method must be between 1 and 5.") from error
            if thumbnail_test_method not in range(1, 6):
                raise ValueError("The map preview test method must be between 1 and 5.")
        self.thumbnail_test_method = thumbnail_test_method
        self.artwork_mods_dir = Path(artwork_mods_dir or mods_dir)
        self.runtime_mods_dir = Path(runtime_mods_dir or mods_dir)
        self._cancel_requested = threading.Event()
        self._process_lock = threading.Lock()
        self._active_process = None
        self._install_started = False

    def run(self):
        try:
            append_diagnostic_log(
                self.diagnostic_log_path,
                "Map preparation worker started: "
                f"modes={self.modes}, bounds={self.selection_bounds}, "
                f"anchor={self.selection_anchor}, spawns={self.selection_spawns}, "
                f"map_scale_percent={self.map_scale_percent}.",
            )
            self.convert()
        except ConversionCancelled:
            append_diagnostic_log(
                self.diagnostic_log_path,
                "Map preparation was cancelled.",
            )
            self.cancelled.emit()
        except Exception as error:
            append_diagnostic_exception(
                self.diagnostic_log_path,
                "Map preparation failed",
                error,
            )
            self.failed.emit(str(error))

    @property
    def can_cancel(self):
        with self._process_lock:
            return not self._install_started and not self._cancel_requested.is_set()

    def cancel(self):
        with self._process_lock:
            if self._install_started:
                return False
            self._cancel_requested.set()
            process = self._active_process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                if process.poll() is None:
                    raise
        return True

    def _track_process(self, process):
        with self._process_lock:
            self._active_process = process
            terminate = (
                process is not None
                and self._cancel_requested.is_set()
                and not self._install_started
            )
        if terminate and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                if process.poll() is None:
                    raise

    def _check_cancelled(self):
        if self._cancel_requested.is_set():
            raise ConversionCancelled("The map build was cancelled.")

    def _begin_install(self):
        with self._process_lock:
            if self._cancel_requested.is_set():
                raise ConversionCancelled("The map build was cancelled.")
            self._install_started = True

    def convert(self):
        self._check_cancelled()
        self.progress_updated.emit(0, "Validating conversion settings")
        if not self.modes:
            raise ValueError("Select at least one game mode.")
        unsupported_modes = set(self.modes) - set(ALL_MODES)
        if unsupported_modes:
            raise ValueError(
                "Unsupported game mode selection: "
                + ", ".join(sorted(unsupported_modes))
            )
        if set(self.modes) & AI_NAV_MODES:
            if not self.recast_executable:
                raise ValueError(
                    "Attrition, Bounty Hunt, and Frontier Defense require a "
                    "Northstar-compatible "
                    "R2Recast batch executable. Set it in Configuration first."
                )
            if not Path(self.recast_executable).expanduser().is_file():
                raise FileNotFoundError(
                    "The configured Recast generator does not exist: "
                    f"{self.recast_executable}"
                )
        if set(self.modes) & FD_MODE_ALIASES:
            if not cartography_utils_mod_enabled(self.runtime_mods_dir):
                raise ValueError(
                    "The Cartography.Utils support mod is disabled in the "
                    "configured Northstar mods folder."
                )
        if not (self.world_path / "level.dat").is_file():
            raise ValueError("The selected source folder does not contain level.dat.")
        if not self.mods_dir.is_dir():
            raise ValueError("The configured Northstar mods folder does not exist.")

        missing = missing_dependencies()
        if missing:
            raise RuntimeError(
                "Required conversion tools are missing:\n"
                + "\n".join(missing)
            )

        interpreter = python_executable()
        if self.map_name:
            if not self.map_name.startswith("mp_"):
                raise ValueError("The existing map identifier is not valid.")
            name = None
            map_name = self.target_map_name or self.map_name
            if (
                not map_name.startswith("mp_")
                or len(map_name) > MAX_MAP_ID_LENGTH
            ):
                raise ValueError(
                    "Map IDs must use the mp_ prefix and be at most 15 "
                    "characters. Rebuild the map to shorten its ID."
                )
            existing_mod = self.mods_dir / (self.mod_name or "")
            existing_manifest = existing_mod / MANIFEST_NAME
            if existing_manifest.is_file():
                existing_data = json.loads(
                    existing_manifest.read_text(encoding="utf-8")
                )
                name = existing_data.get("asset_name")
            if not name:
                name = (
                    map_name.removeprefix("mp_minecraft_")
                    if map_name.startswith("mp_minecraft_")
                    else map_name.removeprefix("mp_")
                )
            generated_mod_name = self.mod_name or (
                "Cartography." + name.title().replace("_", "")
            )
        else:
            identity = unique_map_identity(self.display_name, self.mods_dir)
            if identity["display_name"] != self.display_name:
                self.progress.emit(
                    f"This name is already in use; using "
                    f"'{identity['display_name']}' instead."
                )
            self.display_name = identity["display_name"]
            name = identity["slug"]
            map_name = self.target_map_name or identity["map_name"]
            if (
                not map_name.startswith("mp_")
                or len(map_name) > MAX_MAP_ID_LENGTH
            ):
                raise ValueError(
                    "Map IDs must use the mp_ prefix and be at most 15 "
                    "characters. Rebuild the map to shorten its ID."
                )
            generated_mod_name = identity["mod_name"]

        destination_name = self.mod_name or generated_mod_name
        destination = self.mods_dir / destination_name
        numeric_id = self.numeric_id
        if self.map_name and numeric_id is None:
            manifest_path = destination / MANIFEST_NAME
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                numeric_id = manifest.get("numeric_id")
        if numeric_id is None:
            numeric_id = reserve_map_numeric_id(destination_name)
        if self.map_name and not destination.is_dir():
            raise FileNotFoundError(
                f"The existing mod folder could not be found: {destination}"
            )

        with tempfile.TemporaryDirectory(
            prefix="cartography_",
            dir=str(self.mods_dir.parent),
        ) as temporary:
            temp_dir = Path(temporary)
            world_zip = (
                self.world_archive_path
                if self.world_archive_path is not None
                else temp_dir / "world.zip"
            )
            output = temp_dir / "build"

            self.progress_updated.emit(2, "Preparing Minecraft world")
            if self.world_archive_path is not None:
                if not world_zip.is_file():
                    raise FileNotFoundError(
                        f"The prepared Minecraft archive is missing: {world_zip}"
                    )
                self.progress.emit("Using the analyzed, upgraded Minecraft copy...")
            else:
                self.progress.emit("Reading the Minecraft world...")
                make_world_zip(
                    self.world_path, world_zip, self.selection_bounds
                )
            self._check_cancelled()
            version = detect_data_version(world_zip)
            self.progress_updated.emit(7, "Checking Minecraft version")
            self.progress.emit(
                f"Detected Minecraft {version['name']} "
                f"(DataVersion {version['data_version']})."
            )

            has_legacy_chunks = (
                self.world_archive_path is None
                and version["data_version"] >= 1519
                and has_legacy_block_ids(world_zip, self.selection_bounds)
            )
            if version["data_version"] < 1519 or has_legacy_chunks:
                self.progress_updated.emit(8, "Upgrading old Minecraft world")
                if (
                    self.selection_bounds is not None
                    and self.world_archive_path is None
                ):
                    make_world_zip(
                        self.world_path, world_zip, self.selection_bounds
                    )
                self.upgrade_old_world(interpreter, world_zip, temp_dir)
                self._check_cancelled()
                world_zip = temp_dir / "world-upgraded.zip"
                version = detect_data_version(world_zip)
                self.progress_updated.emit(14, "Preparing map conversion")
            elif version["data_version"] > 3839:
                self.progress.emit(
                    "Newer Minecraft release detected; matching client data "
                    "will be used for conversion."
                )

            self.progress_updated.emit(14, "Selecting Minecraft conversion data")
            converter_jar = resolve_minecraft_client_jar(
                version,
                progress=self.progress.emit,
                check_cancelled=self._check_cancelled,
            )
            self._check_cancelled()

            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join([
                get_project_python_path(),
                env.get("PYTHONPATH", ""),
            ])
            env["PYTHONUNBUFFERED"] = "1"

            self.progress_updated.emit(14, "Preparing test map artwork")
            custom_loadscreen_image = None
            if self.loadscreen_image is not None:
                custom_loadscreen_image = temp_dir / "mc2ns_custom_loadscreen.png"
                normalize_artwork_image(
                    self.loadscreen_image, custom_loadscreen_image, LOADSCREEN_SIZE
                )
                loadscreen_image = custom_loadscreen_image
            elif not self.preserve_disabled_loadscreen:
                loadscreen_image = temp_dir / "mc2ns_default_loadscreen.png"
                normalize_artwork_image(
                    DEFAULT_THUMBNAIL_IMAGE,
                    loadscreen_image,
                    LOADSCREEN_SIZE,
                )
            else:
                loadscreen_image = None
            custom_thumbnail_image = None
            if self.thumbnail_image is not None:
                custom_thumbnail_image = temp_dir / "mc2ns_custom_thumbnail.png"
                normalize_artwork_image(
                    self.thumbnail_image, custom_thumbnail_image, (512, 288)
                )
            elif self.thumbnail_test_method is not None:
                custom_thumbnail_image = temp_dir / "mc2ns_test_thumbnail.png"
                create_test_thumbnail(
                    custom_thumbnail_image, self.thumbnail_test_method
                )
            else:
                custom_thumbnail_image = temp_dir / "mc2ns_default_thumbnail.png"
                normalize_artwork_image(
                    DEFAULT_THUMBNAIL_IMAGE,
                    custom_thumbnail_image,
                    (512, 288),
                )
            loadscreen_template = (
                prepare_loadscreen_template(self.artwork_mods_dir, temp_dir)
                if loadscreen_image is not None else None
            )
            command = [
                interpreter,
                str(CONVERTER),
                "--name", name,
                "--map-id", map_name,
                "--world", str(world_zip),
                "--jar", str(converter_jar),
                "--output", str(output),
                "--remap", str(REMAP),
                "--repak", str(find_repak()),
                "--material-template", str(MATERIAL_TEMPLATE),
                "--material-templates", str(MATERIAL_TEMPLATES),
                "--display-name", self.display_name,
                "--optimized-collision",
                "--map-scale-percent", str(self.map_scale_percent),
                "--luxel-size", "48",
                "--fill-floor-notches",
                "--modes", *ALL_MODES,
            ]
            if self.interactions_enabled:
                command.append("--redstone")
            else:
                command.append("--no-interactions")
            if self.texture_pack_path is not None:
                command.extend([
                    "--texture-pack",
                    str(self.texture_pack_path),
                ])
            if loadscreen_image is not None:
                command.extend([
                    "--loadscreen", str(loadscreen_image),
                    "--loadscreen-template", str(loadscreen_template),
                ])
            if self.preserve_disabled_minimap:
                command.append("--no-minimap-debug-support")
            command.extend([
                "--thumbnail-method",
                str(self.thumbnail_test_method or 3),
            ])
            if self.selection_bounds is not None:
                command.extend([
                    "--bounds",
                    *(str(value) for value in self.selection_bounds),
                    "--anchor",
                    *(str(value) for value in self.selection_anchor),
                    "--spawns",
                    *(
                        str(value)
                        for point in self.selection_spawns
                        for value in point
                    ),
                ])
                for rule in self.selection_roofs:
                    command.extend(["--invisible-block", rule])
            if custom_thumbnail_image is not None:
                command.extend(["--thumbnail", str(custom_thumbnail_image)])
            if self.pilot_spawn_seed is not None:
                command.extend([
                    "--pilot-spawn-seed", str(self.pilot_spawn_seed),
                ])
            if self.titan_spawn_seed is not None:
                command.extend([
                    "--titan-spawn-seed", str(self.titan_spawn_seed),
                ])

            self.progress_updated.emit(15, "Converting blocks and building geometry")
            self.progress.emit("Compiling the map and preparing Northstar assets...")
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                cwd=str(REPO_DIR),
                **hidden_console_options(),
            )
            self._track_process(process)
            output_lines = []
            try:
                for line in process.stdout:
                    self._check_cancelled()
                    message = line.rstrip()
                    if message:
                        update = parse_converter_progress(message)
                        if update is not None:
                            value, phase = update
                            overall_value = min(85, 15 + round(value * 0.7))
                            self.progress_updated.emit(overall_value, phase)
                            self.progress.emit(phase)
                            continue
                        output_lines.append(message)
                        self.progress.emit(message)
                exit_code = process.wait()
                self._check_cancelled()
            finally:
                if process.poll() is None:
                    process.wait()
                self._track_process(None)
            if exit_code:
                raise RuntimeError(
                    "The converter failed:\n\n" + "\n".join(output_lines[-25:])
                )

            self.progress_updated.emit(88, "Planning game-mode spawn sites")
            generated_mod = output / generated_mod_name
            if not all(
                (generated_mod / relative).exists()
                for relative in ("mod.json", "mod", "paks", "vpk")
            ):
                raise RuntimeError(
                    "The conversion finished, but required mod files are missing."
                )
            self._check_cancelled()
            spawn_cache = output / "spawn-candidates.json"
            if not spawn_cache.is_file():
                raise RuntimeError(
                    "The conversion did not create its safe spawn cache."
                )
            shutil.copyfile(
                spawn_cache,
                generated_mod / "mc2ns-spawn-cache.json",
            )
            spawn_data = json.loads(
                spawn_cache.read_text(encoding="utf-8")
            )
            battery_modes = set(self.modes) & BATTERY_MODE_ALIASES
            battery_max_count = 0
            battery_sites = []
            if battery_modes & LTS_MODE_ALIASES:
                battery_max_count, battery_sites = lts_battery_plan(
                    spawn_data,
                    self.battery_count,
                    self.titan_spawn_seed,
                    self.battery_seed,
                )
            if "fra" in battery_modes:
                free_agent_sites = choose_battery_sites(
                    spawn_data["candidates"],
                    self.battery_count,
                    self.battery_seed,
                )
                free_agent_max = len(
                    choose_battery_sites(
                        spawn_data["candidates"], 4, self.battery_seed
                    )
                )
                battery_max_count = (
                    min(battery_max_count, free_agent_max)
                    if battery_modes & LTS_MODE_ALIASES
                    else free_agent_max
                )
                if battery_modes & LTS_MODE_ALIASES:
                    battery_sites = battery_sites[:len(free_agent_sites)]
                else:
                    battery_sites = free_agent_sites
            actual_battery_count = len(battery_sites)
            if actual_battery_count < self.battery_count:
                self.progress.emit(
                    f"Battery count limited to {actual_battery_count}; "
                    f"this map supports up to {battery_max_count} valid sites."
                )
            write_spawn_entities(
                generated_mod,
                map_name,
                spawn_data,
                self.pilot_spawn_seed,
                self.titan_spawn_seed,
                self.battery_seed,
                actual_battery_count,
                self.modes,
                self.ctf_seed,
                self.cp_seed,
                self.npc_seed,
                self.bank_seed,
            )
            self.progress_updated.emit(89, "Finalizing map-specific entities")
            script_path = (
                generated_mod / "mod" / "scripts" / "vscripts" / "mp"
                / "levels" / f"{map_name}.nut"
            )
            set_interaction_state(
                script_path,
                self.interactions_enabled,
                prepared=True,
            )
            if set(self.modes) & FD_MODE_ALIASES:
                self.progress_updated.emit(89, "Preparing Frontier Defense")
                self.frontier_defense_warning = (
                    write_frontier_defense_map_script(
                        generated_mod,
                        map_name,
                        spawn_data,
                        self.modes,
                        self.frontier_defense_seed,
                        runtime_mods_dir=self.runtime_mods_dir,
                    )
                )

            if (
                not self.map_name
                and unique_map_identity(self.display_name, self.mods_dir)["map_name"]
                != map_name
            ):
                raise FileExistsError(
                    "Another map claimed this name during conversion. "
                    "Nothing was overwritten; create the map again to use a numbered name."
                )
            if self.map_name and map_identity_in_use(
                {
                    "mod_name": self.mod_name or "",
                    "map_name": map_name,
                },
                self.mods_dir,
                exclude_mod_name=self.mod_name,
            ):
                raise FileExistsError(
                    "Another map claimed the shortened map ID during conversion. "
                    "Nothing was overwritten; retry the rebuild to choose a unique ID."
                )

            navmesh_generated = bool(set(self.modes) & AI_NAV_MODES)
            if navmesh_generated:
                self._check_cancelled()
                self.progress_updated.emit(
                    90, "Building NPC navigation meshes"
                )
                self.progress.emit(
                    "Generating native Attrition, Bounty Hunt, and "
                    "Frontier Defense navigation..."
                )
                build_navigation_meshes(
                    self.recast_executable,
                    output / "geometry.json",
                    map_name,
                    generated_mod,
                    progress=self.progress.emit,
                    process_started=self._track_process,
                    check_cancelled=self._check_cancelled,
                )
                readme_path = generated_mod / "README.md"
                if readme_path.is_file():
                    readme = readme_path.read_text(encoding="utf-8")
                    readme += (
                        "\n\nAttrition and Bounty Hunt use native NPC spawn "
                        "entities, two regenerable deposit banks, generated "
                        "node entities, and four Recast navigation meshes. "
                        "Attrition, Bounty Hunt, and Frontier Defense generate "
                        "a native .ain graph "
                        "automatically the first time the map is loaded in "
                        "an enabled AI mode. That initial load may restart the "
                        "map; later launches reuse the graph. "
                        "Frontier Defense uses the Cartography.Utils runtime "
                        "mod. Generated navigation still requires in-game "
                        "verification.\n"
                    )
                    readme_path.write_text(readme, encoding="utf-8")

            mod_json = generated_mod / "mod.json"
            mod_metadata = json.loads(mod_json.read_text(encoding="utf-8"))
            mod_metadata["Name"] = destination_name
            mod_json.write_text(
                json.dumps(mod_metadata, indent=2), encoding="utf-8"
            )
            write_private_match_support(
                generated_mod,
                map_name,
                self.modes,
            )
            artwork_dir = generated_mod / "mc2ns-artwork"
            if custom_loadscreen_image is not None:
                artwork_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(
                    custom_loadscreen_image, artwork_dir / "loadscreen.png"
                )
            if custom_thumbnail_image is not None:
                artwork_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(
                    custom_thumbnail_image, artwork_dir / "thumbnail.png"
                )

            manifest = {
                "schema_version": 1,
                "display_name": self.display_name,
                "map_name": map_name,
                "asset_name": name,
                "mod_name": destination_name,
                "numeric_id": numeric_id,
                "source_world_path": str(self.world_path),
                "map_scale_percent": self.map_scale_percent,
                "map_scale_version": MAP_SCALE_FORMAT_VERSION,
                "selection_bounds": self.selection_bounds,
                "selection_anchor": self.selection_anchor,
                "selection_spawns": self.selection_spawns,
                "selection_roofs": self.selection_roofs,
                "modes": self.modes,
                "prepared_modes": prepared_mode_aliases(navmesh_generated),
                "navmesh_generated": navmesh_generated,
                "ain_generated": False,
                "interactions_enabled": self.interactions_enabled,
                "settings_mode": "easy",
                "prepared_interactions": self.interactions_enabled,
                "pilot_spawn_seed": self.pilot_spawn_seed,
                "titan_spawn_seed": self.titan_spawn_seed,
                "battery_seed": self.battery_seed,
                "ctf_seed": self.ctf_seed,
                "manual_ctf_flag_spawns": [],
                "manual_locations": {
                    "hardpoints": [],
                    "bounty_banks": [],
                    "live_fire_flag": [],
                    "frontier_defense_harvester": [],
                    "frontier_defense_bank": [],
                    "initial_spawn_set_team_a": [],
                    "initial_spawn_set_team_b": [],
                    "lts_batteries": [],
                },
                "cp_seed": self.cp_seed,
                "npc_seed": self.npc_seed,
                "bank_seed": self.bank_seed,
                "frontier_defense_seed": self.frontier_defense_seed,
                "artwork": {
                    "loadscreen": (
                        "mc2ns-artwork/loadscreen.png"
                        if custom_loadscreen_image is not None else None
                    ),
                    "thumbnail": (
                        "mc2ns-artwork/thumbnail.png"
                        if custom_thumbnail_image is not None else None
                    ),
                    "preview_test_method": self.thumbnail_test_method,
                },
                "battery_count": actual_battery_count,
                "battery_max_count": battery_max_count,
                "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            manifest_file = generated_mod / MANIFEST_NAME
            manifest_file.write_text(
                json.dumps(manifest, indent=2), encoding="utf-8"
            )

            self._begin_install()
            self.progress_updated.emit(95, "Installing map in Northstar")
            self.progress.emit("Installing the mod...")
            install_mod(
                generated_mod,
                destination,
                self.progress,
                allow_update=bool(self.map_name),
            )
            self.progress_updated.emit(100, "Conversion complete")
            self.completed.emit(str(destination), map_name)

    def upgrade_old_world(self, interpreter, world_zip, temp_dir):
        self._check_cancelled()
        self.progress.emit("Upgrading a working copy of this old Minecraft world...")
        upgraded_zip = temp_dir / "world-upgraded.zip"
        upgrade_world_archive(
            interpreter,
            world_zip,
            upgraded_zip,
            progress=self.progress.emit,
            process_started=self._track_process,
            check_cancelled=self._check_cancelled,
        )


class MinimapPreviewWorker(QThread):
    progress = Signal(str)
    progress_updated = Signal(int, str)
    completed = Signal(str, str)
    failed = Signal(str)
    dialog_title = "Generating Minimap Preview"
    failure_title = "Minimap Generation Failed"
    completion_title = "Minimap Preview Ready"

    def __init__(self, world_path):
        super().__init__()
        self.world_path = Path(world_path)
        self.image_path = self.world_path / "mc2ns_minimap_preview.png"
        self.completion_message = (
            f"The minimap image was saved to:\n{self.image_path}"
        )

    def run(self):
        try:
            if not (self.world_path / "level.dat").is_file():
                raise ValueError(
                    "The selected folder does not contain level.dat."
                )
            self.progress_updated.emit(5, "Preparing Minecraft world")
            with tempfile.TemporaryDirectory(
                prefix="mc2ns_minimap_preview_"
            ) as temporary:
                temporary = Path(temporary)
                world_archive = temporary / "world.zip"
                self.progress.emit("Reading the selected Minecraft world...")
                make_world_zip(self.world_path, world_archive)
                self.progress_updated.emit(
                    45, "Reading blocks for minimap generation"
                )
                staged_image = temporary / "mc2ns_minimap_preview.png"
                environment = os.environ.copy()
                environment["PYTHONPATH"] = os.pathsep.join(
                    filter(
                        None,
                        (
                            get_project_python_path(),
                            environment.get("PYTHONPATH", ""),
                        ),
                    )
                )
                environment["PYTHONUNBUFFERED"] = "1"
                command = [
                    python_executable(),
                    str(
                        REPO_DIR
                        / "tools"
                        / "respawn"
                        / "build_minimap_preview.py"
                    ),
                    "--world",
                    str(world_archive),
                    "--output",
                    str(staged_image),
                ]
                result = subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=str(REPO_DIR),
                    env=environment,
                    **hidden_console_options(),
                )
                if result.returncode:
                    raise RuntimeError(
                        "Could not generate the minimap preview:\n"
                        + result.stdout[-3000:]
                    )
                if not staged_image.is_file():
                    raise RuntimeError(
                        "The minimap generator did not create its output image."
                    )
                shutil.copyfile(staged_image, self.image_path)
            self.progress_updated.emit(100, "Opening minimap preview")
            self.completed.emit(str(self.image_path), self.world_path.name)
        except Exception as error:
            self.failed.emit(str(error))


class MapSettingsWorker(QThread):
    progress = Signal(str)
    progress_updated = Signal(int, str)
    completed = Signal(str, str)
    failed = Signal(str)
    cancelled = Signal()
    dialog_title = "Saving Map Settings"
    cancel_button_text = "Cancel Save"
    cancel_confirmation_title = "Cancel Map Save"
    cancel_confirmation_message = (
        "Are you sure you want to cancel saving these settings? "
        "The installed map will remain unchanged."
    )
    cancel_error_title = "Could Not Cancel Save"
    cancelled_title = "Map Save Cancelled"
    cancelled_message = (
        "Saving was cancelled. The installed map was not changed."
    )

    def __init__(
        self,
        entry,
        mods_dir,
        modes,
        interactions_enabled,
        pilot_spawn_seed,
        titan_spawn_seed,
        regenerate_pilots,
        regenerate_titans,
        regenerate_batteries=False,
        battery_count=0,
        battery_seed=None,
        regenerate_ctf_flags=False,
        regenerate_hardpoints=False,
        ctf_seed=None,
        cp_seed=None,
        loadscreen_image=None,
        thumbnail_image=None,
        reset_loadscreen=False,
        reset_thumbnail=False,
        regenerate_banks=False,
        npc_seed=None,
        bank_seed=None,
        regenerate_npc_droppods=False,
        install_destination=None,
        install_numeric_id=None,
        pending_ai_modes=None,
        create_backup=True,
        artwork_mods_dir=None,
        regenerate_frontier_defense=False,
        frontier_defense_seed=None,
        runtime_mods_dir=None,
        thumbnail_test_method=None,
        force_thumbnail_rebuild=False,
        manual_ctf_flag_spawns=None,
        manual_locations=None,
        display_name=None,
        settings_mode=None,
    ):
        super().__init__()
        self.entry = dict(entry)
        self.mods_dir = Path(mods_dir)
        self.modes = list(modes)
        self.interactions_enabled = bool(interactions_enabled)
        self.pilot_spawn_seed = pilot_spawn_seed
        self.titan_spawn_seed = titan_spawn_seed
        self.regenerate_pilots = bool(regenerate_pilots)
        self.regenerate_titans = bool(regenerate_titans)
        self.regenerate_batteries = bool(regenerate_batteries)
        self.battery_count = int(battery_count)
        self.battery_seed = battery_seed
        self.regenerate_ctf_flags = bool(regenerate_ctf_flags)
        self.regenerate_hardpoints = bool(regenerate_hardpoints)
        self.ctf_seed = ctf_seed
        self.cp_seed = cp_seed
        self.loadscreen_image = Path(loadscreen_image) if loadscreen_image else None
        self.thumbnail_image = Path(thumbnail_image) if thumbnail_image else None
        self.reset_loadscreen = bool(reset_loadscreen)
        self.reset_thumbnail = bool(reset_thumbnail)
        self.regenerate_banks = bool(regenerate_banks)
        self.npc_seed = npc_seed
        self.bank_seed = bank_seed
        self.regenerate_npc_droppods = bool(regenerate_npc_droppods)
        self.regenerate_frontier_defense = bool(
            regenerate_frontier_defense
        )
        self.frontier_defense_seed = frontier_defense_seed
        self.runtime_mods_dir = Path(runtime_mods_dir or mods_dir)
        self.frontier_defense_warning = None
        self.install_destination = (
            Path(install_destination) if install_destination else None
        )
        self._cancel_lock = threading.Lock()
        self._cancel_requested = threading.Event()
        self._can_cancel = self.install_destination is None
        self.install_numeric_id = install_numeric_id
        self.pending_ai_modes = list(pending_ai_modes or ())
        self.create_backup = bool(create_backup)
        self.artwork_mods_dir = Path(
            artwork_mods_dir or mods_dir
        )
        if thumbnail_test_method is None:
            artwork = self.entry.get("artwork")
            thumbnail_test_method = (
                artwork.get("preview_test_method")
                if isinstance(artwork, dict) else None
            )
        self.thumbnail_test_method = (
            thumbnail_test_method
            if type(thumbnail_test_method) is int
            and thumbnail_test_method in range(1, 6)
            else None
        )
        self.thumbnail_build_method = (
            self.thumbnail_test_method
            if self.thumbnail_test_method in (1, 2)
            else 3
        )
        self.force_thumbnail_rebuild = bool(force_thumbnail_rebuild)
        self.manual_ctf_flag_spawns = manual_ctf_flag_spawns
        self.manual_locations = manual_locations
        self.display_name = display_name
        self.settings_mode = settings_mode
        if self.install_destination:
            self.dialog_title = "Installing Prepared Map"
            self.cancel_button_text = "Cancel Build"

    @property
    def can_cancel(self):
        with self._cancel_lock:
            return self._can_cancel and not self._cancel_requested.is_set()

    def cancel(self):
        with self._cancel_lock:
            if not self._can_cancel or self._cancel_requested.is_set():
                return False
            self._cancel_requested.set()
            return True

    def check_cancelled(self):
        if self._cancel_requested.is_set():
            raise SettingsUpdateCancelled()

    def begin_commit(self):
        with self._cancel_lock:
            self.check_cancelled()
            self._can_cancel = False
        self.progress_updated.emit(95, "Finalizing map settings")

    def run(self):
        try:
            self.progress_updated.emit(5, "Preparing map settings")
            frontier_defense_warnings = []
            with tempfile.TemporaryDirectory(prefix="mc2ns_artwork_") as temporary:
                map_name = self.entry["map_name"]
                paks_dir = Path(self.entry["mod_path"]) / "paks"
                artwork_record = self.entry.get("artwork")
                preserve_existing_artwork = (
                    not self.force_thumbnail_rebuild
                    and self.loadscreen_image is None
                    and self.thumbnail_image is None
                    and not self.reset_loadscreen
                    and not self.reset_thumbnail
                    and (paks_dir / f"{map_name}_loadscreen.rpak").is_file()
                    and (
                        (paks_dir / f"{map_name}_lobby.rpak").is_file()
                        or (paks_dir / f"{map_name}_patch.rpak").is_file()
                        or (
                            isinstance(artwork_record, dict)
                            and artwork_record.get("preview_test_method") == 5
                        )
                    )
                )
                if preserve_existing_artwork:
                    loadscreen_rpak = None
                    thumbnail_rpak = None
                    stored_loadscreen = None
                    stored_thumbnail = None
                else:
                    (
                        loadscreen_rpak,
                        thumbnail_rpak,
                        stored_loadscreen,
                        stored_thumbnail,
                    ) = self.prepare_artwork(temporary)
                destination = apply_map_settings(
                    self.entry,
                    self.mods_dir,
                    self.modes,
                    self.interactions_enabled,
                    self.pilot_spawn_seed,
                    self.titan_spawn_seed,
                    self.regenerate_pilots,
                    self.regenerate_titans,
                    self.progress,
                    self.regenerate_batteries,
                    self.battery_count,
                    self.battery_seed,
                    self.regenerate_ctf_flags,
                    self.regenerate_hardpoints,
                    self.ctf_seed,
                    self.cp_seed,
                    loadscreen_rpak,
                    stored_loadscreen,
                    stored_thumbnail,
                    self.reset_loadscreen,
                    self.reset_thumbnail,
                    self.regenerate_banks,
                    self.npc_seed,
                    self.bank_seed,
                    self.regenerate_npc_droppods,
                    self.create_backup,
                    thumbnail_rpak=thumbnail_rpak,
                    thumbnail_postload=self.thumbnail_build_method == 3,
                    pending_ai_modes=self.pending_ai_modes,
                    cancel_check=self.check_cancelled,
                    before_commit=self.begin_commit,
                    regenerate_frontier_defense=(
                        self.regenerate_frontier_defense
                    ),
                    frontier_defense_seed=self.frontier_defense_seed,
                    frontier_defense_warning_sink=(
                        frontier_defense_warnings
                    ),
                    runtime_mods_dir=self.runtime_mods_dir,
                    thumbnail_test_method=(
                        self.thumbnail_build_method
                        if thumbnail_rpak is not None else None
                    ),
                    manual_ctf_flag_spawns=self.manual_ctf_flag_spawns,
                    manual_locations=self.manual_locations,
                    display_name=self.display_name,
                    settings_mode=self.settings_mode,
                )
            self.frontier_defense_warning = "\n".join(
                frontier_defense_warnings
            ) or None
            if self.install_destination:
                if (
                    not isinstance(self.install_numeric_id, int)
                    or self.install_numeric_id < 1
                ):
                    raise ValueError("A valid numeric map ID is required for installation.")
                if set(self.pending_ai_modes) - AI_NAV_MODES:
                    raise ValueError("Only AI modes may be marked as pending.")
                manifest_path = Path(destination) / MANIFEST_NAME
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("map_name") != self.entry["map_name"]:
                    raise ValueError("The prepared map record changed unexpectedly.")
                manifest["numeric_id"] = self.install_numeric_id
                if self.pending_ai_modes:
                    manifest["pending_ai_modes"] = self.pending_ai_modes
                else:
                    manifest.pop("pending_ai_modes", None)
                manifest_path.write_text(
                    json.dumps(manifest, indent=2), encoding="utf-8"
                )
                self.progress_updated.emit(95, "Installing the prepared map")
                install_mod(
                    destination,
                    self.install_destination,
                    self.progress,
                    allow_update=False,
                )
                destination = str(self.install_destination)
            self.progress_updated.emit(100, "Map settings saved")
            self.completed.emit(destination, self.entry["map_name"])
        except SettingsUpdateCancelled:
            self.cancelled.emit()
        except Exception as error:
            self.failed.emit(str(error))

    def prepare_artwork(self, temporary):
        map_name = self.entry["map_name"]
        mod_path = Path(self.entry["mod_path"])
        paks_dir = mod_path / "paks"
        loadscreen_pak = paks_dir / f"{map_name}_loadscreen.rpak"
        thumbnail_pak = paks_dir / f"{map_name}_lobby.rpak"
        aliases_path = paks_dir / "rpak.json"
        artwork_dir = mod_path / "mc2ns-artwork"
        stored_loadscreen = artwork_dir / "loadscreen.png"
        stored_thumbnail = artwork_dir / "thumbnail.png"
        has_loadscreen_alias = False
        thumbnail_postloaded = False
        if aliases_path.is_file():
            rpak_config = json.loads(aliases_path.read_text(encoding="utf-8"))
            if not isinstance(rpak_config, dict):
                raise ValueError("The map's RPAK configuration must be an object.")
            aliases = rpak_config.get("Aliases", {})
            if not isinstance(aliases, dict):
                raise ValueError("The map's RPAK aliases entry must be an object.")
            has_loadscreen_alias = (
                f"{map_name}_loadscreen.rpak" in aliases
            )
            postload = rpak_config.get("Postload", {})
            if not isinstance(postload, dict):
                raise ValueError("The map's RPAK postload entry must be an object.")
            thumbnail_postloaded = postload.get(thumbnail_pak.name) == "common.rpak"
        if (
            loadscreen_pak.is_file()
            and thumbnail_pak.is_file()
            and thumbnail_postloaded
            and not has_loadscreen_alias
            and self.loadscreen_image is None
            and self.thumbnail_image is None
            and not self.reset_loadscreen
            and not self.reset_thumbnail
            and not self.force_thumbnail_rebuild
        ):
            return None, None, None, None

        temp_dir = Path(temporary)
        need_loadscreen = (
            self.loadscreen_image is None
            and not self.reset_loadscreen
            and not stored_loadscreen.is_file()
        )
        need_thumbnail = (
            self.thumbnail_image is None
            and not self.reset_thumbnail
            and not stored_thumbnail.is_file()
            and not thumbnail_pak.is_file()
        )
        recovered = {}
        if (
            loadscreen_pak.is_file()
            and not has_loadscreen_alias
            and (need_loadscreen or need_thumbnail)
        ):
            names = {}
            if need_loadscreen:
                names[f"loadscreens/{map_name}_widescreen"] = "loadscreen"
            if need_thumbnail:
                names[f"loadscreens/{map_name}_lobby"] = "thumbnail"
            try:
                recovered = recover_legacy_artwork(loadscreen_pak, temp_dir, names)
            except (OSError, ValueError, struct.error, IndexError) as error:
                raise ValueError(
                    "Could not recover this older map's artwork. Select the "
                    "loading screen and thumbnail again, or rebuild the map."
                ) from error
            if need_loadscreen and "loadscreen" not in recovered:
                raise ValueError(
                    "This older map has no recoverable loading screen. Select "
                    "the loading screen again or rebuild the map."
                )

        if self.loadscreen_image is not None:
            loadscreen_image = temp_dir / "loadscreen.png"
            normalize_artwork_image(
                self.loadscreen_image, loadscreen_image, LOADSCREEN_SIZE
            )
            custom_loadscreen = loadscreen_image
        elif not self.reset_loadscreen and stored_loadscreen.is_file():
            loadscreen_image = temp_dir / "loadscreen.png"
            normalize_artwork_image(
                stored_loadscreen, loadscreen_image, LOADSCREEN_SIZE
            )
            custom_loadscreen = None
        elif "loadscreen" in recovered:
            loadscreen_image = recovered["loadscreen"]
            custom_loadscreen = loadscreen_image
        else:
            loadscreen_image = temp_dir / "loadscreen.png"
            normalize_artwork_image(
                DEFAULT_THUMBNAIL_IMAGE,
                loadscreen_image,
                LOADSCREEN_SIZE,
            )
            custom_loadscreen = None

        custom_thumbnail = None
        if self.thumbnail_image is not None:
            thumbnail_image = temp_dir / "thumbnail.png"
            normalize_artwork_image(
                self.thumbnail_image, thumbnail_image, (512, 288)
            )
            custom_thumbnail = thumbnail_image
        elif not self.reset_thumbnail and stored_thumbnail.is_file():
            thumbnail_image = temp_dir / "thumbnail.png"
            normalize_artwork_image(
                stored_thumbnail, thumbnail_image, (512, 288)
            )
        elif "thumbnail" in recovered:
            thumbnail_image = recovered["thumbnail"]
            custom_thumbnail = thumbnail_image
        else:
            thumbnail_image = temp_dir / "thumbnail.png"
            normalize_artwork_image(
                DEFAULT_THUMBNAIL_IMAGE,
                thumbnail_image,
                (512, 288),
            )

        template = prepare_loadscreen_template(
            self.artwork_mods_dir, temp_dir
        )
        repak = find_repak()
        if repak is None:
            raise FileNotFoundError("The RePak executable could not be found.")
        output = temp_dir / f"{map_name}_loadscreen.rpak"
        thumbnail_output = temp_dir / f"{map_name}_lobby.rpak"
        command = [
            python_executable(),
            str(REPO_DIR / "tools" / "respawn" / "build_map_artwork.py"),
            "--level", map_name,
            "--loadscreen", str(loadscreen_image),
            "--template", str(template),
            "--repak", str(repak),
            "--output", str(output),
            "--thumbnail-output", str(thumbnail_output),
            "--thumbnail-method",
            str(self.thumbnail_build_method),
        ]
        if thumbnail_image is not None:
            command.extend(["--thumbnail", str(thumbnail_image)])
        self.progress_updated.emit(35, "Building loading screen and thumbnail")
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **hidden_console_options(),
        )
        if result.returncode:
            raise RuntimeError(
                "Could not build the map loading screen:\n"
                + result.stdout[-2000:]
            )
        if not output.is_file() or not thumbnail_output.is_file():
            raise RuntimeError("The artwork builder did not create both RPAK outputs.")

        return (
            output,
            thumbnail_output,
            custom_loadscreen,
            custom_thumbnail,
        )
