from datetime import datetime
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import zipfile

from PIL import Image
from PySide6.QtCore import QThread, Signal


MAX_COMMUNITY_ARCHIVE_BYTES = 60 * 1024 * 1024
MAX_SUBMISSION_IMAGE_BYTES = 8 * 1024 * 1024
MAX_GALLERY_IMAGES = 4


def _safe_archive_stem(value):
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value)).strip(".-_")
    return normalized[:80] or "mapa"


def _unique_archive_path(output_dir, display_name):
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"Cartography-{_safe_archive_stem(display_name)}"
    candidate = directory / f"{stem}.zip"
    suffix = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{suffix}.zip"
        suffix += 1
    return candidate


def _validated_mod_path(entry, mods_dir, require_manifest=False):
    if entry.get("community_map"):
        raise ValueError("Los mapas de Community no se pueden volver a compartir.")
    mod_path = Path(entry["mod_path"])
    resolved_mods = Path(mods_dir).resolve(strict=True)
    resolved_mod = mod_path.resolve(strict=True)
    if (
        mod_path.is_symlink()
        or resolved_mod.parent != resolved_mods
        or resolved_mod.name != entry.get("mod_name")
        or not (resolved_mod / "mod.json").is_file()
    ):
        raise ValueError(
            "La carpeta del mod no coincide con el mapa seleccionado."
        )
    manifest_path = resolved_mod / "mc2ns-map.json"
    if require_manifest and not manifest_path.is_file():
        raise ValueError(
            "Este mapa antiguo no tiene configuraciones guardadas. "
            "Ábrelo en Ajustes y guarda los cambios antes de publicarlo."
        )
    return resolved_mod


def _reject_symlinks(root):
    for current, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            path = Path(current) / name
            if path.is_symlink():
                raise ValueError(
                    f"El mod contiene un enlace simbólico no permitido: {name}"
                )


def _copy_mod_for_sharing(source, staged_mod):
    _reject_symlinks(source)
    shutil.copytree(source, staged_mod)
    _reject_symlinks(staged_mod)
    manifest_path = staged_mod / "mc2ns-map.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("Los ajustes guardados del mapa no son válidos.")
        manifest["source_world_path"] = ""
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _zip_mod_folder(source, output_path):
    source = Path(source)
    output_path = Path(output_path)
    _reject_symlinks(source)
    completed = False
    try:
        with zipfile.ZipFile(
            output_path,
            "x",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=1,
        ) as archive:
            for path in sorted(source.rglob("*")):
                if path.is_file():
                    relative = PurePosixPath(
                        source.name,
                        *path.relative_to(source).parts,
                    )
                    archive.write(path, relative.as_posix())
        completed = True
    finally:
        if not completed and output_path.exists():
            output_path.unlink()
    return output_path


def create_friend_archive(entry, mods_dir, output_dir):
    source = _validated_mod_path(entry, mods_dir)
    output_path = _unique_archive_path(
        output_dir,
        entry.get("display_name", entry["map_name"]),
    )
    with tempfile.TemporaryDirectory(prefix="cartography-friend-package-") as temporary:
        staged_mod = Path(temporary) / source.name
        _copy_mod_for_sharing(source, staged_mod)
        _zip_mod_folder(staged_mod, output_path)
    return output_path


class FriendArchiveWorker(QThread):
    def __init__(self, entry, mods_dir, output_dir, parent=None):
        super().__init__(parent)
        self.entry = dict(entry)
        self.mods_dir = Path(mods_dir)
        self.output_dir = Path(output_dir)
        self.archive_path = None
        self.error = None

    def run(self):
        try:
            self.archive_path = create_friend_archive(
                self.entry,
                self.mods_dir,
                self.output_dir,
            )
        except (OSError, ValueError, KeyError) as error:
            self.error = str(error)


def _validate_screenshot(path, require_widescreen=False):
    image_path = Path(path)
    if image_path.suffix.casefold() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError(
            f"{image_path.name}: usa una imagen PNG o JPG."
        )
    if not image_path.is_file():
        raise ValueError(f"No se encontró la imagen {image_path.name}.")
    if image_path.stat().st_size > MAX_SUBMISSION_IMAGE_BYTES:
        raise ValueError(f"{image_path.name} supera el límite de 8 MB.")
    try:
        with Image.open(image_path) as image:
            image.verify()
        with Image.open(image_path) as image:
            if (
                image.width > 8192
                or image.height > 8192
                or image.width * image.height > 20_000_000
            ):
                raise ValueError(
                    f"{image_path.name}: la resolución máxima es 20 megapíxeles."
                )
            if (
                require_widescreen
                and image.width * 9 != image.height * 16
            ):
                raise ValueError(
                    f"{image_path.name}: la imagen debe tener proporción 16:9."
                )
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(
            f"No se pudo leer la imagen {image_path.name}: {error}"
        ) from error
    return image_path


