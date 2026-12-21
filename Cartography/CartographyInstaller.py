import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import zipfile

from PySide6.QtCore import QThread, QProcess, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from bug_reports import ReportableMessageBox as QMessageBox
from ui_localization import (
    LocalizedCheckBox as QCheckBox,
    LocalizedFileDialog as QFileDialog,
    LocalizedLabel as QLabel,
    LocalizedLineEdit as QLineEdit,
    LocalizedMainWindow as QMainWindow,
    LocalizedProgressBar as QProgressBar,
    LocalizedPushButton as QPushButton,
    install_qt_spanish_translations,
)
from desktop_shortcut import DesktopShortcutError, set_desktop_shortcut
from northstar_paths import (
    find_northstar_mods_dir,
    is_northstar_mods_dir,
)


REPOSITORY = "xfrannm-art/Cartography-Distribution"
RELEASE_API = (
    f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
)
ARCHIVE_NAME = "Cartography-distribution.zip"
MAX_DOWNLOAD_BYTES = 1_000_000_000
MAX_EXTRACTED_BYTES = 2_000_000_000
MAX_ARCHIVE_ENTRIES = 100_000
APP_EXECUTABLE = re.compile(
    r"^Cartography v[0-9]+(?:\.[0-9]+)*\.exe$",
    re.IGNORECASE,
)
REQUIRED_FILES = (
    "resources/Cartography.ico",
    "resources/material-templates/opaque_wld.json",
    "resources/material-templates/translucent_wld.json",
    "runtime/DroidSans.ttf",
    "runtime/RecastDemo.exe",
    "runtime/SDL2.dll",
    "runtime/decode-v7/decode_v7.exe",
    "runtime/install/Release/remap.exe",
    "runtime/python/python.exe",
    "runtime/tools/repak/repak.exe",
    "runtime/tools/respawn/build_minecraft_ports_optimized.py",
)


class InstallationError(RuntimeError):
    pass


class InstallationCancelled(InstallationError):
    pass


def _configured_northstar_mods_dir():
    settings_path = (
        Path(os.environ.get("LOCALAPPDATA", Path.home()))
        / "Cartography"
        / "settings.json"
    )
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        settings = {}
    configured = settings.get("mods_dir") if isinstance(settings, dict) else None
    if isinstance(configured, str) and is_northstar_mods_dir(configured):
        return configured
    discovered = find_northstar_mods_dir()
    return str(discovered) if discovered else ""


