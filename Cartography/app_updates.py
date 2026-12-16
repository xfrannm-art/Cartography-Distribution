from dataclasses import dataclass
import json
import os
import re
import subprocess
import sys
from threading import Event
from pathlib import Path
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from bug_reports import ReportableMessageBox as QMessageBox
from ui_localization import (
    LocalizedLabel as QLabel,
    LocalizedMainWindow as QMainWindow,
    LocalizedProgressBar as QProgressBar,
    LocalizedPushButton as QPushButton,
    install_qt_spanish_translations,
)
from app_version import ExecutableVersionError, read_executable_version

from CartographyInstaller import (
    InstallationCancelled,
    REQUIRED_FILES,
    install_latest_distribution,
)
from desktop_shortcut import (
    DesktopShortcutError,
    powershell_literal,
    replace_desktop_shortcuts,
)


RELEASE_API = (
    "https://api.github.com/repos/"
    "xfrannm-art/Cartography-Distribution/releases/latest"
)
VERSION_PATTERN = re.compile(
    r"^(?:Cartography\s+)?[vV]?([0-9]+(?:\.[0-9]+)*)$",
    re.IGNORECASE,
)
LEGACY_APP_VERSION = (0, 1, 2)


class UpdateCheckError(RuntimeError):
    pass


@dataclass(frozen=True)
class AppUpdate:
    current_version: tuple
    latest_version: tuple
    latest_version_label: str
    release_url: str


@dataclass(frozen=True)
class UpdateCheckResult:
    update: AppUpdate = None
    error: str = None


def parse_app_version(value):
    normalized = str(value or "").strip()
    if normalized.casefold().endswith(".exe"):
        normalized = normalized[:-4]
    match = VERSION_PATTERN.fullmatch(normalized)
    if not match:
        return None
    components = tuple(int(component) for component in match.group(1).split("."))
    while len(components) > 1 and components[-1] == 0:
        components = components[:-1]
    return components


def installed_app_version():
    if not getattr(sys, "frozen", False):
        return None
    try:
        version = read_executable_version(sys.executable)
    except ExecutableVersionError as error:
        raise UpdateCheckError(
            f"Cartography's embedded version could not be read: {error}"
        ) from error
    return version or LEGACY_APP_VERSION


