param([string]$VenvDir)

$platformRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $VenvDir) {
    $VenvDir = Join-Path $platformRoot '.venv'
}
elseif (-not [System.IO.Path]::IsPathRooted($VenvDir)) {
    $VenvDir = Join-Path $platformRoot $VenvDir
}
$VenvDir = [System.IO.Path]::GetFullPath($VenvDir)

$required = @('Scripts\python.exe', 'Scripts\dbt.exe', 'Scripts\Activate.ps1')
$missing = @($required | Where-Object { -not (Test-Path -LiteralPath (Join-Path $VenvDir $_) -PathType Leaf) })
if ($missing.Count -gt 0) {
    . (Join-Path $platformRoot 'setup.ps1') -VenvDir $VenvDir -NoActivate
}
else {
    . (Join-Path $PSScriptRoot 'setup-dev-env.ps1') -VenvDir $VenvDir -UseExisting
}

. (Join-Path $PSScriptRoot 'use-platform-venv.ps1') -VenvDir $VenvDir
