import gzip
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from core import REPO_DIR

sys.path.insert(0, str(REPO_DIR / "tools" / "respawn"))

from build_minecraft_ports_optimized import (
    detect_build,
    glass_roof_rules_from_layer_counts,
)
from minecraft_world import chunks, read_nbt, sections


VERSION_BASELINE = 3839


def uses_release_specific_assets(version_name, data_version):
    if int(data_version) > VERSION_BASELINE:
        return True

    version_id = str(version_name or "").strip()
    if version_id.casefold().startswith("minecraft "):
        version_id = version_id[len("minecraft "):].strip()

    release = re.match(r"^(\d+)\.\d+", version_id)
    if release and int(release.group(1)) >= 24:
        return True

    snapshot = re.match(r"^(\d{2,4})w\d{2}[a-z]", version_id, re.IGNORECASE)
    return bool(snapshot and int(snapshot.group(1)) >= 24)


def _log(log, message):
    if log is not None:
        log(message)


def parse_selection_bounds(values):
    if values is None:
        return None
    try:
        raw_values = tuple(values)
    except TypeError as error:
        raise ValueError("Enter six integer coordinates for the import range.") from error
    if len(raw_values) != 6:
        raise ValueError("Enter six integer coordinates for the import range.")
    if all(value is None or not str(value).strip() for value in raw_values):
        return None
    if any(value is None or not str(value).strip() for value in raw_values):
        raise ValueError(
            "Fill all six coordinates, or leave all six blank to import the full map."
        )
    try:
        bounds = tuple(int(str(value).strip(), 10) for value in raw_values)
    except ValueError as error:
        raise ValueError("Import range coordinates must be whole numbers.") from error
    lower = tuple(min(bounds[axis], bounds[axis + 3]) for axis in range(3))
    upper = tuple(max(bounds[axis], bounds[axis + 3]) for axis in range(3))
    return lower + upper


normalize_selection_bounds = parse_selection_bounds


def has_legacy_block_ids(world_archive, bounds=None):
    bounds = normalize_selection_bounds(bounds)
    for chunk, _version in chunks(world_archive, bounds):
        for section in chunk.get("sections", chunk.get("Sections", [])):
            section_y = int(section.get("Y", 0))
            if bounds and not bounds[1] - 15 <= section_y * 16 <= bounds[4]:
                continue
            block_states = section.get("block_states", {})
            palette = (
                block_states.get("palette", [])
                if isinstance(block_states, dict) else []
            )
            if not palette:
                palette = section.get("Palette", [])
            if "Blocks" in section and not palette:
                return True
    return False


def _region_file_overlaps_bounds(file, bounds):
    if bounds is None or file.parent.name != "region" or file.suffix not in {
        ".mca",
        ".mcr",
    }:
        return True
    parts = file.stem.split(".")
    if len(parts) != 3 or parts[0] != "r":
        return True
    try:
        region_x, region_z = (int(value) for value in parts[1:])
    except ValueError:
        return True
    min_x, max_x = region_x * 512, region_x * 512 + 511
    min_z, max_z = region_z * 512, region_z * 512 + 511
    return (
        min_x <= bounds[3]
        and max_x >= bounds[0]
        and min_z <= bounds[5]
        and max_z >= bounds[2]
    )


def _chunk_overlaps_bounds(chunk_x, chunk_z, bounds):
    block_x = chunk_x * 16
    block_z = chunk_z * 16
    return (
        block_x <= bounds[3]
        and block_x + 15 >= bounds[0]
        and block_z <= bounds[5]
        and block_z + 15 >= bounds[2]
    )


def _crop_region_data(data, region_x, region_z, bounds):
    if len(data) < 8192:
        raise ValueError("A Minecraft region file has a truncated header.")
    cropped = bytearray(8192)
    next_sector = 2
    kept_chunks = 0
    for index in range(1024):
        entry = data[index * 4:index * 4 + 4]
        sector_offset = int.from_bytes(entry[:3], "big")
        if not sector_offset:
            continue
        chunk_x = region_x * 32 + index % 32
        chunk_z = region_z * 32 + index // 32
        if not _chunk_overlaps_bounds(chunk_x, chunk_z, bounds):
            continue
        chunk_offset = sector_offset * 4096
        if chunk_offset < 8192 or chunk_offset + 4 > len(data):
            raise ValueError(
                f"Chunk ({chunk_x}, {chunk_z}) has an invalid region offset."
            )
        chunk_length = int.from_bytes(
            data[chunk_offset:chunk_offset + 4], "big"
        )
        chunk_end = chunk_offset + 4 + chunk_length
        if chunk_length < 1 or chunk_end > len(data):
            raise ValueError(
                f"Chunk ({chunk_x}, {chunk_z}) has an invalid region length."
            )
        chunk_record = data[chunk_offset:chunk_end]
        sector_count = (len(chunk_record) + 4095) // 4096
        if sector_count > 255:
            raise ValueError(
                f"Chunk ({chunk_x}, {chunk_z}) exceeds the region sector limit."
            )
        new_offset = next_sector
        cropped.extend(chunk_record)
        cropped.extend(b"\x00" * (sector_count * 4096 - len(chunk_record)))
        cropped[index * 4:index * 4 + 4] = (
            new_offset.to_bytes(3, "big") + bytes((sector_count,))
        )
        cropped[4096 + index * 4:4096 + index * 4 + 4] = (
            data[4096 + index * 4:4096 + index * 4 + 4]
        )
        next_sector += sector_count
        kept_chunks += 1
    return bytes(cropped) if kept_chunks else None


