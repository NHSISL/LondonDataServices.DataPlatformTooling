param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('ci-dev', 'ci-test', 'ci-release')]
    [string]$Target,
    [string]$VenvDir,
    [string]$Python = 'python'
)

$required = if ($Target -eq 'ci-dev') {
    if ([string]::IsNullOrWhiteSpace($env:SVC_DEV_ACCOUNT_PIPELINE_ACCOUNT)) {
        $env:SVC_DEV_ACCOUNT_PIPELINE_ACCOUNT = 'ATKJNCU-LDS_DEV'
    }
    @('SVC_DEV_ACCOUNT_PIPELINE_ACCOUNT', 'SVC_DEV_ACCOUNT_PIPELINE_USER', 'SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY')
} else {
    @('SVC_PID_ACCOUNT_PIPELINE_ACCOUNT', 'SVC_PID_ACCOUNT_PIPELINE_USER', 'SVC_PID_ACCOUNT_PIPELINE_PRIVATE_KEY')
}
$missing = @($required | Where-Object {
    [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, 'Process'))
})
if ($missing.Count -gt 0) {
    throw "Missing required environment variables for ${Target}: $($missing -join ', ')"
}
Write-Host "CI environment validated for $Target."

if ($VenvDir) {
    $toolingRoot = Split-Path -Parent $PSScriptRoot
    $version = (Get-Content -LiteralPath (Join-Path $toolingRoot 'PYTHON_VERSION') -Raw).Trim()
    $actualVersion = & $Python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($LASTEXITCODE -ne 0 -or $actualVersion -ne $version) {
        throw "CI setup requires Python $version."
    }
    if (-not [System.IO.Path]::IsPathRooted($VenvDir)) {
        $VenvDir = Join-Path $PWD.Path $VenvDir
    }
    $VenvDir = [System.IO.Path]::GetFullPath($VenvDir)
    if (-not (Test-Path -LiteralPath $VenvDir)) {
        & $Python -m venv $VenvDir
        if ($LASTEXITCODE -ne 0) {
            throw "Creating the CI virtual environment failed with exit code $LASTEXITCODE."
        }
    }
    $pythonPath = if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        Join-Path $VenvDir 'Scripts\python.exe'
    } else {
        Join-Path (Join-Path $VenvDir 'bin') 'python'
    }
    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
        throw "The CI virtual environment is incomplete: $pythonPath"
    }
    $venvVersion = & $pythonPath -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($LASTEXITCODE -ne 0 -or $venvVersion -ne $version) {
        throw "The CI virtual environment must use Python $version."
    }
    & $pythonPath -m pip install -e $toolingRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Installing CI tooling failed with exit code $LASTEXITCODE."
    }
    Write-Host "CI virtual environment ready: $VenvDir"
}
