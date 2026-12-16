import threading
import traceback
from datetime import datetime
from pathlib import Path

from core import STATE_DIR


_LOG_LOCK = threading.Lock()


def create_analysis_log(world_path, selection_bounds):
    log_dir = STATE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = log_dir / f"analysis-{timestamp}.log"
    with log_path.open("x", encoding="utf-8") as log_file:
        log_file.write("Cartography analysis diagnostics\n")
    append_diagnostic_log(log_path, f"World: {world_path}")
    append_diagnostic_log(log_path, f"Selection bounds: {selection_bounds}")
    return log_path


def append_diagnostic_log(log_path, message):
    if log_path is None:
        return
    timestamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
    lines = str(message).rstrip("\n").splitlines() or [""]
    with _LOG_LOCK:
        with Path(log_path).open("a", encoding="utf-8") as log_file:
            for line in lines:
                log_file.write(f"{timestamp} {line}\n")


def append_diagnostic_exception(log_path, context, error):
    append_diagnostic_log(
        log_path,
        f"{context}: {type(error).__name__}: {error}",
    )
    append_diagnostic_log(log_path, traceback.format_exc().rstrip())
