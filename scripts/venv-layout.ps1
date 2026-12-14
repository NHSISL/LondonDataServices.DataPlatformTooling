function Get-VenvLayout {
    param([Parameter(Mandatory = $true)][string]$VenvDir)

    $onWindows = [System.IO.Path]::DirectorySeparatorChar -eq '\'
    $bin = Join-Path $VenvDir $(if ($onWindows) { 'Scripts' } else { 'bin' })
    $suffix = if ($onWindows) { '.exe' } else { '' }
    [pscustomobject]@{
        Bin      = $bin
        Suffix   = $suffix
        Python   = Join-Path $bin "python$suffix"
        Dbt      = Join-Path $bin "dbt$suffix"
        Activate = Join-Path $bin 'Activate.ps1'
    }
}
