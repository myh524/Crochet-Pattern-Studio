param(
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONPATH = "."

if ($Port -gt 0) {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\run.py" $Port
} else {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\run.py"
}