def _mcc_file_overlaps_bounds(file, bounds):
    if bounds is None or file.parent.name != "region" or file.suffix != ".mcc":
        return True
    parts = file.stem.split(".")
    if len(parts) != 3 or parts[0] != "c":
        return True
    try:
        chunk_x, chunk_z = (int(value) for value in parts[1:])
    except ValueError:
        return True
    return _chunk_overlaps_bounds(chunk_x, chunk_z, bounds)


def make_world_zip(world_path, destination, bounds=None):
    world_path = Path(world_path)
    bounds = normalize_selection_bounds(bounds)
    with zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for file in world_path.rglob("*"):
            if (
                file.is_file()
                and file.name != "session.lock"
                and _region_file_overlaps_bounds(file, bounds)
                and _mcc_file_overlaps_bounds(file, bounds)
            ):
                if (
                    bounds is not None
                    and file.parent.name == "region"
                    and file.suffix in {".mca", ".mcr"}
                ):
                    parts = file.stem.split(".")
                    if len(parts) == 3 and parts[0] == "r":
                        try:
                            region_x, region_z = (
                                int(value) for value in parts[1:]
                            )
                        except ValueError:
                            region_x = region_z = None
                        if region_x is not None:
                            data = _crop_region_data(
                                file.read_bytes(), region_x, region_z, bounds
                            )
                            if data is None:
                                continue
                            archive.writestr(
                                str(
                                    Path(world_path.name)
                                    / file.relative_to(world_path)
                                ),
                                data,
                            )
                            continue
                archive.write(
                    file,
                    Path(world_path.name) / file.relative_to(world_path),
                )


def version_indicator(data_version, version_name="Unknown"):
    if uses_release_specific_assets(version_name, data_version):
        version_id = str(version_name or "").strip()
        if version_id.casefold().startswith("minecraft "):
            version_id = version_id[len("minecraft "):].strip()
        if version_id.casefold() in {"", "unknown", "none", "null"}:
            return (
                "yellow",
                "A matching Minecraft release name is needed for conversion.",
            )
        return (
            "green",
            "The converter will use data from the matching Minecraft release.",
        )
    if 3465 <= data_version <= VERSION_BASELINE:
        return "green", "Close to the converter's Minecraft 1.20.6 baseline."
    if 3105 <= data_version < 3465:
        return "yellow", "A different Minecraft era; some blocks may need attention."
    return "red", "Far from the supported baseline; compatibility may be limited."


def complexity_indicator(block_count, dimensions):
    largest_dimension = max(dimensions)
    if block_count <= 50000 and largest_dimension <= 160:
        return "green", "A relatively compact map for Titanfall 2."
    if block_count <= 200000 and largest_dimension <= 320:
        return "yellow", "A larger map; conversion may take longer or need tuning."
    return "red", "A very large map; conversion limits or performance may be a concern."


