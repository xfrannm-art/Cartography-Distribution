import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
import zipfile


MINECRAFT_26_3_RESOURCE_PACK_FORMAT = (97, 1)
MAX_TEXTURE_PACK_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_TEXTURE_BYTES = 64 * 1024 * 1024
MAX_METADATA_BYTES = 2 * 1024 * 1024
_BLOCK_TEXTURE_MARKER = "assets/minecraft/textures/block/"


def _pack_root(metadata_path):
    normalized = metadata_path.replace("\\", "/")
    return normalized[:-len("pack.mcmeta")]


def _read_archive_metadata(archive, metadata_path):
    info = archive.getinfo(metadata_path)
    if info.file_size > MAX_METADATA_BYTES:
        raise ValueError("The texture pack's pack.mcmeta file is too large.")
    try:
        metadata = json.loads(archive.read(info).decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(
            "The texture pack contains an invalid pack.mcmeta file."
        ) from error
    if not isinstance(metadata, dict):
        raise ValueError("The texture pack's pack.mcmeta must contain an object.")
    if not isinstance(metadata.get("pack"), dict):
        raise ValueError("The texture pack's pack.mcmeta is missing its pack object.")
    return metadata


def _format_boundary(value, is_maximum):
    if isinstance(value, bool):
        raise ValueError("Invalid resource-pack format range in pack.mcmeta.")
    if isinstance(value, int):
        return (value, float("inf") if is_maximum else 0)
    if (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(part, int) and not isinstance(part, bool) for part in value)
    ):
        return tuple(value)
    raise ValueError("Invalid resource-pack format range in pack.mcmeta.")


def _overlay_supports_26_3(entry):
    minimum = entry.get("min_format")
    maximum = entry.get("max_format")
    if minimum is not None or maximum is not None:
        lower = (
            _format_boundary(minimum, False)
            if minimum is not None
            else (0, 0)
        )
        upper = (
            _format_boundary(maximum, True)
            if maximum is not None
            else (float("inf"), float("inf"))
        )
        return lower <= MINECRAFT_26_3_RESOURCE_PACK_FORMAT <= upper

    formats = entry.get("formats")
    if formats is None:
        return True
    if isinstance(formats, int) and not isinstance(formats, bool):
        return formats == MINECRAFT_26_3_RESOURCE_PACK_FORMAT[0]
    if isinstance(formats, (list, tuple)) and len(formats) == 2:
        lower = _format_boundary(formats[0], False)
        upper = _format_boundary(formats[1], True)
        return lower <= MINECRAFT_26_3_RESOURCE_PACK_FORMAT <= upper
    if isinstance(formats, dict):
        lower = formats.get("min_inclusive")
        upper = formats.get("max_inclusive")
        if lower is None or upper is None:
            raise ValueError("Invalid resource-pack overlay formats in pack.mcmeta.")
        return (
            _format_boundary(lower, False)
            <= MINECRAFT_26_3_RESOURCE_PACK_FORMAT
            <= _format_boundary(upper, True)
        )
    raise ValueError("Invalid resource-pack overlay formats in pack.mcmeta.")


