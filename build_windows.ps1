$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSCommandPath
Set-Location -LiteralPath $projectRoot

python -m PyInstaller --noconfirm --clean NOVA-app.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller no pudo generar NOVA-app.exe."
}

$compilerCandidates = @(
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)
$compiler = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $compiler) {
    Write-Output "NOVA-app.exe quedó en dist\NOVA-app.exe. Instale Inno Setup 6 y compile NOVA-app.iss para crear el instalador."
    exit 0
}

& $compiler "NOVA-app.iss"
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup no pudo compilar el instalador."
}
