import os
from pathlib import Path
import re


_LIBRARY_PATH_LINE = re.compile(
    r'^\s*"(?:path|[0-9]+)"\s+"((?:[^"\\]|\\.)*)"\s*$',
    re.IGNORECASE | re.MULTILINE,
)


def is_northstar_mods_dir(path):
    try:
        candidate = Path(path).expanduser()
        return (
            candidate.is_dir()
            and candidate.name.casefold() == "mods"
            and candidate.parent.name.casefold() == "r2northstar"
        )
    except (OSError, TypeError, ValueError):
        return False


def _steam_install_roots():
    roots = set()
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        value = os.environ.get(variable)
        if value:
            roots.add(Path(value) / "Steam")
    roots.add(
        Path.home() / "AppData" / "Local" / "Programs" / "Steam"
    )
    roots.add(Path.home() / "Steam")

    if os.name != "nt":
        return roots

    try:
        import winreg
    except ImportError:
        return roots

    registry_locations = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
    )
    access_flags = (
        0,
        getattr(winreg, "KEY_WOW64_32KEY", 0),
        getattr(winreg, "KEY_WOW64_64KEY", 0),
    )
    for hive, key_path in registry_locations:
        for access in set(access_flags):
            try:
                with winreg.OpenKey(
                    hive,
                    key_path,
                    0,
                    winreg.KEY_READ | access,
                ) as key:
                    for value_name in ("SteamPath", "InstallPath"):
                        try:
                            value, _value_type = winreg.QueryValueEx(
                                key, value_name
                            )
                        except OSError:
                            continue
                        if isinstance(value, str) and value.strip():
                            roots.add(Path(value).expanduser())
            except OSError:
                continue
    return roots


def _steam_library_roots(steam_roots):
    libraries = set(steam_roots)
    for steam_root in steam_roots:
        library_file = (
            Path(steam_root) / "steamapps" / "libraryfolders.vdf"
        )
        try:
            content = library_file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        for match in _LIBRARY_PATH_LINE.finditer(content):
            library = re.sub(r"\\(.)", r"\1", match.group(1))
            if library.strip():
                libraries.add(Path(library).expanduser())
    return libraries


def _registered_titanfall_roots():
    if os.name != "nt":
        return set()
    try:
        import winreg
    except ImportError:
        return set()

    uninstall_locations = (
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    access_flags = (
        0,
        getattr(winreg, "KEY_WOW64_32KEY", 0),
        getattr(winreg, "KEY_WOW64_64KEY", 0),
    )
    roots = set()
    for hive, key_path in uninstall_locations:
        for access in set(access_flags):
            try:
                with winreg.OpenKey(
                    hive,
                    key_path,
                    0,
                    winreg.KEY_READ | access,
                ) as uninstall_key:
                    index = 0
                    while True:
                        try:
                            subkey_name = winreg.EnumKey(
                                uninstall_key, index
                            )
                        except OSError:
                            break
                        index += 1
                        try:
                            with winreg.OpenKey(
                                uninstall_key, subkey_name
                            ) as game_key:
                                display_name, _ = winreg.QueryValueEx(
                                    game_key, "DisplayName"
                                )
                                if (
                                    not isinstance(display_name, str)
                                    or "titanfall" not
                                    in display_name.casefold()
                                ):
                                    continue
                                for value_name in (
                                    "InstallLocation",
                                    "InstallPath",
                                ):
                                    try:
                                        value, _ = winreg.QueryValueEx(
                                            game_key, value_name
                                        )
                                    except OSError:
                                        continue
                                    if (
                                        isinstance(value, str)
                                        and value.strip()
                                    ):
                                        roots.add(
                                            Path(value).expanduser()
                                        )
                        except OSError:
                            continue
            except OSError:
                continue
    return roots


def _known_titanfall_roots():
    roots = _registered_titanfall_roots()
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        value = os.environ.get(variable)
        if not value:
            continue
        for publisher in ("EA Games", "Origin Games"):
            roots.add(Path(value) / publisher / "Titanfall2")
    return roots


def find_northstar_mods_dir(steam_roots=None, game_roots=None):
    roots = _steam_install_roots() if steam_roots is None else set(
        Path(root).expanduser() for root in steam_roots
    )
    candidates = []
    for library in _steam_library_roots(roots):
        candidates.extend((
            library
            / "steamapps"
            / "common"
            / "Titanfall2"
            / "R2Northstar"
            / "mods",
            library / "Titanfall2" / "R2Northstar" / "mods",
        ))
    game_install_roots = (
        _known_titanfall_roots()
        if game_roots is None else {
            Path(root).expanduser() for root in game_roots
        }
    )
    for game_root in game_install_roots:
        candidates.append(game_root / "R2Northstar" / "mods")
        candidates.append(
            game_root / "Titanfall2" / "R2Northstar" / "mods"
        )
    for candidate in candidates:
        if is_northstar_mods_dir(candidate):
            return candidate
    return None
