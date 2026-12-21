import json
import re
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from time import monotonic

from PySide6.QtCore import (
    QPoint,
    QRectF,
    QSize,
    QStandardPaths,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QButtonGroup,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from bug_reports import (
    community_submission_endpoint,
    ReportBugDialog,
    ReportableMessageBox as QMessageBox,
)
from map_sharing import (
    CommunityArchiveWorker,
    CommunitySubmissionWorker,
    FriendArchiveWorker,
)
from ui_localization import (
    LocalizedCheckBox as QCheckBox,
    LocalizedComboBox as QComboBox,
    LocalizedDialog as QDialog,
    LocalizedDialogButtonBox as QDialogButtonBox,
    LocalizedFileDialog as QFileDialog,
    LocalizedFormLayout as QFormLayout,
    LocalizedGroupBox as QGroupBox,
    LocalizedLabel as QLabel,
    LocalizedLineEdit as QLineEdit,
    LocalizedMainWindow as QMainWindow,
    LocalizedProgressBar as QProgressBar,
    LocalizedPushButton as QPushButton,
    LocalizedRadioButton as QRadioButton,
    LocalizedSpinBox as QSpinBox,
    LocalizedTableWidget as QTableWidget,
    LocalizedTabWidget as QTabWidget,
    LocalizedTextEdit as QTextEdit,
    install_qt_spanish_translations,
    translate_ui_text,
)
from analysis import analyze_world, parse_selection_bounds
from diagnostics import (
    append_diagnostic_exception,
    append_diagnostic_log,
    create_analysis_log,
)
from ain_generation import (
    game_directory_from_mods,
    graph_signature,
    install_ai_graph,
    titanfall_is_running,
)
from conversion_worker import (
    ConversionWorker,
    MapSettingsWorker,
    python_executable,
    upgrade_world_archive,
)
from app_updates import (
    UpdateCheckResult,
    UpdateCheckWorker,
    UpdateCheckError,
    installed_app_version,
    launch_update_helper,
    run_update_helper,
)
from app_release_notes import show_patch_notes_if_needed
from cartography_utils import CARTOGRAPHY_UTILS_NAME
from settings_updater import (
    MAP_CACHE_NAME,
    map_battery_capacity,
    parse_manual_ctf_flag_spawns,
    parse_manual_locations,
)
from core import (
    AI_NAV_MODES,
    ALL_MODES,
    BATTERY_MODE_ALIASES,
    CREATION_MODE_GROUPS,
    DEFAULT_MODES,
    FD_MODE_ALIASES,
    HIDDEN_MODE_ALIASES,
    DEFAULT_MAP_SCALE_PERCENT,
    MAX_MAP_SCALE_PERCENT,
    MIN_MAP_SCALE_PERCENT,
    MAX_MAP_ID_LENGTH,
    MANIFEST_NAME,
    COMMUNITY_INSTALL_MARKER,
    MODE_OPTIONS,
    STATE_DIR,
    ai_navmeshes_ready,
    ai_navigation_ready,
    default_mods_dir,
    delete_map_mod,
    discover_maps,
    ensure_map_numeric_ids,
    identity_for_name,
    load_settings,
    map_identity_in_use,
    migrate_legacy_state_directory,
    reserve_map_numeric_id,
    runtime_directory,
    save_settings,
    unique_map_identity,
    validate_mods_dir,
)
from tools.respawn.minecraft_map_scripts import (
    remove_unsupported_position_clipboard_support,
)
from tools.respawn.texture_packs import download_texture_pack, validate_texture_pack


EMOJI = {"green": "🟢", "yellow": "🟡", "red": "🔴"}
MAPS_PER_PAGE = 7
FALLBACK_PREVIEW_DIRECTORY = tempfile.TemporaryDirectory(
    prefix="mc2ns_loadscreen_preview_"
)
FALLBACK_PREVIEW_PATH = Path(FALLBACK_PREVIEW_DIRECTORY.name) / "default.png"
_HOME_FONT_FAMILY = None
MAP_SCALE_GUIDANCE = (
    "Recommended scale: 100% (1 Minecraft block = 1 meter).\n"
    "Standing Pilot: under 2 blocks; crouching Pilot: under 1.5 blocks.\n"
    "Standing Titan: 7 blocks; crouching Titan: 4 blocks."
)


def add_map_scale_guidance(layout):
    guidance = QLabel(MAP_SCALE_GUIDANCE)
    guidance.setObjectName("mapScaleGuidance")
    guidance.setWordWrap(True)
    layout.addWidget(guidance)


class TexturePackDownloadWorker(QThread):
    downloaded = Signal(str, int)
    failed = Signal(str)

    def __init__(self, url, destination_directory, parent=None):
        super().__init__(parent)
        self.url = url
        self.destination_directory = Path(destination_directory)

    def run(self):
        try:
            path = download_texture_pack(self.url, self.destination_directory)
            texture_count = validate_texture_pack(path)
        except (OSError, ValueError) as error:
            self.failed.emit(str(error))
            return
        self.downloaded.emit(str(path), texture_count)


def format_duration(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def application_asset_path(relative_path):
    bundle_dir = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
    return Path(bundle_dir) / relative_path


def register_home_font():
    global _HOME_FONT_FAMILY
    if _HOME_FONT_FAMILY is not None:
        return _HOME_FONT_FAMILY
    font_path = application_asset_path("DroidSans.ttf")
    if not font_path.is_file():
        raise FileNotFoundError(f"The home-screen font is missing: {font_path}")
    font_id = QFontDatabase.addApplicationFont(str(font_path))
    if font_id < 0:
        raise RuntimeError(f"Could not load the home-screen font: {font_path}")
    families = QFontDatabase.applicationFontFamilies(font_id)
    if not families:
        raise RuntimeError(f"The home-screen font has no family: {font_path}")
    _HOME_FONT_FAMILY = families[0]
    return _HOME_FONT_FAMILY


def application_icon_path():
    return application_asset_path("Cartography.ico")


def application_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def community_packages_directory():
    return application_directory() / "Community"


COMMUNITY_REPOSITORY = "xfrannm-art/Cartography-Community-Maps"
COMMUNITY_CATALOG_URL = (
    "https://raw.githubusercontent.com/"
    f"{COMMUNITY_REPOSITORY}/main/catalog.json"
)
COMMUNITY_RELEASE_BASE_URL = (
    f"https://github.com/{COMMUNITY_REPOSITORY}/releases/download"
)
COMMUNITY_CATALOG_MAX_BYTES = 2 * 1024 * 1024
COMMUNITY_ARCHIVE_MAX_BYTES = 100 * 1024 * 1024
COMMUNITY_GALLERY_MAX_BYTES = 64 * 1024 * 1024
COMMUNITY_GALLERY_UNPACKED_MAX_BYTES = 100 * 1024 * 1024
COMMUNITY_TAGS = ("Competitivo", "Casual", "Premium", "Meme")
_VALID_COMMUNITY_TAGS = frozenset(COMMUNITY_TAGS)


def _open_community_url(url, allowed_hosts):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in allowed_hosts:
        raise ValueError("Community downloads must use an approved HTTPS URL.")
    response = urlopen(
        Request(url, headers={"User-Agent": "Cartography Community"}),
        timeout=30,
    )
    final_url = urlsplit(response.geturl())
    if final_url.scheme != "https" or final_url.hostname not in allowed_hosts:
        response.close()
        raise ValueError("The community download redirected to an untrusted host.")
    return response


def _read_community_url(url, maximum_bytes, allowed_hosts):
    with _open_community_url(url, allowed_hosts) as response:
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) > maximum_bytes:
            raise ValueError("A community download exceeds the permitted size.")
        data = response.read(maximum_bytes + 1)
    if len(data) > maximum_bytes:
        raise ValueError("A community download exceeds the permitted size.")
    return data


def _download_community_file(url, destination, maximum_bytes):
    release_hosts = {
        "github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    with _open_community_url(url, release_hosts) as response:
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) > maximum_bytes:
            raise ValueError("A community download exceeds the permitted size.")
        with destination.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > maximum_bytes:
                    raise ValueError(
                        "A community download exceeds the permitted size."
                    )
                output.write(chunk)
    if total_bytes == 0:
        raise ValueError("The community download was empty.")
    return destination


def _safe_community_filename(value, extension):
    return (
        isinstance(value, str)
        and value.lower().endswith(extension)
        and value not in ("", ".", "..")
        and "/" not in value
        and "\\" not in value
        and ":" not in value
    )


def _safe_community_member(value):
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    member = PurePosixPath(value)
    return (
        not member.is_absolute()
        and bool(member.parts)
        and all(part not in ("", ".", "..") and ":" not in part
                for part in member.parts)
    )


def _normalize_community_tags(value):
    if not isinstance(value, list):
        return []
    tags = []
    seen = set()
    for tag in value:
        if (
            isinstance(tag, str)
            and tag in _VALID_COMMUNITY_TAGS
            and tag not in seen
        ):
            tags.append(tag)
            seen.add(tag)
    return tags


def _validate_community_catalog(catalog):
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise ValueError("The GitHub community catalog has an unsupported format.")
    release_tag = catalog.get("release_tag")
    if (
        not isinstance(release_tag, str)
        or not release_tag
        or not re.fullmatch(r"[A-Za-z0-9._-]+", release_tag)
        or release_tag in (".", "..")
    ):
        raise ValueError("The GitHub community catalog has an invalid release tag.")
    gallery_archive = catalog.get("gallery_archive")
    if not _safe_community_filename(gallery_archive, ".zip"):
        raise ValueError("The GitHub community catalog has an invalid gallery asset.")
    maps = catalog.get("maps")
    if not isinstance(maps, list):
        raise ValueError("The GitHub community catalog must contain a map list.")

    normalized_maps = []
    seen_mod_names = set()
    seen_archive_names = set()
    for package in maps:
        if not isinstance(package, dict):
            raise ValueError("The GitHub community catalog contains an invalid map.")
        mod_name = package.get("mod_name")
        map_name = package.get("map_name")
        display_name = package.get("display_name")
        archive_filename = package.get("archive")
        active = package.get("active", True)
        if (
            not isinstance(mod_name, str)
            or mod_name in ("", ".", "..")
            or "/" in mod_name
            or "\\" in mod_name
            or ":" in mod_name
            or not isinstance(map_name, str)
            or not map_name
            or not isinstance(display_name, str)
            or not display_name.strip()
            or not _safe_community_filename(archive_filename, ".zip")
            or mod_name in seen_mod_names
            or archive_filename in seen_archive_names
            or not isinstance(active, bool)
        ):
            raise ValueError("The GitHub community catalog contains an invalid map identity.")
        thumbnail_image = package.get("thumbnail_image")
        gallery_images = package.get("gallery_images")
        modes = package.get("modes", [])
        if (
            not _safe_community_member(thumbnail_image)
            or not isinstance(gallery_images, list)
            or not gallery_images
            or any(
                not _safe_community_filename(image, ".jpg")
                and not _safe_community_filename(image, ".png")
                for image in gallery_images
            )
            or len(set(gallery_images)) != len(gallery_images)
            or not isinstance(modes, list)
            or any(
                not isinstance(mode, str) or mode not in ALL_MODES
                for mode in modes
            )
        ):
            raise ValueError(
                f"The GitHub community catalog has invalid assets or modes for {display_name}."
            )
        seen_mod_names.add(mod_name)
        seen_archive_names.add(archive_filename)
        normalized_maps.append({
            "mod_name": mod_name,
            "map_name": map_name,
            "display_name": display_name,
            "active": active,
            "author": package.get("author"),
            "created_at": package.get("created_at"),
            "description": package.get("description"),
            "modes": list(dict.fromkeys(modes)),
            "archive_filename": archive_filename,
            "thumbnail_image": thumbnail_image,
            "gallery_images": gallery_images,
            "tags": _normalize_community_tags(package.get("tags")),
        })

    return {
        "release_tag": release_tag,
        "gallery_archive": gallery_archive,
        "maps": normalized_maps,
    }


def _load_community_catalog():
    cache_path = STATE_DIR / "community-catalog.json"
    warnings = []
    try:
        catalog_data = _read_community_url(
            COMMUNITY_CATALOG_URL,
            COMMUNITY_CATALOG_MAX_BYTES,
            {"raw.githubusercontent.com"},
        )
        catalog = _validate_community_catalog(
            json.loads(catalog_data.decode("utf-8"))
        )
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = cache_path.with_suffix(".json.tmp")
        temporary_path.write_bytes(catalog_data)
        temporary_path.replace(cache_path)
        return catalog, warnings
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        if not cache_path.is_file():
            raise
        cached_catalog = _validate_community_catalog(
            json.loads(cache_path.read_text(encoding="utf-8"))
        )
        warnings.append(
            f"GitHub could not refresh the Community catalog; showing cached "
            f"maps instead. {error}"
        )
        return cached_catalog, warnings


def _ensure_community_gallery(catalog):
    cache_parent = STATE_DIR / "community-gallery"
    cache_parent.mkdir(parents=True, exist_ok=True)
    gallery_directory = cache_parent / catalog["release_tag"]
    gallery_members = {
        f"{package['mod_name']}/{member}"
        for package in catalog["maps"]
        for member in package["gallery_images"]
    }
    expected_members = gallery_members | {
        f"{package['mod_name']}/{package['thumbnail_image']}"
        for package in catalog["maps"]
    }
    if gallery_members and all(
        (gallery_directory / PurePosixPath(member)).is_file()
        for member in gallery_members
    ):
        return gallery_directory

    staging_directory = Path(tempfile.mkdtemp(
        prefix=".community-gallery-",
        dir=str(cache_parent),
    ))
    try:
        gallery_url = (
            f"{COMMUNITY_RELEASE_BASE_URL}/"
            f"{quote(catalog['release_tag'], safe='')}/"
            f"{quote(catalog['gallery_archive'], safe='')}"
        )
        gallery_archive = _download_community_file(
            gallery_url,
            staging_directory / catalog["gallery_archive"],
            COMMUNITY_GALLERY_MAX_BYTES,
        )
        extracted_directory = staging_directory / "images"
        extracted_directory.mkdir()
        extracted_members = set()
        unpacked_bytes = 0
        with zipfile.ZipFile(gallery_archive) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                member_name = info.filename
                member_path = PurePosixPath(member_name)
                if (
                    not _safe_community_member(member_name)
                    or stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK
                ):
                    raise ValueError(
                        f"Unsafe community image: {member_name}"
                    )
                if member_name not in expected_members:
                    continue
                if member_name in extracted_members:
                    raise ValueError(
                        f"Duplicate community image: {member_name}"
                    )
                unpacked_bytes += info.file_size
                if unpacked_bytes > COMMUNITY_GALLERY_UNPACKED_MAX_BYTES:
                    raise ValueError("The community gallery is too large to extract.")
                target = extracted_directory.joinpath(*member_path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                extracted_members.add(member_name)
        if not gallery_members.issubset(extracted_members):
            missing = sorted(gallery_members - extracted_members)
            raise ValueError(
                "The community gallery is incomplete: " + ", ".join(missing)
            )
        if gallery_directory.exists():
            shutil.rmtree(gallery_directory)
        extracted_directory.replace(gallery_directory)
    finally:
        if staging_directory.exists():
            shutil.rmtree(staging_directory, ignore_errors=True)
    return gallery_directory


def duplicate_community_map(entry, mods_dir):
    mods_root = Path(mods_dir).resolve(strict=True)
    if not validate_mods_dir(mods_root):
        raise ValueError("Choose a valid Northstar mods folder in Configuration.")

    source_mod = Path(entry["mod_path"])
    if source_mod.is_symlink():
        raise ValueError("The community map path failed validation.")
    resolved_source = source_mod.resolve(strict=True)
    if (
        resolved_source.parent != mods_root
        or resolved_source.name != entry["mod_name"]
        or not (resolved_source / COMMUNITY_INSTALL_MARKER).is_file()
    ):
        raise ValueError("The selected map is not a valid installed Community map.")

    for path in resolved_source.rglob("*"):
        if path.is_symlink():
            raise ValueError(
                f"Community maps cannot contain symbolic links: {path.name}"
            )

    manifest_path = resolved_source / "mc2ns-map.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("map_name") != entry["map_name"]
    ):
        raise ValueError("The installed Community map record is invalid.")

    display_name = f"{entry['display_name']} - edit"
    base_slug = identity_for_name(display_name)["slug"]
    map_slug_prefix = (
        base_slug[:-len("_edit")]
        if base_slug.endswith("_edit")
        else base_slug
    )
    suffix = 1
    while True:
        identity_display_name = (
            display_name
            if suffix == 1
            else f"{display_name} ({suffix})"
        )
        identity = identity_for_name(identity_display_name)
        map_suffix = "edit" if suffix == 1 else f"edit_{suffix}"
        prefix_length = (
            MAX_MAP_ID_LENGTH - len("mp_") - len(map_suffix) - 1
        )
        if prefix_length < 1:
            raise ValueError("Could not derive a unique map identifier.")
        prefix = map_slug_prefix[:prefix_length].rstrip("_")
        identity["map_name"] = (
            f"mp_{prefix}_{map_suffix}" if prefix else f"mp_{map_suffix}"
        )
        if not map_identity_in_use(identity, mods_root):
            break
        suffix += 1

    source_map_name = entry["map_name"]
    source_mod_name = entry["mod_name"]
    destination = mods_root / identity["mod_name"]
    staging_root = Path(tempfile.mkdtemp(
        prefix=".cartography-community-duplicate-",
        dir=str(mods_root),
    ))
    staging_mod = staging_root / identity["mod_name"]
    text_extensions = {
        ".cfg", ".csv", ".ent", ".ini", ".json", ".kv", ".kv3", ".lst",
        ".md", ".menu", ".nut", ".res", ".txt", ".vdf",
    }
    try:
        shutil.copytree(resolved_source, staging_mod)
        for path in staging_mod.rglob("*"):
            if not path.is_file() or path.suffix.casefold() not in text_extensions:
                continue
            contents = path.read_bytes()
            if contents.startswith((b"\xff\xfe", b"\xfe\xff")):
                encoding = "utf-16"
            elif contents.startswith(b"\xef\xbb\xbf"):
                encoding = "utf-8-sig"
            else:
                encoding = "utf-8"
            text = contents.decode(encoding)
            updated = text.replace(source_map_name, identity["map_name"])
            updated = updated.replace(source_mod_name, identity["mod_name"])
            if updated != text:
                path.write_bytes(updated.encode(encoding))

        for path in sorted(
            staging_mod.rglob("*"),
            key=lambda candidate: len(candidate.parts),
            reverse=True,
        ):
            new_name = path.name.replace(source_map_name, identity["map_name"])
            new_name = new_name.replace(source_mod_name, identity["mod_name"])
            if new_name == path.name:
                continue
            renamed_path = path.with_name(new_name)
            if renamed_path.exists():
                raise FileExistsError(
                    f"Could not rename a duplicated map asset: {new_name}"
                )
            path.rename(renamed_path)

        duplicate_manifest_path = staging_mod / "mc2ns-map.json"
        duplicate_manifest = json.loads(
            duplicate_manifest_path.read_text(encoding="utf-8")
        )
        duplicate_manifest.update({
            "display_name": display_name,
            "map_name": identity["map_name"],
            "asset_name": identity["slug"],
            "mod_name": identity["mod_name"],
            "numeric_id": None,
            "source_world_path": "",
        })
        duplicate_manifest_path.write_text(
            json.dumps(duplicate_manifest, indent=2),
            encoding="utf-8",
        )

        mod_json_path = staging_mod / "mod.json"
        mod_json = json.loads(mod_json_path.read_text(encoding="utf-8"))
        if not isinstance(mod_json, dict):
            raise ValueError("The Community map's mod.json is invalid.")
        mod_json["Name"] = identity["mod_name"]
        mod_json_path.write_text(
            json.dumps(mod_json, indent=2),
            encoding="utf-8",
        )
        (staging_mod / COMMUNITY_INSTALL_MARKER).unlink()
        if destination.exists():
            raise FileExistsError(
                f"A mod named {identity['mod_name']} already exists."
            )
        staging_mod.replace(destination)
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)
    return destination


def map_thumbnail_path(entry):
    mod_path = entry.get("mod_path")
    artwork = entry.get("artwork")
    if isinstance(mod_path, (str, Path)) and isinstance(artwork, dict):
        thumbnail = artwork.get("thumbnail")
        if isinstance(thumbnail, str) and thumbnail:
            path = Path(mod_path) / thumbnail
            if path.is_file():
                return path
    return application_asset_path(Path("assets") / "default_thumbnail.png")


def read_community_package(archive_path):
    archive_path = Path(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        roots = set()
        for info in infos:
            name = info.filename
            member_path = PurePosixPath(name)
            if (
                not name
                or "\\" in name
                or member_path.is_absolute()
                or any(
                    part in ("", ".", "..") or ":" in part
                    for part in member_path.parts
                )
                or not member_path.parts
            ):
                raise ValueError(f"Unsafe path in community archive: {name}")
            if stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK:
                raise ValueError(f"Symbolic links are not allowed: {name}")
            roots.add(member_path.parts[0])
        if len(roots) != 1:
            raise ValueError(
                "Each community archive must contain exactly one map folder."
            )
        map_folder = roots.pop()
        if map_folder in ("", ".", ".."):
            raise ValueError("The community archive has an invalid map folder.")
        files = {
            PurePosixPath(info.filename).as_posix()
            for info in infos
            if not info.is_dir()
        }
        prefix = f"{map_folder}/"
        required_members = (
            f"{prefix}mod.json",
            f"{prefix}mc2ns-map.json",
            f"{prefix}community.json",
            f"{prefix}thumbnail/loadscreen.png",
        )
        for member in required_members:
            if member not in files:
                raise ValueError(
                    f"The community archive is missing {member}."
                )
        metadata = json.loads(
            archive.read(f"{prefix}community.json").decode("utf-8")
        )
        manifest = json.loads(
            archive.read(f"{prefix}mc2ns-map.json").decode("utf-8")
        )
        if not isinstance(metadata, dict) or not isinstance(manifest, dict):
            raise ValueError("The community map metadata is invalid.")
        gallery_images = metadata.get("gallery_images")
        if (
            not isinstance(gallery_images, list)
            or not gallery_images
            or any(
                not isinstance(name, str)
                or not name
                or "\\" in name
                or PurePosixPath(name).is_absolute()
                or len(PurePosixPath(name).parts) != 1
                or ".." in PurePosixPath(name).parts
                or f"{prefix}{name}" not in files
                for name in gallery_images
            )
        ):
            raise ValueError("The community gallery images are invalid.")
        map_name = manifest.get("map_name")
        display_name = metadata.get(
            "display_name", manifest.get("display_name", map_name)
        )
        if (
            not isinstance(map_name, str)
            or not map_name
            or not isinstance(display_name, str)
            or not display_name
        ):
            raise ValueError("The community map identity is invalid.")
        modes = manifest.get("modes", ALL_MODES)
        if (
            not isinstance(modes, list)
            or any(not isinstance(mode, str) or mode not in ALL_MODES for mode in modes)
        ):
            raise ValueError("The community map game-mode settings are invalid.")
        return {
            **metadata,
            "archive_path": str(archive_path.resolve()),
            "archive_root": map_folder,
            "mod_name": map_folder,
            "map_name": map_name,
            "display_name": display_name,
            "modes": list(dict.fromkeys(modes)),
            "gallery_images": gallery_images,
            "tags": _normalize_community_tags(metadata.get("tags")),
        }


def _download_community_thumbnail(package, member_name, image_path):
    archive_filename = package.get("archive_filename")
    if not _safe_community_filename(archive_filename, ".zip"):
        raise ValueError("The community catalog has an invalid map archive.")
    archive_url = package.get("archive_url")
    if not archive_url:
        raise ValueError("The community map archive is unavailable.")

    with tempfile.TemporaryDirectory(
        prefix="cartography-community-thumbnail-"
    ) as temporary_directory:
        archive_path = _download_community_file(
            archive_url,
            Path(temporary_directory) / archive_filename,
        )
        downloaded_package = read_community_package(archive_path)
        if (
            any(
                downloaded_package[key] != package.get(key)
                for key in ("mod_name", "map_name", "display_name")
            )
        ):
            raise ValueError(
                "The downloaded map does not match the GitHub catalog."
            )
        with zipfile.ZipFile(archive_path) as archive:
            image_member = (
                f"{downloaded_package['archive_root']}/{member_name}"
            )
            info = archive.getinfo(image_member)
            if info.file_size > COMMUNITY_GALLERY_UNPACKED_MAX_BYTES:
                raise ValueError("The community thumbnail is too large.")
            image_data = archive.read(info)

    image_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_image_path = image_path.with_name(
        f".{image_path.name}.tmp"
    )
    try:
        temporary_image_path.write_bytes(image_data)
        temporary_image_path.replace(image_path)
    finally:
        if temporary_image_path.exists():
            temporary_image_path.unlink()
    return image_data


def community_image_pixmap(package, member_name):
    image = QPixmap()
    if package.get("gallery_directory"):
        member = f"{package['archive_root']}/{member_name}"
        image_path = (
            Path(package["gallery_directory"])
            / package["archive_root"]
            / PurePosixPath(member_name)
        )
        if not image_path.is_file() and member_name == package.get("thumbnail_image"):
            image_data = _download_community_thumbnail(
                package,
                member_name,
                image_path,
            )
            if not image.loadFromData(image_data):
                raise ValueError(
                    f"Could not decode the community image {member}."
                )
        elif not image.load(str(image_path)):
            raise ValueError(f"Could not decode the community image {member}.")
    else:
        member = f"{package['archive_root']}/{member_name}"
        with zipfile.ZipFile(package["archive_path"]) as archive:
            try:
                image_data = archive.read(member)
            except KeyError as error:
                raise ValueError(
                    f"The community archive is missing {member}."
                ) from error
        if not image.loadFromData(image_data):
            raise ValueError(f"Could not decode the community image {member}.")
    if (
        member_name in {
            "thumbnail/loadscreen.png",
            package.get("thumbnail_image"),
        }
        and image.width() * 9 != image.height() * 16
    ):
        raise ValueError(f"The community image {member} must be 16:9.")
    return image


def discover_community_packages(directory=None):
    if directory is None:
        try:
            catalog, warnings = _load_community_catalog()
            gallery_directory = _ensure_community_gallery(catalog)
        except (
            OSError,
            ValueError,
            KeyError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            zipfile.BadZipFile,
        ) as error:
            return [], [f"Could not load Community from GitHub: {error}"]
        packages = []
        for item in catalog["maps"]:
            if not item["active"]:
                continue
            package = dict(item)
            package["archive_root"] = item["mod_name"]
            package["gallery_directory"] = str(gallery_directory)
            package["archive_url"] = (
                f"{COMMUNITY_RELEASE_BASE_URL}/"
                f"{quote(catalog['release_tag'], safe='')}/"
                f"{quote(item['archive_filename'], safe='')}"
            )
            packages.append(package)
        packages.sort(key=lambda package: package["display_name"].casefold())
        return packages, warnings

    package_directory = Path(directory)
    if not package_directory.is_dir():
        return [], []

    packages = []
    warnings = []
    for archive_path in sorted(
        package_directory.glob("*.zip"),
        key=lambda path: path.name.casefold(),
    ):
        try:
            packages.append(read_community_package(archive_path))
        except (
            OSError,
            ValueError,
            KeyError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            zipfile.BadZipFile,
        ) as error:
            warnings.append(f"{archive_path.name}: {error}")
    packages.sort(key=lambda package: package["display_name"].casefold())
    return packages, warnings


def bundled_recast_executable():
    return runtime_directory(application_directory()) / "RecastDemo.exe"


def map_action_icon(action):
    if action == "edit":
        icon_path = application_asset_path(Path("assets") / "pencil.png")
        icon = QIcon(str(icon_path))
        if icon.isNull():
            raise ValueError(f"Could not load map action icon: {icon_path}")
        return icon
    if action == "duplicate":
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(
            QColor("#e8edf4"),
            2,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        ))
        painter.drawRoundedRect(5, 5, 16, 18, 2, 2)
        painter.drawRoundedRect(11, 9, 16, 18, 2, 2)
        painter.end()
        return QIcon(pixmap)
    if action == "share":
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(
            QColor("#e8edf4"),
            2.4,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        ))
        painter.drawLine(11, 16, 22, 9)
        painter.drawLine(11, 16, 22, 23)
        painter.setBrush(QColor("#09121c"))
        for x, y in ((5, 12), (21, 4), (21, 20)):
            painter.drawEllipse(x, y, 7, 7)
        painter.end()
        return QIcon(pixmap)
    if action != "delete":
        raise ValueError(f"Unknown map action icon: {action}")

    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(
        QColor("#e8edf4"),
        2,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    ))
    painter.drawLine(6, 8, 26, 8)
    painter.drawLine(11, 5, 21, 5)
    painter.drawLine(9, 9, 10, 25)
    painter.drawLine(23, 9, 22, 25)
    painter.drawLine(10, 25, 22, 25)
    painter.drawLine(14, 12, 14, 22)
    painter.drawLine(18, 12, 18, 22)
    painter.end()
    return QIcon(pixmap)


class HomeHeroBanner(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("homeHeroBanner")
        self.setMinimumHeight(116)
        self.setMaximumHeight(142)
        self._background_visible = True
        self._background = QPixmap(
            str(application_asset_path(
                Path("assets") / "home-banner.png"
            ))
        )

    def set_background_visible(self, visible):
        self._background_visible = bool(visible)
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self._background_visible and not self._background.isNull():
            background = self._background.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - background.width()) // 2,
                (self.height() - background.height()) // 2,
                background,
            )
        else:
            painter.fillRect(self.rect(), QColor("#081521"))
        if self._background_visible:
            painter.fillRect(self.rect(), QColor(5, 12, 20, 145))
        painter.setPen(QPen(QColor("#B861FF"), 3))
        painter.drawLine(
            18,
            self.height() - 3,
            self.width() - 18,
            self.height() - 3,
        )


class ClickableImageLabel(QLabel):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = QPixmap()
        self.setMinimumHeight(220)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#08131d"))
        if not self._image.isNull():
            image = self._image.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - image.width()) // 2,
                (self.height() - image.height()) // 2,
                image,
            )
        super().paintEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class CommunityMapCard(QPushButton):
    def __init__(self, entry, parent=None, preview_parent=None):
        super().__init__(parent)
        self.entry = entry
        self.tags = _normalize_community_tags(entry.get("tags"))
        self.setAccessibleDescription(
            ", ".join(translate_ui_text(tag) for tag in self.tags)
        )
        self._images = (
            community_image_pixmap(
                entry,
                entry.get("thumbnail_image", "thumbnail/loadscreen.png"),
            ),
            *(
                community_image_pixmap(entry, name)
                for name in entry["gallery_images"]
            ),
        )
        self._image_index = 0
        self.setMinimumWidth(140)
        self.setMinimumHeight(79)
        size_policy = QSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        size_policy.setHeightForWidth(True)
        self.setSizePolicy(size_policy)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        overlay_parent = preview_parent or parent or self
        self._hover_preview = CommunityHoverPreview(
            entry,
            self._images[0],
            overlay_parent,
        )
        self._gallery_timer = QTimer(self)
        self._gallery_timer.setInterval(2500)
        self._gallery_timer.timeout.connect(self._advance_gallery)
        self._enlarge_timer = QTimer(self)
        self._enlarge_timer.setSingleShot(True)
        self._enlarge_timer.setInterval(1000)
        self._enlarge_timer.timeout.connect(self._show_enlarged_preview)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return (width * 9 + 15) // 16

    def enterEvent(self, event):
        self._image_index = 1
        self._gallery_timer.start()
        self._enlarge_timer.start()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._gallery_timer.stop()
        self._enlarge_timer.stop()
        self._hover_preview.hide()
        self._image_index = 0
        self.update()
        super().leaveEvent(event)

    def _advance_gallery(self):
        self._image_index = (
            self._image_index % (len(self._images) - 1)
        ) + 1
        if self._hover_preview.isVisible():
            self._hover_preview.set_image(self._images[self._image_index])
        self.update()

    def _show_enlarged_preview(self):
        grid_parent = self.parentWidget()
        preview_parent = self._hover_preview.parentWidget()
        if preview_parent is None:
            return
        grid_layout = grid_parent.layout() if grid_parent is not None else None
        if grid_layout is not None and grid_layout.count() == 1:
            width = preview_parent.width()
            height = preview_parent.height()
            x = 0
            y = 0
        else:
            width = min(self.width() * 2, preview_parent.width())
            height = min(self.height() * 2, preview_parent.height())
            position = self.mapTo(preview_parent, QPoint(0, 0))
            x = position.x() - (width - self.width()) // 2
            y = position.y() - (height - self.height()) // 2
            x = max(0, min(x, max(0, preview_parent.width() - width)))
            y = max(0, min(y, max(0, preview_parent.height() - height)))
        self._hover_preview.setGeometry(x, y, width, height)
        self._hover_preview.set_image(self._images[self._image_index])
        self._hover_preview.show()
        self._hover_preview.raise_()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        draw_community_card(
            painter,
            QRectF(self.rect()),
            self._images[self._image_index],
            self.entry.get("display_name", self.entry["map_name"]),
            self.font(),
            self.tags,
        )
        border = QColor("#B861FF") if self.underMouse() else QColor("#51405B")
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border, 2 if self.underMouse() else 1))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 8, 8)