def analyze_world(
    world_path,
    selection_bounds=None,
    legacy_upgrader=None,
    world_archive_path=None,
    log=None,
):
    world = Path(world_path)
    selection_bounds = normalize_selection_bounds(selection_bounds)
    _log(log, "Validating Minecraft world folder.")
    level_file = world / "level.dat"
    if not level_file.is_file():
        raise ValueError("The selected folder does not contain level.dat.")

    if world_archive_path is not None:
        archive_path = Path(world_archive_path)
        if not archive_path.is_file():
            raise FileNotFoundError(
                f"The prepared Minecraft archive is missing: {archive_path}"
            )
        _log(log, f"Reusing prepared world archive: {archive_path}")
        result = analyze_world_archive(
            archive_path, world, selection_bounds, log
        )
        result["upgraded_world_archive"] = str(archive_path.resolve())
        return result

    with tempfile.TemporaryDirectory(
        prefix="cartography_analysis_"
    ) as temporary:
        archive_path = Path(temporary) / "world.zip"
        _log(log, "Creating a temporary archive for the selected world range.")
        make_world_zip(world, archive_path, selection_bounds)
        _log(
            log,
            f"Temporary world archive created ({archive_path.stat().st_size} bytes).",
        )
        try:
            return analyze_world_archive(
                archive_path, world, selection_bounds, log
            )
        except ValueError as error:
            if "world saved before Minecraft 1.13 (numeric block IDs)" not in str(error):
                raise
            _log(log, "Legacy numeric block IDs detected during section analysis.")
            if legacy_upgrader is None:
                raise
            full_world_archive = Path(temporary) / "world-full.zip"
            upgraded_archive = Path(temporary) / "world-upgraded.zip"
            _log(log, "Preparing the selected range for the legacy chunk upgrade.")
            make_world_zip(world, full_world_archive, selection_bounds)
            _log(
                log,
                f"Legacy upgrade input created ({full_world_archive.stat().st_size} bytes).",
            )
            result_archive = legacy_upgrader(
                full_world_archive, upgraded_archive
            )
            if result_archive is not None:
                upgraded_archive = Path(result_archive)
            _log(log, f"Reanalyzing upgraded archive: {upgraded_archive}")
            result = analyze_world_archive(
                upgraded_archive, world, selection_bounds, log
            )
            result["upgraded_world_archive"] = str(
                upgraded_archive.resolve()
            )
            return result


def analyze_world_archive(
    archive_path, source_world_path, selection_bounds=None, log=None
):
    source_world = Path(source_world_path)
    selection_bounds = normalize_selection_bounds(selection_bounds)

    _log(log, f"Reading world metadata from archive: {archive_path}")
    with zipfile.ZipFile(archive_path) as archive:
        level_names = [
            name for name in archive.namelist()
            if name.rstrip("/").split("/")[-1] == "level.dat"
        ]
        if not level_names:
            raise ValueError("The world archive does not contain level.dat.")
        level_name = min(level_names, key=lambda name: name.count("/"))
        level_bytes = archive.read(level_name)
    level = read_nbt(gzip.decompress(level_bytes))
    data = level.get("Data", level)
    world_name = str(data.get("LevelName", source_world.name))
    version_name = str(data.get("Version", {}).get("Name", "Unknown"))
    data_version = int(data.get("DataVersion", 0))

    _log(
        log,
        f"World metadata: {world_name!r}, Minecraft {version_name}, "
        f"DataVersion {data_version}.",
    )
    _log(log, "Detecting map bounds, anchor, and spawn locations.")
    try:
        detected_bounds, anchor, spawns, detected_roofs = detect_build(
            archive_path, selection_bounds
        )
    except Exception:
        _log(log, "World geometry scan/detection stage raised an exception.")
        raise
    _log(
        log,
        f"Map detection complete: bounds={detected_bounds}, "
        f"anchor={anchor}, spawns={spawns}.",
    )
    bounds = selection_bounds or detected_bounds
    block_count = 0
    glass_layers = Counter()
    air_names = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}

    _log(log, f"Counting blocks inside bounds {bounds}.")
    for (sx, sy, sz), palette, values in sections(archive_path, bounds):
        names = [entry["Name"] for entry in palette]
        for index, value in enumerate(values):
            x = sx + index % 16
            y = sy + index // 256
            z = sz + (index // 16) % 16
            if (
                bounds[0] <= x <= bounds[3]
                and bounds[1] <= y <= bounds[4]
                and bounds[2] <= z <= bounds[5]
                and names[value] not in air_names
            ):
                block_count += 1
                if selection_bounds and "glass" in names[value]:
                    glass_layers[(names[value].split(":")[-1], y)] += 1
    _log(log, f"Block counting complete: {block_count} non-air blocks.")
    roofs = (
        glass_roof_rules_from_layer_counts(glass_layers, bounds)
        if selection_bounds else detected_roofs
    )

    dimensions = (
        bounds[3] - bounds[0] + 1,
        bounds[5] - bounds[2] + 1,
        bounds[4] - bounds[1] + 1,
    )
    version_status, version_note = version_indicator(
        data_version, version_name
    )
    complexity_status, complexity_note = complexity_indicator(
        block_count, dimensions
    )

    return {
        "world_name": world_name,
        "source_world_path": str(source_world.resolve()),
        "version_name": version_name,
        "data_version": data_version,
        "bounds": bounds,
        "selection_bounds": selection_bounds,
        "anchor": anchor,
        "spawns": spawns,
        "roofs": roofs,
        "width": dimensions[0],
        "length": dimensions[1],
        "height": dimensions[2],
        "block_count": block_count,
        "version_status": version_status,
        "version_note": version_note,
        "complexity_status": complexity_status,
        "complexity_note": complexity_note,
    }
