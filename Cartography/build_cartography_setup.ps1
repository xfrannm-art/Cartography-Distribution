param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]+(?:\.[0-9]+)*$')]
    [string]$Version
)

$ErrorActionPreference = "Stop"

$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Get-Command python -ErrorAction Stop
$distributionBuilder = Join-Path $projectPath "build_cartography_distribution.py"
$installerSpec = Join-Path $projectPath "CartographyInstaller.spec"
$installerWorkPath = Join-Path $projectPath "..\old\build\CartographySetup"
$installerPath = Join-Path $projectPath "Cartography Setup.exe"

Push-Location $projectPath
try {
    & (Join-Path $projectPath "build_cartography.ps1") -Version $Version
    if (!$?) {
        throw "The Cartography application build failed."
    }

    & $python.Source $distributionBuilder --version $Version
    if ($LASTEXITCODE -ne 0) {
        throw "The Cartography distribution archive could not be built."
    }

    & $python.Source -m PyInstaller --noconfirm --clean `
        --distpath $projectPath `
        --workpath $installerWorkPath `
        $installerSpec
    if ($LASTEXITCODE -ne 0) {
        throw "The Cartography Setup executable could not be built."
    }
}
finally {
    Pop-Location
}

if (!(Test-Path -LiteralPath $installerPath -PathType Leaf)) {
    throw "PyInstaller did not create the expected setup executable: $installerPath"
}

$installer = Get-Item -LiteralPath $installerPath
if ($installer.Length -lt 1000000) {
    throw "The generated setup executable is unexpectedly small."
}
Write-Host "Built $($installer.Name) ($($installer.Length) bytes)."
Write-Host "Built Cartography-distribution.zip for release v$Version."
