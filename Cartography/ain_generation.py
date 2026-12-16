import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from core import MANIFEST_NAME, MAX_MAP_ID_LENGTH


EA_PROCESS_NAMES = frozenset({
    "eadesktop.exe",
    "ealauncher.exe",
    "origin.exe",
})


@dataclass(frozen=True)
class AIGenerationRequirements:
    ea_app_running: bool
    titanfall_installed: bool
    northstar_installed: bool
    titanfall_running: bool

    @property
    def can_generate(self):
        return (
            self.ea_app_running
            and self.titanfall_installed
            and self.northstar_installed
            and not self.titanfall_running
        )


def game_directory_from_mods(mods_dir):
    resolved_mods = Path(mods_dir).expanduser().resolve(strict=True)
    if (
        resolved_mods.name.casefold() != "mods"
        or resolved_mods.parent.name.casefold() != "r2northstar"
    ):
        raise ValueError(
            "The configured folder must be the Titanfall 2 R2Northstar\\mods folder."
        )
    return resolved_mods.parent.parent


def running_process_names():
    if os.name != "nt":
        raise OSError("AI graph generation currently requires Windows.")
    result = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise RuntimeError(
            "Could not inspect running applications:\n"
            + (result.stderr or result.stdout).strip()
        )
    return {
        row[0].casefold()
        for row in csv.reader(io.StringIO(result.stdout))
        if row
    }


def titanfall_is_running():
    return "titanfall2.exe" in running_process_names()


def inspect_ai_requirements(mods_dir):
    game_dir = game_directory_from_mods(mods_dir)
    processes = running_process_names()
    northstar_client = (
        Path(mods_dir).expanduser()
        / "Northstar.Client"
        / "mod.json"
    )
    return AIGenerationRequirements(
        ea_app_running=bool(processes & EA_PROCESS_NAMES),
        titanfall_installed=(game_dir / "Titanfall2.exe").is_file(),
        northstar_installed=(
            (game_dir / "NorthstarLauncher.exe").is_file()
            and northstar_client.is_file()
        ),
        titanfall_running="titanfall2.exe" in processes,
    )


def missing_ai_requirements(requirements):
    missing = []
    if not requirements.ea_app_running:
        missing.append("The EA App must be running in the background.")
    if not requirements.titanfall_installed:
        missing.append("Titanfall 2 could not be found in the configured game folder.")
    if not requirements.northstar_installed:
        missing.append(
            "Northstar is not installed (NorthstarLauncher.exe or "
            "Northstar.Client is missing)."
        )
    if requirements.titanfall_running:
        missing.append("Close Titanfall 2 before generating the graph.")
    return missing


def graph_signature(path):
    try:
        if not path.is_file():
            return None
        content = path.read_bytes()
        return path.stat().st_mtime_ns, hashlib.sha256(content).digest()
    except OSError:
        return None


