import shutil
import subprocess
from pathlib import Path


class DesktopShortcutError(RuntimeError):
    pass


def powershell_literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def set_desktop_shortcut(executable, create_if_missing):
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise DesktopShortcutError(
            "PowerShell was not found, so Cartography could not update "
            "the Desktop shortcut."
        )

    executable = Path(executable).resolve()
    working_directory = executable.parent
    script = (
        "$desktop=[Environment]::GetFolderPath('Desktop');"
        "$shortcutPath=Join-Path $desktop 'Cartography.lnk';"
        f"$createIfMissing=${str(bool(create_if_missing)).lower()};"
        "if ($createIfMissing -or "
        " (Test-Path -LiteralPath $shortcutPath)) {"
        "$shell=New-Object -ComObject WScript.Shell;"
        "$shortcut=$shell.CreateShortcut($shortcutPath);"
        f"$shortcut.TargetPath={powershell_literal(executable)};"
        f"$shortcut.WorkingDirectory={powershell_literal(working_directory)};"
        f"$shortcut.IconLocation={powershell_literal(str(executable) + ',0')};"
        "$shortcut.Save();"
        "}"
    )
    try:
        subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise DesktopShortcutError(
            f"Cartography was installed, but its Desktop shortcut could not "
            f"be updated: {error}"
        ) from error


def replace_desktop_shortcuts(previous_executable, executable):
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise DesktopShortcutError(
            "PowerShell was not found, so Cartography could not replace "
            "its previous shortcut."
        )

    executable = Path(executable).resolve()
    previous_executable = (
        Path(previous_executable).resolve()
        if previous_executable is not None else None
    )
    if previous_executable == executable:
        raise DesktopShortcutError(
            "The previous and new Cartography executables are the same file."
        )

    previous_path = (
        powershell_literal(previous_executable)
        if previous_executable is not None else "$null"
    )
    shortcut_name = executable.stem + ".lnk"
    script = (
        "$ErrorActionPreference='Stop';"
        "$desktop=[Environment]::GetFolderPath('Desktop');"
        "if ([string]::IsNullOrWhiteSpace($desktop) -or "
        "!(Test-Path -LiteralPath $desktop -PathType Container)) {"
        "throw 'The Desktop folder could not be found.';"
        "}"
        f"$oldExecutable={previous_path};"
        f"$newExecutable={powershell_literal(executable)};"
        f"$newShortcutName={powershell_literal(shortcut_name)};"
        "$shell=New-Object -ComObject WScript.Shell;"
        "$matchingShortcuts=@();"
        "if ($oldExecutable) {"
        "$candidates=Get-ChildItem -LiteralPath $desktop "
        "-Filter '*.lnk' -File -Recurse -Force -ErrorAction Stop;"
        "foreach ($candidate in $candidates) {"
        "$candidateShortcut=$shell.CreateShortcut($candidate.FullName);"
        "if (-not [string]::IsNullOrWhiteSpace("
        "$candidateShortcut.TargetPath)) {"
        "$candidateTarget=[System.IO.Path]::GetFullPath("
        "$candidateShortcut.TargetPath);"
        "if ([string]::Equals($candidateTarget,$oldExecutable,"
        "[System.StringComparison]::OrdinalIgnoreCase)) {"
        "$matchingShortcuts+= $candidate;"
        "}"
        "}"
        "}"
        "}"
        "$shortcutFolders=@($matchingShortcuts | "
        "ForEach-Object {$_.DirectoryName} | Sort-Object -Unique);"
        "if ($shortcutFolders.Count -eq 0) {$shortcutFolders=@($desktop)};"
        "foreach ($folder in $shortcutFolders) {"
        "$newShortcutPath=Join-Path $folder $newShortcutName;"
        "$alreadyPointsToNew=$false;"
        "if (Test-Path -LiteralPath $newShortcutPath) {"
        "$existingShortcut=$shell.CreateShortcut($newShortcutPath);"
        "$existingTarget=$existingShortcut.TargetPath;"
        "if ([string]::IsNullOrWhiteSpace($existingTarget)) {"
        "throw 'The new shortcut path is occupied by a shortcut without a target.';"
        "}"
        "$existingTarget=[System.IO.Path]::GetFullPath($existingTarget);"
        "if ([string]::Equals($existingTarget,$newExecutable,"
        "[System.StringComparison]::OrdinalIgnoreCase)) {"
        "$alreadyPointsToNew=$true;"
        "} elseif (-not ($oldExecutable -and "
        "[string]::Equals($existingTarget,$oldExecutable,"
        "[System.StringComparison]::OrdinalIgnoreCase))) {"
        "throw 'The new shortcut path is already used by another application.';"
        "}"
        "}"
        "if (-not $alreadyPointsToNew) {"
        "$replacement=$shell.CreateShortcut($newShortcutPath);"
        "$replacement.TargetPath=$newExecutable;"
        "$replacement.WorkingDirectory=[System.IO.Path]::GetDirectoryName("
        "$newExecutable);"
        "$replacement.IconLocation=$newExecutable+',0';"
        "$replacement.Save();"
        "}"
        "foreach ($oldShortcut in $matchingShortcuts) {"
        "if ([string]::Equals([System.IO.Path]::GetFullPath("
        "$oldShortcut.DirectoryName),[System.IO.Path]::GetFullPath($folder),"
        "[System.StringComparison]::OrdinalIgnoreCase) -and "
        "-not [string]::Equals([System.IO.Path]::GetFullPath("
        "$oldShortcut.FullName),[System.IO.Path]::GetFullPath($newShortcutPath),"
        "[System.StringComparison]::OrdinalIgnoreCase)) {"
        "Remove-Item -LiteralPath $oldShortcut.FullName -Force "
        "-ErrorAction Stop;"
        "}"
        "}"
        "}"
    )
    try:
        subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise DesktopShortcutError(
            f"Cartography was updated, but its previous shortcut could not "
            f"be replaced: {error}"
        ) from error
