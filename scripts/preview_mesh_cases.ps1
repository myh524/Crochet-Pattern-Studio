param([int]$Port = 8788, [string]$SdkRepo = '')
$ErrorActionPreference = 'Stop'
$meshProjectDir = Split-Path -Parent $PSScriptRoot
Push-Location $meshProjectDir
try {
    $meshCommonDir = & git rev-parse --path-format=absolute --git-common-dir
    if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the main repository.' }
    $meshMainRepo = Split-Path -Parent $meshCommonDir
    $meshPython = Join-Path $meshMainRepo '.venv/Scripts/python.exe'
    $meshSdkRepo = if ($SdkRepo) { $SdkRepo } elseif ($env:CROCHET_3D_PREVIEW_DIR) { $env:CROCHET_3D_PREVIEW_DIR } else { Join-Path (Split-Path -Parent $meshMainRepo) 'crochet-3d-preview' }
    if (-not (Test-Path -LiteralPath $meshPython)) { throw "Python environment missing: $meshPython" }
    if (-not (Test-Path -LiteralPath (Join-Path $meshSdkRepo 'src/viewport/Viewport3D.js'))) { throw "3D SDK missing: $meshSdkRepo" }
    $env:PYTHONPATH = '.'
    $env:CROCHET_3D_PREVIEW_DIR = $meshSdkRepo
    $env:CROCHET_3D_PREVIEW_SRC_DIR = Join-Path $meshSdkRepo 'src'
    Write-Host "Mesh review: http://127.0.0.1:$Port/mesh-preview"
    & $meshPython -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'Server stopped with an error; check whether the port is in use.' }
} finally {
    Pop-Location
}