class MinecraftTexturePack:
    def __init__(self, path):
        self.path = Path(path).expanduser()
        if not self.path.is_file():
            raise FileNotFoundError(
                f"The selected Minecraft texture pack does not exist: {self.path}"
            )
        try:
            self.archive = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile as error:
            raise ValueError(
                f"The selected file is not a valid Minecraft texture pack ZIP: "
                f"{self.path}"
            ) from error

        try:
            self._load_textures()
        except Exception:
            self.archive.close()
            raise

    def _load_textures(self):
        names = [
            name.replace("\\", "/")
            for name in self.archive.namelist()
            if not name.endswith("/")
        ]
        metadata_names = [
            name for name in names
            if name.endswith("pack.mcmeta")
            and name.rsplit("/", 1)[-1] == "pack.mcmeta"
        ]
        if not metadata_names:
            raise ValueError(
                "The archive is missing pack.mcmeta and is not a Minecraft "
                "Java resource pack."
            )

        metadata_names.sort(key=lambda name: (len(_pack_root(name)), name))
        self.root = _pack_root(metadata_names[0])
        metadata = _read_archive_metadata(
            self.archive, metadata_names[0]
        )
        self.block_textures = self._textures_from_prefix(
            self.root + _BLOCK_TEXTURE_MARKER
        )

        overlays = metadata.get("overlays", {})
        if overlays is None:
            overlays = {}
        if not isinstance(overlays, dict):
            raise ValueError("The texture pack's overlays field must be an object.")
        entries = overlays.get("entries", [])
        if not isinstance(entries, list):
            raise ValueError("The texture pack's overlay entries must be an array.")

        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Each texture-pack overlay must be an object.")
            if not _overlay_supports_26_3(entry):
                continue
            directory = entry.get("directory")
            if (
                not isinstance(directory, str)
                or directory in {".", ".."}
                or not re.fullmatch(r"[a-zA-Z0-9_.-]+", directory)
            ):
                raise ValueError("A texture-pack overlay has an invalid directory.")
            overlay_prefix = (
                self.root + directory.strip("/") + "/" + _BLOCK_TEXTURE_MARKER
            )
            self.block_textures.update(
                self._textures_from_prefix(overlay_prefix)
            )

        if not self.block_textures:
            raise ValueError(
                "The texture pack contains no "
                "assets/minecraft/textures/block/*.png textures."
            )

    def _textures_from_prefix(self, prefix):
        textures = {}
        for name in self.archive.namelist():
            normalized = name.replace("\\", "/")
            if not normalized.startswith(prefix) or not normalized.lower().endswith(".png"):
                continue
            relative = normalized[len(prefix):-4]
            if relative:
                textures[relative] = normalized
        return textures

    def read_block_texture(self, name):
        normalized = str(name).replace("\\", "/")
        normalized = normalized.removeprefix("minecraft:").removeprefix("block/")
        normalized = normalized.removesuffix(".png")
        archive_name = self.block_textures.get(normalized)
        if archive_name is None:
            raise KeyError(normalized)
        info = self.archive.getinfo(archive_name)
        if info.file_size > MAX_TEXTURE_BYTES:
            raise ValueError(
                f"Texture pack image {normalized}.png is too large to process."
            )
        return self.archive.read(info)

    def close(self):
        self.archive.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exception):
        self.close()


def validate_texture_pack(path):
    with MinecraftTexturePack(path) as texture_pack:
        return len(texture_pack.block_textures)


def _download_filename(url):
    name = unquote(Path(urlsplit(url).path).name)
    extension = Path(name).suffix.lower()
    if extension not in {".zip", ".mcpack"}:
        name = "minecraft-texture-pack.zip"
    stem = Path(name).stem
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("._-")
    return stem[:80] or "minecraft-texture-pack", Path(name).suffix.lower()


def download_texture_pack(url, destination_directory):
    parsed = urlsplit(url.strip())
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Enter a direct HTTPS URL for a Minecraft texture-pack ZIP.")

    destination_directory = Path(destination_directory).expanduser()
    destination_directory.mkdir(parents=True, exist_ok=True)
    request = Request(
        url.strip(),
        headers={"User-Agent": "Cartography/1.0 Minecraft texture-pack downloader"},
    )
    temporary_path = None
    try:
        with urlopen(request, timeout=30) as response:
            final_url = urlsplit(response.geturl())
            if final_url.scheme.lower() != "https":
                raise ValueError(
                    "The texture-pack download redirected to a non-HTTPS URL."
                )
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    declared_size = int(content_length)
                except ValueError as error:
                    raise ValueError(
                        "The texture-pack server returned an invalid file size."
                    ) from error
                if declared_size > MAX_TEXTURE_PACK_DOWNLOAD_BYTES:
                    raise ValueError(
                        "The texture pack exceeds the 512 MB download limit."
                    )

            digest = hashlib.sha256()
            downloaded = 0
            with tempfile.NamedTemporaryFile(
                prefix=".mc2ns-texture-pack-",
                suffix=".part",
                dir=destination_directory,
                delete=False,
            ) as output:
                temporary_path = Path(output.name)
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_TEXTURE_PACK_DOWNLOAD_BYTES:
                        raise ValueError(
                            "The texture pack exceeds the 512 MB download limit."
                        )
                    digest.update(chunk)
                    output.write(chunk)

        if content_length and downloaded != declared_size:
            raise ValueError("The texture-pack download was incomplete.")
        validate_texture_pack(temporary_path)

        stem, extension = _download_filename(final_url.geturl())
        destination = destination_directory / (
            f"{stem}-{digest.hexdigest()[:12]}{extension}"
        )
        if destination.exists():
            temporary_path.unlink()
            temporary_path = None
            return destination
        os.replace(temporary_path, destination)
        temporary_path = None
        return destination
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
