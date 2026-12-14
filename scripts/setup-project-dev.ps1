param([string]$VenvDir)

$platformRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $VenvDir) {
    $VenvDir = Join-Path $platformRoot '.venv'
}
elseif (-not [System.IO.Path]::IsPathRooted($VenvDir)) {
    $VenvDir = Join-Path $platformRoot $VenvDir
}
$VenvDir = [System.IO.Path]::GetFullPath($VenvDir)

. (Join-Path $PSScriptRoot 'venv-layout.ps1')
$layout = Get-VenvLayout $VenvDir
$required = @($layout.Python, $layout.Dbt, $layout.Activate)
$missing = @($required | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) })
if ($missing.Count -gt 0) {
    . (Join-Path $platformRoot 'setup.ps1') -VenvDir $VenvDir -NoActivate
}
else {
    . (Join-Path $PSScriptRoot 'setup-dev-env.ps1') -VenvDir $VenvDir -UseExisting
}

. (Join-Path $PSScriptRoot 'use-platform-venv.ps1') -VenvDir $VenvDir