def _save_northstar_mods_dir(mods_dir):
    if not is_northstar_mods_dir(mods_dir):
        raise InstallationError(
            "Choose an existing Northstar R2Northstar\\mods folder."
        )
    settings_path = (
        Path(os.environ.get("LOCALAPPDATA", Path.home()))
        / "Cartography"
        / "settings.json"
    )
    try:
        if settings_path.is_file():
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            if not isinstance(settings, dict):
                raise InstallationError(
                    "The application settings file must contain an object."
                )
        else:
            settings = {}
        settings["mods_dir"] = str(Path(mods_dir).resolve())
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = settings_path.with_suffix(".tmp")
        temporary_path.write_text(
            json.dumps(settings, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(settings_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InstallationError(
            f"Could not save the Northstar mods folder: {error}"
        ) from error


def _check_cancelled(cancelled):
    if cancelled is not None and cancelled():
        raise InstallationCancelled("The Cartography update was cancelled.")


def _notify(progress, percent, message):
    if progress:
        progress(percent, message)


def _read_release_metadata(progress=None, cancelled=None):
    _check_cancelled(cancelled)
    _notify(progress, 2, "Checking the latest Cartography release...")
    request = urllib.request.Request(
        RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Cartography-Setup",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read(5_000_001)
    except urllib.error.HTTPError as error:
        if error.code in (403, 404):
            raise InstallationError(
                "The Cartography download is not publicly available yet. "
                "The distribution repository may still be private, or it "
                "does not have a published release."
            ) from error
        raise InstallationError(
            f"GitHub could not provide release information (HTTP {error.code})."
        ) from error
    _check_cancelled(cancelled)
    if len(payload) > 5_000_000:
        raise InstallationError("GitHub's release information is too large.")
    try:
        release = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InstallationError(
            "GitHub returned invalid release information."
        ) from error
    if not isinstance(release, dict):
        raise InstallationError("GitHub's release information is invalid.")

    assets = release.get("assets")
    asset = next(
        (
            item for item in assets
            if isinstance(item, dict) and item.get("name") == ARCHIVE_NAME
        ),
        None,
    ) if isinstance(assets, list) else None
    if asset is None:
        raise InstallationError(
            f"The latest release does not contain {ARCHIVE_NAME}."
        )

    download_url = asset.get("browser_download_url")
    digest = str(asset.get("digest", "")).casefold()
    size = asset.get("size")
    if (
        not isinstance(download_url, str)
        or urlsplit(download_url).scheme != "https"
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        or not isinstance(size, int)
        or size <= 0
        or size > MAX_DOWNLOAD_BYTES
    ):
        raise InstallationError(
            "The release asset's download information or SHA-256 digest "
            "is invalid."
        )
    return download_url, digest.removeprefix("sha256:"), size


def _download_archive(
    download_url,
    expected_size,
    expected_digest,
    archive_path,
    progress,
    cancelled=None,
):
    _check_cancelled(cancelled)
    request = urllib.request.Request(
        download_url,
        headers={"User-Agent": "Cartography-Setup"},
    )
    digest = hashlib.sha256()
    downloaded = 0
    with urllib.request.urlopen(request, timeout=90) as response:
        final_host = (urlsplit(response.geturl()).hostname or "").casefold()
        if not (
            final_host == "github.com"
            or final_host.endswith(".githubusercontent.com")
        ):
            raise InstallationError(
                "GitHub redirected the download to an untrusted host."
            )
        with archive_path.open("wb") as output:
            while True:
                _check_cancelled(cancelled)
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                downloaded += len(chunk)
                if downloaded > MAX_DOWNLOAD_BYTES or downloaded > expected_size:
                    raise InstallationError(
                        "The downloaded package exceeded its published size."
                    )
                output.write(chunk)
                digest.update(chunk)
                percent = 5 + min(65, downloaded * 65 // expected_size)
                _notify(progress, percent, "Downloading Cartography...")

    if downloaded != expected_size:
        raise InstallationError(
            "The downloaded package size does not match GitHub's release."
        )
    if digest.hexdigest() != expected_digest:
        raise InstallationError(
            "The downloaded package failed its SHA-256 integrity check."
        )


def _validated_member_path(name):
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise InstallationError("The package contains an unsafe file path.")
    normalized_name = name[:-1] if name.endswith("/") else name
    raw_parts = normalized_name.split("/")
    if (
        not normalized_name
        or any(part in ("", ".", "..") for part in raw_parts)
        or any(":" in part for part in raw_parts)
        or any(part.endswith((" ", ".")) for part in raw_parts)
    ):
        raise InstallationError("The package contains an unsafe file path.")
    return PurePosixPath(normalized_name)


def extract_distribution(
    archive_path,
    destination,
    progress=None,
    cancelled=None,
):
    _check_cancelled(cancelled)
    target = Path(destination).expanduser().resolve()
    if target == Path(target.anchor) or target == target.parent:
        raise InstallationError(
            "Choose a folder below a drive or filesystem root."
        )
    if target.exists() and not target.is_dir():
        raise InstallationError("The installation path is not a folder.")
    if target.exists() and any(target.iterdir()):
        raise InstallationError(
            "The installation folder must be empty. Choose a new folder."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(
        prefix=f".{target.name}-install-",
        dir=target.parent,
    ))
    try:
        with zipfile.ZipFile(archive_path) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
                raise InstallationError(
                    "The Cartography package has an invalid number of files."
                )
            total_size = sum(entry.file_size for entry in entries)
            if total_size > MAX_EXTRACTED_BYTES:
                raise InstallationError(
                    "The Cartography package is too large to install."
                )

            seen = set()
            extracted = 0
            for entry in entries:
                _check_cancelled(cancelled)
                member = _validated_member_path(entry.filename)
                normalized = member.as_posix().rstrip("/").casefold()
                if normalized in seen:
                    raise InstallationError(
                        "The package contains duplicate file paths."
                    )
                seen.add(normalized)
                mode = entry.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise InstallationError(
                        "The package contains an unsupported symbolic link."
                    )
                output_path = staging.joinpath(*member.parts)
                if entry.is_dir():
                    output_path.mkdir(parents=True, exist_ok=True)
                else:
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, output_path.open("xb") as output:
                        while True:
                            _check_cancelled(cancelled)
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            output.write(chunk)
                extracted += entry.file_size
                _notify(
                    progress,
                    70 + (extracted * 30 // max(1, total_size)),
                    "Installing Cartography files...",
                )

        executable = next(
            (
                path for path in staging.iterdir()
                if path.is_file() and APP_EXECUTABLE.fullmatch(path.name)
            ),
            None,
        )
        if executable is None:
            raise InstallationError(
                "The package does not contain a Cartography executable."
            )
        missing = [
            item for item in REQUIRED_FILES
            if not (staging / Path(item)).is_file()
        ]
        if missing:
            raise InstallationError(
                "The package is missing required application files: "
                + ", ".join(missing)
            )

        _check_cancelled(cancelled)
        if target.exists():
            target.rmdir()
        staging.replace(target)
    except (zipfile.BadZipFile, OSError) as error:
        if staging.exists():
            shutil.rmtree(staging)
        if isinstance(error, zipfile.BadZipFile):
            raise InstallationError(
                "The downloaded Cartography package is not a valid ZIP file."
            ) from error
        raise
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return target / executable.name


def install_latest_distribution(
    destination,
    progress=None,
    cancelled=None,
):
    download_url, expected_digest, expected_size = _read_release_metadata(
        progress,
        cancelled,
    )
    with tempfile.TemporaryDirectory(prefix="cartography-setup-") as temporary:
        archive_path = Path(temporary) / ARCHIVE_NAME
        _download_archive(
            download_url,
            expected_size,
            expected_digest,
            archive_path,
            progress,
            cancelled,
        )
        _notify(progress, 70, "Verifying and unpacking Cartography...")
        return extract_distribution(
            archive_path,
            destination,
            progress,
            cancelled,
        )


class InstallWorker(QThread):
    progress_changed = Signal(int, str)
    installed = Signal(str)
    failed = Signal(str)

    def __init__(self, destination):
        super().__init__()
        self.destination = destination

    def run(self):
        try:
            executable = install_latest_distribution(
                self.destination,
                progress=self.progress_changed.emit,
            )
        except Exception as error:
            self.failed.emit(str(error))
            return
        self.installed.emit(str(executable))


class InstallerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cartography Setup")
        self.setFixedSize(560, 360)
        self.executable_path = None
        self.worker = None
        self.northstar_mods_dir = ""

        default_path = (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "Programs"
            / "Cartography"
        )
        self.path_input = QLineEdit(str(default_path))
        self.path_input.setObjectName("installationPath")
        browse_button = QPushButton("Browse...")
        browse_button.clicked.connect(self._browse)

        path_row = QHBoxLayout()
        path_row.addWidget(self.path_input)
        path_row.addWidget(browse_button)

        self.northstar_path_input = QLineEdit(
            _configured_northstar_mods_dir()
        )
        self.northstar_path_input.setObjectName("northstarModsPath")
        northstar_browse_button = QPushButton("Browse...")
        northstar_browse_button.clicked.connect(self._browse_northstar)
        northstar_row = QHBoxLayout()
        northstar_row.addWidget(self.northstar_path_input)
        northstar_row.addWidget(northstar_browse_button)

        self.status_label = QLabel(
            "Download and install the latest Cartography release."
        )
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.desktop_shortcut_checkbox = QCheckBox(
            "Create a desktop shortcut"
        )
        self.desktop_shortcut_checkbox.setObjectName(
            "createDesktopShortcut"
        )
        self.desktop_shortcut_checkbox.setChecked(True)
        self.install_button = QPushButton("Download and Install")
        self.install_button.clicked.connect(self._start_install)
        self.launch_button = QPushButton("Launch Cartography")
        self.launch_button.setEnabled(False)
        self.launch_button.clicked.connect(self._launch)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.launch_button)

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Installation folder"))
        layout.addLayout(path_row)
        layout.addWidget(QLabel(
            "Northstar mods folder (R2Northstar\\mods)"
        ))
        layout.addLayout(northstar_row)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.desktop_shortcut_checkbox)
        layout.addStretch(1)
        layout.addLayout(buttons)
        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

    def _browse(self):
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose an installation folder",
            str(Path(self.path_input.text()).expanduser()),
        )
        if selected:
            self.path_input.setText(selected)

    def _browse_northstar(self):
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose the Northstar mods folder",
            self.northstar_path_input.text().strip()
            or str(Path.home()),
        )
        if selected:
            self.northstar_path_input.setText(selected)

    def _start_install(self):
        destination = self.path_input.text().strip()
        if not destination:
            QMessageBox.warning(
                self, "Installation folder required",
                "Choose where Cartography should be installed.",
            )
            return
        northstar_mods_dir = self.northstar_path_input.text().strip()
        if northstar_mods_dir and not is_northstar_mods_dir(
            northstar_mods_dir
        ):
            QMessageBox.warning(
                self,
                "Northstar folder required",
                "Choose an existing Northstar R2Northstar\\mods folder.",
            )
            return
        self.northstar_mods_dir = northstar_mods_dir
        self.install_button.setEnabled(False)
        self.launch_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.status_label.setText("Preparing installation...")
        self.worker = InstallWorker(destination)
        self.worker.progress_changed.connect(self._update_progress)
        self.worker.installed.connect(self._installation_finished)
        self.worker.failed.connect(self._installation_failed)
        self.worker.start()

    def _update_progress(self, percent, message):
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def _installation_finished(self, executable):
        self.executable_path = executable
        self.progress_bar.setValue(100)
        self.status_label.setText(
            "Cartography was installed successfully."
        )
        if self.northstar_mods_dir:
            try:
                _save_northstar_mods_dir(self.northstar_mods_dir)
            except InstallationError as error:
                QMessageBox.warning(
                    self,
                    "Northstar folder was not saved",
                    str(error),
                )
        if self.desktop_shortcut_checkbox.isChecked():
            try:
                set_desktop_shortcut(executable, create_if_missing=True)
            except DesktopShortcutError as error:
                QMessageBox.warning(
                    self,
                    "Desktop Shortcut",
                    str(error),
                )
        if self._launch():
            self.close()
            return
        self.status_label.setText(
            "Cartography was installed, but Windows could not start it."
        )
        self.install_button.setEnabled(True)
        self.launch_button.setEnabled(True)

    def _installation_failed(self, message):
        self.status_label.setText("Installation failed.")
        self.install_button.setEnabled(True)
        QMessageBox.critical(self, "Cartography Setup", message)

    def _launch(self):
        if not self.executable_path:
            return False
        process = QProcess(self)
        process.setProgram(self.executable_path)
        if not process.startDetached():
            QMessageBox.critical(
                self,
                "Cartography Setup",
                "Cartography was installed, but Windows could not start it.",
            )
            return False
        return True


def main():
    application = QApplication([])
    install_qt_spanish_translations(application)
    window = InstallerWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
