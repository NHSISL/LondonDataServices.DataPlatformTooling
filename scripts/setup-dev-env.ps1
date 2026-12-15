param(
    [string]$VenvDir,
    [switch]$UseExisting
)

$toolingRoot = Split-Path -Parent $PSScriptRoot
$platformRoot = Split-Path -Parent $toolingRoot
if (-not $VenvDir) {
    $VenvDir = Join-Path $platformRoot '.venv'
}
elseif (-not [System.IO.Path]::IsPathRooted($VenvDir)) {
    $VenvDir = Join-Path $platformRoot $VenvDir
}
$VenvDir = [System.IO.Path]::GetFullPath($VenvDir)
$pythonVersion = (Get-Content -LiteralPath (Join-Path $toolingRoot 'PYTHON_VERSION') -Raw).Trim()
if (-not $pythonVersion) {
    throw "PYTHON_VERSION must contain a Python major.minor version."
}

. (Join-Path $PSScriptRoot 'venv-layout.ps1')
$layout = Get-VenvLayout $VenvDir

if (-not (Test-Path -LiteralPath $VenvDir) -and -not $UseExisting) {
    $creator = @(if (Get-Command py -ErrorAction SilentlyContinue) { @('py', "-$pythonVersion") } else { @("python$pythonVersion") })
    & $creator[0] @($creator | Select-Object -Skip 1) -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        throw "Creating the Python venv failed with exit code $LASTEXITCODE."
    }
}
$python = $layout.Python
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The venv at '$VenvDir' is incomplete. Choose another -VenvDir or repair it."
}
$actualVersion = & $python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0 -or $actualVersion -ne $pythonVersion) {
    throw "The venv at '$VenvDir' must use Python $pythonVersion; it was not removed."
}

$checkDevEnv = Join-Path (Join-Path (Join-Path $toolingRoot 'src') 'dbt_platform_tooling') 'check_dev_env.py'
& $python $checkDevEnv $toolingRoot
if ($LASTEXITCODE -eq 2) {
    & $python -m pip install -e "${toolingRoot}[dev]"
    if ($LASTEXITCODE -ne 0) {
        throw "Installing dbt-platform-tooling failed with exit code $LASTEXITCODE."
    }
    & $python $checkDevEnv $toolingRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Developer dependencies are still incomplete after installation."
    }
}
elseif ($LASTEXITCODE -ne 0) {
    throw "Checking developer dependencies failed with exit code $LASTEXITCODE."
}

. (Join-Path $PSScriptRoot 'use-platform-venv.ps1') -VenvDir $VenvDir
$oldPath = $env:PATH
try {
    $env:PATH = "$($layout.Bin)$([System.IO.Path]::PathSeparator)$oldPath"
    if (-not (Get-Command infisical -ErrorAction SilentlyContinue)) {
        & (Join-Path $layout.Bin "install-infisical$($layout.Suffix)")
        if ($LASTEXITCODE -ne 0) {
            throw "install-infisical failed with exit code $LASTEXITCODE."
        }
    }
    if (-not (Get-Command infisical -ErrorAction SilentlyContinue)) {
        Write-Warning "Infisical is not on PATH; secret scanning cannot run until it is available."
    }
    & (Join-Path $layout.Bin "attach-precommit-hooks$($layout.Suffix)") --root $platformRoot
    if ($LASTEXITCODE -ne 0) {
        throw "attach-precommit-hooks failed with exit code $LASTEXITCODE."
    }
}
finally {
    $env:PATH = $oldPath
}

foreach ($name in @('DBT_SNOWFLAKE_USER', 'DBT_DEV_SUFFIX')) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, 'Process'))) {
        $value = [Environment]::GetEnvironmentVariable($name, 'User')
        if (-not [string]::IsNullOrWhiteSpace($value)) {
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}
if ([string]::IsNullOrWhiteSpace($env:DBT_SNOWFLAKE_USER) -or
    [string]::IsNullOrWhiteSpace($env:DBT_DEV_SUFFIX) -or
    $env:DBT_DEV_SUFFIX -cnotmatch '^[A-Za-z0-9_]+\z') {
    & $venvPython -m dbt_platform_tooling.setup_snowflake_dev
    if ($LASTEXITCODE -ne 0) {
        throw "Developer environment setup failed."
    }
    foreach ($name in @('DBT_SNOWFLAKE_USER', 'DBT_DEV_SUFFIX')) {
        if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, 'Process'))) {
            $value = [Environment]::GetEnvironmentVariable($name, 'User')
            if ([string]::IsNullOrWhiteSpace($value)) {
                throw "Developer environment variable $name is not available."
            }
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}