def draw_community_card(painter, rect, image, title, base_font, tags=()):
    scaled = image.scaled(
        rect.size().toSize(),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    painter.drawPixmap(
        int(rect.x() + (rect.width() - scaled.width()) / 2),
        int(rect.y() + (rect.height() - scaled.height()) / 2),
        scaled,
    )
    band_height = max(24, round(rect.height() * 0.23))
    painter.fillRect(
        QRectF(
            rect.x(),
            rect.bottom() - band_height,
            rect.width(),
            band_height,
        ),
        QColor(0, 0, 0, 172),
    )
    font = QFont(base_font)
    font.setPointSize(max(8, round(rect.height() * 0.08)))
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(QColor("#f4f8fc"))
    name = QFontMetrics(font).elidedText(
        title,
        Qt.TextElideMode.ElideRight,
        max(1, round(rect.width() - 24)),
    )
    painter.drawText(
        QRectF(
            rect.x() + 12,
            rect.bottom() - band_height,
            rect.width() - 24,
            band_height,
        ),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        name,
    )
    draw_community_tag_chips(
        painter,
        rect,
        tags,
        base_font,
        band_height,
    )


def draw_community_tag_chips(painter, rect, tags, base_font, reserved_bottom):
    tags = _normalize_community_tags(tags)
    if not tags or rect.width() <= 0 or rect.height() <= 0:
        return

    margin = max(4, round(rect.height() * 0.05))
    horizontal_padding = max(5, round(rect.height() * 0.05))
    vertical_padding = max(2, round(rect.height() * 0.02))
    gap = max(4, round(rect.height() * 0.03))
    row_gap = max(3, round(rect.height() * 0.025))
    badge_font = QFont(base_font)
    badge_font.setPointSize(
        max(7, min(10, round(rect.height() * 0.075)))
    )
    badge_font.setWeight(QFont.Weight.DemiBold)
    metrics = QFontMetrics(badge_font)
    badge_height = metrics.height() + 2 * vertical_padding
    left = rect.x() + margin
    right = rect.x() + rect.width() - margin
    bottom = rect.y() + rect.height() - reserved_bottom - margin
    x = left
    y = rect.y() + margin

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(badge_font)
    for tag in tags:
        label = translate_ui_text(tag)
        badge_width = metrics.horizontalAdvance(label) + 2 * horizontal_padding
        if badge_width > right - left:
            continue
        if x > left and x + badge_width > right:
            x = left
            y += badge_height + row_gap
        if y + badge_height > bottom:
            break
        badge_rect = QRectF(x, y, badge_width, badge_height)
        painter.setBrush(QColor("#28183A"))
        painter.setPen(QPen(QColor("#7541A1"), 1))
        painter.drawRoundedRect(
            badge_rect,
            badge_height / 2,
            badge_height / 2,
        )
        painter.setPen(QColor("#F3E9FB"))
        painter.drawText(
            badge_rect,
            Qt.AlignmentFlag.AlignCenter,
            label,
        )
        x += badge_width + gap
    painter.restore()


class CommunityHoverPreview(QWidget):
    def __init__(self, entry, image, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.tags = _normalize_community_tags(entry.get("tags"))
        self._image = image
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.hide()

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        draw_community_card(
            painter,
            QRectF(self.rect()),
            self._image,
            self.entry.get("display_name", self.entry["map_name"]),
            self.font(),
            self.tags,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#B861FF"), 2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 8, 8)


def install_community_map(package, mods_dir):
    if package.get("archive_url"):
        archive_filename = package.get("archive_filename")
        if not _safe_community_filename(archive_filename, ".zip"):
            raise ValueError("The community catalog has an invalid map archive.")
        with tempfile.TemporaryDirectory(
            prefix="cartography-community-download-"
        ) as temporary_directory:
            archive_path = _download_community_file(
                package["archive_url"],
                Path(temporary_directory) / archive_filename,
                COMMUNITY_ARCHIVE_MAX_BYTES,
            )
            downloaded_package = read_community_package(archive_path)
            for key in ("mod_name", "map_name", "display_name"):
                if downloaded_package[key] != package.get(key):
                    raise ValueError(
                        "The downloaded map does not match the GitHub catalog."
                    )
            return _install_community_package(downloaded_package, mods_dir)
    return _install_community_package(
        read_community_package(package["archive_path"]),
        mods_dir,
    )


def _install_community_package(package, mods_dir):
    destination_root = Path(mods_dir).resolve(strict=True)
    if not validate_mods_dir(destination_root):
        raise ValueError("Choose a valid Northstar mods folder in Configuration.")

    mod_name = package["mod_name"]
    if (
        Path(mod_name).name != mod_name
        or mod_name in ("", ".", "..")
        or ":" in mod_name
    ):
        raise ValueError("The community archive has an invalid mod folder name.")
    destination = destination_root / mod_name
    if destination.exists():
        manifest_path = destination / "mc2ns-map.json"
        if manifest_path.is_file():
            try:
                existing_manifest = json.loads(
                    manifest_path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError):
                existing_manifest = {}
            if existing_manifest.get("map_name") == package["map_name"]:
                return None
        raise FileExistsError(
            f"A mod named {mod_name} already exists in the configured mods folder."
        )

    staging_root = Path(tempfile.mkdtemp(
        prefix=".cartography-community-",
        dir=str(destination_root),
    ))
    staging_map = staging_root / mod_name
    try:
        with zipfile.ZipFile(package["archive_path"]) as archive:
            for info in archive.infolist():
                member_path = PurePosixPath(info.filename)
                if (
                    not info.filename
                    or "\\" in info.filename
                    or member_path.is_absolute()
                    or any(
                        part in ("", ".", "..") or ":" in part
                        for part in member_path.parts
                    )
                    or not member_path.parts
                    or member_path.parts[0] != package["archive_root"]
                    or stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK
                ):
                    raise ValueError(
                        f"Unsafe path in community archive: {info.filename}"
                    )
                relative_parts = member_path.parts[1:]
                if not relative_parts:
                    continue
                target = staging_map.joinpath(*relative_parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source_file, target.open("xb") as target_file:
                    shutil.copyfileobj(source_file, target_file)
        remove_unsupported_position_clipboard_support(staging_map)
        (staging_map / COMMUNITY_INSTALL_MARKER).write_text(
            json.dumps(
                {
                    "archive": Path(package["archive_path"]).name,
                    "map_name": package["map_name"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        if destination.exists():
            raise FileExistsError(
                f"A mod named {mod_name} already exists in the configured mods folder."
            )
        staging_map.replace(destination)
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)
    return destination


def fit_window_to_screen(preferred_size, available_size):
    if available_size is None:
        return QSize(preferred_size), 1.0
    available_width = max(1, available_size.width() - 24)
    available_height = max(1, available_size.height() - 64)
    scale = min(
        1.0,
        available_width / preferred_size.width(),
        available_height / preferred_size.height(),
    )
    return (
        _scaled_size(
            preferred_size.width(),
            preferred_size.height(),
            scale,
        ),
        scale,
    )


def _scaled_size(width, height, scale):
    return QSize(
        max(1, round(width * scale)),
        max(1, round(height * scale)),
    )


def _scaled_dimension(value, scale):
    return max(1, round(value * scale))


def _scale_stylesheet_dimensions(style_sheet, scale):
    if scale >= 1.0:
        return style_sheet
    return re.sub(
        r"(-?\d+(?:\.\d+)?)px",
        lambda match: (
            f"{_scaled_dimension(float(match.group(1)), scale)}px"
        ),
        style_sheet,
    )


class AnimatedLoadingBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 67
        self._phase = 0.2
        self.setFixedHeight(8)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(16)

    def set_value(self, value):
        self._value = min(100, max(0, int(value)))
        self.update()

    def _advance(self):
        self._phase = (self._phase + 0.012) % 1.0
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#182a38"))
        painter.drawRoundedRect(track, 4, 4)

        fill_width = track.width() * self._value / 100
        if fill_width <= 0:
            return
        gradient = QLinearGradient(
            0,
            0,
            fill_width,
            0,
        )
        gradient.setColorAt(0.0, QColor("#9638D4"))
        gradient.setColorAt(1.0, QColor("#C780FF"))
        painter.setBrush(gradient)
        painter.drawRoundedRect(
            QRectF(0, 0, fill_width, track.height()), 4, 4
        )
        glow_width = min(max(42.0, fill_width * 0.22), fill_width)
        glow_x = (self._phase * (fill_width + glow_width) - glow_width)
        painter.save()
        painter.setClipRect(QRectF(0, 0, fill_width, track.height()))
        shine = QLinearGradient(glow_x, 0, glow_x + glow_width, 0)
        shine.setColorAt(0.0, QColor(184, 97, 255, 0))
        shine.setColorAt(0.5, QColor(224, 184, 255, 180))
        shine.setColorAt(1.0, QColor(184, 97, 255, 0))
        painter.setBrush(shine)
        painter.drawRoundedRect(
            QRectF(glow_x, 0, glow_width, track.height()), 4, 4
        )
        painter.restore()


class FirstRunModsFolderDialog(QDialog):
    def __init__(self, initial_path="", parent=None):
        super().__init__(parent)
        self.selected_path = ""
        self.setWindowTitle("Configuración inicial")
        self.setModal(True)
        self.setMinimumWidth(620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(14)
        self.instruction_label = QLabel(
            "Selecciona tu carpeta de mods de Northstar. Normalmente suele "
            "ser Titanfall2\\R2Northstar\\mods"
        )
        self.instruction_label.setWordWrap(True)
        layout.addWidget(self.instruction_label)
        self.frontier_defense_label = QLabel(
            "Cartography.Utils es un complemento opcional que se instala por "
            "separado para jugar Defensa Fronteriza. Cartography seguirá "
            "funcionando sin ese mod."
        )
        self.frontier_defense_label.setWordWrap(True)
        self.frontier_defense_label.setObjectName(
            "firstRunFrontierDefenseInfo"
        )
        layout.addWidget(self.frontier_defense_label)

        folder_row = QHBoxLayout()
        self.mods_folder_edit = QLineEdit(str(initial_path or ""))
        self.mods_folder_edit.setProperty("preserveText", True)
        self.mods_folder_edit.setObjectName("firstRunModsFolderPath")
        self.mods_folder_edit.setPlaceholderText(
            "Carpeta Titanfall2\\R2Northstar\\mods"
        )
        folder_row.addWidget(self.mods_folder_edit, 1)
        self.browse_folder_button = QPushButton("Examinar...")
        self.browse_folder_button.setObjectName("browseFirstRunModsFolder")
        self.browse_folder_button.clicked.connect(self.choose_folder)
        folder_row.addWidget(self.browse_folder_button)
        layout.addLayout(folder_row)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("firstRunModsFolderStatus")
        self.status_label.hide()
        layout.addWidget(self.status_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.confirm_button = QPushButton("Confirmar")
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.clicked.connect(self.confirm_selection)
        footer.addWidget(self.confirm_button)
        layout.addLayout(footer)

    def choose_folder(self):
        initial_path = self.mods_folder_edit.text().strip()
        if not Path(initial_path).is_dir():
            initial_path = str(Path.home())
        selected_path = QFileDialog.getExistingDirectory(
            self,
            "Seleccionar carpeta de mods",
            initial_path,
        )
        if selected_path:
            self.mods_folder_edit.setText(selected_path)

    def confirm_selection(self):
        path = Path(self.mods_folder_edit.text().strip()).expanduser()
        if not validate_mods_dir(path):
            self.status_label.setText(
                "Selecciona la carpeta mods dentro de "
                "Titanfall2\\R2Northstar."
            )
            self.status_label.show()
            return
        self.selected_path = str(path.resolve())
        self.accept()


class StartupSplash(QWidget):
    def __init__(self, parent=None):
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(parent, flags)
        self.setObjectName("startupSplash")
        screen = QApplication.primaryScreen()
        available_size = (
            screen.availableGeometry().size()
            if screen is not None else None
        )
        self.ui_size, self.ui_scale = fit_window_to_screen(
            QSize(1152, 648),
            available_size,
        )
        self.setFixedSize(self.ui_size)
        self._started_at = None
        self._finish_callback = None
        self._background = QPixmap(
            str(application_asset_path(
                Path("assets") / "startup-splash.png"
            ))
        )
        if self._background.isNull():
            raise FileNotFoundError("The startup splash artwork is missing.")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(
            _scaled_dimension(value, self.ui_scale)
            for value in (44, 34, 44, 38)
        ))
        layout.setSpacing(0)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(_scaled_dimension(16, self.ui_scale))
        logo = QLabel()
        logo.setPixmap(
            QPixmap(str(application_asset_path(
                Path("assets") / "cartography-icon.png"
            ))).scaled(
                _scaled_dimension(58, self.ui_scale),
                _scaled_dimension(58, self.ui_scale),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        brand_row.addWidget(logo)
        brand_copy = QVBoxLayout()
        brand_copy.setSpacing(_scaled_dimension(2, self.ui_scale))
        title = QLabel("CARTOGRAPHY")
        title.setObjectName("splashTitle")
        subtitle = QLabel("Titanfall 2 + Northstar hub for Minecraft maps")
        subtitle.setObjectName("splashSubtitle")
        brand_copy.addWidget(title)
        brand_copy.addWidget(subtitle)
        brand_row.addLayout(brand_copy)
        brand_row.addStretch(1)
        layout.addLayout(brand_row)
        layout.addStretch(1)

        status = QLabel("PREPARING YOUR MAP WORKSPACE")
        status.setObjectName("splashStatus")
        layout.addWidget(status)
        loading_row = QHBoxLayout()
        loading_row.setSpacing(_scaled_dimension(14, self.ui_scale))
        self.loading_bar = AnimatedLoadingBar(self)
        self.loading_bar.setFixedHeight(
            _scaled_dimension(8, self.ui_scale)
        )
        loading_row.addWidget(self.loading_bar, 1)
        self.loading_percent = QLabel("67%")
        self.loading_percent.setObjectName("splashPercent")
        loading_row.addWidget(self.loading_percent)
        layout.addLayout(loading_row)
        self.setStyleSheet(_scale_stylesheet_dimensions("""
            QWidget#startupSplash {
                color: #eef8ff;
                border: 1px solid #B861FF;
                background: #07111b;
            }
            QLabel#splashTitle {
                color: #f3f8fc;
                font-size: 25px;
                font-weight: 800;
                letter-spacing: 3px;
            }
            QLabel#splashSubtitle {
                color: #b4c7d4;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 3px;
            }
            QLabel#splashPercent {
                color: #ead8fb;
                font-size: 12px;
                font-weight: 700;
                min-width: 38px;
            }
            QLabel#splashStatus {
                color: #eef8ff;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 2px;
                padding-bottom: 12px;
            }
        """, self.ui_scale))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        background = self._background.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawPixmap(
            (self.width() - background.width()) // 2,
            (self.height() - background.height()) // 2,
            background,
        )
        overlay = QLinearGradient(0, 0, 0, self.height())
        overlay.setColorAt(0.0, QColor(4, 12, 21, 100))
        overlay.setColorAt(0.55, QColor(4, 12, 21, 65))
        overlay.setColorAt(1.0, QColor(4, 12, 21, 210))
        painter.fillRect(self.rect(), overlay)
        painter.setPen(QPen(QColor(4, 200, 245, 180), 1))
        painter.drawRect(self.rect().adjusted(1, 1, -2, -2))

    def finish_loading(self, callback):
        self._finish_callback = callback
        self._started_at = monotonic()
        self._completion_timer = QTimer(self)
        self._completion_timer.setInterval(16)
        self._completion_timer.timeout.connect(self._advance_completion)
        self._completion_timer.start()

    def _advance_completion(self):
        elapsed = monotonic() - self._started_at
        progress = min(1.0, elapsed / 0.55)
        eased = 1.0 - (1.0 - progress) ** 3
        value = round(67 + 33 * eased)
        self.loading_bar.set_value(value)
        self.loading_percent.setText(f"{value}%")
        if progress >= 1.0:
            self._completion_timer.stop()
            self.loading_bar.set_value(100)
            self.loading_percent.setText("100%")
            QTimer.singleShot(120, self._finish_callback)

    def hideEvent(self, event):
        self.loading_bar._timer.stop()
        if hasattr(self, "_completion_timer"):
            self._completion_timer.stop()
        super().hideEvent(event)


def show_required_update(update, splash, application):
    splash.close()
    dialog = QMessageBox()
    dialog.setWindowTitle("New update")
    dialog.setText(
        "There is a new update for Cartography! Please download the "
        "latest version to continue using the app"
    )
    dialog.setIcon(QMessageBox.Icon.Information)
    update_button = dialog.addButton(
        "Update App",
        QMessageBox.ButtonRole.AcceptRole,
    )
    dialog.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    dialog.exec()
    if dialog.clickedButton() is update_button:
        try:
            launch_update_helper(update)
        except (OSError, UpdateCheckError) as error:
            QMessageBox.critical(
                None,
                "Could Not Start Update",
                str(error),
            )
    application.quit()


def render_loadscreen_preview(label, image_path, _display_name, _default_path):
    preview_path = (
        Path(image_path)
        if image_path
        else application_asset_path(Path("assets") / "default_thumbnail.png")
    )
    pixmap = QPixmap(str(preview_path))
    if pixmap.isNull():
        raise ValueError(f"Could not load the loading-screen image: {preview_path}")
    target = QSize(512, 288)
    scaled = pixmap.scaled(
        target,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    crop_x = (scaled.width() - target.width()) // 2
    crop_y = (scaled.height() - target.height()) // 2
    label.setPixmap(
        scaled.copy(crop_x, crop_y, target.width(), target.height())
    )
    label.setText("")


def show_success_message(parent, title, message):
    icon = QPixmap(48, 48)
    icon.fill(Qt.GlobalColor.transparent)
    painter = QPainter(icon)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#39d884"), 5, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(9, 25, 20, 36)
    painter.drawLine(20, 36, 40, 12)
    painter.end()

    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setText(message)
    dialog.setIcon(QMessageBox.Icon.NoIcon)
    dialog.setIconPixmap(icon)
    dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
    dialog.exec()


class BuildProgressEstimate:
    MINIMUM_RATE = 0.08
    MAXIMUM_RATE = 1.5
    MAXIMUM_ESTIMATED_PROGRESS = 99.5
    DISPLAY_RATE = 16.0
    PROGRESS_SAMPLE_LIMIT = 20
    RATE_WINDOW_SIZE = 8

    def __init__(self, clock=monotonic, started_at=None):
        self.clock = clock
        now = clock()
        self.started_at = now if started_at is None else min(now, started_at)
        self.last_tick = now
        self.last_activity = now
        self.reported = 0.0
        self.displayed = 0.0
        self.phase = "Starting"
        self.is_complete = False
        self.progress_samples = [(now, 0.0, self.phase)]

    def update(self, value, phase):
        now = self.clock()
        self._advance(now)
        previous_reported = self.reported
        previous_phase = self.phase
        self.reported = max(
            self.reported,
            min(100.0, max(0.0, float(value))),
        )
        self.phase = str(phase)
        if self.reported > previous_reported or self.phase != previous_phase:
            self.last_activity = now
        if self.reported > previous_reported:
            self.progress_samples.append((now, self.reported, self.phase))
            if len(self.progress_samples) > self.PROGRESS_SAMPLE_LIMIT:
                self.progress_samples.pop(0)
        if self.reported >= 100.0:
            self.complete()

    def complete(self):
        self.is_complete = True
        self.reported = 100.0
        self.displayed = 100.0
        self.last_tick = self.clock()
        self.last_activity = self.last_tick

    def snapshot(self):
        now = self.clock()
        self._advance(now)
        elapsed = max(0.0, now - self.started_at)
        finalizing = (
            not self.is_complete
            and self.displayed >= self.MAXIMUM_ESTIMATED_PROGRESS
        )
        if self.is_complete:
            eta = 0.0
        elif finalizing or (self.reported < 1.0 and elapsed < 20.0):
            eta = None
        else:
            eta = (100.0 - self.displayed) / self._rate(elapsed, now)
        return self.phase, self.displayed, elapsed, eta, finalizing

    def _rate(self, elapsed, now):
        baseline = (
            self.reported / max(elapsed, 30.0)
            if self.reported > 0.0
            else self.MINIMUM_RATE
        )
        recent = self._robust_rate(self.progress_samples[-self.RATE_WINDOW_SIZE:])
        if recent is None:
            rate = baseline
        else:
            sample_count = len(self.progress_samples)
            recent_weight = min(0.7, max(0.0, (sample_count - 2) * 0.12))
            idle = max(0.0, now - self.last_activity)
            recent_weight *= max(0.2, 1.0 - idle / 240.0)
            rate = baseline * (1.0 - recent_weight) + recent * recent_weight

            phase_samples = [
                sample
                for sample in self.progress_samples
                if sample[2] == self.phase
            ][-self.RATE_WINDOW_SIZE:]
            phase_rate = self._robust_rate(phase_samples)
            if phase_rate is not None:
                rate = rate * 0.7 + phase_rate * 0.3

        return min(
            self.MAXIMUM_RATE,
            max(self.MINIMUM_RATE, rate),
        )

    @staticmethod
    def _robust_rate(samples):
        if len(samples) < 3:
            return None

        rates = []
        for start_index, (start_time, start_progress, _phase) in enumerate(
            samples[:-1]
        ):
            for end_time, end_progress, _end_phase in samples[start_index + 1:]:
                elapsed = end_time - start_time
                progress = end_progress - start_progress
                if elapsed >= 1.0 and progress > 0.0:
                    rates.append(progress / elapsed)
        if not rates:
            return None

        rates.sort()
        middle = len(rates) // 2
        if len(rates) % 2:
            return rates[middle]
        return (rates[middle - 1] + rates[middle]) / 2.0

    def _advance(self, now):
        elapsed = max(0.0, now - self.started_at)
        idle = max(0.0, now - self.last_activity)
        if self.is_complete:
            target = 100.0
        else:
            target = min(
                self.MAXIMUM_ESTIMATED_PROGRESS,
            self.reported + self._rate(elapsed, now) * idle,
            )
        step = max(0.05, max(0.0, now - self.last_tick) * self.DISPLAY_RATE)
        self.displayed += min(max(0.0, target - self.displayed), step)
        self.last_tick = now


def rebuild_target_identity(entry, source, mods_dir):
    map_name = entry["map_name"]
    if (
        map_name.startswith("mp_")
        and len(map_name) <= MAX_MAP_ID_LENGTH
        and map_name.isascii()
        and all(
            character in "abcdefghijklmnopqrstuvwxyz0123456789_"
            for character in map_name
        )
    ):
        return {
            "display_name": entry.get("display_name", Path(source).name),
            "map_name": map_name,
            "mod_name": entry["mod_name"],
        }
    return unique_map_identity(
        entry.get("display_name", Path(source).name),
        mods_dir,
        exclude_mod_name=entry["mod_name"],
    )


class BuildProgressDialog(QDialog):
    def reject(self):
        pass


class AnalysisCancelled(Exception):
    pass


class AnalysisWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)
    progress = Signal(str)
    legacy_upgrade_requested = Signal()
    cancelled = Signal(str)

    def __init__(
        self,
        world_path,
        selection_bounds=None,
        world_archive_path=None,
        diagnostic_log_path=None,
    ):
        super().__init__()
        self.world_path = world_path
        self.selection_bounds = selection_bounds
        self.upgraded_archive_path = (
            Path(world_archive_path) if world_archive_path else None
        )
        self.upgraded_archive_dir = None
        self.diagnostic_log_path = diagnostic_log_path
        self._cancel_requested = threading.Event()
        self._upgrade_response = threading.Event()
        self._upgrade_accepted = False
        self._process_lock = threading.Lock()
        self._active_process = None

    def resolve_legacy_upgrade(self, accepted):
        self._upgrade_accepted = bool(accepted)
        self._upgrade_response.set()

    def cancel(self):
        self._cancel_requested.set()
        self._upgrade_response.set()
        with self._process_lock:
            process = self._active_process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                if process.poll() is None:
                    raise

    def _check_cancelled(self):
        if self._cancel_requested.is_set():
            raise AnalysisCancelled("The world analysis was cancelled.")

    def _log(self, message):
        append_diagnostic_log(self.diagnostic_log_path, message)

    def _report_upgrade_progress(self, message):
        self._log(f"Minecraft server: {message}")
        self.progress.emit(message)

    def _track_process(self, process):
        with self._process_lock:
            self._active_process = process
            terminate = (
                process is not None and self._cancel_requested.is_set()
            )
        if terminate and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                if process.poll() is None:
                    raise

    def upgrade_legacy_archive(self, world_zip, upgraded_zip):
        self._log("Waiting for user confirmation to upgrade legacy chunks.")
        self.progress.emit(
            "Legacy numeric block IDs found. Confirm the temporary upgrade..."
        )
        self.legacy_upgrade_requested.emit()
        while not self._upgrade_response.wait(0.1):
            self._check_cancelled()
        self._check_cancelled()
        if not self._upgrade_accepted:
            self._log("User declined the legacy chunk upgrade.")
            raise AnalysisCancelled(
                "The legacy chunk upgrade was declined; the original world was not changed."
            )
        self.upgraded_archive_dir = Path(
            tempfile.mkdtemp(prefix="cartography_legacy_")
        )
        self.upgraded_archive_path = (
            self.upgraded_archive_dir / "world-upgraded.zip"
        )
        self.progress.emit(
            "Upgrading a temporary copy with the official Minecraft 1.20.6 server..."
        )
        upgrade_world_archive(
            python_executable(),
            world_zip,
            self.upgraded_archive_path,
            process_started=self._track_process,
            check_cancelled=self._check_cancelled,
            progress=self._report_upgrade_progress,
        )
        self._log(
            f"Legacy upgrade finished; output archive: {self.upgraded_archive_path}"
        )
        self.progress.emit("Legacy chunks upgraded. Resuming world analysis...")
        return self.upgraded_archive_path

    def run(self):
        try:
            self._log("Analysis worker started.")
            self._log(f"World folder: {self.world_path}")
            self._log(f"Selection bounds: {self.selection_bounds}")
            if self.upgraded_archive_path:
                self._log(
                    f"Prepared archive supplied: {self.upgraded_archive_path}"
                )
            result = analyze_world(
                self.world_path,
                self.selection_bounds,
                self.upgrade_legacy_archive,
                self.upgraded_archive_path,
                self._log,
            )
            self._check_cancelled()
            self._log(
                "Analysis completed: "
                f"bounds={result.get('bounds')}, "
                f"anchor={result.get('anchor')}, "
                f"spawns={result.get('spawns')}, "
                f"blocks={result.get('block_count')}."
            )
            self.completed.emit(result)
        except AnalysisCancelled as error:
            self._log(f"Analysis cancelled: {error}")
            self.cancelled.emit(str(error))
        except Exception as error:
            append_diagnostic_exception(
                self.diagnostic_log_path,
                "Analysis failed",
                error,
            )
            self.failed.emit(str(error))


class ModeSelector(QWidget):
    modes_changed = Signal()
    mode_toggled = Signal(str, bool)

    def __init__(
        self,
        selected=None,
        parent=None,
        groups=None,
        hidden_modes=HIDDEN_MODE_ALIASES,
    ):
        super().__init__(parent)
        selected = set(selected if selected is not None else DEFAULT_MODES)
        self.hidden_modes = set(hidden_modes)
        self._hidden_selected_modes = selected & self.hidden_modes
        self._partial_alias_selections = {}
        self.checkboxes = {}
        self._alias_checkboxes = {}
        self._mode_checkboxes = []
        self.select_all_button = QPushButton("Select All")
        self.select_all_button.setObjectName("selectAllModesButton")
        self.select_all_button.clicked.connect(
            lambda: self._set_modes_checked(True)
        )
        self.unselect_all_button = QPushButton("Unselect All")
        self.unselect_all_button.setObjectName("unselectAllModesButton")
        self.unselect_all_button.clicked.connect(
            lambda: self._set_modes_checked(False)
        )

        if groups is None:
            layout = QGridLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setHorizontalSpacing(18)
            layout.setVerticalSpacing(8)
            layout.addWidget(self.select_all_button, 0, 0)
            layout.addWidget(self.unselect_all_button, 0, 1)
            column_count = 2
            visible_options = [
                (label, alias) for label, alias in MODE_OPTIONS
                if alias not in self.hidden_modes
            ]
            visible_options.sort(
                key=lambda option: translate_ui_text(option[0]).casefold()
            )
            row_count = (
                len(visible_options) + column_count - 1
            ) // column_count
            for index, (label, alias) in enumerate(visible_options):
                checkbox = self._add_mode_checkbox(
                    label,
                    (alias,),
                    selected,
                )
                layout.addWidget(
                    checkbox, index % row_count + 1, index // row_count
                )
        else:
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            controls = QGridLayout()
            controls.addWidget(self.select_all_button, 0, 0)
            controls.addWidget(self.unselect_all_button, 0, 1)
            layout.addLayout(controls)
            for title, options in groups:
                group = QGroupBox(title)
                group_layout = QGridLayout(group)
                group_layout.setHorizontalSpacing(18)
                group_layout.setVerticalSpacing(6)
                sorted_options = sorted(
                    options,
                    key=lambda option: translate_ui_text(
                        option[0]
                    ).casefold(),
                )
                row_count = (len(sorted_options) + 1) // 2
                for index, (label, aliases) in enumerate(sorted_options):
                    checkbox = self._add_mode_checkbox(
                        label,
                        aliases,
                        selected,
                    )
                    group_layout.addWidget(
                        checkbox, index % row_count, index // row_count
                    )
                layout.addWidget(group)

    def _add_mode_checkbox(self, label, aliases, selected):
        aliases = tuple(aliases)
        checkbox = QCheckBox(label)
        selected_aliases = set(aliases) & selected
        if selected_aliases and len(selected_aliases) < len(aliases):
            checkbox.setChecked(True)
            self._partial_alias_selections[checkbox] = selected_aliases
        else:
            checkbox.setChecked(bool(selected_aliases))
        tooltip = "Northstar console alias: " + ", ".join(aliases)
        if set(aliases) & FD_MODE_ALIASES:
            tooltip += (
                f"\nFrontier Defense gameplay requires the optional "
                f"{CARTOGRAPHY_UTILS_NAME} mod and generated Recast navigation."
            )
        if selected_aliases and len(selected_aliases) < len(aliases):
            tooltip += (
                "\nSome aliases were previously enabled; toggling this "
                "option applies to all of them."
            )
        checkbox.setToolTip(tooltip)
        checkbox.toggled.connect(
            lambda checked, source=checkbox, modes=aliases:
            self._on_mode_checkbox_toggled(source, modes, checked)
        )
        self._mode_checkboxes.append((checkbox, aliases))
        for alias in aliases:
            self.checkboxes.setdefault(alias, checkbox)
            self._alias_checkboxes.setdefault(alias, []).append(checkbox)
        return checkbox

    def _on_mode_checkbox_toggled(self, source, aliases, checked):
        self._partial_alias_selections.pop(source, None)
        for alias in aliases:
            for checkbox in self._alias_checkboxes[alias]:
                if checkbox.isChecked() == checked:
                    continue
                previous_blocked = checkbox.blockSignals(True)
                checkbox.setChecked(checked)
                checkbox.blockSignals(previous_blocked)
            self.mode_toggled.emit(alias, checked)
        self.modes_changed.emit()

    def _set_modes_checked(self, checked):
        selected_modes = set(self.selected_modes())
        changed_modes = [
            alias for _, alias in MODE_OPTIONS
            if (alias in selected_modes) != checked
        ]
        checkboxes = {
            checkbox for checkbox, _aliases in self._mode_checkboxes
        }
        target_state = (
            Qt.CheckState.Checked
            if checked else Qt.CheckState.Unchecked
        )
        for checkbox in checkboxes:
            if checkbox.checkState() != target_state:
                previous_blocked = checkbox.blockSignals(True)
                checkbox.setChecked(checked)
                checkbox.blockSignals(previous_blocked)
            self._partial_alias_selections.pop(checkbox, None)
        self._hidden_selected_modes = (
            set(self.hidden_modes) if checked else set()
        )
        for alias in changed_modes:
            self.mode_toggled.emit(alias, checked)
        self.modes_changed.emit()

    def selected_modes(self):
        selected = []
        for _, alias in MODE_OPTIONS:
            if alias in self._hidden_selected_modes:
                selected.append(alias)
                continue
            checkbox = self.checkboxes.get(alias)
            if checkbox is None:
                continue
            partial_selection = self._partial_alias_selections.get(checkbox)
            if (
                alias in partial_selection
                if partial_selection is not None
                else checkbox.isChecked()
            ):
                selected.append(alias)
        return selected


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(
            "Cartography - Titanfall 2 + Northstar hub for Minecraft maps"
        )
        self.setWindowIcon(QIcon(str(application_icon_path())))
        screen = QApplication.primaryScreen()
        available_size = (
            screen.availableGeometry().size()
            if screen is not None else None
        )
        self.ui_size, self.ui_scale = fit_window_to_screen(
            QSize(1020, 760),
            available_size,
        )
        self.setFixedSize(self.ui_size)
        self.active_worker = None
        self.progress_dialog = None
        self.success_callback = None
        self.texture_pack_download_worker = None
        self.friend_archive_worker = None
        self.friend_archive_progress_dialog = None
        self.community_archive_worker = None
        self.community_submission_worker = None
        self.community_submission_tempdir = None
        self.community_submission_progress_dialog = None
        self.community_submission_metadata = None
        self.community_publish_entry = None
        self.pending_ai_rebuild_modes = set()
        self.current_map_page = 0
        self.map_entries = []
        self.loadscreen_preview_directory = tempfile.TemporaryDirectory(
            prefix="mc2ns_loadscreen_preview_"
        )
        self.default_loadscreen_preview_path = (
            Path(self.loadscreen_preview_directory.name) / "default.png"
        )
        self.home_font_family = register_home_font()
        font = QFont(self.home_font_family)
        if self.ui_scale < 1.0:
            point_size = font.pointSizeF()
            if point_size <= 0:
                point_size = QApplication.font().pointSizeF()
            if point_size > 0:
                font.setPointSizeF(max(6.0, point_size * self.ui_scale))
        self.setFont(font)
        try:
            self.settings = load_settings()
            configured_mods_dir = self.settings.get("mods_dir")
            configured_mods_path = (
                Path(configured_mods_dir).expanduser()
                if isinstance(configured_mods_dir, str)
                and configured_mods_dir.strip()
                else None
            )
            has_valid_mods_dir = (
                configured_mods_path is not None
                and validate_mods_dir(configured_mods_path)
            )
            self.mods_dir = (
                configured_mods_path
                if has_valid_mods_dir
                else default_mods_dir()
            )
            has_available_mods_dir = (
                self.mods_dir is not None
                and validate_mods_dir(self.mods_dir)
            )
            self.requires_initial_configuration = not has_available_mods_dir
            if has_available_mods_dir and not has_valid_mods_dir:
                self.settings["mods_dir"] = str(
                    Path(self.mods_dir).resolve()
                )
            settings_error = ""
        except (OSError, ValueError, TypeError) as error:
            self.settings = {}
            self.mods_dir = default_mods_dir()
            self.requires_initial_configuration = True
            settings_error = f"Could not load settings: {error}"

        self.settings.pop("recast_executable", None)
        self.recast_executable = str(bundled_recast_executable())

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(*(
            _scaled_dimension(value, self.ui_scale)
            for value in (24, 10, 24, 14)
        ))
        root.setSpacing(_scaled_dimension(10, self.ui_scale))

        self.stack = QStackedWidget()
        self.home_page = self.build_home_page()
        self.home_content_stack.setCurrentWidget(self.community_view)
        self.map_settings_page = self.build_map_settings_page()
        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.map_settings_page)
        root.addWidget(self.stack, 1)

        self.setCentralWidget(central)
        check_icon_path = str(
            application_asset_path(Path("assets") / "checkbox-check.png")
        ).replace("\\", "/")
        style_sheet = """
            QMainWindow, QWidget {
                background-color: #0b121a;
                color: #e4eef6;
            }
            QDialog {
                background-color: #0b121a;
                color: #e4eef6;
            }
            QLabel { background: transparent; }
            QPushButton {
                color: #dceaf4;
                background: #152331;
                border: 1px solid #4D3D59;
                border-radius: 6px;
                padding: 8px 13px;
                min-height: 20px;
            }
            QPushButton:hover {
                color: #f3fbff;
                background: #1b3447;
                border-color: #B861FF;
            }
            QPushButton:disabled {
                color: #748697;
                background: #111b25;
                border-color: #37313D;
            }
            QPushButton#primaryButton {
                color: #f3fbff;
                background: #B861FF;
                border-color: #D18BFF;
                font-weight: 700;
            }
            QPushButton#primaryButton:hover { background: #C778FF; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit,
            QPlainTextEdit, QListWidget {
                color: #e2edf5;
                background: #0c1924;
                border: 1px solid #463652;
                border-radius: 6px;
                padding: 8px 10px;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
            QDoubleSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {
                border-color: #B861FF;
            }
            QComboBox::drop-down {
                width: 24px;
                border: none;
            }
            QComboBox QAbstractItemView {
                color: #e2edf5;
                background: #0c1924;
                selection-background-color: #4B2863;
                border: 1px solid #463652;
            }
            QGroupBox {
                color: #dceaf4;
                border: 1px solid #463652;
                border-radius: 9px;
                margin-top: 13px;
                padding: 14px;
                font-weight: 700;
                background: #0c1721;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: #D6A7FF;
            }
            QTabWidget::pane {
                background: #0c1721;
                border: 1px solid #3C2E48;
                border-radius: 7px;
                top: -1px;
            }
            QTabBar::tab {
                color: #9eb2c2;
                background: #101c27;
                border: 1px solid #3C2E48;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                padding: 9px 14px;
                margin-right: 3px;
            }
            QTabBar::tab:selected {
                color: #effaff;
                background: #3B2250;
                border-color: #B861FF;
            }
            QTabBar::tab:hover { color: #effaff; }
            QTabBar#mapEditorTabBar::tab:disabled {
                color: #666f78;
                background: #20252b;
                border-color: #30363d;
            }
            QTabBar#mapEditorTabBar::tab:disabled:hover {
                color: #666f78;
                background: #20252b;
            }
            QScrollArea { border: none; background: transparent; }
            QTableWidget::item:selected {
                background: #3B2250;
                color: #ffffff;
            }
            QCheckBox, QRadioButton { spacing: 8px; }
            QCheckBox::indicator, QRadioButton::indicator {
                width: 16px;
                height: 16px;
            }
            QCheckBox::indicator:unchecked {
                background: #0c1924;
                border: 1px solid #786686;
                border-radius: 3px;
            }
            QCheckBox::indicator:checked {
                background: #A548E6;
                border: 1px solid #D4A0FF;
                border-radius: 3px;
                image: url("CHECK_ICON_URL");
            }
            QRadioButton::indicator:unchecked {
                background: #0c1924;
                border: 1px solid #786686;
                border-radius: 8px;
            }
            QRadioButton::indicator:checked {
                background: #A548E6;
                border: 1px solid #D4A0FF;
                border-radius: 8px;
            }
            QAbstractItemView {
                selection-background-color: #4B2863;
                selection-color: #ffffff;
            }
            QProgressBar {
                color: #dceaf4;
                border: 1px solid #463652;
                border-radius: 5px;
                background: #0c1924;
                height: 14px;
            }
            QProgressBar::chunk {
                background: #B861FF;
                border-radius: 4px;
            }
            QToolTip {
                color: #eef8ff;
                background: #102330;
                border: 1px solid #B861FF;
                padding: 5px;
            }
        """
        self.setStyleSheet(
            _scale_stylesheet_dimensions(
                style_sheet.replace("CHECK_ICON_URL", check_icon_path),
                self.ui_scale,
            )
        )
        if self.requires_initial_configuration:
            self.map_navigation_button.setEnabled(False)
            self.community_button.setEnabled(False)
            self.create_button.setEnabled(False)
            self.configuration_cancel_button.hide()
        self.refresh_maps()
        if settings_error:
            self.home_status.setText(settings_error)
            self.configuration_status.setText(settings_error)
            self.configuration_status.show()

    def build_home_page(self):
        page = QWidget()
        page.setObjectName("homePage")
        page.setFont(QFont(self.home_font_family))
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        hero = HomeHeroBanner()
        self.home_hero_banner = hero
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 16, 24, 18)
        hero_layout.setSpacing(18)
        brand_icon = QLabel()
        brand_icon.setObjectName("homeBrandIcon")
        brand_icon.setPixmap(
            QPixmap(str(application_asset_path(
                Path("assets") / "cartography-icon.png"
            ))).scaled(
                72,
                72,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        hero_layout.addWidget(brand_icon)
        brand_copy = QVBoxLayout()
        brand_copy.setSpacing(1)
        brand_title = QLabel("CARTOGRAPHY")
        brand_title.setObjectName("homeBrandTitle")
        brand_subtitle = QLabel(
            "Titanfall 2 + Northstar hub for Minecraft maps"
        )
        brand_subtitle.setObjectName("homeBrandSubtitle")
        brand_copy.addWidget(brand_title)
        brand_copy.addWidget(brand_subtitle)
        hero_layout.addLayout(brand_copy)
        hero_layout.addStretch(1)
        layout.addWidget(hero)

        content_row = QHBoxLayout()
        content_row.setSpacing(14)
        sidebar = QFrame()
        sidebar.setObjectName("homeSidebar")
        sidebar.setFixedWidth(182)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(10, 18, 10, 14)
        sidebar_layout.setSpacing(8)
        navigation_title = QLabel("NAVIGATION")
        navigation_title.setObjectName("homeNavigationTitle")
        sidebar_layout.addWidget(navigation_title)
        self.community_button = QPushButton("Community")
        self.community_button.setObjectName("homeNavigationActive")
        self.community_button.setFixedHeight(46)
        self.community_button.clicked.connect(self.open_community)
        sidebar_layout.addWidget(self.community_button)
        self.map_navigation_button = QPushButton("My Maps")
        self.map_navigation_button.setObjectName("homeNavigationButton")
        self.map_navigation_button.setFixedHeight(46)
        self.map_navigation_button.clicked.connect(self.open_maps_panel)
        sidebar_layout.addWidget(self.map_navigation_button)
        self.settings_button = QPushButton("Configuration")
        self.settings_button.setObjectName("homeNavigationButton")
        self.settings_button.setFixedHeight(46)
        self.settings_button.clicked.connect(self.open_configuration)
        sidebar_layout.addWidget(self.settings_button)
        self.help_button = QPushButton("Ayuda")
        self.help_button.setObjectName("homeNavigationButton")
        self.help_button.setFixedHeight(46)
        self.help_button.clicked.connect(self.open_help)
        sidebar_layout.addWidget(self.help_button)
        self.report_bug_button = QPushButton("Report error")
        self.report_bug_button.setObjectName("homeNavigationButton")
        self.report_bug_button.setFixedHeight(46)
        self.report_bug_button.clicked.connect(self.open_bug_report)
        sidebar_layout.addWidget(self.report_bug_button)
        sidebar_layout.addStretch(1)
        content_row.addWidget(sidebar)

        panel = QFrame()
        panel.setObjectName("homeMapPanel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(18, 16, 18, 14)
        panel_layout.setSpacing(10)

        self.home_content_stack = QStackedWidget()
        self.map_list_view = QWidget()
        map_list_layout = QVBoxLayout(self.map_list_view)
        map_list_layout.setContentsMargins(0, 0, 0, 0)
        map_list_layout.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)
        title_column = QVBoxLayout()
        title_column.setSpacing(1)
        self.home_heading = QLabel("Minecraft Ports")
        self.home_heading.setObjectName("homeHeading")
        self.map_count_label = QLabel("0 Minecraft ports found.")
        self.map_count_label.setObjectName("homeMapCount")
        title_column.addWidget(self.home_heading)
        title_column.addWidget(self.map_count_label)
        toolbar.addLayout(title_column)
        toolbar.addStretch(1)
        sort_label = QLabel("SORT BY")
        sort_label.setObjectName("homeSortLabel")
        toolbar.addWidget(sort_label)
        self.sort_selector = QComboBox()
        self.sort_selector.setObjectName("homeSortSelector")
        self.sort_selector.addItem("ID", "id")
        self.sort_selector.addItem("Map name", "name")
        self.sort_selector.addItem("Last Modified (newest first)", "modified")
        saved_sort = self.settings.get("map_sort", "id")
        saved_index = self.sort_selector.findData(saved_sort)
        if saved_index >= 0:
            self.sort_selector.setCurrentIndex(saved_index)
        self.sort_selector.currentIndexChanged.connect(self.on_sort_changed)
        toolbar.addWidget(self.sort_selector)
        self.create_button = QPushButton("Create Map")
        self.create_button.setObjectName("homeCreateButton")
        self.create_button.clicked.connect(self.open_create_dialog)
        toolbar.addWidget(self.create_button)
        self.home_action_buttons_layout = toolbar
        map_list_layout.addLayout(toolbar)

        self.map_table = QTableWidget(0, 4)
        self.map_table.setObjectName("homeMapTable")
        self.map_table.setHorizontalHeaderLabels([
            "Actions", "ID", "Map name", "Last Modified",
        ])
        self.map_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.map_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.map_table.setAlternatingRowColors(True)
        self.map_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.map_table.verticalHeader().setVisible(False)
        self.map_table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.map_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.map_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Fixed
        )
        self.map_table.setColumnWidth(0, 148)
        self.map_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.map_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.map_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents
        )
        header = self.map_table.horizontalHeader()
        header.setSectionsMovable(True)
        header.moveSection(2, 0)
        header.moveSection(1, 3)
        header.setSectionsMovable(False)
        header.setFixedHeight(38)
        self.map_table.setIconSize(QSize(72, 40))
        self.map_table.setFixedHeight(38 + MAPS_PER_PAGE * 48 + 2)
        self.map_table.cellClicked.connect(self.open_selected_map)
        map_list_layout.addWidget(self.map_table)

        self.home_status = QLabel()
        self.home_status.setObjectName("homeStatus")
        self.home_status.setWordWrap(True)
        self.home_status.setMaximumHeight(44)
        self.home_status.hide()
        map_list_layout.addWidget(self.home_status)

        pager = QHBoxLayout()
        pager.setSpacing(8)
        self.home_footer_label = QLabel("Showing 0-0 of 0 maps")
        self.home_footer_label.setObjectName("homeFooter")
        pager.addWidget(self.home_footer_label)
        pager.addStretch(1)
        self.previous_page_button = QPushButton("Previous")
        self.previous_page_button.setObjectName("mapPageButton")
        self.previous_page_button.clicked.connect(
            lambda: self.show_map_page(self.current_map_page - 1)
        )
        pager.addWidget(self.previous_page_button)
        self.map_page_label = QLabel("Page 1 of 1")
        self.map_page_label.setObjectName("mapPageLabel")
        pager.addWidget(self.map_page_label)
        self.next_page_button = QPushButton("Next")
        self.next_page_button.setObjectName("mapPageButton")
        self.next_page_button.clicked.connect(
            lambda: self.show_map_page(self.current_map_page + 1)
        )
        pager.addWidget(self.next_page_button)
        map_list_layout.addLayout(pager)

        self.home_content_stack.addWidget(self.map_list_view)
        self.configuration_page = self.build_configuration_page()
        self.home_content_stack.addWidget(self.configuration_page)
        self.community_view = self.build_community_page()
        self.home_content_stack.addWidget(self.community_view)
        self.community_publish_page = self.build_community_publish_page()
        self.home_content_stack.addWidget(self.community_publish_page)
        self.help_page = self.build_help_page()
        self.home_content_stack.addWidget(self.help_page)
        panel_layout.addWidget(self.home_content_stack, 1)
        content_row.addWidget(panel, 1)
        layout.addLayout(content_row, 1)

        page.setStyleSheet("""
            QWidget#homePage {
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #101b27, stop:1 #060b12
                );
                color: #e7f2fb;
            }
            QWidget#homePage QLabel {
                background: transparent;
            }
            QWidget#homePage QFrame#homeSidebar,
            QWidget#homePage QFrame#homeMapPanel {
                border: 1px solid #3B2F46;
                border-radius: 12px;
                background-color: #09121c;
            }
            QWidget#homePage QWidget#homeHeroBanner {
                border: 1px solid #60377C;
                border-radius: 12px;
            }
            QLabel#homeBrandTitle {
                color: #f3f8fc;
                font-size: 29px;
                font-weight: 800;
                letter-spacing: 3px;
            }
            QLabel#homeBrandSubtitle {
                color: #9ab0c1;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 4px;
            }
            QLabel#homeNavigationTitle,
            QLabel#homeSortLabel {
                color: #8ca5b8;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
            }
            QLabel#homeHeading {
                color: #edf7ff;
                font-size: 24px;
                font-weight: 700;
            }
            QLabel#homeMapCount, QLabel#homeSidebarNote,
            QLabel#homeStatus {
                color: #9aabba;
            }
            QLabel#configurationStatus {
                color: #f0bc7a;
            }
            QPushButton#homeNavigationActive,
            QPushButton#homeNavigationButton {
                text-align: left;
                padding-left: 14px;
                border-radius: 7px;
                font-weight: 700;
            }
            QPushButton#homeNavigationActive {
                color: #e9faff;
                background: #3B2250;
                border: 1px solid #B861FF;
            }
            QPushButton#homeNavigationButton {
                color: #9eb2c2;
                background: transparent;
                border: 1px solid transparent;
            }
            QPushButton#homeNavigationButton:hover {
                color: #e7f2fb;
                background: #132431;
                border-color: #4A3655;
            }
            QPushButton#homeCreateButton {
                color: #f3fbff;
                font-size: 14px;
                font-weight: 700;
                padding: 9px 18px;
                border: 1px solid #D18BFF;
                border-radius: 7px;
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #B861FF, stop:1 #9638D4
                );
            }
            QPushButton#homeCreateButton:hover {
                background: #C778FF;
            }
            QPushButton#saveConfigurationButton {
                color: #f3fbff;
                background: #B861FF;
                border: 1px solid #D18BFF;
                font-weight: 700;
            }
            QPushButton#saveConfigurationButton:hover {
                background: #C778FF;
            }
            QComboBox#homeSortSelector {
                min-width: 120px;
                max-height: 32px;
                padding: 5px 8px;
                font-size: 11px;
                color: #dceaf4;
                background: #0c1722;
                border: 1px solid #4A3955;
                border-radius: 6px;
            }
            QTableWidget#homeMapTable {
                color: #deebf5;
                background: #07111b;
                alternate-background-color: #0a1621;
                border: 1px solid #3D2F49;
                border-radius: 8px;
                gridline-color: #33263E;
                selection-background-color: #3B2250;
                selection-color: #ffffff;
            }
            QTableWidget#homeMapTable::item {
                padding: 5px 10px;
                border-bottom: 1px solid #342841;
            }
            QTableWidget#homeMapTable::item:selected {
                background: #3B2250;
                border-top: 1px solid #B861FF;
                border-bottom: 1px solid #B861FF;
            }
            QWidget#homePage QHeaderView::section {
                color: #9bb2c3;
                padding: 9px 10px;
                background: #0d1a26;
                border: none;
                border-bottom: 1px solid #483653;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton#editMapButton {
                background: #102a3a;
                border: 1px solid #7541A1;
                border-radius: 6px;
            }
            QPushButton#editMapButton:hover {
                background: #4B2863;
                border-color: #D18BFF;
            }
            QPushButton#deleteMapButton {
                background: #291b21;
                border: 1px solid #9a4c55;
                border-radius: 6px;
            }
            QPushButton#deleteMapButton:hover {
                background: #43232b;
                border-color: #e45c68;
            }
            QLabel#homeFooter {
                color: #c1d0dd;
                padding: 4px 2px;
            }
            QLabel#mapPageLabel {
                color: #c6d9e7;
                padding: 0 7px;
                font-weight: 700;
            }
            QPushButton#mapPageButton {
                color: #cbe4ef;
                background: #10212e;
                border: 1px solid #493857;
                border-radius: 6px;
                padding: 6px 12px;
                min-height: 18px;
            }
            QPushButton#mapPageButton:hover {
                background: #153449;
                border-color: #B861FF;
            }
            QPushButton#mapPageButton:disabled {
                color: #61798b;
                background: #0b151e;
                border-color: #36303D;
            }
            QGroupBox#texturePacksGroup {
                background: #0a1a25;
                border-color: #60377C;
            }
            QLabel#configurationSubtitle,
            QLabel#configurationHelp {
                color: #9fb3c1;
            }
            QLabel#communityTagChip {
                color: #ead8fb;
                background: #28183A;
                border: 1px solid #7541A1;
                border-radius: 9px;
                padding: 3px 8px;
                font-size: 9px;
                font-weight: 700;
            }
            QLabel#communityPublishStatus {
                color: #ffe0bd;
                background: #2b1d12;
                border: 1px solid #a86130;
                border-radius: 6px;
                padding: 9px 12px;
                font-weight: 700;
            }
            QLabel#communityPublishStatus[status="working"] {
                color: #ead8fb;
                background: #28183A;
                border-color: #7541A1;
            }
            QLabel#communityPublishStatus[status="success"] {
                color: #c9f5d3;
                background: #11291b;
                border-color: #3b9a5a;
            }
            QLabel#communityPublishStatus[status="error"] {
                color: #ffd1d1;
                background: #321919;
                border-color: #aa4747;
            }
            QLabel#texturePackHelp {
                color: #dec7ee;
                background: #1A1223;
                border: 1px solid #55346C;
                border-radius: 6px;
                padding: 10px 12px;
            }
        """)
        return page

    def build_community_page(self):
        page = QWidget()
        page.setObjectName("communityPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.community_content_stack = QStackedWidget()
        gallery_page = QWidget()
        gallery_layout = QVBoxLayout(gallery_page)
        gallery_layout.setContentsMargins(0, 0, 0, 0)
        gallery_layout.setSpacing(8)
        self.community_heading = QLabel("Community Maps")
        self.community_heading.setObjectName("homeHeading")
        gallery_layout.addWidget(self.community_heading)
        self.community_subtitle = QLabel(
            "Browse and download Community maps from GitHub. Hover over a map to preview its gallery."
        )
        self.community_subtitle.setObjectName("configurationSubtitle")
        self.community_subtitle.setWordWrap(True)
        gallery_layout.addWidget(self.community_subtitle)
        community_filters = QHBoxLayout()
        self.community_search_edit = QLineEdit()
        self.community_search_edit.setObjectName("communitySearchEdit")
        self.community_search_edit.setPlaceholderText("Search by map name...")
        self.community_search_edit.setClearButtonEnabled(True)
        self.community_search_edit.textChanged.connect(
            self.filter_community_gallery
        )
        community_filters.addWidget(self.community_search_edit, 1)
        self.community_mode_filter = QComboBox()
        self.community_mode_filter.setObjectName("communityModeFilter")
        self.community_mode_filter.setMinimumWidth(
            _scaled_dimension(210, self.ui_scale)
        )
        self.community_mode_filter.currentIndexChanged.connect(
            self.filter_community_gallery
        )
        community_filters.addWidget(self.community_mode_filter)
        gallery_layout.addLayout(community_filters)
        self.community_status_label = QLabel()
        self.community_status_label.setObjectName("configurationHelp")
        self.community_status_label.setWordWrap(True)
        self.community_status_label.hide()
        gallery_layout.addWidget(self.community_status_label)

        gallery_scroll = QScrollArea()
        gallery_scroll.setWidgetResizable(True)
        gallery_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        gallery_content = QWidget()
        gallery_content_layout = QVBoxLayout(gallery_content)
        gallery_content_layout.setContentsMargins(2, 4, 2, 8)
        gallery_content_layout.setSpacing(10)
        self.community_empty_label = QLabel(
            "No community map packages were found in the Community folder."
        )
        self.community_empty_label.setObjectName("communityEmptyLabel")
        self.community_empty_label.setWordWrap(True)
        gallery_content_layout.addWidget(self.community_empty_label)
        self.community_grid = QWidget()
        self.community_grid_layout = QGridLayout(self.community_grid)
        self.community_grid_layout.setContentsMargins(0, 0, 0, 0)
        self.community_grid_layout.setHorizontalSpacing(12)
        self.community_grid_layout.setVerticalSpacing(12)
        gallery_content_layout.addWidget(self.community_grid)
        gallery_content_layout.addStretch(1)
        gallery_scroll.setWidget(gallery_content)
        self.community_gallery_viewport = gallery_scroll.viewport()
        gallery_scroll.verticalScrollBar().valueChanged.connect(
            self.hide_community_hover_previews
        )
        gallery_layout.addWidget(gallery_scroll, 1)
        self.community_content_stack.addWidget(gallery_page)

        detail_page = QWidget()
        detail_layout = QVBoxLayout(detail_page)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(8)
        detail_toolbar = QHBoxLayout()
        self.community_back_button = QPushButton("← Community")
        self.community_back_button.setObjectName("mapPageButton")
        self.community_back_button.clicked.connect(self.show_community_gallery)
        detail_toolbar.addWidget(self.community_back_button)
        detail_toolbar.addStretch(1)
        detail_layout.addLayout(detail_toolbar)

        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        detail_content = QWidget()
        detail_content_layout = QVBoxLayout(detail_content)
        detail_content_layout.setContentsMargins(2, 2, 2, 8)
        detail_content_layout.setSpacing(12)

        overview = QHBoxLayout()
        self.community_detail_loadscreen = QLabel()
        self.community_detail_loadscreen.setFixedSize(
            _scaled_size(256, 144, self.ui_scale)
        )
        self.community_detail_loadscreen.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.community_detail_loadscreen.setStyleSheet(
            "background: #08131d; border: 1px solid #51405B; border-radius: 6px;"
        )
        overview.addWidget(self.community_detail_loadscreen)
        metadata = QVBoxLayout()
        self.community_detail_name = QLabel()
        self.community_detail_name.setProperty("preserveText", True)
        self.community_detail_name.setObjectName("homeHeading")
        self.community_detail_name.setWordWrap(True)
        self.community_detail_tags = QWidget()
        self.community_detail_tags.setObjectName("communityDetailTags")
        self.community_detail_tags_layout = QHBoxLayout(
            self.community_detail_tags
        )
        self.community_detail_tags_layout.setContentsMargins(0, 0, 0, 0)
        self.community_detail_tags_layout.setSpacing(6)
        self.community_detail_tag_labels = []
        for _tag in COMMUNITY_TAGS:
            chip = QLabel()
            chip.setObjectName("communityTagChip")
            chip.setProperty("preserveText", True)
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip.hide()
            self.community_detail_tags_layout.addWidget(
                chip,
                0,
                Qt.AlignmentFlag.AlignLeft,
            )
            self.community_detail_tag_labels.append(chip)
        self.community_detail_tags_layout.addStretch(1)
        self.community_detail_tags.hide()
        self.community_detail_author = QLabel()
        self.community_detail_created = QLabel()
        self.community_detail_modes = QLabel()
        for label in (
            self.community_detail_author,
            self.community_detail_created,
            self.community_detail_modes,
        ):
            label.setObjectName("configurationSubtitle")
            label.setWordWrap(True)
        metadata.addWidget(self.community_detail_name)
        metadata.addWidget(self.community_detail_tags)
        metadata.addSpacing(6)
        metadata.addWidget(self.community_detail_author)
        metadata.addWidget(self.community_detail_created)
        metadata.addWidget(self.community_detail_modes)
        metadata.addStretch(1)
        overview.addLayout(metadata, 1)
        detail_content_layout.addLayout(overview)

        description_group = QGroupBox("Description")
        description_layout = QVBoxLayout(description_group)
        self.community_detail_description = QLabel()
        self.community_detail_description.setProperty("preserveText", True)
        self.community_detail_description.setWordWrap(True)
        description_layout.addWidget(self.community_detail_description)
        detail_content_layout.addWidget(description_group)

        gallery_group = QGroupBox("Gallery")
        gallery_group.setObjectName("communityGalleryGroup")
        gallery_layout = QVBoxLayout(gallery_group)
        self.community_gallery_preview = ClickableImageLabel()
        self.community_gallery_preview.setObjectName("communityGalleryPreview")
        self.community_gallery_preview.setFixedSize(
            _scaled_size(640, 360, self.ui_scale)
        )
        self.community_gallery_preview.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.community_gallery_preview.clicked.connect(
            self.open_community_gallery_image
        )
        gallery_layout.addWidget(self.community_gallery_preview)
        gallery_navigation = QHBoxLayout()
        self.community_previous_image = QPushButton("←")
        self.community_previous_image.setAccessibleName("Previous gallery image")
        self.community_previous_image.clicked.connect(
            lambda: self.change_community_gallery_image(-1)
        )
        gallery_navigation.addWidget(self.community_previous_image)
        self.community_gallery_counter = QLabel("1 of 4")
        self.community_gallery_counter.setObjectName("communityGalleryCounter")
        gallery_navigation.addWidget(
            self.community_gallery_counter, 1, Qt.AlignmentFlag.AlignCenter
        )
        self.community_next_image = QPushButton("→")
        self.community_next_image.setAccessibleName("Next gallery image")
        self.community_next_image.clicked.connect(
            lambda: self.change_community_gallery_image(1)
        )
        gallery_navigation.addWidget(self.community_next_image)
        gallery_layout.addLayout(gallery_navigation)
        self.community_thumbnails_widget = QWidget()
        self.community_thumbnails_layout = QHBoxLayout(
            self.community_thumbnails_widget
        )
        self.community_thumbnails_layout.setContentsMargins(0, 4, 0, 0)
        self.community_thumbnails_layout.setSpacing(8)
        self.community_thumbnails_layout.addStretch(1)
        gallery_layout.addWidget(self.community_thumbnails_widget)
        detail_content_layout.addWidget(gallery_group)

        self.community_download_button = QPushButton("Download Map")
        self.community_download_button.setObjectName("primaryButton")
        self.community_download_button.clicked.connect(
            self.confirm_community_download
        )
        detail_content_layout.addWidget(
            self.community_download_button, 0, Qt.AlignmentFlag.AlignRight
        )
        detail_content_layout.addStretch(1)
        detail_scroll.setWidget(detail_content)
        detail_layout.addWidget(detail_scroll, 1)
        self.community_content_stack.addWidget(detail_page)
        layout.addWidget(self.community_content_stack, 1)
        return page

    def build_community_publish_page(self):
        page = QWidget()
        page.setObjectName("communityPublishPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        heading = QLabel("Publicar mapa en Community")
        heading.setObjectName("homeHeading")
        toolbar.addWidget(heading)
        toolbar.addStretch(1)
        back_button = QPushButton("Volver a mis mapas")
        back_button.setObjectName("mapPageButton")
        back_button.clicked.connect(self.open_maps_panel)
        toolbar.addWidget(back_button)
        layout.addLayout(toolbar)

        introduction = QLabel(
            "Completa la información del mapa. La publicación se enviará "
            "de forma privada para revisión antes de aparecer en Community."
        )
        introduction.setObjectName("configurationSubtitle")
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        self.community_publish_status = QLabel()
        self.community_publish_status.setObjectName(
            "communityPublishStatus"
        )
        self.community_publish_status.setWordWrap(True)
        self.community_publish_status.hide()
        layout.addWidget(self.community_publish_status)

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.community_publish_name_edit = QLineEdit()
        self.community_publish_name_edit.setProperty("preserveText", True)
        self.community_publish_name_edit.setObjectName(
            "communityPublishDisplayName"
        )
        self.community_publish_name_edit.setMaxLength(80)
        form.addRow("Nombre del mapa", self.community_publish_name_edit)

        self.community_publish_author_edit = QLineEdit()
        self.community_publish_author_edit.setProperty("preserveText", True)
        self.community_publish_author_edit.setObjectName(
            "communityPublishAuthor"
        )
        self.community_publish_author_edit.setMaxLength(80)
        self.community_publish_author_edit.setPlaceholderText(
            "Nombre que se mostrará como autor"
        )
        form.addRow("Autor", self.community_publish_author_edit)

        self.community_publish_description_edit = QTextEdit()
        self.community_publish_description_edit.setObjectName(
            "communityPublishDescription"
        )
        self.community_publish_description_edit.setPlaceholderText(
            "Describe el mapa, sus características y cualquier detalle útil."
        )
        self.community_publish_description_edit.setMinimumHeight(78)
        form.addRow("Descripción", self.community_publish_description_edit)

        loadscreen_row = QWidget()
        loadscreen_layout = QHBoxLayout(loadscreen_row)
        loadscreen_layout.setContentsMargins(0, 0, 0, 0)
        loadscreen_layout.setSpacing(12)
        self.community_publish_loadscreen_preview = QLabel(
            "No se seleccionó una imagen"
        )
        self.community_publish_loadscreen_preview.setObjectName(
            "communityPublishLoadscreenPreview"
        )
        self.community_publish_loadscreen_preview.setFixedSize(
            _scaled_size(256, 144, self.ui_scale)
        )
        self.community_publish_loadscreen_preview.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.community_publish_loadscreen_preview.setWordWrap(True)
        self.community_publish_loadscreen_preview.setStyleSheet(
            "background: #08131d; border: 1px solid #51405B; border-radius: 6px;"
        )
        loadscreen_layout.addWidget(self.community_publish_loadscreen_preview)
        select_loadscreen_button = QPushButton("Elegir pantalla de carga")
        select_loadscreen_button.clicked.connect(
            self.select_community_loadscreen
        )
        loadscreen_layout.addWidget(select_loadscreen_button, 0, Qt.AlignmentFlag.AlignTop)
        loadscreen_layout.addStretch(1)
        form.addRow("Pantalla de carga", loadscreen_row)

        gallery_row = QWidget()
        gallery_layout = QVBoxLayout(gallery_row)
        gallery_layout.setContentsMargins(0, 0, 0, 0)
        self.community_publish_gallery_list = QListWidget()
        self.community_publish_gallery_list.setObjectName(
            "communityPublishGalleryImages"
        )
        self.community_publish_gallery_list.setMaximumHeight(82)
        gallery_layout.addWidget(self.community_publish_gallery_list)
        gallery_actions = QHBoxLayout()
        self.community_publish_add_image_button = QPushButton(
            "Agregar capturas (máximo 4)"
        )
        self.community_publish_add_image_button.clicked.connect(
            self.add_community_gallery_images
        )
        gallery_actions.addWidget(self.community_publish_add_image_button)
        self.community_publish_remove_image_button = QPushButton(
            "Quitar seleccionada"
        )
        self.community_publish_remove_image_button.clicked.connect(
            self.remove_community_gallery_images
        )
        self.community_publish_remove_image_button.setEnabled(False)
        gallery_actions.addWidget(self.community_publish_remove_image_button)
        gallery_actions.addStretch(1)
        gallery_layout.addLayout(gallery_actions)
        self.community_publish_gallery_list.itemSelectionChanged.connect(
            self._update_community_gallery_actions
        )
        form.addRow("Capturas adicionales (opcional)", gallery_row)
        layout.addLayout(form)

        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_button = QPushButton("Cancelar")
        cancel_button.clicked.connect(self.open_maps_panel)
        footer.addWidget(cancel_button)
        self.community_publish_button = QPushButton("Publicar")
        self.community_publish_button.setObjectName("primaryButton")
        self.community_publish_button.clicked.connect(
            self.confirm_community_publication
        )
        footer.addWidget(self.community_publish_button)
        layout.addLayout(footer)
        return page

    def build_help_page(self):
        page = QWidget()
        page.setObjectName("helpCenterPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        heading = QLabel("Centro de ayuda")
        heading.setObjectName("homeHeading")
        layout.addWidget(heading)
        introduction = QLabel(
            "Respuestas sobre cómo jugar, crear y publicar mapas de Cartography."
        )
        introduction.setObjectName("configurationSubtitle")
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        sections = [
            (
                "01 · Jugar mapas de Cartography",
                [
                    (
                        "¿Qué necesito para jugar mapas de Cartography?",
                        "Necesitas una copia legítima de Titanfall 2 con "
                        "Northstar instalado y configurado. Descarga los mapas "
                        "desde la sección Comunidad de Cartography "
                        "(recomendado) o instala manualmente el mod del mapa.",
                    ),
                    (
                        "¿Cómo instalo e inicio un mapa de Cartography?",
                        "Una vez instalado, inicia Titanfall 2 a través de "
                        "Northstar. El mapa debería aparecer en la lista de "
                        "mods. Selecciónalo al alojar una partida privada o "
                        "únete a un servidor que lo esté ejecutando.",
                    ),
                    (
                        "¿Todos los jugadores deben descargar el mapa?",
                        "Sí. Cada jugador debe tener el mapa instalado antes "
                        "de unirse a la partida.",
                    ),
                    (
                        "¿Qué modos de juego son compatibles?",
                        "Cada mapa admite los modos habilitados por su creador. "
                        "Titanfall 2 solo permite seleccionar modos compatibles "
                        "con ese mapa.",
                    ),
                    (
                        "¿Los mapas de Cartography reciben actualizaciones?",
                        "Los mapas de la Comunidad son publicaciones "
                        "independientes y no reciben actualizaciones. Si se "
                        "edita un mapa compartido en privado, su creador debe "
                        "compartir la nueva versión para que los jugadores "
                        "puedan instalarla.",
                    ),
                    (
                        "¿Cómo desinstalo un mapa de Cartography?",
                        "Elimina el mapa desde Mis mapas en Cartography o borra "
                        "manualmente su mod de la carpeta de mods de Titanfall 2.",
                    ),
                    (
                        "¿Qué hago si un mapa no carga?",
                        "Envía un reporte de error desde Cartography y adjunta "
                        "el mapa afectado y, si corresponde, el registro del "
                        "fallo.",
                    ),
                ],
            ),
            (
                "02 · Crear mapas de Cartography",
                [
                    (
                        "¿Cómo creo mi primer mapa de Cartography?",
                        "Ve a Mis mapas > Crear mapa y selecciona la carpeta "
                        "de tu mundo de Minecraft. Si quieres, indica un rango "
                        "de coordenadas. Configura el mapa mientras se procesa "
                        "en segundo plano. Cartography instala automáticamente "
                        "el mod resultante en la carpeta de mods de Titanfall 2 "
                        "que hayas configurado.",
                    ),
                    (
                        "¿Qué versiones de Minecraft son compatibles?",
                        "Solo se admite Java Edition. Las versiones 26.3 "
                        "(recomendada) y 1.20.6 ofrecen la mejor compatibilidad. "
                        "Es posible que funcionen versiones cercanas, pero no "
                        "se garantiza la compatibilidad completa. Para otras "
                        "versiones o mundos de Bedrock, prueba Chunker para "
                        "convertirlos a una versión compatible de Java, si está "
                        "disponible. Consulta el sitio web de Chunker.",
                    ),
                    (
                        "¿Necesito experiencia en modding o programación?",
                        "No. Cartography genera automáticamente las apariciones "
                        "de pilotos y Titanes, las banderas y otros elementos "
                        "de juego. Conocer las coordenadas de Minecraft es útil "
                        "para recortar el mundo. Revisa y ajusta las ubicaciones "
                        "generadas para mejorar la partida.",
                    ),
                    (
                        "¿Hay límites de tamaño para los mapas?",
                        "Recomendamos no superar los 300 × 300 bloques en "
                        "horizontal ni los 100 bloques en vertical. Es una "
                        "orientación, no un límite fijo: también influyen la "
                        "complejidad y las restricciones del motor. Usa a Steve "
                        "como referencia aproximada del tamaño de un piloto.",
                    ),
                    (
                        "¿Qué bloques y características de Minecraft son compatibles?",
                        "Se admiten los bloques estándar de vanilla. No se "
                        "admiten bloques de comandos, bloques invisibles o "
                        "técnicos, redstone funcional, criaturas u otras "
                        "entidades ni bloques de mods. La compatibilidad puede "
                        "variar según el bloque.",
                    ),
                    (
                        "¿Cómo configuro mi mapa?",
                        "Durante la creación, elige los modos de juego, los "
                        "bloques interactivos (puertas, palancas y botones; E "
                        "por defecto) y la cantidad de baterías para Último "
                        "Titán en pie. Después, regenera o coloca manualmente "
                        "apariciones, banderas y otros elementos de juego, y "
                        "personaliza el nombre del mapa y la pantalla de carga.",
                    ),
                    (
                        "¿Cómo pruebo mi mapa?",
                        "Inicia Titanfall 2 a través de Northstar y comienza "
                        "una partida privada. El mapa recién creado debería "
                        "aparecer al final del selector de mapas. Selecciónalo "
                        "e inicia la partida.",
                    ),
                ],
            ),
            (
                "03 · Publicar mapas en la Comunidad",
                [
                    (
                        "¿Cómo publico mi mapa en la Comunidad?",
                        "En Mis mapas, pulsa el icono Compartir junto al mapa y "
                        "elige Enviar a la Comunidad. El equipo de Cartography "
                        "revisa y prueba manualmente los envíos cada semana. "
                        "La publicación no es inmediata ni está garantizada.",
                    ),
                    (
                        "¿Qué requisitos hay para publicar?",
                        "Cada mapa se evalúa individualmente. Al menos un modo "
                        "debería poder jugarse y contar con apariciones "
                        "razonables, objetivos y un flujo de juego coherente. "
                        "Cuando corresponda, los Titanes deben poder desplazarse "
                        "y combatir eficazmente.",
                    ),
                    (
                        "¿Puedo publicar un mapa de Minecraft creado por otra persona?",
                        "Sí, siempre que tengas permiso o una licencia que "
                        "autorice su adaptación y redistribución. Da crédito a "
                        "la persona creadora original y respeta las condiciones "
                        "de la licencia. No redistribuyas mapas de pago sin "
                        "autorización ni presentes el trabajo de otra persona "
                        "como propio. Que una descarga sea gratuita no concede "
                        "automáticamente esos derechos.",
                    ),
                    (
                        "¿Cómo personalizo la ficha de mi mapa en la Comunidad?",
                        "Elige un nombre para el mapa y para su autor, una "
                        "pantalla de carga personalizada y hasta cuatro "
                        "capturas adicionales. Se conservan los ajustes "
                        "existentes y los modos de juego compatibles. Todos "
                        "los envíos requieren aprobación manual.",
                    ),
                    (
                        "¿Puedo retirar mi mapa de la Comunidad?",
                        "Sí. Contacta a frannmar1 por Discord para solicitar "
                        "que lo retiren. El equipo de Cartography gestiona "
                        "manualmente estas solicitudes.",
                    ),
                ],
            ),
        ]

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 4, 8)
        content_layout.setSpacing(10)
        self.help_section_buttons = []

        for index, (title, questions) in enumerate(sections):
            section = QWidget()
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(0, 0, 0, 4)
            section_layout.setSpacing(0)

            toggle = QPushButton(f"▶ {title}")
            toggle.setObjectName("helpSectionToggle")
            toggle.setAccessibleName(title)
            toggle.setCheckable(True)
            toggle.setMinimumHeight(48)
            section_layout.addWidget(toggle)

            answers = QWidget()
            answers.setObjectName("helpSectionContent")
            answers_layout = QVBoxLayout(answers)
            answers_layout.setContentsMargins(16, 10, 16, 16)
            answers_layout.setSpacing(6)
            for question, answer in questions:
                question_label = QLabel(question)
                question_label.setObjectName("helpQuestion")
                question_label.setWordWrap(True)
                answer_label = QLabel(answer)
                answer_label.setObjectName("helpAnswer")
                answer_label.setWordWrap(True)
                answers_layout.addWidget(question_label)
                answers_layout.addWidget(answer_label)
                answers_layout.addSpacing(8)
            answers.setVisible(index == 0)
            section_layout.addWidget(answers)
            toggle.toggled.connect(answers.setVisible)
            toggle.toggled.connect(
                lambda expanded, button=toggle, label=title:
                    button.setText(
                        f"{'▼' if expanded else '▶'} {label}"
                    )
            )
            toggle.setChecked(index == 0)
            self.help_section_buttons.append(toggle)
            content_layout.addWidget(section)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        page.setStyleSheet("""
            QPushButton#helpSectionToggle {
                text-align: left;
                padding: 10px 14px;
                border: 1px solid #4A3655;
                border-radius: 7px;
                background: #132431;
                color: #e7f2fb;
                font-size: 15px;
                font-weight: 700;
            }
            QPushButton#helpSectionToggle:hover,
            QPushButton#helpSectionToggle:checked {
                background: #3B2250;
                border-color: #B861FF;
            }
            QLabel#helpQuestion {
                color: #e9f4fc;
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#helpAnswer {
                color: #b6c5d1;
                font-size: 12px;
            }
        """)
        return page

    def build_configuration_page(self):
        page = QWidget()
        page.setObjectName("configurationPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        heading = QLabel("Configuration")
        heading.setObjectName("homeHeading")
        self.configuration_heading = heading
        subtitle = QLabel("Manage map output and texture-pack options.")
        subtitle.setObjectName("configurationSubtitle")
        subtitle.setWordWrap(True)
        self.configuration_subtitle = subtitle
        layout.addWidget(heading)
        layout.addWidget(subtitle)
        self.configuration_status = QLabel()
        self.configuration_status.setObjectName("configurationStatus")
        self.configuration_status.setWordWrap(True)
        self.configuration_status.hide()
        layout.addWidget(self.configuration_status)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 8, 8, 8)
        content_layout.setSpacing(14)

        output_group = QGroupBox("Northstar Map Output")
        output_layout = QVBoxLayout(output_group)
        output_row = QHBoxLayout()
        self.mods_output_path = QLineEdit(str(self.mods_dir or ""))
        self.mods_output_path.setObjectName("modsOutputPath")
        output_row.addWidget(self.mods_output_path, 1)
        self.mods_output_browse = QPushButton("Browse...")
        output_row.addWidget(self.mods_output_browse)
        output_layout.addLayout(output_row)
        output_help = QLabel(
            "Choose the mods folder itself, usually "
            "Titanfall2\\R2Northstar\\mods."
        )
        output_help.setObjectName("configurationHelp")
        output_help.setWordWrap(True)
        output_layout.addWidget(output_help)
        content_layout.addWidget(output_group)
        self.mods_output_browse.clicked.connect(self.browse_mods_output_folder)

        texture_group = QGroupBox("Minecraft Texture Packs")
        texture_group.setObjectName("texturePacksGroup")
        texture_layout = QVBoxLayout(texture_group)

        local_pack_row = QHBoxLayout()
        self.texture_pack_path_edit = QLineEdit(
            str(self.settings.get("texture_pack_path") or "")
        )
        self.texture_pack_path_edit.setObjectName("texturePackPath")
        self.texture_pack_path_edit.setPlaceholderText(
            "Select a local resource-pack ZIP or .mcpack"
        )
        local_pack_row.addWidget(self.texture_pack_path_edit, 1)
        self.texture_pack_browse_button = QPushButton("Browse...")
        self.texture_pack_browse_button.clicked.connect(
            self.browse_texture_pack
        )
        local_pack_row.addWidget(self.texture_pack_browse_button)
        self.texture_pack_clear_button = QPushButton("Clear texture pack")
        self.texture_pack_clear_button.clicked.connect(
            self.texture_pack_path_edit.clear
        )
        local_pack_row.addWidget(self.texture_pack_clear_button)
        texture_layout.addLayout(local_pack_row)

        texture_pack_or = QLabel("OR")
        texture_pack_or.setObjectName("texturePackOr")
        texture_pack_or.setAlignment(Qt.AlignmentFlag.AlignCenter)
        texture_pack_or.setStyleSheet(
            "color: #aab6c5; font-weight: 600; padding: 2px;"
        )
        texture_layout.addWidget(texture_pack_or)

        self.texture_pack_url_edit = QLineEdit()
        self.texture_pack_url_edit.setObjectName("texturePackUrl")
        self.texture_pack_url_edit.setPlaceholderText(
            "Direct HTTPS URL to a resource-pack .zip or .mcpack"
        )
        self.texture_pack_download_button = QPushButton("Download Pack")
        self.texture_pack_download_button.clicked.connect(
            self.start_texture_pack_download
        )
        download_pack_row = QHBoxLayout()
        download_pack_row.addWidget(self.texture_pack_url_edit, 1)
        download_pack_row.addWidget(self.texture_pack_download_button)
        texture_layout.addLayout(download_pack_row)

        self.texture_pack_status = QLabel()
        self.texture_pack_status.setObjectName("texturePackStatus")
        self.texture_pack_status.setWordWrap(True)
        texture_layout.addWidget(self.texture_pack_status)

        texture_help = QLabel(
            "Texture packs are applied when you create a new map or rebuild "
            "an existing map. They do not affect maps that have already "
            "been ported."
        )
        texture_help.setObjectName("texturePackHelp")
        texture_help.setWordWrap(True)
        texture_layout.addWidget(texture_help)
        content_layout.addWidget(texture_group)
        content_layout.addStretch(1)
        layout.addWidget(content, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("cancelConfigurationButton")
        cancel.clicked.connect(self.open_maps_panel)
        self.configuration_cancel_button = cancel
        footer.addWidget(cancel)
        self.save_configuration_button = QPushButton("Save")
        self.save_configuration_button.setObjectName(
            "saveConfigurationButton"
        )
        self.save_configuration_button.clicked.connect(
            self.save_configuration
        )
        footer.addWidget(self.save_configuration_button)
        layout.addLayout(footer)
        return page

    def refresh_community_gallery(self):
        for _package, card in getattr(self, "community_cards", []):
            card._gallery_timer.stop()
            card._enlarge_timer.stop()
            card._hover_preview.hide()
            card.hide()
            card.deleteLater()
        while self.community_grid_layout.count():
            self.community_grid_layout.takeAt(0)

        packages, warnings = discover_community_packages()
        self.community_packages = packages
        self.community_package_warnings = warnings
        self.community_cards = []
        for package in packages:
            try:
                card = CommunityMapCard(
                    package,
                    self.community_grid,
                    self.community_gallery_viewport,
                )
            except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
                source = (
                    package.get("archive_filename")
                    or package.get("archive_path")
                    or package.get("archive_url")
                    or package.get("display_name", "community map")
                )
                warnings.append(f"{source}: {error}")
                continue
            card.clicked.connect(
                lambda _checked=False, selected=package:
                self.open_community_map(selected)
            )
            card.destroyed.connect(card._hover_preview.deleteLater)
            self.community_cards.append((package, card))
        for column in range(3):
            self.community_grid_layout.setColumnStretch(column, 1)
        self.community_status_label.setText(
            "Some community packages could not be loaded:\n"
            + "\n".join(warnings)
            if warnings
            else ""
        )
        self.community_status_label.setVisible(bool(warnings))
        self._refresh_community_mode_filter()
        self.filter_community_gallery()

    def hide_community_hover_previews(self, *_args):
        for _package, card in getattr(self, "community_cards", []):
            card._hover_preview.hide()

    def _refresh_community_mode_filter(self):
        selected_mode = self.community_mode_filter.currentData()
        was_blocked = self.community_mode_filter.blockSignals(True)
        self.community_mode_filter.clear()
        self.community_mode_filter.addItem("All game modes", "")
        available_modes = {
            mode
            for package in self.community_packages
            for mode in package["modes"]
        }
        for label, mode in MODE_OPTIONS:
            if (
                mode in available_modes
                and mode not in HIDDEN_MODE_ALIASES
            ):
                self.community_mode_filter.addItem(label, mode)
        selected_index = self.community_mode_filter.findData(selected_mode)
        self.community_mode_filter.setCurrentIndex(
            max(0, selected_index)
        )
        self.community_mode_filter.blockSignals(was_blocked)

    def filter_community_gallery(self, *_args):
        while self.community_grid_layout.count():
            item = self.community_grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget._gallery_timer.stop()
                widget._enlarge_timer.stop()
                widget._hover_preview.hide()
                widget.hide()

        query = self.community_search_edit.text().strip().casefold()
        selected_mode = self.community_mode_filter.currentData() or ""
        visible_cards = 0
        for package, card in self.community_cards:
            searchable_name = (
                f"{package['display_name']} {package['map_name']}"
            ).casefold()
            matches_query = not query or query in searchable_name
            matches_mode = not selected_mode or selected_mode in package["modes"]
            if not (matches_query and matches_mode):
                continue
            self.community_grid_layout.addWidget(
                card,
                visible_cards // 3,
                visible_cards % 3,
            )
            card.show()
            visible_cards += 1

        if not self.community_cards:
            empty_text = (
                "No valid community map packages could be displayed."
                if self.community_packages or self.community_package_warnings
                else "No community map packages are currently available."
            )
        elif not visible_cards:
            empty_text = "No community maps match the selected filters."
        else:
            empty_text = ""
        self.community_empty_label.setText(empty_text)
        self.community_empty_label.setVisible(bool(empty_text))

    def show_community_gallery(self):
        self.community_content_stack.setCurrentIndex(0)

    def _set_community_detail_tags(self, tags):
        tags = _normalize_community_tags(tags)
        for index, chip in enumerate(self.community_detail_tag_labels):
            if index < len(tags):
                chip.setText(translate_ui_text(tags[index]))
                chip.show()
            else:
                chip.clear()
                chip.hide()
        self.community_detail_tags.setVisible(bool(tags))

    def open_community_map(self, package):
        try:
            image = community_image_pixmap(
                package,
                package.get("thumbnail_image", "thumbnail/loadscreen.png"),
            )
            gallery_images = [
                community_image_pixmap(package, name)
                for name in package["gallery_images"]
            ]
        except (
            OSError,
            ValueError,
            KeyError,
            zipfile.BadZipFile,
        ) as error:
            QMessageBox.warning(
                self,
                "Community Preview Unavailable",
                f"Could not load this community map's images:\n{error}",
            )
            return
        self.current_community_entry = package
        scaled = image.scaled(
            self.community_detail_loadscreen.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.community_detail_loadscreen.setPixmap(
            scaled
        )
        self.community_detail_name.setText(
            package.get("display_name", package["map_name"])
        )
        self._set_community_detail_tags(package.get("tags"))
        author = package.get("author") or "Comunidad de Cartography"
        self.community_detail_author.setText(f"Author: {author}")
        created = (
            package.get("created_at")
            or package.get("creation_date")
            or package.get("last_modified")
        )
        if isinstance(created, (int, float)):
            try:
                created_text = datetime.fromtimestamp(created).strftime(
                    "%d/%m/%Y"
                )
            except (OSError, OverflowError, ValueError):
                created_text = "Date unavailable"
        elif created:
            try:
                created_text = datetime.fromisoformat(
                    str(created).replace("Z", "+00:00")
                ).strftime("%d/%m/%Y")
            except ValueError:
                created_text = str(created)
        else:
            created_text = "Date unavailable"
        self.community_detail_created.setText(f"Created: {created_text}")
        mode_labels = [
            translate_ui_text(label)
            for label, mode in MODE_OPTIONS
            if mode in package["modes"]
        ]
        self.community_detail_modes.setText(
            "Game modes: " + ", ".join(mode_labels)
            if mode_labels
            else "Game modes: None specified"
        )
        description = package.get("description")
        if not isinstance(description, str) or not description.strip():
            description = "Paquete de mapa de la comunidad para Northstar."
        self.community_detail_description.setText(description)
        self.community_gallery_pixmaps = gallery_images
        self.community_gallery_index = 0
        self.render_community_gallery_image()
        self.community_content_stack.setCurrentIndex(1)

    def render_community_gallery_image(self):
        if not getattr(self, "community_gallery_pixmaps", None):
            return
        image = self.community_gallery_pixmaps[self.community_gallery_index]
        self.community_gallery_preview.set_image(image)
        self.community_gallery_counter.setText(
            f"{self.community_gallery_index + 1} of "
            f"{len(self.community_gallery_pixmaps)}"
        )
        while self.community_thumbnails_layout.count():
            item = self.community_thumbnails_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for index, thumbnail in enumerate(self.community_gallery_pixmaps):
            button = QPushButton()
            button.setObjectName("communityThumbnail")
            button.setCheckable(True)
            button.setChecked(index == self.community_gallery_index)
            button.setIcon(QIcon(thumbnail))
            button.setIconSize(_scaled_size(92, 52, self.ui_scale))
            button.setFixedSize(_scaled_size(102, 62, self.ui_scale))
            button.setToolTip(f"View gallery image {index + 1}")
            button.clicked.connect(
                lambda _checked=False, selected=index:
                self.set_community_gallery_image(selected)
            )
            self.community_thumbnails_layout.addWidget(button)
        self.community_thumbnails_layout.addStretch(1)

    def set_community_gallery_image(self, index):
        count = len(self.community_gallery_pixmaps)
        self.community_gallery_index = index % count
        self.render_community_gallery_image()

    def change_community_gallery_image(self, direction):
        self.set_community_gallery_image(
            self.community_gallery_index + direction
        )

    def open_community_gallery_image(self):
        if not getattr(self, "community_gallery_pixmaps", None):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Community Gallery Image")
        dialog.resize(_scaled_size(920, 590, self.ui_scale))
        layout = QVBoxLayout(dialog)
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image_label.setPixmap(
            self.community_gallery_pixmaps[self.community_gallery_index].scaled(
                QSize(880, 500),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        layout.addWidget(image_label, 1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def confirm_community_download(self):
        entry = getattr(self, "current_community_entry", None)
        if entry is None:
            return
        if not self.mods_dir or not Path(self.mods_dir).is_dir():
            QMessageBox.warning(
                self,
                "Northstar Mods Folder Required",
                "Choose a valid Northstar mods folder in Configuration first.",
            )
            return
        try:
            destination = install_community_map(entry, self.mods_dir)
        except (
            OSError,
            ValueError,
            UnicodeDecodeError,
            shutil.Error,
            zipfile.BadZipFile,
        ) as error:
            QMessageBox.warning(
                self,
                "Community Map Download Failed",
                str(error),
            )
            return
        if destination is None:
            QMessageBox.information(
                self,
                "Map Already Installed",
                "This Community map is already available in My Maps.",
            )
        else:
            QMessageBox.information(
                self,
                "Community Map Downloaded",
                "The Community map has been downloaded correctly and has been "
                "added to \"My Maps\".",
            )
            self.refresh_maps()

    def build_map_settings_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)

        header = QHBoxLayout()
        self.editing_heading = QLabel("Editing")
        self.editing_heading.setStyleSheet(
            "font-size: 20px; font-weight: 600;"
        )
        header.addWidget(self.editing_heading)
        header.addStretch(1)

        outer.addLayout(header)

        self.editor_tabs = QTabWidget()
        self.editor_tabs.setObjectName("mapEditorTabs")
        self.editor_tabs.setDocumentMode(True)
        self.editor_tabs.tabBar().setObjectName("mapEditorTabBar")
        outer.addWidget(self.editor_tabs, 1)

        def add_scroll_tab(title):
            contents = QWidget()
            contents_layout = QVBoxLayout(contents)
            contents_layout.setContentsMargins(0, 0, 0, 0)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            scroll.setWidget(contents)
            self.editor_tabs.addTab(scroll, title)
            return contents_layout

        general_layout = add_scroll_tab("General settings")
        mode_page_layout = add_scroll_tab("Gamemodes")
        in_game_layout = add_scroll_tab("In-game settings")
        environment_index = self.editor_tabs.addTab(QWidget(), "Environment")
        self.editor_tabs.setTabEnabled(environment_index, False)
        self.editor_tabs.setTabToolTip(environment_index, "Próximamente")

        self.map_title = QLineEdit()
        self.map_title.setProperty("preserveText", True)
        self.map_title.setPlaceholderText("Map display name")
        self.map_title.setToolTip(
            "Shown in Cartography only. The Northstar map ID and generated map code "
            "remain unchanged."
        )
        self.map_title.hide()
        self.manual_ctf_flag_spawns = []
        self.manual_locations = parse_manual_locations({})
        self.manual_ctf_flag_fields = []
        self.manual_location_fields = {}
        self.respawn_zone_rows = {}
        self.respawn_zone_layouts = {}
        self.respawn_zone_add_buttons = {}
        self.source_world_path = ""
        self.source_note_text = ""
        display_name_row = QHBoxLayout()
        self.map_display_name = QLabel()
        self.map_display_name.setProperty("preserveText", True)
        self.map_display_name.setStyleSheet(
            "font-size: 22px; font-weight: 700;"
        )
        display_name_row.setSpacing(8)
        self.edit_name_button = QPushButton()
        self.edit_name_button.setIcon(map_action_icon("edit"))
        self.edit_name_button.setIconSize(QSize(22, 22))
        self.edit_name_button.setToolTip("Edit map name")
        self.edit_name_button.setAccessibleName("Edit map name")
        self.edit_name_button.setFixedSize(
            _scaled_size(44, 42, self.ui_scale)
        )
        self.edit_name_button.setStyleSheet(
            "QPushButton { padding: 2px; min-height: 0; }"
        )
        self.edit_name_button.setObjectName("editMapDisplayNameButton")
        self.edit_name_button.clicked.connect(self.edit_map_display_name)
        display_name_row.addWidget(self.edit_name_button)
        display_name_row.addWidget(self.map_display_name)
        self.map_display_name_row = display_name_row
        general_layout.addLayout(display_name_row)

        self.map_name_edit_panel = QWidget()
        name_edit_panel_layout = QVBoxLayout(self.map_name_edit_panel)
        name_edit_panel_layout.setContentsMargins(0, 0, 0, 0)
        name_edit_row = QHBoxLayout()
        self.map_display_name_edit = QLineEdit()
        self.map_display_name_edit.setProperty("preserveText", True)
        self.map_display_name_edit.setPlaceholderText("Map display name")
        self.map_display_name_edit.returnPressed.connect(
            self.confirm_map_display_name_edit
        )
        name_edit_row.addWidget(self.map_display_name_edit, 1)
        self.cancel_map_name_edit_button = QPushButton("Cancel")
        self.cancel_map_name_edit_button.clicked.connect(
            self.cancel_map_display_name_edit
        )
        name_edit_row.addWidget(self.cancel_map_name_edit_button)
        self.confirm_map_name_edit_button = QPushButton("Confirm")
        self.confirm_map_name_edit_button.setObjectName("primaryButton")
        self.confirm_map_name_edit_button.clicked.connect(
            self.confirm_map_display_name_edit
        )
        name_edit_row.addWidget(self.confirm_map_name_edit_button)
        name_edit_panel_layout.addLayout(name_edit_row)
        self.map_display_name_hint = QLabel("Press Enter to save")
        self.map_display_name_hint.setStyleSheet("color: #aab6c5; font-size: 11px;")
        name_edit_panel_layout.addWidget(self.map_display_name_hint)
        self.map_name_edit_panel.hide()
        general_layout.addWidget(self.map_name_edit_panel)

        self.map_identifier = QLabel()
        self.map_identifier.setStyleSheet("color: #aab6c5;")
        general_layout.addWidget(self.map_identifier)

        artwork_group = QGroupBox("Loading Screen")
        artwork_layout = QVBoxLayout(artwork_group)
        artwork_help = QLabel(
            "The image is center-cropped and resized to 1920 × 1080 (16:9)."
        )
        artwork_help.setWordWrap(True)
        artwork_help.setStyleSheet("color: #aab6c5;")
        artwork_layout.addWidget(artwork_help)
        self.settings_loadscreen_edit = QLineEdit()
        self.settings_loadscreen_edit.setReadOnly(True)
        self.settings_loadscreen_edit.setPlaceholderText(
            "Default loading screen image (1920 × 1080)"
        )
        loadscreen_row = QHBoxLayout()
        loadscreen_row.addWidget(self.settings_loadscreen_edit, 1)
        choose_loadscreen = QPushButton("Choose Loading Screen…")
        choose_loadscreen.clicked.connect(self.choose_settings_loadscreen)
        loadscreen_row.addWidget(choose_loadscreen)
        self.delete_settings_loadscreen = QPushButton("Delete")
        self.delete_settings_loadscreen.setObjectName("deleteLoadscreenButton")
        self.delete_settings_loadscreen.clicked.connect(
            self.reset_settings_loadscreen
        )
        self.delete_settings_loadscreen.hide()
        loadscreen_row.addWidget(self.delete_settings_loadscreen)
        artwork_layout.addLayout(loadscreen_row)
        self.settings_loadscreen_preview = QLabel()
        self.settings_loadscreen_preview.setObjectName(
            "settingsLoadscreenPreview"
        )
        self.settings_loadscreen_preview.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.settings_loadscreen_preview.setFixedSize(
            _scaled_size(512, 288, self.ui_scale)
        )
        self.settings_loadscreen_preview.setStyleSheet(
            "background-color: #202a35;"
        )
        artwork_layout.addWidget(
            self.settings_loadscreen_preview,
            0,
            Qt.AlignmentFlag.AlignHCenter,
        )
        general_layout.addWidget(artwork_group)

        map_actions_group = QGroupBox("Map Actions")
        map_actions_layout = QHBoxLayout(map_actions_group)
        self.rebuild_map_button = QPushButton("Rebuild Map")
        self.rebuild_map_button.setToolTip(
            "Use only after changing the Minecraft world. Cartography settings "
            "changes require Save Changes, not a rebuild."
        )
        self.rebuild_map_button.clicked.connect(self.open_rebuild_map_dialog)
        map_actions_layout.addWidget(self.rebuild_map_button)
        self.delete_map_button = QPushButton("Delete Mod")
        self.delete_map_button.setStyleSheet(
            "QPushButton { color: #ff8a80; border-color: #9f4b4b; }"
        )
        self.delete_map_button.clicked.connect(self.delete_current_map)
        map_actions_layout.addWidget(self.delete_map_button)
        map_actions_layout.addStretch(1)
        general_layout.addWidget(map_actions_group)
        general_layout.addStretch(1)

        interactions_group = QGroupBox("Interactive Blocks")
        interactions_layout = QVBoxLayout(interactions_group)
        self.interactions_checkbox = QCheckBox(
            "Enable interactive Minecraft blocks (press E)"
        )
        self.interactions_checkbox.setChecked(True)
        interactions_layout.addWidget(self.interactions_checkbox)
        in_game_layout.addWidget(interactions_group)

        settings_mode_group = QGroupBox("Settings Mode")
        mode_layout = QVBoxLayout(settings_mode_group)
        mode_buttons_layout = QHBoxLayout()
        self.settings_mode_group = QButtonGroup(self)
        self.easy_mode_button = QRadioButton("Easy Mode")
        self.easy_mode_button.setObjectName("easyModeButton")
        self.advanced_mode_button = QRadioButton("Advanced Mode")
        self.advanced_mode_button.setObjectName("advancedModeButton")
        self.settings_mode_group.addButton(self.easy_mode_button)
        self.settings_mode_group.addButton(self.advanced_mode_button)
        mode_buttons_layout.addWidget(self.easy_mode_button)
        mode_buttons_layout.addWidget(self.advanced_mode_button)
        mode_buttons_layout.addStretch(1)
        mode_layout.addLayout(mode_buttons_layout)
        mode_description = QLabel(
            "Easy Mode shows Regenerate controls. Advanced Mode shows Player "
            "Spawning, Object Spawning, and Desired Batteries."
        )
        mode_description.setWordWrap(True)
        mode_description.setStyleSheet("color: #aab6c5;")
        mode_layout.addWidget(mode_description)
        mode_layout.addSpacing(10)

        regenerate_group = QGroupBox("Regenerate")
        regenerate_layout = QVBoxLayout(regenerate_group)
        regenerate_layout.addWidget(QLabel(
            "Selected locations are regenerated when saving. Navmeshes are "
            "rebuilt only with Rebuild from Minecraft."
        ))
        self.regenerate_pilots = QCheckBox("Regenerate Pilot Spawns")
        self.regenerate_titans = QCheckBox("Regenerate Titan Spawns")
        self.regenerate_pilots.setEnabled(True)
        self.regenerate_titans.setEnabled(True)
        self.regenerate_ctf_flags = QCheckBox("Regenerate Flag Locations")
        self.regenerate_hardpoints = QCheckBox(
            "Regenerate Amped Hardpoint Locations"
        )
        self.regenerate_banks = QCheckBox(
            "Regenerate Bounty Hunt Deposit Banks"
        )
        self.regenerate_npc_droppods = QCheckBox("Regenerate Drop Pods")
        self.regenerate_npc_droppods.setToolTip(
            "Regenerates AI drop-pod locations when saving. Use Rebuild from "
            "Minecraft to regenerate navigation meshes."
        )
        self.settings_regenerate_batteries = QCheckBox(
            "Regenerate Battery Locations"
        )
        self.regenerate_frontier_defense = QCheckBox(
            "Regenerate Frontier Defense"
        )
        self.regenerate_frontier_defense.setToolTip(
            "Rebuild the Harvester site, dispersed enemy spawn sites, and "
            "wave schedule. Targets are 80 m for infantry and 140 m for Titans; "
            "smaller maps use farther connected sites and show a warning."
        )
        self.regenerate_frontier_defense.toggled.connect(
            self.on_settings_modes_changed
        )
        self.settings_regenerate_batteries.toggled.connect(
            self.on_settings_modes_changed
        )
        for checkbox in (
            self.regenerate_pilots,
            self.regenerate_titans,
            self.regenerate_ctf_flags,
            self.regenerate_hardpoints,
            self.regenerate_banks,
            self.regenerate_npc_droppods,
            self.regenerate_frontier_defense,
            self.settings_regenerate_batteries,
        ):
            regenerate_layout.addWidget(checkbox)

        self.easy_settings_group = QWidget()
        easy_layout = QVBoxLayout(self.easy_settings_group)
        easy_layout.setContentsMargins(0, 0, 0, 0)
        easy_layout.addWidget(regenerate_group)

        self.settings_battery_count = QSpinBox()
        self.settings_battery_count.setRange(2, 4)
        self.settings_battery_count.setToolTip(
            "Choose the number of LTS battery locations to prepare."
        )
        desired_batteries_group = QGroupBox("Desired Batteries")
        desired_batteries_layout = QHBoxLayout(desired_batteries_group)
        desired_batteries_layout.addWidget(self.settings_battery_count)
        desired_batteries_layout.addStretch(1)

        modes_group = QGroupBox("Game Modes to Include")
        modes_layout = QVBoxLayout(modes_group)
        modes_layout.addWidget(QLabel(
            "Select the gamemodes you want to make compatible with the mod."
        ))
        self.settings_modes = ModeSelector(
            ALL_MODES,
            self,
            groups=CREATION_MODE_GROUPS,
        )
        self.settings_modes_group = modes_group
        self.settings_modes_layout = modes_layout
        self.settings_modes.modes_changed.connect(self.on_settings_modes_changed)
        modes_layout.addWidget(self.settings_modes)
        mode_page_layout.addWidget(modes_group)
        mode_page_layout.addStretch(1)

        player_spawning_group = QGroupBox("Player Spawning")
        player_spawning_layout = QVBoxLayout(player_spawning_group)
        player_spawning_layout.addWidget(
            self._create_manual_coordinate_group(
                "First Spawn Sets",
                (
                    (
                        "initial_spawn_set_team_a",
                        "First Spawn Set Team A",
                        "manualInitialSpawnTeamA",
                        0,
                    ),
                    (
                        "initial_spawn_set_team_b",
                        "First Spawn Set Team B",
                        "manualInitialSpawnTeamB",
                        0,
                    ),
                ),
            )
        )
        pilot_zones_group = self._create_respawn_zone_group(
            "pilot_respawn_zones", "Pilot Respawn Zones"
        )
        titan_zones_group = self._create_respawn_zone_group(
            "titan_respawn_zones", "Titan Respawn Zones"
        )
        player_spawning_layout.addWidget(pilot_zones_group)
        player_spawning_layout.addWidget(titan_zones_group)

        object_spawning_group = QGroupBox("Object Spawning")
        object_spawning_layout = QVBoxLayout(object_spawning_group)
        object_sections = (
            ("CTF Flag Locations", (
                ("ctf_flags", "Flag Team A", "manualCtfFlagSpawn1", 0),
                ("ctf_flags", "Flag Team B", "manualCtfFlagSpawn2", 1),
            )),
            ("LTS Battery Locations", (
                ("lts_batteries", "Battery 1", "manualLtsBattery1", 0),
                ("lts_batteries", "Battery 2", "manualLtsBattery2", 1),
                ("lts_batteries", "Battery 3", "manualLtsBattery3", 2),
            )),
            ("Live Fire flag location", (
                ("live_fire_flag", "Flag location", "manualLiveFireFlag", 0),
            )),
            ("Hardpoint locations", (
                ("hardpoints", "Hardpoint A", "manualHardpointA", 0),
                ("hardpoints", "Hardpoint B", "manualHardpointB", 1),
                ("hardpoints", "Hardpoint C", "manualHardpointC", 2),
            )),
            ("Bounty Hunt bank locations", (
                ("bounty_banks", "Bank 1", "manualBountyBank1", 0),
                ("bounty_banks", "Bank 2", "manualBountyBank2", 1),
            )),
            ("Frontier Defense locations", (
                (
                    "frontier_defense_harvester",
                    "Harvester location (FD)",
                    "manualFDHarvester",
                    0,
                ),
                (
                    "frontier_defense_bank",
                    "Bank location (FD)",
                    "manualFDBank",
                    0,
                ),
            )),
        )
        for title, field_specs in object_sections:
            object_spawning_layout.addWidget(
                self._create_manual_coordinate_group(title, field_specs)
            )
        self.player_spawning_group = player_spawning_group
        self.object_spawning_group = object_spawning_group

        self.advanced_settings_group = QWidget()
        advanced_layout = QVBoxLayout(self.advanced_settings_group)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_help = QLabel(
            "Enter coordinates as three space-separated values (x y z)."
        )
        advanced_help.setWordWrap(True)
        advanced_help.setObjectName("advancedCoordinatesHelp")
        advanced_layout.addWidget(advanced_help)
        advanced_layout.addWidget(player_spawning_group)
        advanced_layout.addWidget(object_spawning_group)
        advanced_layout.addWidget(desired_batteries_group)
        mode_layout.addWidget(self.easy_settings_group)
        mode_layout.addWidget(self.advanced_settings_group)
        in_game_layout.addWidget(settings_mode_group)
        in_game_layout.addStretch(1)
        self.easy_mode_button.toggled.connect(
            self.update_map_settings_mode
        )
        self.advanced_mode_button.toggled.connect(
            self.update_map_settings_mode
        )
        self.easy_mode_button.setChecked(True)
        self.update_map_settings_mode()

        footer = QHBoxLayout()
        self.back_to_maps_button = QPushButton("Back to Maps")
        self.back_to_maps_button.clicked.connect(self.request_leave_settings)
        self.back_to_maps_button.hide()
        footer.addWidget(self.back_to_maps_button)
        footer.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.request_leave_settings)
        footer.addWidget(cancel)
        self.save_map_button = QPushButton("Save Changes")
        self.save_map_button.setObjectName("primaryButton")
        self.save_map_button.clicked.connect(self.save_map_changes)
        footer.addWidget(self.save_map_button)
        self.map_settings_footer = footer
        outer.addLayout(footer)
        return page

    def _create_manual_coordinate_group(self, title, field_specs):
        group = QGroupBox(title)
        form = QFormLayout(group)
        for key, label, object_name, _index in field_specs:
            field = QLineEdit()
            field.setObjectName(object_name)
            field.textChanged.connect(self.on_settings_modes_changed)
            if key == "ctf_flags":
                self.manual_ctf_flag_fields.append(field)
            else:
                self.manual_location_fields.setdefault(key, []).append(field)
            form.addRow(label, field)
        return group

    def _create_respawn_zone_group(self, key, title):
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        instructions = QLabel(
            "Add any number of preferred respawn areas. Safe spawns are "
            "selected within 15 m of each coordinate."
        )
        instructions.setWordWrap(True)
        instructions.setStyleSheet("color: #aab6c5;")
        layout.addWidget(instructions)

        rows_container = QWidget()
        rows_layout = QVBoxLayout(rows_container)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(rows_container)
        self.manual_location_fields[key] = []
        self.respawn_zone_rows[key] = []
        self.respawn_zone_layouts[key] = rows_layout

        add_button = QPushButton("+ Add Zone")
        add_button.setObjectName(
            "addPilotRespawnZoneButton"
            if key == "pilot_respawn_zones"
            else "addTitanRespawnZoneButton"
        )
        add_button.clicked.connect(
            lambda _checked=False, zone_key=key:
            self.add_respawn_zone_field(zone_key)
        )
        self.respawn_zone_add_buttons[key] = add_button
        layout.addWidget(add_button, 0, Qt.AlignmentFlag.AlignLeft)
        return group

    def add_respawn_zone_field(self, key, value=""):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        field = QLineEdit()
        field.setObjectName(
            f"{'pilot' if key == 'pilot_respawn_zones' else 'titan'}"
            f"RespawnZone{len(self.manual_location_fields[key]) + 1}"
        )
        field.setText(value)
        field.textChanged.connect(self.on_settings_modes_changed)
        row_layout.addWidget(field, 1)

        record = {"field": field, "row": row}
        remove_button = QPushButton("Remove")
        remove_button.clicked.connect(
            lambda _checked=False, zone_key=key, zone_record=record:
            self.remove_respawn_zone_field(zone_key, zone_record)
        )
        row_layout.addWidget(remove_button)
        self.respawn_zone_rows[key].append(record)
        self.manual_location_fields[key].append(field)
        self.respawn_zone_layouts[key].addWidget(row)

    def remove_respawn_zone_field(self, key, record):
        self.respawn_zone_rows[key].remove(record)
        self.manual_location_fields[key].remove(record["field"])
        self.respawn_zone_layouts[key].removeWidget(record["row"])
        record["row"].setParent(None)
        record["row"].deleteLater()
        self.on_settings_modes_changed()

    def _clear_respawn_zone_fields(self, key):
        for record in self.respawn_zone_rows[key]:
            self.respawn_zone_layouts[key].removeWidget(record["row"])
            record["row"].setParent(None)
            record["row"].deleteLater()
        self.respawn_zone_rows[key].clear()
        self.manual_location_fields[key].clear()

    @staticmethod
    def _format_manual_position(position):
        return " ".join(f"{coordinate:g}" for coordinate in position)

    def _populate_manual_location_fields(self):
        for field, position in zip(
            self.manual_ctf_flag_fields, self.manual_ctf_flag_spawns
        ):
            field.setText(self._format_manual_position(position))
        for field in self.manual_ctf_flag_fields[
            len(self.manual_ctf_flag_spawns):
        ]:
            field.clear()

        respawn_keys = {"pilot_respawn_zones", "titan_respawn_zones"}
        for key, fields in self.manual_location_fields.items():
            positions = self.manual_locations.get(key, [])
            if key in respawn_keys:
                self._clear_respawn_zone_fields(key)
                for position in positions:
                    self.add_respawn_zone_field(
                        key, self._format_manual_position(position)
                    )
                continue
            for index, field in enumerate(fields):
                if index < len(positions):
                    field.setText(self._format_manual_position(positions[index]))
                else:
                    field.clear()

    def _read_manual_configuration(self):
        flag_spawns = parse_manual_ctf_flag_spawns(
            [field.text() for field in self.manual_ctf_flag_fields]
        )
        locations = parse_manual_locations({
            key: [field.text() for field in fields]
            for key, fields in self.manual_location_fields.items()
        })
        return flag_spawns, locations

    def _manual_location_is_set(self, key):
        return any(
            field.text().strip()
            for field in self.manual_location_fields.get(key, ())
        )

    def _manual_ctf_flags_are_set(self):
        return any(field.text().strip() for field in self.manual_ctf_flag_fields)

    def _manual_configuration_snapshot(self):
        return (
            tuple(field.text() for field in self.manual_ctf_flag_fields),
            tuple(
                (key, tuple(field.text() for field in fields))
                for key, fields in sorted(self.manual_location_fields.items())
            ),
        )

    def open_rebuild_map_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Rebuild Map")
        dialog.setMinimumWidth(_scaled_dimension(620, self.ui_scale))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Saved Minecraft world folder"))
        path_row = QHBoxLayout()
        path_edit = QLineEdit(self.source_world_path)
        path_edit.setObjectName("rebuildSourcePath")
        path_edit.setReadOnly(True)
        path_row.addWidget(path_edit, 1)
        change_folder_button = QPushButton("Change Map Folder")
        change_folder_button.setObjectName("changeMapFolderButton")
        path_row.addWidget(change_folder_button)
        layout.addLayout(path_row)

        scale_row = QHBoxLayout()
        scale_row.addWidget(QLabel("Map scale"))
        map_scale_percent = QSpinBox()
        map_scale_percent.setObjectName("rebuildMapScalePercent")
        map_scale_percent.setRange(
            MIN_MAP_SCALE_PERCENT, MAX_MAP_SCALE_PERCENT
        )
        map_scale_percent.setValue(
            self.current_entry.get(
                "map_scale_percent", DEFAULT_MAP_SCALE_PERCENT
            )
        )
        map_scale_percent.setToolTip(
            "100% is the recommended scale (1 Minecraft block = 1 meter). "
            "Rebuild to apply a different scale."
        )
        scale_row.addWidget(map_scale_percent)
        scale_row.addWidget(QLabel("%"))
        scale_row.addStretch(1)
        layout.addLayout(scale_row)
        add_map_scale_guidance(layout)

        note = QLabel(self.source_note_text)
        note.setWordWrap(True)
        note.setStyleSheet("color: #f0bf6a;")
        note.setVisible(bool(self.source_note_text))
        layout.addWidget(note)
        change_folder_button.clicked.connect(
            lambda: self.choose_source_for_map(path_edit, note)
        )

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(dialog.reject)
        footer.addWidget(cancel_button)
        rebuild_button = QPushButton("Rebuild Map")
        rebuild_button.setObjectName("confirmRebuildMapButton")

        def start_rebuild():
            self.source_world_path = path_edit.text().strip()
            self.rebuild_current_map(
                map_scale_percent.value(),
                on_confirmed=dialog.accept,
            )

        rebuild_button.clicked.connect(start_rebuild)
        footer.addWidget(rebuild_button)
        layout.addLayout(footer)
        dialog.exec()

    def edit_map_display_name(self):
        self.map_display_name_edit.setText(self.map_title.text().strip())
        self.map_display_name.hide()
        self.edit_name_button.hide()
        self.map_name_edit_panel.show()
        self.map_display_name_edit.setFocus()
        self.map_display_name_edit.selectAll()

    def cancel_map_display_name_edit(self):
        self.map_name_edit_panel.hide()
        self.map_display_name.show()
        self.edit_name_button.show()

    def confirm_map_display_name_edit(self):
        if self.map_name_edit_panel.isHidden():
            return True
        display_name = self.map_display_name_edit.text().strip()
        try:
            identity_for_name(display_name)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Map Display Name", str(error))
            return False
        self.map_title.setText(display_name)
        self.map_display_name.setText(display_name)
        self.editing_heading.setText(f"Editing {display_name}")
        self.update_settings_loadscreen_preview(display_name=display_name)
        self.cancel_map_display_name_edit()
        return True

    def update_map_settings_mode(self, _checked=False):
        advanced = self.advanced_mode_button.isChecked()
        self.easy_settings_group.setVisible(not advanced)
        self.advanced_settings_group.setVisible(advanced)

    def refresh_maps(self):
        clipboard_warnings = []
        mods_path = Path(self.mods_dir) if self.mods_dir else None
        if mods_path is not None and mods_path.is_dir():
            for mod_path in mods_path.iterdir():
                if (
                    mod_path.is_symlink()
                    or not mod_path.is_dir()
                    or not (mod_path / MANIFEST_NAME).is_file()
                ):
                    continue
                try:
                    remove_unsupported_position_clipboard_support(mod_path)
                except (OSError, ValueError, TypeError) as error:
                    clipboard_warnings.append(
                        f"Could not remove unsupported clipboard scripts from "
                        f"{mod_path.name}: {error}"
                    )
        try:
            entries, warnings = discover_maps(self.mods_dir)
        except OSError as error:
            self.map_entries = []
            self.map_count_label.setText("0 Minecraft ports found.")
            self.show_map_page(0)
            self.home_status.setText(
                f"Could not scan the configured mods folder: {error}"
            )
            self.home_status.show()
            return
        warnings.extend(clipboard_warnings)
        try:
            ensure_map_numeric_ids(entries)
        except (OSError, ValueError, TypeError) as error:
            warnings.append(f"Could not assign numeric map IDs: {error}")
        sort_key = self.sort_selector.currentData()
        if sort_key == "modified":
            entries.sort(key=lambda entry: entry["last_modified"], reverse=True)
        elif sort_key == "name":
            entries.sort(
                key=lambda entry: entry.get(
                    "display_name", entry["map_name"]
                ).casefold()
            )
        else:
            entries.sort(key=lambda entry: entry.get("numeric_id", 2**63 - 1))

        self.map_count_label.setText(
            f"{len(entries)} Minecraft ports found."
        )
        self.map_entries = entries
        self.show_map_page(0)

        if not self.mods_dir:
            status = "Choose the Northstar mods folder in Configuration to get started."
        elif not Path(self.mods_dir).is_dir():
            status = "The configured output folder is unavailable. Update it in Configuration."
        elif not entries:
            status = "No Minecraft map mods were found in this folder. Create your first map."
        else:
            status = ""
        if warnings:
            if status:
                status += "\n\n"
            status += "Some map records could not be loaded:\n" + "\n".join(warnings)
        self.home_status.setText(status)
        self.home_status.setVisible(bool(status))

    def show_map_page(self, page_index):
        page_count = max(
            1,
            (len(self.map_entries) + MAPS_PER_PAGE - 1) // MAPS_PER_PAGE,
        )
        self.current_map_page = min(max(0, page_index), page_count - 1)
        start = self.current_map_page * MAPS_PER_PAGE
        page_entries = self.map_entries[start:start + MAPS_PER_PAGE]
        self.map_table.setRowCount(0)
        for entry in page_entries:
            row = self.map_table.rowCount()
            self.map_table.insertRow(row)

            action_item = QTableWidgetItem()
            action_item.setData(Qt.ItemDataRole.UserRole, entry)
            self.map_table.setItem(row, 0, action_item)
            actions_widget = QWidget()
            actions_layout = QHBoxLayout(actions_widget)
            actions_layout.setContentsMargins(4, 3, 4, 3)
            actions_layout.setSpacing(6)
            if entry.get("community_map"):
                duplicate_button = QPushButton()
                duplicate_button.setObjectName("duplicateMapButton")
                duplicate_button.setAccessibleName("Duplicate community map")
                duplicate_button.setToolTip("Duplicate community map to edit")
                duplicate_button.setIcon(map_action_icon("duplicate"))
                duplicate_button.setIconSize(QSize(22, 22))
                duplicate_button.setFixedSize(
                    _scaled_size(38, 36, self.ui_scale)
                )
                duplicate_button.setStyleSheet(
                    "QPushButton { padding: 2px; min-height: 0; }"
                )
                duplicate_button.clicked.connect(
                    lambda _checked=False, selected_entry=entry:
                        self.duplicate_map_entry(selected_entry)
                )
                actions_layout.addWidget(duplicate_button)
                delete_button = QPushButton()
                delete_button.setObjectName("deleteMapButton")
                delete_button.setAccessibleName(
                    "Delete downloaded Community map"
                )
                delete_button.setToolTip("Delete downloaded Community map")
                delete_button.setIcon(map_action_icon("delete"))
                delete_button.setIconSize(QSize(22, 22))
                delete_button.setFixedSize(
                    _scaled_size(38, 36, self.ui_scale)
                )
                delete_button.setStyleSheet(
                    "QPushButton { padding: 2px; min-height: 0; }"
                )
                delete_button.clicked.connect(
                    lambda _checked=False, selected_entry=entry:
                        self.delete_map_entry(selected_entry)
                )
                actions_layout.addWidget(delete_button)
            else:
                edit_button = QPushButton()
                edit_button.setObjectName("editMapButton")
                edit_button.setAccessibleName("Edit map settings")
                edit_button.setToolTip("Edit map settings")
                edit_button.setIcon(map_action_icon("edit"))
                edit_button.setIconSize(QSize(19, 19))
                edit_button.setFixedSize(
                    _scaled_size(38, 36, self.ui_scale)
                )
                edit_button.setStyleSheet(
                    "QPushButton { padding: 2px; min-height: 0; }"
                )
                edit_button.clicked.connect(
                    lambda _checked=False, selected_row=row:
                        self.open_selected_map(selected_row, 0)
                )
                actions_layout.addWidget(edit_button)
                share_button = QPushButton()
                share_button.setObjectName("shareMapButton")
                share_button.setAccessibleName("Share map")
                share_button.setToolTip(
                    "Share this map with friends or submit it to Community"
                )
                share_button.setIcon(map_action_icon("share"))
                share_button.setIconSize(QSize(22, 22))
                share_button.setFixedSize(
                    _scaled_size(38, 36, self.ui_scale)
                )
                share_button.setStyleSheet(
                    "QPushButton { padding: 2px; min-height: 0; }"
                )
                share_button.clicked.connect(
                    lambda _checked=False, selected_entry=entry:
                        self.open_share_map(selected_entry)
                )
                actions_layout.addWidget(share_button)
                delete_button = QPushButton()
                delete_button.setObjectName("deleteMapButton")
                delete_button.setAccessibleName("Delete map mod")
                delete_button.setToolTip("Delete map mod")
                delete_button.setIcon(map_action_icon("delete"))
                delete_button.setIconSize(QSize(22, 22))
                delete_button.setFixedSize(
                    _scaled_size(38, 36, self.ui_scale)
                )
                delete_button.setStyleSheet(
                    "QPushButton { padding: 2px; min-height: 0; }"
                )
                delete_button.clicked.connect(
                    lambda _checked=False, selected_entry=entry:
                        self.delete_map_entry(selected_entry)
                )
                actions_layout.addWidget(delete_button)
            self.map_table.setCellWidget(row, 0, actions_widget)
            self.map_table.setRowHeight(row, 48)

            numeric_id = entry.get("numeric_id")
            id_text = f"ID{numeric_id}" if numeric_id is not None else "ID?"
            self.map_table.setItem(
                row, 1, QTableWidgetItem(id_text)
            )
            world_item = QTableWidgetItem(
                entry.get("display_name", entry["map_name"])
            )
            world_item.setIcon(QIcon(str(map_thumbnail_path(entry))))
            world_item.setSizeHint(QSize(0, 48))
            self.map_table.setItem(row, 2, world_item)
            self.map_table.setItem(
                row, 3,
                QTableWidgetItem(
                    datetime.fromtimestamp(entry["last_modified"]).strftime("%Y-%m-%d %H:%M")
                ),
            )

        end = start + len(page_entries)
        self.home_footer_label.setText(
            f"Showing {start + 1}-{end} of {len(self.map_entries)} maps"
            if page_entries else "Showing 0-0 of 0 maps"
        )
        self.map_page_label.setText(
            f"Page {self.current_map_page + 1} of {page_count}"
        )
        self.previous_page_button.setEnabled(self.current_map_page > 0)
        self.next_page_button.setEnabled(
            self.current_map_page + 1 < page_count
        )

    def on_sort_changed(self, _index):
        if not hasattr(self, "settings"):
            return
        self.settings["map_sort"] = self.sort_selector.currentData()
        try:
            save_settings(self.settings)
        except OSError as error:
            QMessageBox.warning(
                self, "Could Not Save Sorting Preference", str(error)
            )
        self.refresh_maps()

    def open_selected_map(self, row, _column):
        item = self.map_table.item(row, 0)
        entry = item.data(Qt.ItemDataRole.UserRole)
        if entry.get("community_map"):
            return
        self.current_entry = entry
        self.pending_ai_rebuild_modes.clear()
        display_name = entry.get("display_name", entry["map_name"])
        self.map_title.setText(display_name)
        self.map_display_name.setText(display_name)
        self.editing_heading.setText(f"Editing {display_name}")
        self.cancel_map_display_name_edit()
        self.editor_tabs.setCurrentIndex(0)
        self.map_identifier.setText(
            f"ID{entry.get('numeric_id', '?')}    ·    Launch ID: {entry['map_name']}    "
            f"·    Mod: {entry['mod_name']}"
        )
        source = entry.get("source_world_path", "")
        self.source_world_path = source
        if entry.get("legacy"):
            self.source_note_text = (
                "This older mod has no settings record. Rebuild from Minecraft "
                "once to enable incremental settings and safe spawn regeneration."
            )
        elif not source or not Path(source).is_dir():
            self.source_note_text = (
                "The saved Minecraft source is unavailable. Choose it only if "
                "you want to explicitly rebuild the map from Minecraft."
            )
        else:
            self.source_note_text = (
                "The Minecraft save is used only by Rebuild from Minecraft; "
                "Save Changes applies settings to the current map."
            )
        try:
            battery_max = map_battery_capacity(
                entry["mod_path"],
                entry.get("titan_spawn_seed"),
                entry.get("battery_seed"),
                entry.get("modes", ()),
            )
            battery_error = ""
        except (OSError, ValueError, TypeError, KeyError) as error:
            battery_max = 0
            battery_error = f"Could not inspect cached Titan walkable sites: {error}"
        self.current_battery_max = battery_max if battery_max is not None else 0
        self.settings_battery_count.setRange(
            2, max(2, self.current_battery_max)
        )
        self.settings_battery_count.setToolTip(
            "Choose the number of LTS battery locations to prepare."
        )
        current_battery_count = int(
            entry.get("battery_count", random.SystemRandom().choice((2, 3)))
        )
        if battery_max is None:
            self.settings_battery_count.setToolTip(
                "Use Rebuild Map to prepare battery locations."
            )
        elif battery_max >= 2:
            self.settings_battery_count.setValue(
                min(max(current_battery_count, 2), battery_max)
            )
        elif battery_error:
            self.settings_battery_count.setToolTip(battery_error)
        else:
            self.settings_battery_count.setToolTip(
                "This map has fewer than two valid connected sites."
            )
        artwork_dir = Path(entry["mod_path"]) / "mc2ns-artwork"
        loadscreen_image = artwork_dir / "loadscreen.png"
        thumbnail_image = artwork_dir / "thumbnail.png"
        self.settings_loadscreen_path = (
            str(loadscreen_image) if loadscreen_image.is_file() else None
        )
        self.settings_thumbnail_path = (
            str(thumbnail_image) if thumbnail_image.is_file() else None
        )
        self.settings_loadscreen_changed = False
        self.settings_loadscreen_reset = False
        self.settings_loadscreen_edit.setText(
            "Custom loading screen installed in this mod."
            if self.settings_loadscreen_path else ""
        )
        self.delete_settings_loadscreen.setVisible(
            self.settings_loadscreen_path is not None
        )
        self.update_settings_loadscreen_preview(display_name=display_name)

        old_selector = self.settings_modes
        selected_modes = list(entry.get("modes", ALL_MODES))
        pending_ai_modes = list(entry.get("pending_ai_modes", ()))
        if ai_navmeshes_ready(entry):
            selected_modes = list(dict.fromkeys(selected_modes + pending_ai_modes))
        else:
            selected_modes = [
                mode for mode in selected_modes if mode not in AI_NAV_MODES
            ]
        self.settings_modes = ModeSelector(
            selected_modes,
            groups=CREATION_MODE_GROUPS,
        )
        self.settings_modes.mode_toggled.connect(
            self.on_settings_mode_toggled
        )
        self.settings_modes.modes_changed.connect(self.on_settings_modes_changed)
        self.settings_modes_layout.replaceWidget(old_selector, self.settings_modes)
        old_selector.deleteLater()
        settings_mode = entry.get("settings_mode", "easy")
        if not isinstance(settings_mode, str) or settings_mode not in {
            "easy", "advanced",
        }:
            settings_mode = "easy"
        self.advanced_mode_button.setChecked(settings_mode == "advanced")
        self.easy_mode_button.setChecked(settings_mode != "advanced")

        self.interactions_checkbox.setChecked(
            bool(entry.get("interactions_enabled", True))
        )
        try:
            self.manual_ctf_flag_spawns = parse_manual_ctf_flag_spawns(
                entry.get("manual_ctf_flag_spawns", [])
            )
            self.manual_locations = parse_manual_locations(
                entry.get("manual_locations", {})
            )
        except ValueError as error:
            QMessageBox.warning(
                self,
                "Invalid Advanced Settings Coordinates",
                str(error),
            )
            self.manual_ctf_flag_spawns = []
            self.manual_locations = parse_manual_locations({})
        self._populate_manual_location_fields()
        self.regenerate_pilots.setChecked(False)
        self.regenerate_titans.setChecked(False)
        self.regenerate_ctf_flags.setChecked(False)
        self.regenerate_hardpoints.setChecked(False)
        self.regenerate_banks.setChecked(False)
        self.regenerate_npc_droppods.setChecked(False)
        self.regenerate_frontier_defense.setChecked(False)
        self.settings_regenerate_batteries.setChecked(False)
        for alias in AI_NAV_MODES:
            checkbox = self.settings_modes.checkboxes[alias]
            tooltip = f"Northstar console alias: {alias}"
            if alias in FD_MODE_ALIASES:
                tooltip += (
                    f"\nFrontier Defense gameplay requires the optional "
                    f"{CARTOGRAPHY_UTILS_NAME} mod."
                )
            checkbox.setToolTip(tooltip)
        self.on_settings_modes_changed()
        self.original_settings_snapshot = self.settings_snapshot()
        self.stack.setCurrentWidget(self.map_settings_page)
        self.create_button.hide()
        self.settings_button.hide()
        self.back_to_maps_button.show()

    def settings_snapshot(self):
        if not hasattr(self, "current_entry"):
            return None
        selected_modes = set(self.settings_modes.selected_modes())
        original_modes = set(self.current_entry.get("modes", ()))
        battery_count = int(self.current_entry.get("battery_count", 0))
        battery_modes = BATTERY_MODE_ALIASES
        if (
            self.settings_regenerate_batteries.isChecked()
            or (
                selected_modes & battery_modes
                and not original_modes & battery_modes
            )
            or (
                selected_modes & battery_modes
                and self.settings_battery_count.value() != battery_count
            )
        ):
            battery_count = self.settings_battery_count.value()
        return (
            self.map_title.text().strip(),
            tuple(self.settings_modes.selected_modes()),
            self.interactions_checkbox.isChecked(),
            "advanced" if self.advanced_mode_button.isChecked() else "easy",
            self.regenerate_pilots.isChecked(),
            self.regenerate_titans.isChecked(),
            self.regenerate_ctf_flags.isChecked(),
            self.regenerate_hardpoints.isChecked(),
            self.regenerate_banks.isChecked(),
            self.regenerate_npc_droppods.isChecked(),
            self.regenerate_frontier_defense.isChecked(),
            self.settings_regenerate_batteries.isChecked(),
            battery_count,
            self._manual_configuration_snapshot(),
            self.settings_loadscreen_path,
            self.settings_loadscreen_changed,
            self.settings_loadscreen_reset,
        )

    def confirm_discard_unsaved_changes(self):
        if self.settings_snapshot() == self.original_settings_snapshot:
            return True
        first = QMessageBox.question(
            self,
            "Unsaved Changes",
            "You have unsaved changes. Are you sure you want to lose them?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if first != QMessageBox.StandardButton.Yes:
            return False
        second = QMessageBox.question(
            self,
            "Confirm Discard",
            "Please confirm again: discard all changes made to this map?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return second == QMessageBox.StandardButton.Yes

    def request_leave_settings(self):
        if not self.confirm_discard_unsaved_changes():
            return
        self.show_home()

    def closeEvent(self, event):
        worker = self.texture_pack_download_worker
        if worker is not None and worker.isRunning():
            QMessageBox.information(
                self,
                "Texture Pack Download in Progress",
                "Wait for the resource-pack download to finish before closing Cartography.",
            )
            event.ignore()
            return
        if (
            self.stack.currentWidget() == self.map_settings_page
            and not self.confirm_discard_unsaved_changes()
        ):
            event.ignore()
            return
        self.loadscreen_preview_directory.cleanup()
        event.accept()

    def show_home(self):
        self.open_maps_panel()
        self.create_button.show()
        self.settings_button.show()
        self.back_to_maps_button.hide()

    def delete_map_entry(self, entry):
        self.current_entry = entry
        self.delete_current_map()

    def duplicate_map_entry(self, entry):
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Duplicate Community Map")
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setText(
            "This is a community map, you cannot edit it. If you want to edit "
            "a community map, you need to duplicate it first"
        )
        duplicate_button = dialog.addButton(
            "Duplicate",
            QMessageBox.ButtonRole.AcceptRole,
        )
        dialog.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        dialog.exec()
        if dialog.clickedButton() != duplicate_button:
            return
        if not self.mods_dir or not Path(self.mods_dir).is_dir():
            QMessageBox.warning(
                self,
                "Northstar Mods Folder Required",
                "Choose a valid Northstar mods folder in Configuration first.",
            )
            return
        try:
            duplicate_path = duplicate_community_map(entry, self.mods_dir)
        except (
            OSError,
            ValueError,
            UnicodeDecodeError,
            shutil.Error,
        ) as error:
            QMessageBox.warning(
                self,
                "Community Map Duplication Failed",
                str(error),
            )
            return
        self.refresh_maps()
        QMessageBox.information(
            self,
            "Community Map Duplicated",
            f"The map was duplicated as {duplicate_path.name} and is now "
            "editable in My Maps.",
        )

    def delete_current_map(self):
        entry = self.current_entry
        if entry.get("community_map"):
            confirmation_title = "Delete Community Map"
            confirmation_text = (
                f"Delete the downloaded Community map "
                f"'{entry['display_name']}' from My Maps?\n\n"
                "This removes its installed files from your Northstar mods "
                "folder. You can download it again from Community."
            )
        else:
            confirmation_title = "Delete Map Mod"
            confirmation_text = (
                f"Delete '{entry['display_name']}' from the Northstar mods folder?\n\n"
                "This removes the installed mod and its internal map record. "
                "The original Minecraft world will not be deleted. Any unsaved "
                "settings changes will also be lost."
            )
        confirm = QMessageBox.question(
            self,
            confirmation_title,
            confirmation_text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        second = QMessageBox.question(
            self,
            "Confirm Permanent Deletion",
            f"This will permanently delete {entry['mod_name']}. "
            "This action cannot be undone. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if second != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_map_mod(entry, self.mods_dir)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Could Not Delete Map", str(error))
            return

        self.refresh_maps()
        self.show_home()
        QMessageBox.information(
            self, "Map Deleted", "The installed mod and its map record were deleted."
        )

    def on_settings_mode_toggled(self, mode, checked):
        if not checked or mode not in AI_NAV_MODES:
            return
        entry = getattr(self, "current_entry", {})
        if ai_navigation_ready(entry) or ai_navmeshes_ready(entry):
            return

        self.pending_ai_rebuild_modes.add(mode)

    def on_settings_modes_changed(self):
        selected = set(self.settings_modes.selected_modes())
        pilot_modes = {
            "tdm", "ps", "speedball", "mfd", "ffa", "ctf", "ctf_comp",
            "cp", "gg", "chamber", "sns", "tt", "inf", "kr", "fra",
            "rocket_lf", "holopilot_lf", *AI_NAV_MODES,
        }
        titan_modes = {
            "tdm", "lts", "ttdm", "attdm", "turbo_ttdm", "turbo_lts", "tffa"
        }
        manual_initial_spawns = (
            self._manual_location_is_set("initial_spawn_set_team_a")
            or self._manual_location_is_set("initial_spawn_set_team_b")
        )
        self.regenerate_pilots.setEnabled(
            bool(selected & pilot_modes)
            and not manual_initial_spawns
            and not self._manual_location_is_set("pilot_respawn_zones")
        )
        self.regenerate_titans.setEnabled(
            bool(selected & titan_modes)
            and not manual_initial_spawns
            and not self._manual_location_is_set("titan_respawn_zones")
        )
        battery_modes = BATTERY_MODE_ALIASES
        batteries_selected = bool(selected & battery_modes)
        ctf_selected = bool(
            selected & {"ctf", "ctf_comp", "speedball", "rocket_lf", "holopilot_lf"}
        )
        cp_selected = "cp" in selected
        bounty_selected = "at" in selected
        self.regenerate_ctf_flags.setEnabled(
            ctf_selected
            and not self._manual_ctf_flags_are_set()
            and not self._manual_location_is_set("live_fire_flag")
        )
        self.regenerate_hardpoints.setEnabled(
            cp_selected and not self._manual_location_is_set("hardpoints")
        )
        self.regenerate_banks.setEnabled(
            bounty_selected and not self._manual_location_is_set("bounty_banks")
        )
        current_entry = getattr(self, "current_entry", {})
        ai_modes_available = bool(
            current_entry.get("navmesh_generated")
            and not current_entry.get("legacy")
            and (Path(current_entry.get("mod_path", "")) / MAP_CACHE_NAME).is_file()
        )
        npc_drop_modes = {"aitdm", "at"}
        regenerate_droppods = (
            bool(selected & npc_drop_modes) and ai_modes_available
        )
        self.regenerate_npc_droppods.setEnabled(regenerate_droppods)
        if not regenerate_droppods:
            self.regenerate_npc_droppods.setChecked(False)
        regenerate_frontier_defense = (
            bool(selected & FD_MODE_ALIASES) and ai_modes_available
        )
        self.regenerate_frontier_defense.setEnabled(
            regenerate_frontier_defense
            and not self._manual_location_is_set(
                "frontier_defense_harvester"
            )
            and not self._manual_location_is_set("frontier_defense_bank")
        )
        if not self.regenerate_frontier_defense.isEnabled():
            self.regenerate_frontier_defense.setChecked(False)
        if not self.regenerate_ctf_flags.isEnabled():
            self.regenerate_ctf_flags.setChecked(False)
        if not self.regenerate_hardpoints.isEnabled():
            self.regenerate_hardpoints.setChecked(False)
        if not self.regenerate_banks.isEnabled():
            self.regenerate_banks.setChecked(False)
        battery_available = getattr(self, "current_battery_max", 0) >= 2
        self.settings_battery_count.setEnabled(
            batteries_selected
            and battery_available
            and not self._manual_location_is_set("lts_batteries")
        )
        self.settings_regenerate_batteries.setEnabled(
            batteries_selected
            and battery_available
            and not self._manual_location_is_set("lts_batteries")
        )
        if not self.settings_regenerate_batteries.isEnabled():
            self.settings_regenerate_batteries.setChecked(False)
        if not self.regenerate_pilots.isEnabled():
            self.regenerate_pilots.setChecked(False)
        if not self.regenerate_titans.isEnabled():
            self.regenerate_titans.setChecked(False)

    def choose_source_for_map(self, path_edit=None, note_label=None):
        current_source = Path(self.source_world_path)
        start = (
            str(current_source)
            if current_source.is_dir()
            else str(Path.home() / "AppData" / "Roaming" / ".minecraft" / "saves")
        )
        folder = QFileDialog.getExistingDirectory(
            self, "Choose Minecraft Source World", start
        )
        if folder:
            if not (Path(folder) / "level.dat").is_file():
                QMessageBox.warning(
                    self,
                    "Invalid Minecraft World",
                    "The selected folder does not contain level.dat.",
                )
                return
            self.source_world_path = folder
            if path_edit is not None:
                path_edit.setText(folder)
            self.source_note_text = ""
            if note_label is not None:
                note_label.clear()
                note_label.hide()

    def choose_settings_loadscreen(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Loading-Screen Image",
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            try:
                render_loadscreen_preview(
                    self.settings_loadscreen_preview,
                    path,
                    self.map_title.text().strip(),
                    self.default_loadscreen_preview_path,
                )
            except (OSError, ValueError) as error:
                QMessageBox.warning(
                    self,
                    "Invalid Loading Screen Image",
                    str(error),
                )
                return
            self.settings_loadscreen_path = path
            self.settings_loadscreen_changed = True
            self.settings_loadscreen_reset = False
            self.settings_loadscreen_edit.setText(
                "Custom loading screen selected; a copy will be saved in this mod."
            )
            self.delete_settings_loadscreen.show()

    def update_settings_loadscreen_preview(
        self, image_path=None, display_name=None
    ):
        render_loadscreen_preview(
            self.settings_loadscreen_preview,
            (
                self.settings_loadscreen_path
                if image_path is None else image_path
            ),
            display_name or self.map_title.text().strip() or "Minecraft Map",
            self.default_loadscreen_preview_path,
        )

    def reset_settings_loadscreen(self):
        self.settings_loadscreen_path = None
        self.settings_loadscreen_changed = True
        self.settings_loadscreen_reset = True
        self.update_settings_loadscreen_preview()
        self.settings_loadscreen_edit.clear()
        self.delete_settings_loadscreen.hide()

    def save_map_changes(self):
        if not self.confirm_map_display_name_edit():
            return
        modes = self.settings_modes.selected_modes()
        if not modes:
            QMessageBox.warning(
                self, "Select a Game Mode", "Select at least one game mode."
            )
            return
        if set(modes) & AI_NAV_MODES and not ai_navmeshes_ready(
            self.current_entry
        ):
            QMessageBox.warning(
                self,
                "Recast Navigation Required",
                "Rebuild this map with the Northstar-compatible Recast "
                "generator before enabling Attrition, Bounty Hunt, or "
                "Frontier Defense.",
            )
            return
        if not self.mods_dir or not Path(self.mods_dir).is_dir():
            QMessageBox.warning(
                self, "Output Folder Unavailable", "Set a valid mods folder in Configuration."
            )
            return
        display_name = self.map_title.text().strip()
        try:
            identity_for_name(display_name)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Map Display Name", str(error))
            return
        try:
            manual_ctf_flag_spawns, manual_locations = (
                self._read_manual_configuration()
            )
        except ValueError as error:
            QMessageBox.warning(
                self,
                "Invalid Advanced Settings Coordinates",
                str(error),
            )
            return
        self.manual_ctf_flag_spawns = manual_ctf_flag_spawns
        self.manual_locations = manual_locations

        pilot_seed = self.current_entry.get("pilot_spawn_seed")
        titan_seed = self.current_entry.get("titan_spawn_seed")
        if self.regenerate_pilots.isChecked():
            pilot_seed = random.SystemRandom().randint(0, 2**31 - 1)
        if self.regenerate_titans.isChecked():
            titan_seed = random.SystemRandom().randint(0, 2**31 - 1)
        battery_modes = BATTERY_MODE_ALIASES
        regenerate_batteries = self.settings_regenerate_batteries.isChecked() or (
            bool(set(modes) & battery_modes)
            and not manual_locations["lts_batteries"]
            and self.settings_battery_count.value()
            != int(self.current_entry.get("battery_count", 0))
        )
        battery_seed = self.current_entry.get("battery_seed")
        if regenerate_batteries:
            battery_seed = random.SystemRandom().randint(0, 2**31 - 1)
        ctf_seed = self.current_entry.get("ctf_seed")
        if self.regenerate_ctf_flags.isChecked():
            ctf_seed = random.SystemRandom().randint(0, 2**31 - 1)
        cp_seed = self.current_entry.get("cp_seed")
        if self.regenerate_hardpoints.isChecked():
            cp_seed = random.SystemRandom().randint(0, 2**31 - 1)
        bank_seed = self.current_entry.get("bank_seed")
        if self.regenerate_banks.isChecked():
            bank_seed = random.SystemRandom().randint(0, 2**31 - 1)
        npc_seed = self.current_entry.get("npc_seed")
        if self.regenerate_npc_droppods.isChecked():
            npc_seed = random.SystemRandom().randint(0, 2**31 - 1)
        frontier_defense_seed = self.current_entry.get(
            "frontier_defense_seed"
        )
        if self.regenerate_frontier_defense.isChecked():
            frontier_defense_seed = random.SystemRandom().randint(
                0, 2**31 - 1
            )

        worker = MapSettingsWorker(
            self.current_entry,
            self.mods_dir,
            modes,
            self.interactions_checkbox.isChecked(),
            pilot_seed,
            titan_seed,
            self.regenerate_pilots.isChecked(),
            self.regenerate_titans.isChecked(),
            regenerate_batteries,
            self.settings_battery_count.value(),
            battery_seed,
            self.regenerate_ctf_flags.isChecked(),
            self.regenerate_hardpoints.isChecked(),
            ctf_seed,
            cp_seed,
            loadscreen_image=(
                self.settings_loadscreen_path
                if self.settings_loadscreen_changed
                and not self.settings_loadscreen_reset
                else None
            ),
            reset_loadscreen=self.settings_loadscreen_reset,
            regenerate_banks=self.regenerate_banks.isChecked(),
            npc_seed=npc_seed,
            bank_seed=bank_seed,
            regenerate_npc_droppods=self.regenerate_npc_droppods.isChecked(),
            pending_ai_modes=(
                [mode for mode in modes if mode in AI_NAV_MODES]
                if set(modes) & AI_NAV_MODES
                and not ai_navigation_ready(self.current_entry)
                else []
            ),
            regenerate_frontier_defense=(
                self.regenerate_frontier_defense.isChecked()
            ),
            frontier_defense_seed=frontier_defense_seed,
            manual_ctf_flag_spawns=manual_ctf_flag_spawns,
            manual_locations=manual_locations,
            display_name=display_name,
            settings_mode=(
                "advanced"
                if self.advanced_mode_button.isChecked() else "easy"
            ),
        )

        def saved(_destination, _map_name):
            self.refresh_maps()
            self.show_home()

        self.start_conversion(worker, saved)

    def rebuild_current_map(self, map_scale_percent=None, on_confirmed=None):
        if map_scale_percent is None:
            map_scale_percent = self.current_entry.get(
                "map_scale_percent", DEFAULT_MAP_SCALE_PERCENT
            )
        source = self.source_world_path.strip()
        if not source or not (Path(source) / "level.dat").is_file():
            QMessageBox.warning(
                self,
                "Minecraft Source Required",
                "Choose a valid Minecraft world before rebuilding the map.",
            )
            return
        modes = list(
            dict.fromkeys(
                self.settings_modes.selected_modes()
                + sorted(self.pending_ai_rebuild_modes)
            )
        )
        if not modes:
            QMessageBox.warning(
                self, "Select a Game Mode", "Select at least one game mode."
            )
            return
        if set(modes) & AI_NAV_MODES:
            if not Path(self.recast_executable).is_file():
                QMessageBox.warning(
                    self,
                    "RecastDemo.exe Not Found",
                    "Attrition, Bounty Hunt, and Frontier Defense require the "
                    "Northstar-compatible RecastDemo.exe. Place it beside "
                    "Cartography or deselect those modes.",
                )
                return
        if not self.mods_dir or not Path(self.mods_dir).is_dir():
            QMessageBox.warning(
                self, "Output Folder Unavailable",
                "Set a valid mods folder in Configuration before rebuilding.",
            )
            return
        try:
            target_identity = rebuild_target_identity(
                self.current_entry, source, self.mods_dir
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could Not Choose Map ID", str(error))
            return

        id_change = target_identity["map_name"] != self.current_entry["map_name"]
        id_notice = (
            f"\n\nEsta reconstrucción cambiará el ID del mapa de "
            f"{self.current_entry['map_name']} a {target_identity['map_name']}. "
            "Usa el nuevo ID en los comandos de consola."
            if id_change else ""
        )
        confirm = QMessageBox.question(
            self,
            "Reconstruir mapa",
            "Utiliza la función Reconstruir mapa únicamente si realizaste "
            "cambios en tu mundo de Minecraft. Para cambios de configuración "
            "en Cartography, usa Guardar cambios; no hace falta reconstruir "
            "el mapa. Los ID de mapa de más de 15 caracteres se acortarán "
            "durante esta reconstrucción."
            + id_notice + "\n\n¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        if on_confirmed is not None:
            on_confirmed()

        pilot_seed = self.current_entry.get("pilot_spawn_seed")
        titan_seed = self.current_entry.get("titan_spawn_seed")
        if self.regenerate_pilots.isChecked():
            pilot_seed = random.SystemRandom().randint(0, 2**31 - 1)
        if self.regenerate_titans.isChecked():
            titan_seed = random.SystemRandom().randint(0, 2**31 - 1)
        ctf_seed = self.current_entry.get("ctf_seed")
        if self.regenerate_ctf_flags.isChecked():
            ctf_seed = random.SystemRandom().randint(0, 2**31 - 1)
        cp_seed = self.current_entry.get("cp_seed")
        if self.regenerate_hardpoints.isChecked():
            cp_seed = random.SystemRandom().randint(0, 2**31 - 1)
        bank_seed = self.current_entry.get("bank_seed")
        if self.regenerate_banks.isChecked():
            bank_seed = random.SystemRandom().randint(0, 2**31 - 1)

        worker = ConversionWorker(
            source,
            self.mods_dir,
            modes,
            self.interactions_checkbox.isChecked(),
            map_name=self.current_entry["map_name"],
            target_map_name=target_identity["map_name"],
            mod_name=self.current_entry["mod_name"],
            display_name=self.current_entry.get("display_name", Path(source).name),
            pilot_spawn_seed=pilot_seed,
            titan_spawn_seed=titan_seed,
            numeric_id=self.current_entry["numeric_id"],
            battery_count=self.current_entry.get("battery_count", 2),
            battery_seed=self.current_entry.get("battery_seed"),
            ctf_seed=ctf_seed,
            cp_seed=cp_seed,
            npc_seed=self.current_entry.get("npc_seed"),
            bank_seed=bank_seed,
            recast_executable=self.recast_executable,
            texture_pack_path=self.settings.get("texture_pack_path"),
            loadscreen_image=(
                None
                if self.settings_loadscreen_reset
                else self.settings_loadscreen_path
            ),
            thumbnail_image=self.settings_thumbnail_path,
            selection_bounds=self.current_entry.get("selection_bounds"),
            selection_anchor=self.current_entry.get("selection_anchor"),
            selection_spawns=self.current_entry.get("selection_spawns"),
            selection_roofs=self.current_entry.get("selection_roofs"),
            map_scale_percent=map_scale_percent,
        )
        worker.suppress_success_popup = True

        def rebuilt(_destination, _map_name):
            self.pending_ai_rebuild_modes.clear()
            self.refresh_maps()
            self.show_home()

        self.start_conversion(worker, rebuilt)
        return True

    def open_configuration(self):
        self.home_hero_banner.set_background_visible(True)
        if self.requires_initial_configuration:
            self.configuration_heading.setText("Welcome to Cartography")
            self.configuration_subtitle.setText(
                "Choose your Northstar mods folder to get started. This is "
                "the only required path. Keep Cartography's distribution "
                "folder together for its bundled tools. Texture packs are "
                "optional, and Java is only needed to upgrade legacy worlds."
            )
            self.configuration_cancel_button.hide()
            self.save_configuration_button.setText("Continue")
        else:
            self.configuration_heading.setText("Configuration")
            self.configuration_subtitle.setText(
                "Manage map output and texture-pack options."
            )
            self.configuration_cancel_button.show()
            self.save_configuration_button.setText("Save")
        self.mods_output_path.setText(str(self.mods_dir or ""))
        self.texture_pack_path_edit.setText(
            str(self.settings.get("texture_pack_path") or "")
        )
        worker = self.texture_pack_download_worker
        download_running = worker is not None and worker.isRunning()
        self.texture_pack_download_button.setEnabled(not download_running)
        self.texture_pack_url_edit.setEnabled(not download_running)
        self.save_configuration_button.setEnabled(not download_running)
        if not download_running:
            self.texture_pack_url_edit.clear()
            self.texture_pack_status.clear()
        self.home_content_stack.setCurrentWidget(self.configuration_page)
        self.stack.setCurrentWidget(self.home_page)
        self.map_navigation_button.setObjectName("homeNavigationButton")
        self.settings_button.setObjectName("homeNavigationActive")
        self.community_button.setObjectName("homeNavigationButton")
        self.help_button.setObjectName("homeNavigationButton")
        self.map_navigation_button.style().unpolish(
            self.map_navigation_button
        )
        self.map_navigation_button.style().polish(self.map_navigation_button)
        self.settings_button.style().unpolish(self.settings_button)
        self.settings_button.style().polish(self.settings_button)
        self.community_button.style().unpolish(self.community_button)
        self.community_button.style().polish(self.community_button)
        self.help_button.style().unpolish(self.help_button)
        self.help_button.style().polish(self.help_button)

    def open_maps_panel(self):
        self.home_hero_banner.set_background_visible(True)
        self.home_content_stack.setCurrentWidget(self.map_list_view)
        self.stack.setCurrentWidget(self.home_page)
        self.map_navigation_button.setObjectName("homeNavigationActive")
        self.settings_button.setObjectName("homeNavigationButton")
        self.community_button.setObjectName("homeNavigationButton")
        self.help_button.setObjectName("homeNavigationButton")
        self.map_navigation_button.style().unpolish(
            self.map_navigation_button
        )
        self.map_navigation_button.style().polish(self.map_navigation_button)
        self.settings_button.style().unpolish(self.settings_button)
        self.settings_button.style().polish(self.settings_button)
        self.community_button.style().unpolish(self.community_button)
        self.community_button.style().polish(self.community_button)
        self.help_button.style().unpolish(self.help_button)
        self.help_button.style().polish(self.help_button)

    def open_help(self):
        self.home_hero_banner.set_background_visible(True)
        self.home_content_stack.setCurrentWidget(self.help_page)
        self.stack.setCurrentWidget(self.home_page)
        for button in (
            self.map_navigation_button,
            self.settings_button,
            self.community_button,
            self.help_button,
        ):
            button.setObjectName(
                "homeNavigationActive"
                if button is self.help_button
                else "homeNavigationButton"
            )
            button.style().unpolish(button)
            button.style().polish(button)

    def open_community(self):
        self.refresh_community_gallery()
        self.home_hero_banner.set_background_visible(True)
        self.home_content_stack.setCurrentWidget(self.community_view)
        self.stack.setCurrentWidget(self.home_page)
        self.map_navigation_button.setObjectName("homeNavigationButton")
        self.settings_button.setObjectName("homeNavigationButton")
        self.community_button.setObjectName("homeNavigationActive")
        self.help_button.setObjectName("homeNavigationButton")
        for button in (
            self.map_navigation_button,
            self.settings_button,
            self.community_button,
            self.help_button,
        ):
            button.style().unpolish(button)
            button.style().polish(button)
        self.show_community_gallery()

    def open_share_map(self, entry):
        display_name = entry.get("display_name", entry.get("map_name", ""))
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Compartir mapa")
        dialog.setText(f"¿Cómo quieres compartir «{display_name}»?")
        friends_button = dialog.addButton(
            "Compartir con amistades",
            QMessageBox.ButtonRole.AcceptRole,
        )
        community_button = dialog.addButton(
            "Enviar a Community",
            QMessageBox.ButtonRole.ActionRole,
        )
        dialog.addButton(
            "Cancelar",
            QMessageBox.ButtonRole.RejectRole,
        )
        dialog.exec()
        selected = dialog.clickedButton()
        if selected is friends_button:
            self.share_map_with_friends(entry)
        elif selected is community_button:
            self.open_community_publish(entry)

    def _show_busy_progress_dialog(self, title, message):
        dialog = QProgressDialog(self)
        dialog.setWindowTitle(title)
        dialog.setLabelText(message)
        dialog.setCancelButton(None)
        dialog.setRange(0, 0)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.show()
        return dialog

    def share_map_with_friends(self, entry):
        if self.friend_archive_worker is not None:
            return
        downloads = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        downloads_dir = Path(downloads) if downloads else Path.home() / "Downloads"
        self.friend_archive_progress_dialog = self._show_busy_progress_dialog(
            "Preparando el mapa",
            "Creando el ZIP para compartir con tus amistades. "
            "El proceso puede tardar según el tamaño del mapa.",
        )
        self.friend_archive_worker = FriendArchiveWorker(
            entry,
            self.mods_dir,
            downloads_dir,
            self,
        )
        self.friend_archive_worker.finished.connect(
            self._friend_archive_finished
        )
        self.friend_archive_worker.start()

    def _friend_archive_finished(self):
        worker = self.friend_archive_worker
        if worker is None:
            return
        archive_path = worker.archive_path
        error = worker.error
        self.friend_archive_worker = None
        if self.friend_archive_progress_dialog is not None:
            self.friend_archive_progress_dialog.close()
            self.friend_archive_progress_dialog.deleteLater()
            self.friend_archive_progress_dialog = None
        worker.deleteLater()
        if error:
            QMessageBox.warning(
                self,
                "No se pudo crear el ZIP",
                error,
            )
            return
        if archive_path is None:
            QMessageBox.warning(
                self,
                "No se pudo crear el ZIP",
                "No se generó el archivo ZIP del mapa.",
            )
            return
        try:
            subprocess.Popen(
                ["explorer.exe", f"/select,{archive_path}"],
                close_fds=True,
            )
        except OSError as error:
            QMessageBox.warning(
                self,
                "No se pudo abrir Descargas",
                f"El ZIP se creó en {archive_path}, pero no se pudo abrir "
                f"el Explorador: {error}",
            )
            return
        QMessageBox.information(
            self,
            "Mapa listo para compartir",
            "El ZIP del mapa se creó en Descargas y se abrió seleccionado "
            "para que puedas enviarlo a tus amistades.",
        )

    def _set_community_publish_status(self, message, state="warning"):
        label = self.community_publish_status
        label.setText(message)
        label.setProperty("status", state)
        label.setVisible(bool(message))
        label.style().unpolish(label)
        label.style().polish(label)

    def _refresh_community_publish_endpoint_status(self):
        endpoint_configured = bool(community_submission_endpoint())
        self.community_publish_button.setEnabled(endpoint_configured)
        self.community_publish_button.setText(
            "Publicar" if endpoint_configured else "Publicar (no disponible)"
        )
        self.community_publish_button.setToolTip(
            ""
            if endpoint_configured
            else "El servicio de publicación no está configurado."
        )
        self._set_community_publish_status(
            ""
            if endpoint_configured
            else "Publicar no está disponible: falta configurar el servicio "
            "de envío a la Comunidad. No se enviará el mapa hasta que el "
            "servicio esté conectado.",
            "warning",
        )
        return endpoint_configured

    def open_community_publish(self, entry):
        previous_entry = self.community_publish_entry
        same_map = (
            isinstance(previous_entry, dict)
            and previous_entry.get("mod_path") == entry.get("mod_path")
        )
        self.community_publish_entry = entry
        if not same_map:
            self.community_publish_name_edit.setText(
                entry.get("display_name", entry.get("map_name", ""))
            )
            self.community_publish_author_edit.clear()
            self.community_publish_description_edit.clear()
            self.community_publish_gallery_list.clear()
            custom_loadscreen = (
                Path(entry["mod_path"])
                / "mc2ns-artwork"
                / "loadscreen.png"
            )
            if not custom_loadscreen.is_file():
                custom_loadscreen = application_asset_path(
                    Path("assets") / "default_thumbnail.png"
                )
            self.community_publish_loadscreen_path = str(custom_loadscreen)
            self._update_community_publish_loadscreen_preview()
        self._refresh_community_publish_endpoint_status()
        self.home_hero_banner.set_background_visible(True)
        self.home_content_stack.setCurrentWidget(self.community_publish_page)
        self.stack.setCurrentWidget(self.home_page)
        self.map_navigation_button.setObjectName("homeNavigationActive")
        self.settings_button.setObjectName("homeNavigationButton")
        self.community_button.setObjectName("homeNavigationButton")
        self.help_button.setObjectName("homeNavigationButton")
        for button in (
            self.map_navigation_button,
            self.settings_button,
            self.community_button,
            self.help_button,
        ):
            button.style().unpolish(button)
            button.style().polish(button)

    def _update_community_publish_loadscreen_preview(self):
        image_path = getattr(self, "community_publish_loadscreen_path", "")
        pixmap = QPixmap(image_path) if image_path else QPixmap()
        if pixmap.isNull():
            self.community_publish_loadscreen_preview.setPixmap(QPixmap())
            self.community_publish_loadscreen_preview.setText(
                "No se pudo cargar la imagen seleccionada"
            )
            return
        self.community_publish_loadscreen_preview.setText("")
        self.community_publish_loadscreen_preview.setPixmap(
            pixmap.scaled(
                self.community_publish_loadscreen_preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def select_community_loadscreen(self):
        current_path = getattr(self, "community_publish_loadscreen_path", "")
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar pantalla de carga",
            str(Path(current_path).parent) if current_path else str(Path.home()),
            "Imágenes (*.png *.jpg *.jpeg);;Todos los archivos (*)",
        )
        if not filename:
            return
        pixmap = QPixmap(filename)
        if pixmap.isNull():
            QMessageBox.warning(
                self,
                "Imagen no válida",
                "No se pudo abrir la imagen seleccionada.",
            )
            return
        self.community_publish_loadscreen_path = filename
        self._update_community_publish_loadscreen_preview()
        self._refresh_community_publish_endpoint_status()

    def add_community_gallery_images(self):
        current_count = self.community_publish_gallery_list.count()
        remaining = max(0, 4 - current_count)
        if not remaining:
            QMessageBox.information(
                self,
                "Límite de capturas",
                "Puedes agregar hasta 4 capturas adicionales.",
            )
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar capturas del mapa",
            str(Path.home()),
            "Imágenes (*.png *.jpg *.jpeg);;Todos los archivos (*)",
        )
        existing = {
            self.community_publish_gallery_list.item(index).data(
                Qt.ItemDataRole.UserRole
            )
            for index in range(current_count)
        }
        added = 0
        for image_path in paths:
            if image_path in existing:
                continue
            if added >= remaining:
                break
            item = QListWidgetItem(Path(image_path).name)
            item.setData(Qt.ItemDataRole.UserRole, image_path)
            self.community_publish_gallery_list.addItem(item)
            existing.add(image_path)
            added += 1
        self._refresh_community_publish_endpoint_status()
        if len(paths) > added:
            QMessageBox.information(
                self,
                "Límite de capturas",
                "Se agregaron las primeras capturas seleccionadas. "
                "Puedes incluir hasta 4 imágenes.",
            )

    def remove_community_gallery_images(self):
        for item in self.community_publish_gallery_list.selectedItems():
            self.community_publish_gallery_list.takeItem(
                self.community_publish_gallery_list.row(item)
            )
        self._update_community_gallery_actions()

    def _update_community_gallery_actions(self):
        self.community_publish_remove_image_button.setEnabled(
            bool(self.community_publish_gallery_list.selectedItems())
        )

    def _open_map_settings_for_entry(self, entry):
        mod_path = entry.get("mod_path")
        index = next(
            (
                index
                for index, map_entry in enumerate(self.map_entries)
                if map_entry.get("mod_path") == mod_path
            ),
            None,
        )
        if index is None:
            self.refresh_maps()
            index = next(
                (
                    index
                    for index, map_entry in enumerate(self.map_entries)
                    if map_entry.get("mod_path") == mod_path
                ),
                None,
            )
        if index is None:
            QMessageBox.warning(
                self,
                "Mapa no disponible",
                "No se pudo encontrar este mapa en Mis mapas.",
            )
            return
        self.open_maps_panel()
        page_index = index // MAPS_PER_PAGE
        self.show_map_page(page_index)
        self.open_selected_map(index % MAPS_PER_PAGE, 0)

    def confirm_community_publication(self):
        entry = self.community_publish_entry
        if not isinstance(entry, dict):
            return
        if not community_submission_endpoint():
            message = (
                "No se puede publicar: falta configurar el servicio de "
                "envío a la Comunidad."
            )
            self._set_community_publish_status(message, "error")
            QMessageBox.warning(
                self,
                "Publicación no disponible",
                message,
            )
            return
        if not (Path(entry["mod_path"]) / "mc2ns-map.json").is_file():
            dialog = QMessageBox(self)
            dialog.setWindowTitle("Hay que guardar los ajustes del mapa")
            dialog.setText(
                "Este mapa antiguo todavía no tiene sus ajustes guardados. "
                "Guárdalos desde los ajustes del mapa antes de publicarlo."
            )
            settings_button = dialog.addButton(
                "Ir a los ajustes del mapa",
                QMessageBox.ButtonRole.ActionRole,
            )
            dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            dialog.exec()
            if dialog.clickedButton() is settings_button:
                self._open_map_settings_for_entry(entry)
            return

        dialog = QMessageBox(self)
        dialog.setWindowTitle("Confirmar publicación")
        dialog.setText(
            "¿Seguro que quieres publicar este mapa en Community? Se enviará "
            "con los modos y reglas que tiene configurados ahora y no podrás "
            "editarlo después de su publicación."
        )
        settings_button = dialog.addButton(
            "Ir a los ajustes del mapa",
            QMessageBox.ButtonRole.ActionRole,
        )
        continue_button = dialog.addButton(
            "Continuar",
            QMessageBox.ButtonRole.AcceptRole,
        )
        dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        dialog.exec()
        selected = dialog.clickedButton()
        if selected is settings_button:
            self._open_map_settings_for_entry(entry)
        elif selected is continue_button:
            self._start_community_submission(entry)

    def _start_community_submission(self, entry):
        try:
            temporary = tempfile.TemporaryDirectory(
                prefix="cartography-community-submission-"
            )
        except OSError as error:
            message = f"No se pudo preparar el mapa: {error}"
            self._set_community_publish_status(message, "error")
            QMessageBox.warning(
                self,
                "No se pudo preparar el mapa",
                message,
            )
            return

        app_version = installed_app_version()
        metadata = {
            "map_name": entry.get("map_name", ""),
            "display_name": self.community_publish_name_edit.text().strip(),
            "author": self.community_publish_author_edit.text().strip(),
            "description": (
                self.community_publish_description_edit
                .toPlainText()
                .strip()
            ),
            "modes": list(entry.get("modes", ())),
            "app_version": ".".join(map(str, app_version))
            if app_version is not None
            else "source",
        }
        self.community_submission_tempdir = temporary
        self.community_submission_metadata = metadata
        self.community_publish_page.setEnabled(False)
        self._set_community_publish_status(
            "Preparando el ZIP del mapa para enviarlo a revisión...",
            "working",
        )
        self.community_submission_progress_dialog = (
            self._show_busy_progress_dialog(
                "Preparando publicación",
                "Creando el paquete del mapa. El proceso puede tardar según "
                "el tamaño del mapa.",
            )
        )
        self.community_archive_worker = CommunityArchiveWorker(
            entry=entry,
            mods_dir=self.mods_dir,
            output_path=Path(temporary.name) / "community-map.zip",
            display_name=self.community_publish_name_edit.text(),
            author=self.community_publish_author_edit.text(),
            description=(
                self.community_publish_description_edit.toPlainText()
            ),
            loadscreen_path=self.community_publish_loadscreen_path,
            gallery_paths=[
                self.community_publish_gallery_list.item(index).data(
                    Qt.ItemDataRole.UserRole
                )
                for index in range(
                    self.community_publish_gallery_list.count()
                )
            ],
            parent=self,
        )
        self.community_archive_worker.finished.connect(
            self._community_archive_finished
        )
        self.community_archive_worker.start()

    def _close_community_submission_progress_dialog(self):
        dialog = self.community_submission_progress_dialog
        self.community_submission_progress_dialog = None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _community_archive_finished(self):
        worker = self.community_archive_worker
        if worker is None:
            return
        archive_path = worker.archive_path
        error = worker.error
        self.community_archive_worker = None
        worker.deleteLater()
        if error or archive_path is None:
            message = error or "No se generó el archivo ZIP del mapa."
            self._close_community_submission_progress_dialog()
            self._cleanup_community_submission()
            self.community_publish_page.setEnabled(True)
            self._refresh_community_publish_endpoint_status()
            self._set_community_publish_status(
                f"No se pudo preparar el mapa: {message}",
                "error",
            )
            QMessageBox.warning(
                self,
                "No se pudo preparar el mapa",
                message,
            )
            return

        metadata = self.community_submission_metadata
        self.community_submission_metadata = None
        if metadata is None:
            message = "No se pudo recuperar la información de la publicación."
            self._close_community_submission_progress_dialog()
            self._cleanup_community_submission()
            self.community_publish_page.setEnabled(True)
            self._refresh_community_publish_endpoint_status()
            self._set_community_publish_status(message, "error")
            QMessageBox.warning(
                self,
                "No se pudo preparar la publicación",
                message,
            )
            return

        self._set_community_publish_status(
            "ZIP preparado. Enviando el mapa para revisión privada...",
            "working",
        )
        if self.community_submission_progress_dialog is not None:
            self.community_submission_progress_dialog.setLabelText(
                "Enviando el mapa para revisión privada..."
            )
        self.community_submission_worker = CommunitySubmissionWorker(
            community_submission_endpoint(),
            metadata,
            Path(archive_path),
            self,
        )
        self.community_submission_worker.submitted.connect(
            self._community_submission_succeeded
        )
        self.community_submission_worker.failed.connect(
            self._community_submission_failed
        )
        self.community_submission_worker.start()

    def _cleanup_community_submission(self):
        if self.community_submission_tempdir is not None:
            self.community_submission_tempdir.cleanup()
            self.community_submission_tempdir = None
        self.community_submission_metadata = None
        worker = self.community_submission_worker
        self.community_submission_worker = None
        if worker is not None:
            worker.deleteLater()

    def _community_submission_succeeded(self, submission_id, warnings):
        self._close_community_submission_progress_dialog()
        self._cleanup_community_submission()
        self.community_publish_page.setEnabled(True)
        self._refresh_community_publish_endpoint_status()
        if warnings:
            message = (
                f"El mapa se envió para revisión con el ID {submission_id}, "
                f"pero hubo una advertencia: {warnings}"
            )
        else:
            message = (
                "Tu mapa fue enviado para revisión. Gracias por tu "
                f"postulación. ID de envío: {submission_id}."
            )
        self._set_community_publish_status(
            message,
            "warning" if warnings else "success",
        )
        QMessageBox.information(
            self,
            "Envío recibido",
            message,
        )

    def _community_submission_failed(self, message):
        self._close_community_submission_progress_dialog()
        self._cleanup_community_submission()
        self.community_publish_page.setEnabled(True)
        self._refresh_community_publish_endpoint_status()
        self._set_community_publish_status(
            f"No se pudo enviar el mapa: {message}",
            "error",
        )
        QMessageBox.warning(
            self,
            "No se pudo enviar el mapa",
            message,
        )

    def open_bug_report(self):
        entry = getattr(self, "current_entry", {})
        dialog = ReportBugDialog(
            self,
            affected_mod=(
                str(entry.get("mod_name", ""))
                if isinstance(entry, dict)
                else ""
            ),
            available_mods=self.map_entries,
        )
        dialog.exec()

    def browse_mods_output_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose Northstar Mods Folder",
            self.mods_output_path.text() or str(Path.home()),
        )
        if folder:
            self.mods_output_path.setText(folder)

    def browse_texture_pack(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Minecraft Java Resource Pack",
            self.texture_pack_path_edit.text() or str(Path.home()),
            "Minecraft Resource Packs (*.zip *.mcpack);;All files (*)",
        )
        if filename:
            self.texture_pack_path_edit.setText(filename)
            self.texture_pack_status.clear()

    def start_texture_pack_download(self):
        worker = self.texture_pack_download_worker
        if worker is not None and worker.isRunning():
            return
        url = self.texture_pack_url_edit.text().strip()
        if not url:
            QMessageBox.warning(
                self,
                "Texture Pack URL Required",
                "Enter a direct HTTPS URL to a Minecraft Java resource pack.",
            )
            return
        self.texture_pack_download_button.setEnabled(False)
        self.texture_pack_url_edit.setEnabled(False)
        self.save_configuration_button.setEnabled(False)
        self.texture_pack_status.setText(
            "Downloading and validating resource pack..."
        )
        worker = TexturePackDownloadWorker(
            url, STATE_DIR / "texture-packs", self
        )
        self.texture_pack_download_worker = worker
        worker.downloaded.connect(self.texture_pack_download_succeeded)
        worker.failed.connect(self.texture_pack_download_failed)
        worker.finished.connect(self.texture_pack_download_finished)
        worker.start()

    def texture_pack_download_succeeded(self, path, texture_count):
        self.texture_pack_path_edit.setText(path)
        self.texture_pack_status.setText(
            f"Downloaded and validated {texture_count} block textures."
        )

    def texture_pack_download_failed(self, message):
        self.texture_pack_status.setText("Texture-pack download failed.")
        QMessageBox.warning(
            self, "Could Not Download Texture Pack", message
        )

    def texture_pack_download_finished(self):
        self.texture_pack_download_button.setEnabled(True)
        self.texture_pack_url_edit.setEnabled(True)
        self.save_configuration_button.setEnabled(True)
        self.texture_pack_download_worker = None

    def save_initial_mods_folder(self, selected_path):
        path = Path(selected_path).expanduser()
        if not validate_mods_dir(path):
            raise ValueError(
                "La carpeta elegida debe ser Titanfall2\\R2Northstar\\mods."
            )
        path = path.resolve()
        updated_settings = {
            **self.settings,
            "mods_dir": str(path),
        }
        updated_settings.pop("recast_executable", None)
        save_settings(updated_settings)
        self.settings = updated_settings
        self.mods_dir = path
        self.requires_initial_configuration = False
        self.map_navigation_button.setEnabled(True)
        self.community_button.setEnabled(True)
        self.create_button.setEnabled(True)
        self.configuration_cancel_button.show()
        self.configuration_status.clear()
        self.configuration_status.hide()
        self.refresh_maps()

    def save_configuration(self):
        path = Path(self.mods_output_path.text().strip()).expanduser()
        if not validate_mods_dir(path):
            QMessageBox.warning(
                self,
                "Select the Mods Folder",
                "Choose the folder named R2Northstar\\mods inside your Titanfall 2 installation.",
            )
            return
        path = path.resolve()
        texture_pack_path = self.texture_pack_path_edit.text().strip()
        if texture_pack_path:
            try:
                validate_texture_pack(texture_pack_path)
            except (OSError, ValueError) as error:
                QMessageBox.warning(
                    self,
                    "Invalid Minecraft Resource Pack",
                    str(error),
                )
                return
        try:
            updated_settings = {
                **self.settings,
                "mods_dir": str(path),
                "texture_pack_path": (
                    str(Path(texture_pack_path).expanduser().resolve())
                    if texture_pack_path else None
                ),
            }
            updated_settings.pop("recast_executable", None)
            save_settings(updated_settings)
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self, "Could Not Save Configuration", str(error)
            )
            return
        self.settings = updated_settings
        self.mods_dir = path
        self.requires_initial_configuration = False
        self.map_navigation_button.setEnabled(True)
        self.community_button.setEnabled(True)
        self.create_button.setEnabled(True)
        self.configuration_cancel_button.show()
        self.configuration_status.clear()
        self.configuration_status.hide()
        self.refresh_maps()
        self.open_maps_panel()

    def open_create_dialog(self):
        if not self.mods_dir or not validate_mods_dir(self.mods_dir):
            self.open_configuration()
            if not self.mods_dir or not validate_mods_dir(self.mods_dir):
                return
        dialog = CreateMapDialog(self)
        dialog.exec()

    def start_conversion(
        self,
        worker,
        success_callback=None,
        initial_log_messages=None,
    ):
        if self.active_worker and self.active_worker.isRunning():
            return
        self.active_worker = worker
        self.success_callback = success_callback

        dialog = BuildProgressDialog(self)
        dialog.setWindowTitle(
            getattr(worker, "dialog_title", "Building and Installing Map")
        )
        dialog.setMinimumSize(_scaled_size(700, 420, self.ui_scale))
        dialog.setModal(True)
        dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        layout = QVBoxLayout(dialog)
        progress = QProgressBar()
        progress.setRange(0, 1000)
        progress.setFormat("%p%")
        layout.addWidget(progress)
        progress_info = QLabel()
        progress_info.setWordWrap(True)
        layout.addWidget(progress_info)
        log = QTextEdit()
        log.setReadOnly(True)
        if initial_log_messages:
            log.setPlainText(
                "\n".join(
                    translate_ui_text(str(message))
                    for message in initial_log_messages
                )
            )
        layout.addWidget(log, 1)
        cancel_build = QPushButton(
            getattr(worker, "cancel_button_text", "Cancel Build")
        )
        cancel_build.setVisible(
            callable(getattr(worker, "cancel", None))
            and bool(getattr(worker, "can_cancel", True))
        )
        layout.addWidget(cancel_build, 0, Qt.AlignmentFlag.AlignRight)
        self.progress_dialog = dialog

        progress_estimate = BuildProgressEstimate()

        def update_progress_info():
            phase, value, elapsed, eta, finalizing = (
                progress_estimate.snapshot()
            )
            if finalizing:
                progress.setRange(0, 0)
                estimate = "Finishing..."
            else:
                if progress.maximum() == 0:
                    progress.setRange(0, 1000)
                progress.setValue(round(value * 10))
                estimate = (
                    "Calculating..."
                    if eta is None
                    else ("~" if eta else "") + format_duration(eta)
                )
            progress_info.setText(
                f"{phase} | Elapsed: {format_duration(elapsed)} | "
                f"ETA: {estimate}"
            )

        def update_progress(value, phase):
            progress_estimate.update(value, phase)
            if not getattr(worker, "can_cancel", True):
                cancel_build.setEnabled(False)
            update_progress_info()

        def complete_conversion(destination, map_name):
            progress_estimate.complete()
            update_progress_info()
            progress_timer.stop()
            self.on_conversion_completed(destination, map_name)

        def fail_conversion(error):
            progress_timer.stop()
            self.on_conversion_failed(error)

        def cancel_conversion():
            progress_timer.stop()
            self.on_conversion_cancelled()

        def request_cancel():
            if not getattr(worker, "can_cancel", False):
                cancel_build.setEnabled(False)
                return
            confirm = QMessageBox.question(
                dialog,
                getattr(worker, "cancel_confirmation_title", "Cancel Map Build"),
                getattr(
                    worker,
                    "cancel_confirmation_message",
                    "Are you sure you want to cancel this map build? "
                    "The currently installed map will be left unchanged.",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return
            try:
                accepted = worker.cancel()
            except OSError as error:
                QMessageBox.warning(
                    dialog,
                    getattr(worker, "cancel_error_title", "Could Not Cancel Build"),
                    str(error),
                )
                return
            if accepted:
                cancel_build.setEnabled(False)
                cancel_build.setText("Cancelling...")
            else:
                cancel_build.setEnabled(False)

        cancel_build.clicked.connect(request_cancel)
        progress_timer = QTimer(dialog)
        progress_timer.setInterval(100)
        progress_timer.timeout.connect(update_progress_info)
        progress_timer.start()
        update_progress_info()

        def append_progress_log(message):
            log.append(translate_ui_text(str(message)))

        worker.progress.connect(append_progress_log)
        worker.progress_updated.connect(update_progress)
        worker.completed.connect(complete_conversion)
        worker.failed.connect(fail_conversion)
        if hasattr(worker, "cancelled"):
            worker.cancelled.connect(cancel_conversion)
        worker.finished.connect(self.on_worker_finished)
        worker.start()
        dialog.exec()
        progress_timer.stop()
        worker.progress.disconnect(append_progress_log)

    def on_conversion_completed(self, destination, map_name):
        dialog = self.progress_dialog
        if dialog:
            dialog.accept()
        worker = self.active_worker
        callback = self.success_callback
        self.success_callback = None
        self.progress_dialog = None
        if callback:
            callback(destination, map_name)
        completion_title = getattr(worker, "completion_title", "Map Saved")
        completion_message = getattr(
            worker,
            "completion_message",
            f"The Northstar mod was installed successfully.\n\n"
            f"Map: {map_name}\nFolder: {destination}",
        )
        frontier_defense_warning = getattr(
            worker, "frontier_defense_warning", None
        )
        if getattr(worker, "suppress_success_popup", False) is not True:
            show_success_message(
                self,
                completion_title,
                completion_message,
            )

        try:
            game_running = titanfall_is_running()
        except (OSError, RuntimeError) as error:
            QMessageBox.warning(
                self,
                "Could Not Check Titanfall 2",
                "Cartography could not check whether Titanfall 2 is open. If it "
                "is running, close it completely and reopen it before playing "
                f"this map.\n\nDetails: {error}",
            )
            game_running = False
        if game_running:
            QMessageBox.warning(
                self,
                "Restart Titanfall 2",
                "Titanfall 2 is still open. Close it completely and reopen it "
                "before playing this map so the updated mod files load correctly.",
            )
        if frontier_defense_warning:
            QMessageBox.warning(
                self,
                "Frontier Defense Warning",
                frontier_defense_warning,
            )
    def on_conversion_failed(self, error):
        dialog = self.progress_dialog
        if dialog:
            dialog.accept()
        self.progress_dialog = None
        self.success_callback = None
        worker = self.active_worker
        QMessageBox.critical(
            self,
            getattr(worker, "failure_title", "Map Conversion Failed"),
            error,
        )

    def on_conversion_cancelled(self):
        dialog = self.progress_dialog
        if dialog:
            dialog.accept()
        self.progress_dialog = None
        self.success_callback = None
        worker = self.active_worker
        QMessageBox.information(
            self,
            getattr(worker, "cancelled_title", "Map Build Cancelled"),
            getattr(
                worker,
                "cancelled_message",
                "The map build was cancelled. The installed map was not changed.",
            ),
        )

    def on_worker_finished(self):
        worker = self.active_worker
        self.active_worker = None
        if worker:
            worker.deleteLater()

    def configure_ai_graph(
        self,
        mod_path,
        map_name,
        requested_mode=None,
        activate_pending=False,
    ):
        if (
            not isinstance(map_name, str)
            or len(map_name) > MAX_MAP_ID_LENGTH
            or not map_name.startswith("mp_")
        ):
            QMessageBox.warning(
                self,
                "Rebuild Map ID",
                "Map IDs must use the mp_ prefix and be at most 15 characters. "
                "Use Rebuild from Minecraft to shorten this map's ID.",
            )
            return False
        try:
            game_dir = game_directory_from_mods(self.mods_dir)
            mod_path = Path(mod_path).resolve(strict=True)
            graph_path = (
                game_dir / "r2" / "maps" / "graphs" / f"{map_name}.ain"
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self, "AI Graph Source Unavailable", str(error)
            )
            return False

        baseline = graph_signature(graph_path)
        candidate = None
        stable_polls = 0
        installed = False

        dialog = QDialog(self)
        dialog.setWindowTitle("Enable NPC Grunts, Spectres and Reapers")
        dialog.setMinimumWidth(_scaled_dimension(600, self.ui_scale))
        layout = QVBoxLayout(dialog)
        instructions = QLabel(
            "In order to create NPCs, start a match on this custom map, open "
            "the console and paste the following command"
        )
        instructions.setWordWrap(True)
        layout.addWidget(instructions)

        def add_command_row(command, object_name):
            row = QHBoxLayout()
            command_label = QLabel(command)
            command_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            row.addWidget(command_label, 1)
            copy_button = QPushButton("Copy")
            copy_button.setObjectName(object_name)
            copy_button.clicked.connect(
                lambda _checked=False, value=command:
                QApplication.clipboard().setText(value)
            )
            row.addWidget(copy_button)
            layout.addLayout(row)

        add_command_row("buildainfile", "copyBuildAinCommand")

        status = QLabel("Once created, click Enable NPCs.")
        status.setWordWrap(True)
        layout.addWidget(status)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("Cancel")
        footer.addWidget(cancel)
        enable_npcs = QPushButton("Enable NPCs")
        enable_npcs.setObjectName("enableNpcsButton")
        enable_npcs.setEnabled(False)
        footer.addWidget(enable_npcs)
        layout.addLayout(footer)

        timer = QTimer(dialog)

        def install_graph():
            nonlocal installed
            try:
                install_ai_graph(graph_path, mod_path, map_name)
            except (OSError, ValueError, TypeError) as error:
                QMessageBox.critical(
                    dialog, "Could Not Install AI Graph", str(error)
                )
                return
            installed = True
            timer.stop()
            self.refresh_maps()
            QTimer.singleShot(0, dialog.accept)

        def check_graph():
            nonlocal candidate, stable_polls
            signature = graph_signature(graph_path)
            if signature is None:
                candidate = None
                stable_polls = 0
                status.setText("Waiting for buildainfile to create the AI graph.")
                enable_npcs.setEnabled(False)
                return
            if signature == baseline:
                candidate = None
                stable_polls = 0
                status.setText("Waiting for buildainfile to create a new AI graph.")
                enable_npcs.setEnabled(False)
                return
            if signature != candidate:
                candidate = signature
                stable_polls = 0
                status.setText("Graph detected; waiting for the file write to finish...")
                enable_npcs.setEnabled(False)
                return
            stable_polls += 1
            if stable_polls >= 1:
                status.setText("Graph created. Click Enable NPCs.")
                enable_npcs.setEnabled(True)

        def enable_generated_graph():
            signature = graph_signature(graph_path)
            if (
                signature is None
                or signature == baseline
                or signature != candidate
                or stable_polls < 1
            ):
                check_graph()
                return
            install_graph()

        enable_npcs.clicked.connect(enable_generated_graph)
        cancel.clicked.connect(dialog.reject)
        timer.timeout.connect(check_graph)
        timer.start(1000)
        dialog.exec()
        timer.stop()

        if installed and requested_mode:
            self.settings_modes.checkboxes[requested_mode].setChecked(True)
        if installed and activate_pending:
            QTimer.singleShot(
                0,
                lambda: self.activate_pending_ai_modes(mod_path, map_name),
            )
        return installed

    def activate_pending_ai_modes(self, mod_path, map_name):
        try:
            entries, warnings = discover_maps(self.mods_dir)
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self, "Could Not Activate AI Modes", str(error)
            )
            return
        if warnings:
            QMessageBox.warning(
                self,
                "Could Not Activate AI Modes",
                "\n".join(warnings),
            )
            return
        entry = next(
            (
                candidate for candidate in entries
                if candidate["map_name"] == map_name
                and Path(candidate["mod_path"]).resolve() == Path(mod_path).resolve()
            ),
            None,
        )
        if not entry:
            QMessageBox.warning(
                self,
                "Could Not Activate AI Modes",
                "The installed map record could not be found.",
            )
            return
        pending_modes = [
            mode for mode in entry.get("pending_ai_modes", ())
            if mode in AI_NAV_MODES
        ]
        if not pending_modes:
            return
        modes = list(
            dict.fromkeys(list(entry.get("modes", ())) + pending_modes)
        )
        if not ai_navigation_ready(entry):
            QMessageBox.warning(
                self,
                "AI Requirements Not Ready",
                "The map still needs all Recast navmeshes and its native .ain "
                "graph before these modes can be enabled.",
            )
            return

        worker = MapSettingsWorker(
            entry,
            self.mods_dir,
            modes,
            entry.get("interactions_enabled", True),
            entry.get("pilot_spawn_seed"),
            entry.get("titan_spawn_seed"),
            False,
            False,
            battery_count=entry.get("battery_count", 0),
            battery_seed=entry.get("battery_seed"),
            ctf_seed=entry.get("ctf_seed"),
            cp_seed=entry.get("cp_seed"),
            npc_seed=entry.get("npc_seed"),
            bank_seed=entry.get("bank_seed"),
        )

        def activated(_destination, _map_name):
            self.refresh_maps()

        self.start_conversion(worker, activated)


class CreateMapDialog(QDialog):
    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.ui_scale = getattr(main_window, "ui_scale", 1.0)
        self.analysis_result = None
        self.analysis_worker = None
        self.analysis_archive_dir = None
        self.analysis_archive_path = None
        self.analysis_log_path = None
        self._last_logged_preload_progress = None
        self.loadscreen_image_path = None
        self.default_loadscreen_preview_path = getattr(
            main_window,
            "default_loadscreen_preview_path",
            FALLBACK_PREVIEW_PATH,
        )
        self.preload_log_messages = []
        self.preload_worker = None
        self.preload_root = None
        self.preload_mods_dir = None
        self.preload_mod_path = None
        self.preload_key = None
        self.preload_error = None
        self.preload_stale = False
        self.preload_cancelled = False
        self.preload_progress_value = 0
        self.preload_progress_phase = "Preparing map data"
        self.preload_started_at = None
        self.setWindowTitle("Create Minecraft Map")
        self.resize(_scaled_size(760, 720, self.ui_scale))
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = QLabel("Create a Northstar Map")
        title.setStyleSheet("font-size: 21px; font-weight: 700;")
        layout.addWidget(title)
        world_help = QLabel(
            "Choose a Java world to analyze and convert. Import the whole map "
            "by default, or turn that option off to enter an inclusive block range."
        )
        world_help.setWordWrap(True)
        layout.addWidget(world_help)

        self.max_visited_step = 0
        self.page_stack = QTabWidget()
        self.page_stack.setObjectName("creationSteps")
        self.page_stack.setDocumentMode(True)
        self.page_stack.currentChanged.connect(self.on_step_tab_changed)
        layout.addWidget(self.page_stack, 1)

        world_page = QWidget()
        world_layout = QVBoxLayout(world_page)
        path_row = QHBoxLayout()
        self.world_edit = QLineEdit()
        self.world_edit.setReadOnly(True)
        self.world_edit.returnPressed.connect(self.handle_primary_action)
        choose_world = QPushButton("Choose World…")
        choose_world.setAutoDefault(False)
        choose_world.setDefault(False)
        choose_world.clicked.connect(self.choose_world)
        path_row.addWidget(self.world_edit, 1)
        path_row.addWidget(choose_world)
        world_layout.addLayout(path_row)

        self.import_whole_map_checkbox = QCheckBox("Import the whole map")
        self.import_whole_map_checkbox.setChecked(True)
        self.import_whole_map_checkbox.toggled.connect(
            self.on_import_scope_toggled
        )

        scale_group = QGroupBox("Map Scale")
        scale_group.setObjectName("mapScaleGroup")
        scale_layout = QVBoxLayout(scale_group)
        scale_row = QHBoxLayout()
        scale_row.addWidget(QLabel("Map scale"))
        self.map_scale_percent = QSpinBox()
        self.map_scale_percent.setObjectName("mapScalePercent")
        self.map_scale_percent.setRange(
            MIN_MAP_SCALE_PERCENT, MAX_MAP_SCALE_PERCENT
        )
        self.map_scale_percent.setValue(DEFAULT_MAP_SCALE_PERCENT)
        self.map_scale_percent.setToolTip(
            "100% is the recommended scale (1 Minecraft block = 1 meter). "
            "Choose 25% to 200%."
        )
        self.map_scale_percent.valueChanged.connect(
            self.on_map_scale_percent_changed
        )
        scale_row.addWidget(self.map_scale_percent)
        scale_row.addWidget(QLabel("%"))
        scale_row.addStretch(1)
        scale_layout.addLayout(scale_row)
        add_map_scale_guidance(scale_layout)
        world_layout.addWidget(scale_group)
        world_layout.addWidget(self.import_whole_map_checkbox)

        range_group = QGroupBox("Import Range (Optional)")
        self.range_group = range_group
        range_layout = QVBoxLayout(range_group)
        range_help = QLabel(
            "With whole-map import off, enter From and To coordinates in "
            "Minecraft block units, in either order."
        )
        range_help.setWordWrap(True)
        range_layout.addWidget(range_help)
        range_grid = QGridLayout()
        range_grid.addWidget(QLabel(""), 0, 0)
        self.range_from_edits = []
        self.range_to_edits = []
        for column, axis in enumerate(("X", "Y", "Z"), start=1):
            range_grid.addWidget(QLabel(axis), 0, column)
            from_edit = QLineEdit()
            from_edit.setPlaceholderText(axis)
            from_edit.setObjectName(f"rangeFrom{axis}")
            from_edit.textEdited.connect(self.on_range_edited)
            self.range_from_edits.append(from_edit)
            range_grid.addWidget(from_edit, 1, column)
            to_edit = QLineEdit()
            to_edit.setPlaceholderText(axis)
            to_edit.setObjectName(f"rangeTo{axis}")
            to_edit.textEdited.connect(self.on_range_edited)
            self.range_to_edits.append(to_edit)
            range_grid.addWidget(to_edit, 2, column)
        range_grid.addWidget(QLabel("From"), 1, 0)
        range_grid.addWidget(QLabel("To"), 2, 0)
        range_layout.addLayout(range_grid)
        world_layout.addWidget(range_group)
        range_tab_order = [
            *self.range_from_edits,
            *self.range_to_edits,
        ]
        range_group.setVisible(
            not self.import_whole_map_checkbox.isChecked()
        )
        world_layout.addWidget(range_group)
        world_layout.addStretch(1)
        self._add_scroll_page(world_page, "Map selection")
        for current, following in zip(
            range_tab_order, range_tab_order[1:]
        ):
            range_group.setTabOrder(current, following)

        analysis_page = QWidget()
        analysis_layout = QVBoxLayout(analysis_page)
        self.analysis_status = QLabel(
            "Choose a world and continue to start analysis."
        )
        self.analysis_status.setWordWrap(True)
        self.analysis_group = QGroupBox("World Analysis")
        report = QFormLayout(self.analysis_group)
        self.version_label = QLabel("—")
        self.dimension_label = QLabel("—")
        self.blocks_label = QLabel("—")
        self.version_indicator = QLabel("—")
        self.complexity_indicator = QLabel("—")
        report.addRow("Minecraft version:", self.version_label)
        report.addRow("Import dimensions (W × L × H):", self.dimension_label)
        report.addRow("Blocks to import:", self.blocks_label)
        report.addRow("Version compatibility:", self.version_indicator)
        report.addRow("Map complexity:", self.complexity_indicator)
        self.analysis_loading_label = QLabel("Analyzing world...")
        self.analysis_loading_label.hide()
        report.addRow(self.analysis_loading_label)
        self.analysis_progress = QProgressBar()
        self.analysis_progress.setRange(0, 0)
        self.analysis_progress.setTextVisible(False)
        self.analysis_progress.setMaximumHeight(12)
        self.analysis_progress.hide()
        report.addRow(self.analysis_progress)
        self.analysis_group.hide()
        analysis_layout.addWidget(self.analysis_group)
        analysis_layout.addWidget(self.analysis_status)
        analysis_layout.addStretch(1)
        self._add_scroll_page(analysis_page, "World analysis")

        artwork_page = QWidget()
        artwork_layout = QVBoxLayout(artwork_page)
        name_group = QGroupBox("Map and Mod Name")
        name_layout = QVBoxLayout(name_group)
        name_help = QLabel(
            "This name is used for the Minecraft map display name, Northstar mod, "
            "map ID and launch commands. It defaults to the in-game world name."
        )
        name_help.setWordWrap(True)
        name_layout.addWidget(name_help)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Defaults to the selected Minecraft world name")
        self.name_edit.textEdited.connect(self.on_name_edited)
        self.name_edit.editingFinished.connect(self.on_name_editing_finished)
        self.name_edit.returnPressed.connect(self.handle_name_enter)
        name_layout.addWidget(self.name_edit)
        self.name_preview = QLabel(
            "Choose a world to preview the mod name, map ID and console commands."
        )
        self.name_preview.setWordWrap(True)
        self.name_preview.setStyleSheet("color: #aab6c5;")
        name_layout.addWidget(self.name_preview)
        artwork_layout.addWidget(name_group)
        self.name_touched = False
        self.name_identity = None

        loadscreen_group = QGroupBox("Loading Screen (Optional)")
        loadscreen_layout = QVBoxLayout(loadscreen_group)
        artwork_help = QLabel(
            "Custom loading screens are center-cropped and resized to "
            "1920 × 1080 (16:9)."
        )
        artwork_help.setWordWrap(True)
        artwork_help.setStyleSheet("color: #aab6c5;")
        loadscreen_layout.addWidget(artwork_help)
        self.loadscreen_image_edit = QLineEdit()
        self.loadscreen_image_edit.setReadOnly(True)
        self.loadscreen_image_edit.setPlaceholderText(
            "Default loading screen image (1920 × 1080)"
        )
        loadscreen_row = QHBoxLayout()
        loadscreen_row.addWidget(self.loadscreen_image_edit, 1)
        choose_loadscreen = QPushButton("Choose Loading Screen…")
        choose_loadscreen.clicked.connect(self.choose_loadscreen_image)
        loadscreen_row.addWidget(choose_loadscreen)
        self.delete_loadscreen_button = QPushButton("Delete")
        self.delete_loadscreen_button.setObjectName("deleteLoadscreenButton")
        self.delete_loadscreen_button.clicked.connect(self.reset_loadscreen_image)
        self.delete_loadscreen_button.hide()
        loadscreen_row.addWidget(self.delete_loadscreen_button)
        loadscreen_layout.addLayout(loadscreen_row)
        self.loadscreen_preview_label = QLabel()
        self.loadscreen_preview_label.setObjectName("loadscreenPreview")
        self.loadscreen_preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loadscreen_preview_label.setFixedSize(
            _scaled_size(512, 288, self.ui_scale)
        )
        self.loadscreen_preview_label.setStyleSheet(
            "background-color: #202a35;"
        )
        loadscreen_layout.addWidget(
            self.loadscreen_preview_label, 0, Qt.AlignmentFlag.AlignHCenter
        )
        artwork_layout.addWidget(loadscreen_group)

        artwork_layout.addStretch(1)
        self._add_scroll_page(artwork_page, "Mod name and view")

        options_page = QWidget()
        options_layout = QVBoxLayout(options_page)
        miscellaneous_group = QGroupBox("Misc")
        miscellaneous_layout = QVBoxLayout(miscellaneous_group)
        self.interactions_checkbox = QCheckBox(
            "Enable interactive Minecraft blocks (press E)"
        )
        self.interactions_checkbox.setChecked(True)
        miscellaneous_layout.addWidget(self.interactions_checkbox)
        battery_group = QWidget()
        battery_layout = QHBoxLayout(battery_group)
        battery_layout.setContentsMargins(0, 0, 0, 0)
        battery_layout.addWidget(QLabel("Desired batteries"))
        self.battery_count = QSpinBox()
        self.battery_count.setRange(2, 4)
        self.battery_count.setValue(random.SystemRandom().choice((2, 3)))
        battery_layout.addWidget(self.battery_count)
        battery_layout.addStretch(1)
        miscellaneous_layout.addWidget(battery_group)
        options_layout.addWidget(miscellaneous_group)
        self.battery_group = battery_group

        modes_group = QGroupBox("Game Modes to Include")
        modes_layout = QVBoxLayout(modes_group)
        self.enable_all_modes_checkbox = QCheckBox("Enable all gamemodes")
        self.enable_all_modes_checkbox.setChecked(True)
        self.enable_all_modes_checkbox.toggled.connect(
            self.on_enable_all_modes_toggled
        )
        modes_layout.addWidget(self.enable_all_modes_checkbox)
        self.mode_options_widget = QWidget()
        mode_options_layout = QVBoxLayout(self.mode_options_widget)
        mode_options_layout.setContentsMargins(0, 0, 0, 0)
        modes_help = QLabel(
            "Select the gamemodes you want to make compatible with the mod."
        )
        modes_help.setWordWrap(True)
        mode_options_layout.addWidget(modes_help)
        self.mode_selector = ModeSelector(
            set(DEFAULT_MODES) - HIDDEN_MODE_ALIASES,
            self,
            groups=CREATION_MODE_GROUPS,
        )
        self.mode_selector.mode_toggled.connect(self.on_mode_toggled)
        self.mode_selector.modes_changed.connect(self.update_battery_controls)
        mode_options_layout.addWidget(self.mode_selector)
        modes_layout.addWidget(self.mode_options_widget)
        options_layout.addWidget(modes_group)
        self.modes_group = modes_group
        self.mode_options_widget.setVisible(
            not self.enable_all_modes_checkbox.isChecked()
        )
        self.update_battery_controls()

        options_layout.addStretch(1)
        self._add_scroll_page(options_page, "World capabilities")

        footer = QHBoxLayout()
        self.back_button = QPushButton("Back")
        self.back_button.clicked.connect(self.go_back)
        footer.addWidget(self.back_button)
        footer.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.primary_button = QPushButton()
        self.primary_button.setObjectName("primaryButton")
        self.primary_button.setDefault(True)
        self.primary_button.clicked.connect(self.handle_primary_action)
        footer.addWidget(self.primary_button)
        layout.addLayout(footer)
        self.refresh_name_preview()
        self.update_create_enabled()

    def _add_scroll_page(self, page, title):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        page.setMinimumWidth(0)
        scroll.setWidget(page)
        self.page_stack.addTab(scroll, title)

    def on_step_tab_changed(self, index):
        if index > self.max_visited_step:
            self.page_stack.blockSignals(True)
            self.page_stack.setCurrentIndex(self.max_visited_step)
            self.page_stack.blockSignals(False)
            return
        self.update_create_enabled()

    def choose_world(self):
        start = Path.home() / "AppData" / "Roaming" / ".minecraft" / "saves"
        folder = QFileDialog.getExistingDirectory(
            self, "Choose Minecraft World", str(start)
        )
        if not folder:
            return
        if not (Path(folder) / "level.dat").is_file():
            QMessageBox.warning(
                self, "Invalid Minecraft World", "The selected folder does not contain level.dat."
            )
            return
        self.cancel_analysis_worker()
        self.discard_preload()
        self.cleanup_analysis_archive()
        self.world_edit.setText(folder)
        if not self.name_touched:
            self.name_edit.setText(Path(folder).name)
        self.refresh_name_preview()
        self.analysis_result = None
        self.preload_stale = True
        self.analysis_group.hide()
        self.analysis_loading_label.hide()
        self.analysis_progress.hide()
        self.max_visited_step = 0
        self.page_stack.setCurrentIndex(0)
        self.analysis_status.setText("World selected. Run analysis before creating the map.")
        self.update_create_enabled()

    def get_selection_bounds(self):
        if self.import_whole_map_checkbox.isChecked():
            return None
        return parse_selection_bounds(
            [
                *(edit.text() for edit in self.range_from_edits),
                *(edit.text() for edit in self.range_to_edits),
            ]
        )

    def on_import_scope_toggled(self, import_whole_map):
        self.range_group.setVisible(not import_whole_map)
        if not import_whole_map:
            range_fields = self.range_from_edits + self.range_to_edits
            for current, following in zip(
                range_fields,
                range_fields[1:],
            ):
                self.range_group.setTabOrder(current, following)
        if self.analysis_worker and self.analysis_worker.isRunning():
            self.cancel_analysis_worker()
        self.discard_preload()
        self.analysis_result = None
        self.preload_stale = True
        self.analysis_group.hide()
        self.analysis_loading_label.hide()
        self.analysis_progress.hide()
        self.analysis_status.setText(
            "Import scope changed. Continue to analyze the world again."
        )
        self.update_create_enabled()

    def get_selection_worker_kwargs(self):
        if not self.analysis_result:
            return {}
        bounds = self.analysis_result.get("selection_bounds")
        kwargs = {}
        if bounds is not None:
            kwargs.update({
                "selection_bounds": bounds,
                "selection_anchor": self.analysis_result["anchor"],
                "selection_spawns": self.analysis_result["spawns"],
                "selection_roofs": self.analysis_result["roofs"],
            })
        if self.analysis_result.get("upgraded_world_archive"):
            kwargs["world_archive_path"] = self.analysis_result[
                "upgraded_world_archive"
            ]
        return kwargs

    def preload_identity_key(self, world_path, identity):
        bounds = self.analysis_result.get("selection_bounds")
        texture_pack_path = self.main_window.settings.get("texture_pack_path")
        texture_pack_signature = texture_pack_path
        if texture_pack_path:
            path = Path(texture_pack_path).expanduser()
            try:
                details = path.stat()
            except OSError:
                texture_pack_signature = (str(path), None, None)
            else:
                texture_pack_signature = (
                    str(path.resolve()),
                    details.st_mtime_ns,
                    details.st_size,
                )
        return (
            str(world_path.resolve()),
            identity["map_name"],
            identity["mod_name"],
            tuple(bounds) if bounds is not None else None,
            self.map_scale_percent.value(),
            texture_pack_signature,
            self.interactions_checkbox.isChecked(),
        )

    def on_range_edited(self, _text):
        if self.import_whole_map_checkbox.isChecked():
            return
        self.analysis_result = None
        self.preload_stale = True
        self.analysis_group.hide()
        self.analysis_status.setText(
            "Import range changed. Analyze the world again before creating the map."
        )
        self.update_create_enabled()

    def on_map_scale_percent_changed(self, _value):
        self.preload_stale = True
        self.update_create_enabled()

    def on_name_edited(self, _text):
        self.name_touched = True
        self.refresh_name_preview()
        if self.world_edit.text().strip():
            self.preload_stale = True
        self.update_create_enabled()

    def on_name_editing_finished(self):
        if self.world_edit.text().strip():
            self.start_preload()

    def refresh_name_preview(self):
        name = self.name_edit.text().strip()
        if not name or not self.main_window.mods_dir:
            self.name_identity = None
            self.name_preview.setText(
                "Choose a map name and output folder to preview the map ID and mod name."
            )
            self.update_creation_loadscreen_preview(
                display_name=name or "Minecraft Map"
            )
            return
        try:
            identity = unique_map_identity(name, self.main_window.mods_dir)
        except (OSError, ValueError) as error:
            self.name_identity = None
            self.name_preview.setText(str(error))
            self.update_creation_loadscreen_preview(display_name=name)
            return

        self.name_identity = identity
        self.update_creation_loadscreen_preview(
            display_name=identity["display_name"]
        )
        message = ""
        if identity["display_name"] != name:
            message = (
                f"That name already exists. It will be saved as "
                f"'{identity['display_name']}'.\n"
            )
        self.name_preview.setText(
            f"{message}Northstar mod: {identity['mod_name']}\n"
            f"Map ID: {identity['map_name']}\n"
            "Launch command format: "
            f"mp_gamemode <mode>; map {identity['map_name']}"
        )

    def start_preload(self):
        world_path = Path(self.world_edit.text().strip())
        if not (world_path / "level.dat").is_file():
            return
        if not self.analysis_result:
            return
        try:
            selection_bounds = self.get_selection_bounds()
        except ValueError:
            return
        if selection_bounds != self.analysis_result.get("selection_bounds"):
            return
        self.refresh_name_preview()
        identity = self.name_identity
        if not identity:
            return
        key = self.preload_identity_key(world_path, identity)
        if self.preload_key == key and not self.preload_stale and not self.preload_cancelled:
            return

        self.discard_preload()
        root = None
        try:
            root = Path(tempfile.mkdtemp(prefix="mc2ns_preload_"))
            staged_mods = root / "mods"
            staged_mods.mkdir()
            recast_executable = getattr(
                self.main_window,
                "recast_executable",
                str(bundled_recast_executable()),
            )
            if (
                not recast_executable
                or not Path(recast_executable).expanduser().is_file()
            ):
                recast_executable = None
            preload_modes = (
                ALL_MODES
                if recast_executable
                else [
                    mode for mode in ALL_MODES
                    if mode not in AI_NAV_MODES
                ]
            )
            worker = ConversionWorker(
                world_path,
                staged_mods,
                preload_modes,
                self.interactions_checkbox.isChecked(),
                display_name=identity["display_name"],
                target_map_name=identity["map_name"],
                mod_name=identity["mod_name"],
                numeric_id=1,
                battery_count=4,
                recast_executable=recast_executable,
                artwork_mods_dir=self.main_window.mods_dir,
                runtime_mods_dir=self.main_window.mods_dir,
                diagnostic_log_path=self.analysis_log_path,
                map_scale_percent=self.map_scale_percent.value(),
                **self.get_selection_worker_kwargs(),
                texture_pack_path=self.main_window.settings.get(
                    "texture_pack_path"
                ),
            )
        except (OSError, ValueError) as error:
            append_diagnostic_exception(
                self.analysis_log_path,
                "Could not initialize map preparation",
                error,
            )
            if root and root.exists():
                shutil.rmtree(root)
            self.preload_error = str(error)
            self.update_create_enabled()
            return

        self.preload_root = root
        self.preload_mods_dir = staged_mods
        self.preload_key = key
        self.preload_stale = False
        self.preload_error = None
        self.preload_cancelled = False
        self.preload_progress_value = 0
        self.preload_progress_phase = "Preparing map data"
        self.preload_started_at = monotonic()
        self._last_logged_preload_progress = None
        self.preload_mod_path = None
        self.preload_worker = worker
        self.preload_log_messages = [
            f"Starting background map preparation in {root}."
        ]
        append_diagnostic_log(
            self.analysis_log_path,
            f"Starting background map preparation in {root}.",
        )
        worker.progress.connect(
            lambda message, active=worker:
            self.on_preload_log(active, message)
        )
        worker.progress_updated.connect(
            lambda value, message, active=worker:
            self.on_preload_progress(active, value, message)
        )
        worker.completed.connect(
            lambda destination, map_name, active=worker:
            self.on_preload_completed(active, destination, map_name)
        )
        worker.failed.connect(
            lambda error, active=worker:
            self.on_preload_failed(active, error)
        )
        worker.cancelled.connect(
            lambda active=worker: self.on_preload_cancelled(active)
        )
        worker.finished.connect(
            lambda active=worker: self.on_preload_finished(active)
        )
        worker.start()
        self.update_create_enabled()

    def on_preload_log(self, worker, message):
        if worker is self.preload_worker:
            self.preload_log_messages.append(str(message))

    def on_preload_progress(self, worker, value, message):
        if worker is not self.preload_worker:
            return
        self.preload_progress_value = max(0, min(100, int(value)))
        self.preload_progress_phase = message
        progress_marker = (self.preload_progress_value // 5, message)
        if progress_marker != self._last_logged_preload_progress:
            append_diagnostic_log(
                self.analysis_log_path,
                f"Map preparation: {message}",
            )
            self._last_logged_preload_progress = progress_marker

    def on_preload_completed(self, worker, destination, _map_name):
        if worker is not self.preload_worker:
            return
        self.preload_log_messages.append(
            f"Background map preparation completed: {destination}"
        )
        append_diagnostic_log(
            self.analysis_log_path,
            f"Background map preparation completed: {destination}",
        )
        self.preload_mod_path = Path(destination)
        self.preload_error = None
        if self.preload_stale:
            self.start_preload()
            return
        self.preload_progress_value = 100
        self.preload_progress_phase = "Map data ready"
        self.update_create_enabled()

    def on_preload_failed(self, worker, error):
        if worker is not self.preload_worker:
            return
        self.preload_log_messages.append(
            f"Background map preparation failed: {error}"
        )
        append_diagnostic_log(
            self.analysis_log_path,
            f"Background map preparation error reported to UI: {error}",
        )
        self.preload_mod_path = None
        self.preload_error = error
        self.analysis_status.setText(
            "Analysis completed, but background map preparation failed."
        )
        self.update_create_enabled()

    def on_preload_cancelled(self, worker):
        if worker is not self.preload_worker:
            return
        self.preload_log_messages.append(
            "Background map preparation was cancelled."
        )
        append_diagnostic_log(
            self.analysis_log_path,
            "Background map preparation cancellation reported to UI.",
        )
        self.preload_mod_path = None
        self.preload_cancelled = True
        self.update_create_enabled()

    def on_preload_finished(self, worker):
        if worker is self.preload_worker:
            self.update_create_enabled()

    def discard_preload(self):
        worker = self.preload_worker
        if worker and worker.isRunning():
            try:
                worker.cancel()
            except OSError as error:
                QMessageBox.warning(
                    self,
                    "Could Not Cancel Background Preparation",
                    str(error),
                )
            worker.wait()
        self.preload_worker = None
        root = self.preload_root
        self.preload_root = None
        self.preload_mods_dir = None
        self.preload_mod_path = None
        self.preload_key = None
        self.preload_error = None
        self.preload_cancelled = False
        if root and root.exists():
            try:
                shutil.rmtree(root)
            except OSError as error:
                QMessageBox.warning(
                    self,
                    "Could Not Remove Temporary Map Data",
                    str(error),
                )

    def remember_analysis_archive(self, worker=None):
        worker = worker or self.analysis_worker
        archive_value = getattr(worker, "upgraded_archive_path", None)
        if not archive_value:
            return
        archive_path = Path(archive_value)
        archive_dir = getattr(worker, "upgraded_archive_dir", None)
        if archive_dir:
            if archive_path.is_file():
                self.analysis_archive_dir = archive_dir
            else:
                self.remove_worker_archive(worker)
        if archive_path.is_file():
            self.analysis_archive_path = archive_path

    def remove_worker_archive(self, worker):
        archive_dir = getattr(worker, "upgraded_archive_dir", None)
        if archive_dir and Path(archive_dir).exists():
            try:
                shutil.rmtree(archive_dir)
            except OSError as error:
                QMessageBox.warning(
                    self,
                    "Could Not Remove Upgraded World Copy",
                    str(error),
                )

    def cleanup_analysis_archive(self):
        archive_dir = self.analysis_archive_dir
        self.analysis_archive_dir = None
        self.analysis_archive_path = None
        if archive_dir and Path(archive_dir).exists():
            try:
                shutil.rmtree(archive_dir)
            except OSError as error:
                QMessageBox.warning(
                    self,
                    "Could Not Remove Upgraded World Copy",
                    str(error),
                )

    def done(self, result):
        self.cancel_analysis_worker()
        self.discard_preload()
        self.cleanup_analysis_archive()
        super().done(result)

    def cancel_analysis_worker(self):
        worker = self.analysis_worker
        was_running = bool(worker and worker.isRunning())
        if was_running:
            try:
                worker.cancel()
            except OSError as error:
                QMessageBox.warning(
                    self,
                    "Could Not Cancel World Analysis",
                    str(error),
                )
            worker.wait()
            self.remove_worker_archive(worker)
        else:
            self.remember_analysis_archive(worker)

    def update_create_enabled(self):
        if not hasattr(self, "primary_button"):
            return
        page = self.page_stack.currentIndex()
        self.back_button.setEnabled(page > 0)
        if page == 0:
            self.primary_button.setText("Next")
            world_path = self.world_edit.text().strip()
            has_world = bool(
                world_path and (Path(world_path) / "level.dat").is_file()
            )
            analysis_running = bool(
                self.analysis_worker and self.analysis_worker.isRunning()
            )
            self.primary_button.setEnabled(has_world and not analysis_running)
        elif page == 1:
            analysis_running = bool(
                self.analysis_worker and self.analysis_worker.isRunning()
            )
            self.primary_button.setText(
                "Analyzing..." if analysis_running
                else "Next" if self.analysis_result is not None
                else "Retry Analysis"
            )
            self.primary_button.setEnabled(
                not analysis_running
                and (
                    self.analysis_result is not None
                    or self.analysis_worker is not None
                )
            )
        elif page == 2:
            self.primary_button.setText("Next")
            self.primary_button.setEnabled(self.name_identity is not None)
        else:
            self.primary_button.setText("Create and Install Map")
            self.primary_button.setEnabled(bool(self.selected_modes()))

    def wait_for_preload(self):
        worker = self.preload_worker
        dialog = BuildProgressDialog(self)
        dialog.setWindowTitle("Building and Installing Map")
        dialog.setMinimumSize(
            _scaled_size(700, 420, self.ui_scale)
        )
        dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        layout = QVBoxLayout(dialog)
        progress = QProgressBar()
        progress.setRange(0, 1000)
        progress.setFormat("%p%")
        layout.addWidget(progress)
        phase = QLabel(self.preload_progress_phase)
        phase.setWordWrap(True)
        layout.addWidget(phase)
        log = QTextEdit()
        log.setReadOnly(True)
        log.setPlainText(
            "\n".join(
                translate_ui_text(message)
                for message in self.preload_log_messages
            )
        )
        layout.addWidget(log, 1)
        cancel = QPushButton("Cancel Build")
        layout.addWidget(cancel, 0, Qt.AlignmentFlag.AlignRight)
        progress_estimate = BuildProgressEstimate(
            started_at=self.preload_started_at
        )
        progress_estimate.update(
            self.preload_progress_value,
            self.preload_progress_phase,
        )

        def update_progress_visual():
            message, value, elapsed, eta, finalizing = (
                progress_estimate.snapshot()
            )
            if finalizing:
                progress.setRange(0, 0)
                estimate = "Finishing..."
            else:
                if progress.maximum() == 0:
                    progress.setRange(0, 1000)
                progress.setValue(round(value * 10))
                estimate = (
                    "Calculating..."
                    if eta is None
                    else ("~" if eta else "") + format_duration(eta)
                )
            phase.setText(
                f"{message} | Elapsed: {format_duration(elapsed)} | "
                f"ETA: {estimate}"
            )

        def update_progress(value, message):
            progress_estimate.update(value, message)
            update_progress_visual()
            if not worker.can_cancel:
                cancel.setEnabled(False)

        def finish_preload_dialog():
            progress_timer.stop()
            if self.preload_mod_path is not None and not self.preload_error:
                progress_estimate.complete()
                update_progress_visual()
            dialog.accept()

        def request_cancel():
            if not worker.can_cancel:
                cancel.setEnabled(False)
                return
            answer = QMessageBox.question(
                dialog,
                "Cancel Map Build",
                "Are you sure you want to cancel this map build?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                accepted = worker.cancel()
            except OSError as error:
                QMessageBox.warning(dialog, "Could Not Cancel Build", str(error))
                return
            cancel.setEnabled(False)
            if accepted:
                cancel.setText("Cancelling...")

        cancel.clicked.connect(request_cancel)
        progress_timer = QTimer(dialog)
        progress_timer.setInterval(100)
        progress_timer.timeout.connect(update_progress_visual)
        progress_timer.start()
        update_progress_visual()

        def append_progress_log(message):
            log.append(translate_ui_text(str(message)))

        worker.progress.connect(append_progress_log)
        worker.progress_updated.connect(update_progress)
        worker.finished.connect(finish_preload_dialog)
        if not worker.isRunning():
            QTimer.singleShot(0, finish_preload_dialog)
        dialog.exec()
        progress_timer.stop()
        worker.progress.disconnect(append_progress_log)
        worker.progress_updated.disconnect(update_progress)
        worker.finished.disconnect(finish_preload_dialog)

    def handle_primary_action(self):
        page = self.page_stack.currentIndex()
        if page == 0:
            if self.analysis_result is None and not self.start_analysis():
                return
            self.max_visited_step = max(self.max_visited_step, 1)
            self.page_stack.setCurrentIndex(1)
            self.update_create_enabled()
        elif page == 1:
            if self.analysis_result is None:
                self.start_analysis()
            else:
                self.max_visited_step = max(self.max_visited_step, 2)
                self.page_stack.setCurrentIndex(2)
                self.update_create_enabled()
        elif page == 2:
            self.max_visited_step = max(self.max_visited_step, 3)
            self.page_stack.setCurrentIndex(3)
            self.update_create_enabled()
        else:
            self.create_map()

    def handle_name_enter(self):
        self.handle_primary_action()

    def go_back(self):
        page = self.page_stack.currentIndex()
        if page > 0:
            self.page_stack.setCurrentIndex(page - 1)
        self.update_create_enabled()

    def start_analysis(self):
        world_path = self.world_edit.text().strip()
        if not world_path:
            QMessageBox.information(
                self, "Choose a World", "Choose a Minecraft world folder first."
            )
            return False
        if self.analysis_worker and self.analysis_worker.isRunning():
            return False
        try:
            selection_bounds = self.get_selection_bounds()
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Import Range", str(error))
            return False

        self.primary_button.setEnabled(False)
        self.analysis_status.setText(
            "Analyzing dimensions and blocks. Large worlds may take a while..."
        )
        self.analysis_group.show()
        self.analysis_loading_label.show()
        self.analysis_progress.show()
        try:
            self.analysis_log_path = create_analysis_log(
                world_path, selection_bounds
            )
        except OSError as error:
            self.analysis_log_path = None
            QMessageBox.warning(
                self,
                "Diagnostic Log Unavailable",
                "Cartography will continue the analysis, but could not create its "
                f"diagnostic log:\n{error}",
            )
        else:
            append_diagnostic_log(
                self.analysis_log_path,
                "Analysis requested from the map creation dialog.",
            )
        archive_path = self.analysis_archive_path
        if archive_path and not Path(archive_path).is_file():
            self.cleanup_analysis_archive()
            archive_path = None
        self.analysis_worker = AnalysisWorker(
            world_path,
            selection_bounds,
            archive_path,
            self.analysis_log_path,
        )
        self.analysis_worker.completed.connect(self.on_analysis_completed)
        self.analysis_worker.failed.connect(self.on_analysis_failed)
        self.analysis_worker.progress.connect(self.analysis_status.setText)
        self.analysis_worker.legacy_upgrade_requested.connect(
            self.confirm_legacy_chunk_upgrade
        )
        self.analysis_worker.cancelled.connect(self.on_analysis_cancelled)
        self.analysis_worker.finished.connect(self.update_create_enabled)
        self.analysis_worker.start()
        self.update_create_enabled()
        return True

    def confirm_legacy_chunk_upgrade(self):
        worker = self.analysis_worker
        if worker is None:
            return
        answer = QMessageBox.question(
            self,
            "Upgrade Legacy Minecraft Chunks",
            "Some chunks still use pre-1.13 numeric block IDs, even though "
            "the world metadata reports Minecraft 1.20.6. Cartography can create a "
            "temporary copy of the selected range and upgrade it with the "
            "official Minecraft 1.20.6 server. This may download the server "
            "JAR and take several minutes; the original save will not be "
            "modified. Continuing confirms acceptance of the Minecraft EULA. "
            "Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        worker.resolve_legacy_upgrade(
            answer == QMessageBox.StandardButton.Yes
        )

    def on_analysis_completed(self, result):
        append_diagnostic_log(
            self.analysis_log_path,
            "Analysis result received by the map creation dialog.",
        )
        self.remember_analysis_archive()
        try:
            current_bounds = self.get_selection_bounds()
        except ValueError:
            current_bounds = object()
        current_world = self.world_edit.text().strip()
        source_world = result.get("source_world_path")
        if (
            result.get("selection_bounds") != current_bounds
            or (
                source_world
                and source_world != str(Path(current_world).resolve())
            )
        ):
            append_diagnostic_log(
                self.analysis_log_path,
                "Discarding analysis result because source world or range changed.",
            )
            self.analysis_result = None
            self.analysis_group.hide()
            self.analysis_loading_label.hide()
            self.analysis_progress.hide()
            self.analysis_status.setText(
                "The world or import range changed. Analyze again before creating the map."
            )
            self.update_create_enabled()
            return
        self.analysis_result = result
        if not self.name_touched:
            previous_identity = self.name_identity
            self.name_edit.setText(result["world_name"])
            self.refresh_name_preview()
            if (
                previous_identity
                and self.name_identity
                and previous_identity["map_name"] != self.name_identity["map_name"]
            ):
                self.preload_stale = True
        self.start_preload()
        self.version_label.setText(
            f"{result['version_name']} (DataVersion {result['data_version']})"
        )
        self.dimension_label.setText(
            f"{result['width']:,} × {result['length']:,} × {result['height']:,} blocks"
        )
        self.blocks_label.setText(f"{result['block_count']:,}")
        self.version_indicator.setText(
            f"{EMOJI[result['version_status']]}  {result['version_note']}"
        )
        self.complexity_indicator.setText(
            f"{EMOJI[result['complexity_status']]}  {result['complexity_note']}"
        )
        self.analysis_status.setText(
            "Analysis complete."
            if result.get("selection_bounds") is None
            else "Analysis complete for the selected import range."
        )
        self.analysis_loading_label.hide()
        self.analysis_progress.hide()
        self.analysis_group.show()
        self.update_create_enabled()

    def on_analysis_failed(self, error):
        append_diagnostic_log(
            self.analysis_log_path,
            f"Analysis failure displayed to user: {error}",
        )
        if "world saved before Minecraft 1.13 (numeric block IDs)" in error:
            self.remove_worker_archive(self.analysis_worker)
            self.cleanup_analysis_archive()
        else:
            self.remember_analysis_archive()
        self.analysis_result = None
        self.analysis_group.hide()
        self.analysis_loading_label.hide()
        self.analysis_progress.hide()
        self.update_create_enabled()
        self.analysis_status.setText("Analysis failed.")
        QMessageBox.critical(self, "World Analysis Failed", error)

    def on_analysis_cancelled(self, message):
        append_diagnostic_log(
            self.analysis_log_path,
            f"Analysis cancellation displayed to user: {message}",
        )
        self.analysis_result = None
        self.analysis_group.hide()
        self.analysis_loading_label.hide()
        self.analysis_progress.hide()
        self.analysis_status.setText(message or "Analysis cancelled.")
        self.update_create_enabled()

    def create_map(self):
        modes = self.selected_modes()
        if not modes:
            QMessageBox.warning(
                self, "Select a Game Mode", "Select at least one game mode."
            )
            return
        if set(modes) & AI_NAV_MODES:
            recast_executable = getattr(
                self.main_window,
                "recast_executable",
                str(bundled_recast_executable()),
            )
            if not Path(recast_executable).is_file():
                QMessageBox.warning(
                    self,
                    "RecastDemo.exe Not Found",
                    "Attrition, Bounty Hunt, and Frontier Defense require the "
                    "Northstar-compatible RecastDemo.exe. Place it beside "
                    "Cartography or deselect those modes.",
                )
                return
        if not self.analysis_result:
            QMessageBox.warning(
                self, "Analysis Required", "Analyze the Minecraft world before conversion."
            )
            return

        if not self.name_identity:
            QMessageBox.warning(
                self, "Invalid Map Name", "Choose a valid map and mod name."
            )
            return

        self.refresh_name_preview()
        expected_key = self.preload_identity_key(
            Path(self.world_edit.text().strip()), self.name_identity
        )
        if (
            self.preload_stale
            or self.preload_key != expected_key
            or self.preload_cancelled
            or (self.preload_worker is None and not self.preload_error)
        ):
            self.start_preload()
        if (
            self.preload_worker
            and self.preload_mod_path is None
            and not self.preload_error
            and not self.preload_cancelled
        ):
            self.wait_for_preload()
            if self.preload_worker.isRunning() or self.preload_cancelled:
                return
        if self.preload_error:
            retry = QMessageBox.question(
                self,
                "Background Preparation Failed",
                "Background preparation failed:\n\n"
                + self.preload_error
                + "\n\nRetry as a full conversion? This may repeat the same "
                "failure.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if retry != QMessageBox.StandardButton.Yes:
                return
        else:
            if self.preload_mod_path is None:
                QMessageBox.critical(
                    self, "Background Preparation Failed",
                    "The background build did not produce a prepared map.",
                )
                return
            self.create_from_preload(modes)
            return

        worker = ConversionWorker(
            self.world_edit.text().strip(),
            self.main_window.mods_dir,
            modes,
            self.interactions_checkbox.isChecked(),
            display_name=self.name_identity["display_name"],
            battery_count=self.battery_count.value(),
            recast_executable=getattr(
                self.main_window,
                "recast_executable",
                str(bundled_recast_executable()),
            ),
            texture_pack_path=self.main_window.settings.get(
                "texture_pack_path"
            ),
            loadscreen_image=self.loadscreen_image_path,
            map_scale_percent=self.map_scale_percent.value(),
            **self.get_selection_worker_kwargs(),
        )

        def created(_destination, _map_name):
            self.main_window.refresh_maps()
            self.accept()

        self.main_window.start_conversion(
            worker,
            created,
            initial_log_messages=self.preload_log_messages,
        )

    def create_from_preload(self, modes):
        try:
            entries, warnings = discover_maps(self.preload_mods_dir)
            if warnings:
                raise RuntimeError(
                    "The prepared map record could not be read:\n"
                    + "\n".join(warnings)
                )
            entry = next(
                (
                    candidate for candidate in entries
                    if candidate["map_name"] == self.preload_key[1]
                ),
                None,
            )
            if entry is None:
                raise RuntimeError(
                    "The background build did not produce the expected map."
                )
            identity = unique_map_identity(
                self.name_edit.text().strip(),
                self.main_window.mods_dir,
            )
            if (
                identity["map_name"] != entry["map_name"]
                or identity["mod_name"] != entry["mod_name"]
            ):
                self.refresh_name_preview()
                self.preload_stale = True
                self.start_preload()
                return
            pending_ai_modes = [
                mode for mode in modes if mode in AI_NAV_MODES
            ]
            active_modes = [
                mode for mode in modes if mode not in AI_NAV_MODES
            ]
            install_destination = (
                Path(self.main_window.mods_dir) / identity["mod_name"]
            )
            worker = MapSettingsWorker(
                entry,
                self.preload_mods_dir,
                active_modes,
                self.interactions_checkbox.isChecked(),
                entry.get("pilot_spawn_seed"),
                entry.get("titan_spawn_seed"),
                False,
                False,
                regenerate_batteries=bool(
                    set(active_modes) & BATTERY_MODE_ALIASES
                ),
                battery_count=(
                    self.battery_count.value()
                    if set(active_modes) & BATTERY_MODE_ALIASES
                    else 0
                ),
                battery_seed=entry.get("battery_seed"),
                loadscreen_image=self.loadscreen_image_path,
                npc_seed=entry.get("npc_seed"),
                bank_seed=entry.get("bank_seed"),
                install_destination=install_destination,
                install_numeric_id=reserve_map_numeric_id(
                    identity["mod_name"]
                ),
                pending_ai_modes=pending_ai_modes,
                create_backup=False,
                artwork_mods_dir=self.main_window.mods_dir,
                runtime_mods_dir=self.main_window.mods_dir,
            )
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            QMessageBox.critical(
                self, "Could Not Install Prepared Map", str(error)
            )
            return

        map_name = self.preload_key[1]

        def created(_destination, _map_name):
            self.main_window.refresh_maps()
            self.accept()

        self.main_window.start_conversion(
            worker,
            created,
            initial_log_messages=self.preload_log_messages,
        )

    def on_mode_toggled(self, mode, checked):
        self.update_battery_controls()

    def selected_modes(self):
        if self.enable_all_modes_checkbox.isChecked():
            return list(ALL_MODES)
        return self.mode_selector.selected_modes()

    def on_enable_all_modes_toggled(self, enabled):
        self.mode_selector._set_modes_checked(enabled)
        self.mode_options_widget.setVisible(not enabled)
        self.update_battery_controls()

    def choose_loadscreen_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Loading Screen Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)",
        )
        if path:
            try:
                self.update_creation_loadscreen_preview(image_path=path)
            except (OSError, ValueError) as error:
                QMessageBox.warning(
                    self,
                    "Invalid Loading Screen Image",
                    str(error),
                )
                return
            self.loadscreen_image_path = path
            self.loadscreen_image_edit.setText(
                "Custom loading screen selected; a copy will be saved in the mod."
            )
            self.delete_loadscreen_button.show()

    def reset_loadscreen_image(self):
        self.loadscreen_image_path = None
        self.update_creation_loadscreen_preview()
        self.loadscreen_image_edit.clear()
        self.delete_loadscreen_button.hide()

    def update_creation_loadscreen_preview(
        self, display_name=None, image_path=None
    ):
        if display_name is None:
            display_name = (
                self.name_identity["display_name"]
                if self.name_identity else self.name_edit.text().strip()
            )
        if image_path is None:
            image_path = self.loadscreen_image_path
        render_loadscreen_preview(
            self.loadscreen_preview_label,
            image_path,
            display_name or "Minecraft Map",
            self.default_loadscreen_preview_path,
        )

    def update_battery_controls(self):
        selected = set(self.selected_modes())
        if hasattr(self, "battery_group"):
            battery_mode_selected = bool(selected & BATTERY_MODE_ALIASES)
            self.battery_group.setVisible(True)
            self.battery_count.setEnabled(battery_mode_selected)
            self.battery_count.setToolTip(
                "Choose the number of LTS battery locations to prepare."
                if battery_mode_selected
                else "Select a battery game mode to configure this value."
            )
        self.update_create_enabled()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--cartography-update":
        return run_update_helper(sys.argv[2:])
    app = QApplication(sys.argv)
    install_qt_spanish_translations(app)
    try:
        migrate_legacy_state_directory()
    except OSError as error:
        QMessageBox.critical(
            None,
            "Cartography",
            f"Could not migrate existing application data: {error}",
        )
        return 1
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(application_icon_path())))
    app.setFont(QFont(register_home_font()))
    splash = StartupSplash()
    screen = app.primaryScreen()
    if screen is not None:
        splash.move(
            screen.availableGeometry().center()
            - splash.rect().center()
        )
    splash.show()
    app.processEvents()
    splash_started_at = monotonic()
    startup = {
        "splash_finished": False,
        "update_result": None,
        "resolved": False,
        "main_window": None,
    }

    def continue_startup():
        if (
            startup["resolved"]
            or not startup["splash_finished"]
            or startup["update_result"] is None
        ):
            return
        startup["resolved"] = True
        result = startup["update_result"]
        if result.update is not None:
            show_required_update(result.update, splash, app)
            return
        if result.error:
            update_log = STATE_DIR / "logs" / "app-update.log"
            update_log.parent.mkdir(parents=True, exist_ok=True)
            append_diagnostic_log(
                update_log,
                f"Update check unavailable; continuing: {result.error}",
            )
        window = MainWindow()
        startup["main_window"] = window
        if window.requires_initial_configuration:
            initial_path = str(window.mods_dir or "")
            while True:
                dialog = FirstRunModsFolderDialog(initial_path, window)
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    window.close()
                    splash.close()
                    app.quit()
                    return
                initial_path = dialog.selected_path
                try:
                    window.save_initial_mods_folder(initial_path)
                except (OSError, ValueError) as error:
                    QMessageBox.critical(
                        splash,
                        "No se pudo guardar la carpeta",
                        str(error),
                    )
                    continue
                break
        window.open_community()
        splash.close()
        window.show()
        show_patch_notes_if_needed(window)
        if screen is not None and window.ui_scale < 1.0:
            frame = window.frameGeometry()
            frame.moveCenter(screen.availableGeometry().center())
            window.move(frame.topLeft())

    def finish_splash():
        startup["splash_finished"] = True
        continue_startup()

    def on_update_check_completed(result):
        startup["update_result"] = result
        continue_startup()

    update_check = UpdateCheckWorker()
    update_check.result_ready.connect(on_update_check_completed)
    update_check.start()

    remaining_hold = max(
        0,
        round(4000 - (monotonic() - splash_started_at) * 1000),
    )
    QTimer.singleShot(
        remaining_hold,
        lambda: splash.finish_loading(finish_splash),
    )
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