def install_ai_graph(graph_source, mod_path, map_name):
    if (
        not isinstance(map_name, str)
        or len(map_name) > MAX_MAP_ID_LENGTH
        or not re.fullmatch(r"mp_[a-z0-9_]+", map_name)
    ):
        raise ValueError("The map identifier is not valid for AI graph generation.")
    source = Path(graph_source)
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("Titanfall 2 did not produce a native .ain graph.")

    mod_path = Path(mod_path).resolve(strict=True)
    manifest_path = mod_path / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("map_name") != map_name:
        raise ValueError("The map record does not match the generated AI graph.")

    graph_directory = mod_path / "mod" / "maps" / "graphs"
    graph_directory.mkdir(parents=True, exist_ok=True)
    destination = graph_directory / f"{map_name}.ain"
    staged_graph = graph_directory / f".{map_name}.{uuid.uuid4().hex}.tmp"
    staged_manifest = manifest_path.with_name(
        f".{manifest_path.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        shutil.copyfile(source, staged_graph)
        manifest["ain_generated"] = True
        manifest["ain_graph_generated_at"] = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")
        staged_manifest.write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        staged_graph.replace(destination)
        staged_manifest.replace(manifest_path)
    except Exception:
        if staged_graph.exists():
            staged_graph.unlink()
        if staged_manifest.exists():
            staged_manifest.unlink()
        raise
    return destination


class AIGraphWorker(QThread):
    progress = Signal(str)
    progress_updated = Signal(int, str)
    completed = Signal(str, str)
    failed = Signal(str)

    dialog_title = "Generating Native AI Graph"
    completion_title = "AI Graph Generated"
    completion_message = (
        "The native AI graph was generated and installed in the map mod."
    )
    failure_title = "AI Graph Generation Failed"
    timeout_seconds = 900

    def __init__(self, mods_dir, mod_path, map_name):
        super().__init__()
        self.mods_dir = Path(mods_dir)
        self.mod_path = Path(mod_path)
        self.map_name = map_name

    def run(self):
        try:
            self.generate()
        except Exception as error:
            self.failed.emit(str(error))

    def generate(self):
        if (
            not isinstance(self.map_name, str)
            or len(self.map_name) > MAX_MAP_ID_LENGTH
            or not re.fullmatch(r"mp_[a-z0-9_]+", self.map_name)
        ):
            raise ValueError("The map identifier is not valid for AI graph generation.")
        mods_dir = self.mods_dir.resolve(strict=True)
        game_dir = game_directory_from_mods(mods_dir)
        mod_path = self.mod_path.resolve(strict=True)
        if mod_path.parent != mods_dir:
            raise ValueError("The selected map folder is outside the Northstar mods folder.")

        manifest_path = mod_path / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("map_name") != self.map_name:
            raise ValueError("The selected map record does not match the map identifier.")
        if not (mod_path / "mod" / "maps").is_dir():
            raise FileNotFoundError("The selected mod does not contain its compiled map.")

        requirements = inspect_ai_requirements(mods_dir)
        missing = missing_ai_requirements(requirements)
        if missing:
            raise RuntimeError(
                "AI graph generation requirements are not met:\n"
                + "\n".join(f"- {item}" for item in missing)
            )

        launcher = game_dir / "NorthstarLauncher.exe"
        graph_path = (
            game_dir / "r2" / "maps" / "graphs" / f"{self.map_name}.ain"
        )
        previous_graph = graph_signature(graph_path)
        started_at = time.time_ns()
        config_directory = game_dir / "r2" / "cfg"
        config_directory.mkdir(parents=True, exist_ok=True)
        config_path = config_directory / (
            f"mc2ns_buildain_{uuid.uuid4().hex}.cfg"
        )
        config_path.write_text(
            f"map {self.map_name}\n"
            "buildainfile\n"
            "quit\n",
            encoding="ascii",
        )
        self.progress_updated.emit(5, "Preparing Titanfall 2")
        self.progress.emit(
            f"Launching Northstar to generate the AI graph for {self.map_name}..."
        )
        process = None
        try:
            process = subprocess.Popen(
                [
                    str(launcher),
                    "-northstar",
                    "-dev",
                    "+exec",
                    config_path.name,
                ],
                cwd=str(game_dir),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.progress_updated.emit(15, "Loading the map in Northstar")
            self._wait_for_game_session(process)
            if process.poll() is None:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired as error:
                    raise RuntimeError(
                        "Titanfall 2 closed, but Northstar did not exit after "
                        "the AI graph command."
                    ) from error
            if process.returncode:
                raise RuntimeError(
                    f"Northstar exited with code {process.returncode}."
                )
        finally:
            try:
                config_path.unlink()
            except FileNotFoundError:
                pass

        signature = graph_signature(graph_path)
        if signature is None:
            raise RuntimeError(
                "Titanfall 2 did not create the expected graph at "
                f"{graph_path}."
            )
        if signature[0] <= started_at and signature == previous_graph:
            raise RuntimeError(
                "The native graph was not updated. Confirm that Northstar loaded "
                "the map and executed buildainfile."
            )

        self.progress_updated.emit(85, "Installing the native AI graph")
        self.progress.emit("Copying the generated .ain graph into the map mod...")
        installed_graph = install_ai_graph(graph_path, mod_path, self.map_name)
        self.progress_updated.emit(100, "AI graph generated")
        self.completed.emit(str(mod_path), self.map_name)
        return installed_graph

    def _wait_for_game_session(self, process):
        started_at = time.monotonic()
        game_started = False
        last_status = 0
        while time.monotonic() - started_at < self.timeout_seconds:
            processes = running_process_names()
            game_running = "titanfall2.exe" in processes
            if game_running:
                game_started = True
            elif game_started:
                return

            elapsed = time.monotonic() - started_at
            if not game_started and process.poll() is not None and elapsed >= 45:
                raise RuntimeError(
                    "Northstar exited without starting Titanfall 2. "
                    "Check the EA App and Northstar installation."
                )
            if elapsed - last_status >= 15:
                last_status = elapsed
                self.progress.emit(
                    "Waiting for Titanfall 2 to load the map and build its AI graph..."
                )
                self.progress_updated.emit(45, "Building the native AI graph")
            time.sleep(1)

        raise TimeoutError(
            "Titanfall 2 did not finish generating the native AI graph within "
            f"{self.timeout_seconds // 60} minutes."
        )
