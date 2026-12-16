param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]+(?:\.[0-9]+)*$')]
    [string]$Version
)

$ErrorActionPreference = "Stop"

$package = Split-Path -Parent $MyInvocation.MyCommand.Path
$workPath = Join-Path $package "..\old\build\Cartography"
$python = Get-Command python -ErrorAction Stop
$desktopPath = [Environment]::GetFolderPath("Desktop")
$buildName = "Cartography v$Version"
$newExecutable = Join-Path $package "$buildName.exe"
$versionResourceDirectory = Join-Path $env:TEMP (
    "Cartography-version-" + [guid]::NewGuid().ToString("N")
)
$versionResourcePath = Join-Path $versionResourceDirectory "version.txt"
if (Test-Path -LiteralPath $newExecutable) {
    throw "The next build target already exists: $newExecutable"
}

New-Item -ItemType Directory -Force -Path $workPath | Out-Null
$previousBuildName = $env:CARTOGRAPHY_BUILD_NAME
$previousVersionFile = $env:CARTOGRAPHY_VERSION_FILE
try {
    New-Item -ItemType Directory -Path $versionResourceDirectory | Out-Null
    $versionComponents = @(
        $Version.Split('.') | ForEach-Object { [int]$_ }
    )
    if ($versionComponents.Count -gt 4) {
        throw "Windows executable versions support at most four components."
    }
    foreach ($component in $versionComponents) {
        if ($component -gt 65535) {
            throw "Windows executable version components cannot exceed 65535."
        }
    }
    while ($versionComponents.Count -lt 4) {
        $versionComponents += 0
    }
    $versionTuple = $versionComponents -join ", "
    $versionResource = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($versionTuple), prodvers=($versionTuple), mask=0x3f, flags=0x0, OS=0x4, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Cartography'),
        StringStruct('FileDescription', 'Cartography'),
        StringStruct('FileVersion', '$Version'),
        StringStruct('InternalName', 'Cartography'),
        StringStruct('OriginalFilename', 'Cartography.exe'),
        StringStruct('ProductName', 'Cartography'),
        StringStruct('ProductVersion', '$Version')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
    [System.IO.File]::WriteAllText(
        $versionResourcePath,
        $versionResource,
        [System.Text.UTF8Encoding]::new($false)
    )
    $env:CARTOGRAPHY_BUILD_NAME = $buildName
    $env:CARTOGRAPHY_VERSION_FILE = $versionResourcePath
    Push-Location $package
    try {
        & $python.Source -m PyInstaller --noconfirm --distpath $package --workpath $workPath (Join-Path $package "Cartography.spec")
        if ($LASTEXITCODE -ne 0) {
            throw "PyInstaller failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    if ($null -eq $previousBuildName) {
        Remove-Item Env:CARTOGRAPHY_BUILD_NAME -ErrorAction SilentlyContinue
    }
    else {
        $env:CARTOGRAPHY_BUILD_NAME = $previousBuildName
    }
    if ($null -eq $previousVersionFile) {
        Remove-Item Env:CARTOGRAPHY_VERSION_FILE -ErrorAction SilentlyContinue
    }
    else {
        $env:CARTOGRAPHY_VERSION_FILE = $previousVersionFile
    }
    if (Test-Path -LiteralPath $versionResourceDirectory) {
        Remove-Item -LiteralPath $versionResourceDirectory -Recurse -Force
    }
}

if (!(Test-Path -LiteralPath $newExecutable -PathType Leaf)) {
    throw "PyInstaller did not create the expected executable: $newExecutable"
}

$newFile = Get-Item -LiteralPath $newExecutable
if ($newFile.Length -lt 1000000) {
    throw "The generated executable is unexpectedly small: $newExecutable"
}
Write-Host "Built $($newFile.Name) ($($newFile.Length) bytes)."

$desktopShortcut = Join-Path $desktopPath "Cartography.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($desktopShortcut)
$shortcut.TargetPath = $newExecutable
$shortcut.WorkingDirectory = $package
$shortcut.IconLocation = "$newExecutable,0"
$shortcut.Save()
if (!(Test-Path -LiteralPath $shortcut.TargetPath -PathType Leaf)) {
    throw "The Desktop shortcut target does not exist: $($shortcut.TargetPath)"
}
Write-Host "Created Desktop shortcut to $($newFile.Name); runtime tools stay beside the executable."

$runningPaths = @{}
Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | ForEach-Object {
    if ($_.ExecutablePath) {
        $runningPaths[[System.IO.Path]::GetFullPath($_.ExecutablePath)] = $true
    }
}

foreach ($directory in @($package, $desktopPath)) {
    foreach ($executable in Get-ChildItem -LiteralPath $directory -File) {
        if ($executable.FullName -eq $newExecutable) {
            continue
        }
        if ($executable.Name -notmatch '^(?:Cartography|mc2ns) v([0-9]+(?:\.[0-9]+)*)\.exe$') {
            continue
        }
        $candidateVersion = @(
            $Matches[1].Split('.') | ForEach-Object { [long]$_ }
        )
        $requestedVersion = @(
            $Version.Split('.') | ForEach-Object { [long]$_ }
        )
        $componentCount = [Math]::Max(
            $candidateVersion.Count,
            $requestedVersion.Count
        )
        $isOlderVersion = $false
        for ($index = 0; $index -lt $componentCount; $index++) {
            $candidateComponent = 0
            $requestedComponent = 0
            if ($index -lt $candidateVersion.Count) {
                $candidateComponent = $candidateVersion[$index]
            }
            if ($index -lt $requestedVersion.Count) {
                $requestedComponent = $requestedVersion[$index]
            }
            if ($candidateComponent -lt $requestedComponent) {
                $isOlderVersion = $true
                break
            }
            if ($candidateComponent -gt $requestedComponent) {
                break
            }
        }
        if (!$isOlderVersion) {
            continue
        }

        $fullPath = [System.IO.Path]::GetFullPath($executable.FullName)
        if ($runningPaths.ContainsKey($fullPath)) {
            Write-Host "Keeping $($executable.Name): it is currently running."
            continue
        }

        try {
            Remove-Item -LiteralPath $fullPath -ErrorAction Stop
            Write-Host "Removed unused older executable $($executable.Name)."
        }
        catch [System.IO.IOException] {
            Write-Warning "Keeping $($executable.Name): Windows reports that it is in use."
        }
        catch [System.UnauthorizedAccessException] {
            Write-Warning "Keeping $($executable.Name): access was denied during cleanup."
        }
    }
}