def _read_latest_release():
    request = Request(
        RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Cartography",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            payload = response.read(1_000_001)
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        raise UpdateCheckError(
            f"GitHub's latest Cartography release could not be checked: {error}"
        ) from error
    if len(payload) > 1_000_000:
        raise UpdateCheckError(
            "GitHub's latest Cartography release response was too large."
        )
    try:
        release = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateCheckError(
            "GitHub returned invalid Cartography release information."
        ) from error
    if not isinstance(release, dict):
        raise UpdateCheckError(
            "GitHub returned invalid Cartography release information."
        )

    version_label = release.get("tag_name")
    release_url = release.get("html_url")
    version = parse_app_version(version_label)
    if (
        version is None
        or not isinstance(release_url, str)
        or urlsplit(release_url).scheme != "https"
        or urlsplit(release_url).hostname != "github.com"
    ):
        raise UpdateCheckError(
            "GitHub's latest Cartography release has invalid version or URL data."
        )
    return version_label, version, release_url


def check_for_update(current_version=None):
    current = (
        installed_app_version()
        if current_version is None else parse_app_version(current_version)
    )
    if current is None:
        return None

    version_label, latest, release_url = _read_latest_release()
    if latest <= current:
        return None
    return AppUpdate(
        current_version=current,
        latest_version=latest,
        latest_version_label=version_label,
        release_url=release_url,
    )


class UpdateCheckWorker(QThread):
    result_ready = Signal(object)

    def run(self):
        try:
            update = check_for_update()
        except UpdateCheckError as error:
            self.result_ready.emit(UpdateCheckResult(error=str(error)))
            return
        self.result_ready.emit(UpdateCheckResult(update=update))


def _version_directory_name(version):
    return "v" + ".".join(str(component) for component in version)


def update_install_directory(version):
    app_data = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    return (
        app_data
        / "Programs"
        / "Cartography"
        / "versions"
        / _version_directory_name(version)
    )


def _valid_install(directory, version):
    expected_executable = (
        directory
        / f"Cartography {_version_directory_name(version)}.exe"
    )
    return (
        expected_executable.is_file()
        and read_executable_version(expected_executable) == version
        and all((directory / item).is_file() for item in REQUIRED_FILES)
    )


def update_desktop_shortcut(executable, previous_executable=None):
    try:
        replace_desktop_shortcuts(previous_executable, executable)
    except DesktopShortcutError as error:
        raise UpdateCheckError(str(error)) from error


def schedule_old_executable_removal(executable, updater_pid=None):
    executable = Path(executable).resolve()
    if not executable.is_file():
        return
    system_root = os.environ.get("SystemRoot")
    powershell = (
        Path(system_root)
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
        if system_root else None
    )
    if powershell is None or not powershell.is_file():
        raise UpdateCheckError(
            "PowerShell was not found, so the previous Cartography "
            "executable could not be removed."
        )
    updater_pid = os.getpid() if updater_pid is None else int(updater_pid)
    script = (
        "$ErrorActionPreference='Stop';"
        f"$updaterProcessId={updater_pid};"
        f"$oldExecutable={powershell_literal(executable)};"
        "Wait-Process -Id $updaterProcessId -ErrorAction SilentlyContinue;"
        "if (Test-Path -LiteralPath $oldExecutable) {"
        "Remove-Item -LiteralPath $oldExecutable -Force -ErrorAction Stop;"
        "}"
    )
    try:
        subprocess.Popen(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                script,
            ],
            cwd=os.environ.get("TEMP") or str(Path.home()),
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as error:
        raise UpdateCheckError(
            f"Cartography updated, but its previous executable could not "
            f"be scheduled for removal: {error}"
        ) from error


class UpdateApplyWorker(QThread):
    progress_changed = Signal(int, str)
    installed = Signal(str, str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, version_label, destination, previous_executable=None):
        super().__init__()
        self.version_label = version_label
        self.version = parse_app_version(version_label)
        self.destination = Path(destination)
        self.previous_executable = previous_executable
        self._cancel_event = Event()

    def cancel(self):
        self._cancel_event.set()

    def _check_cancelled(self):
        if self._cancel_event.is_set():
            raise InstallationCancelled(
                "The Cartography update was cancelled."
            )

    def run(self):
        try:
            self._check_cancelled()
            if self.version is None:
                raise UpdateCheckError(
                    "GitHub's release tag is not a supported Cartography version."
                )
            if _valid_install(self.destination, self.version):
                executable = (
                    self.destination
                    / f"Cartography {_version_directory_name(self.version)}.exe"
                )
                self.progress_changed.emit(
                    100, "The latest version is already installed."
                )
            else:
                if self.destination.exists() and any(
                    self.destination.iterdir()
                ):
                    self.destination = self.destination.with_name(
                        f"{self.destination.name}-{uuid.uuid4().hex[:8]}"
                    )
                executable = install_latest_distribution(
                    self.destination,
                    progress=self.progress_changed.emit,
                    cancelled=self._cancel_event.is_set,
                )
            self._check_cancelled()
            if read_executable_version(executable) != self.version:
                raise UpdateCheckError(
                    "The embedded executable version does not match the "
                    "latest GitHub release."
                )

            shortcut_warning = ""
            shortcut_updated = True
            try:
                update_desktop_shortcut(
                    executable,
                    self.previous_executable,
                )
            except UpdateCheckError as error:
                shortcut_warning = (
                    f"{error}\nThe previous executable was kept so its "
                    "shortcut can continue to work."
                )
                shortcut_updated = False

            self._check_cancelled()
            subprocess.Popen(
                [str(executable)],
                cwd=str(executable.parent),
                close_fds=True,
            )
            if self.previous_executable is not None and shortcut_updated:
                try:
                    schedule_old_executable_removal(
                        self.previous_executable
                    )
                except UpdateCheckError as error:
                    shortcut_warning = "\n".join(
                        value for value in (shortcut_warning, str(error))
                        if value
                    )
        except InstallationCancelled:
            self.cancelled.emit()
            return
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")
            return
        self.installed.emit(str(executable), shortcut_warning)


class UpdateProgressWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.completed = False
        self.status_label = QLabel("Preparing the update...")
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.cancel_button = QPushButton("Cancel Update")
        self.cancel_button.clicked.connect(self.cancel_update)
        layout = QVBoxLayout()
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(self.cancel_button)
        layout.addLayout(button_row)
        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

    def set_worker(self, worker):
        self.worker = worker

    def cancel_update(self):
        if self.completed or self.worker is None:
            return
        self.cancel_button.setEnabled(False)
        self.status_label.setText("Canceling the update...")
        self.worker.cancel()

    def mark_completed(self):
        self.completed = True
        self.cancel_button.setEnabled(False)

    def closeEvent(self, event):
        if self.completed or self.worker is None or not self.worker.isRunning():
            event.accept()
            return
        self.cancel_update()
        event.ignore()


def launch_update_helper(update):
    if not getattr(sys, "frozen", False):
        raise UpdateCheckError(
            "The automatic updater can only run from the Cartography executable."
        )
    subprocess.Popen(
        [
            sys.executable,
            "--cartography-update",
            update.latest_version_label,
        ],
        cwd=str(Path(sys.executable).resolve().parent),
        close_fds=True,
    )


def run_update_helper(arguments):
    if len(arguments) != 1:
        raise UpdateCheckError("The updater received invalid arguments.")
    version_label = arguments[0]
    version = parse_app_version(version_label)
    if version is None:
        raise UpdateCheckError(
            "The updater received an invalid Cartography version."
        )
    destination = update_install_directory(version)
    if destination.exists() and any(destination.iterdir()) and not _valid_install(
        destination, version
    ):
        destination = destination.with_name(
            f"{destination.name}-{uuid.uuid4().hex[:8]}"
        )

    application = QApplication([])
    install_qt_spanish_translations(application)
    window = UpdateProgressWindow()
    window.setWindowTitle("Updating Cartography")
    window.setFixedSize(460, 180)

    worker = UpdateApplyWorker(
        version_label,
        destination,
        previous_executable=(
            sys.executable if getattr(sys, "frozen", False) else None
        ),
    )
    window.set_worker(worker)
    worker.progress_changed.connect(
        lambda value, message: (
            window.progress_bar.setValue(value),
            window.status_label.setText(message),
        )
    )
    window.show()

    def finish_helper():
        worker.wait()
        window.close()
        application.quit()

    def update_finished(_executable, warning):
        window.progress_bar.setValue(100)
        window.status_label.setText("Cartography was updated and is starting.")
        window.mark_completed()
        if warning:
            QMessageBox.warning(window, "Desktop Shortcut", warning)
        QTimer.singleShot(500, finish_helper)

    def update_failed(message):
        window.status_label.setText("The update could not be completed.")
        window.mark_completed()
        QMessageBox.critical(window, "Cartography Update Failed", message)
        QTimer.singleShot(0, finish_helper)

    def update_cancelled():
        window.status_label.setText("Update cancelled.")
        window.mark_completed()
        QTimer.singleShot(250, finish_helper)

    worker.installed.connect(update_finished)
    worker.failed.connect(update_failed)
    worker.cancelled.connect(update_cancelled)
    worker.start()
    return application.exec()