def create_community_archive(
    entry,
    mods_dir,
    output_path,
    display_name,
    author,
    description,
    loadscreen_path,
    gallery_paths=(),
):
    source = _validated_mod_path(entry, mods_dir, require_manifest=True)
    display_name = str(display_name).strip()
    author = str(author).strip()
    description = str(description).strip()
    if not display_name or len(display_name) > 80:
        raise ValueError("El nombre del mapa debe tener entre 1 y 80 caracteres.")
    if not author or len(author) > 80:
        raise ValueError("El nombre del autor debe tener entre 1 y 80 caracteres.")
    if not description or len(description) > 2000:
        raise ValueError(
            "La descripción debe tener entre 1 y 2000 caracteres."
        )
    if len(gallery_paths) > MAX_GALLERY_IMAGES:
        raise ValueError(
            f"Puedes agregar hasta {MAX_GALLERY_IMAGES} capturas adicionales."
        )

    loadscreen = _validate_screenshot(loadscreen_path, require_widescreen=True)
    gallery = [_validate_screenshot(path) for path in gallery_paths]
    with tempfile.TemporaryDirectory(prefix="cartography-community-package-") as temporary:
        package_root = Path(temporary)
        staged_mod = package_root / source.name
        _copy_mod_for_sharing(source, staged_mod)

        thumbnail_path = staged_mod / "thumbnail" / "loadscreen.png"
        thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(loadscreen) as image:
            image.save(thumbnail_path, format="PNG")

        gallery_names = []
        if gallery:
            for index, image_path in enumerate(gallery, start=1):
                image_name = f"gallery_{index}{image_path.suffix.casefold()}"
                shutil.copyfile(image_path, staged_mod / image_name)
                gallery_names.append(image_name)
        else:
            image_name = f"gallery_1{loadscreen.suffix.casefold()}"
            shutil.copyfile(loadscreen, staged_mod / image_name)
            gallery_names.append(image_name)

        metadata = {
            "display_name": display_name,
            "author": author,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "description": description,
            "thumbnail_image": "thumbnail/loadscreen.png",
            "gallery_images": gallery_names,
        }
        (staged_mod / "community.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        _zip_mod_folder(staged_mod, output_path)
        if output_path.stat().st_size > MAX_COMMUNITY_ARCHIVE_BYTES:
            output_path.unlink()
            raise ValueError(
                "El paquete supera el límite de 60 MB para revisión en Community."
            )
    return output_path


class CommunityArchiveWorker(QThread):
    def __init__(
        self,
        entry,
        mods_dir,
        output_path,
        display_name,
        author,
        description,
        loadscreen_path,
        gallery_paths=(),
        parent=None,
    ):
        super().__init__(parent)
        self.entry = dict(entry)
        self.mods_dir = Path(mods_dir)
        self.output_path = Path(output_path)
        self.display_name = display_name
        self.author = author
        self.description = description
        self.loadscreen_path = loadscreen_path
        self.gallery_paths = list(gallery_paths)
        self.archive_path = None
        self.error = None

    def run(self):
        try:
            self.archive_path = create_community_archive(
                entry=self.entry,
                mods_dir=self.mods_dir,
                output_path=self.output_path,
                display_name=self.display_name,
                author=self.author,
                description=self.description,
                loadscreen_path=self.loadscreen_path,
                gallery_paths=self.gallery_paths,
            )
        except (OSError, ValueError, KeyError) as error:
            self.error = str(error)


class CommunitySubmissionWorker(QThread):
    submitted = Signal(str, str)
    failed = Signal(str)

    def __init__(self, endpoint, metadata, archive_path, parent=None):
        super().__init__(parent)
        self.endpoint = endpoint.strip()
        self.metadata = dict(metadata)
        self.archive_path = Path(archive_path)

    def run(self):
        try:
            endpoint = urlsplit(self.endpoint)
            if (
                endpoint.scheme != "https"
                or not endpoint.netloc
                or endpoint.username
                or endpoint.password
                or endpoint.query
                or endpoint.fragment
            ):
                raise ValueError(
                    "El servicio seguro de publicación aún no está configurado."
                )
            if not self.archive_path.is_file():
                raise ValueError("No se encontró el paquete del mapa.")
            if self.archive_path.stat().st_size > MAX_COMMUNITY_ARCHIVE_BYTES:
                raise ValueError("El paquete supera el límite de 60 MB.")

            boundary = f"----Cartography{uuid.uuid4().hex}"
            metadata = json.dumps(
                self.metadata,
                ensure_ascii=False,
            ).encode("utf-8")
            archive_bytes = self.archive_path.read_bytes()
            body = b"".join((
                (
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="metadata"\r\n'
                    "Content-Type: application/json; charset=utf-8\r\n\r\n"
                ).encode("ascii"),
                metadata,
                (
                    f"\r\n--{boundary}\r\n"
                    'Content-Disposition: form-data; name="archive"; '
                    'filename="mapa.zip"\r\n'
                    "Content-Type: application/zip\r\n\r\n"
                ).encode("ascii"),
                archive_bytes,
                f"\r\n--{boundary}--\r\n".encode("ascii"),
            ))
            request = Request(
                self.endpoint,
                data=body,
                headers={
                    "Accept": "application/json",
                    "Content-Type": (
                        f"multipart/form-data; boundary={boundary}"
                    ),
                    "User-Agent": "Cartography-Community-Submission",
                },
                method="POST",
            )
            with urlopen(request, timeout=180) as response:
                response_body = response.read(1_000_001)
            if len(response_body) > 1_000_000:
                raise ValueError(
                    "El servicio devolvió una respuesta demasiado grande."
                )
            result = json.loads(response_body.decode("utf-8"))
            submission_id = (
                result.get("submission_id")
                if isinstance(result, dict)
                else None
            )
            if not isinstance(submission_id, str) or not submission_id.strip():
                raise ValueError(
                    "El servicio devolvió un identificador de revisión inválido."
                )
            self.submitted.emit(
                submission_id,
                ", ".join(
                    str(item)
                    for item in result.get("attachment_errors", [])
                ),
            )
        except HTTPError as error:
            self.failed.emit(
                f"El servicio de Community respondió con el código HTTP "
                f"{error.code}."
            )
        except (URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError) as error:
            self.failed.emit(str(error))
