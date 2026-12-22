param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string]$ReadyFile,
    [ValidateRange(1, 300)][int]$LifetimeSeconds = 180
)

$ErrorActionPreference = 'Stop'
$stream = $null
try {
    $stream = [System.IO.File]::Open(
        $Path,
        [System.IO.FileMode]::Open,
        [System.IO.FileAccess]::Read,
        [System.IO.FileShare]::Read
    )
    [System.IO.File]::WriteAllText($ReadyFile, [string]$PID)
    Start-Sleep -Seconds $LifetimeSeconds
}
finally {
    if ($null -ne $stream) { $stream.Dispose() }
    if (Test-Path -LiteralPath $ReadyFile) {
        Remove-Item -LiteralPath $ReadyFile -Force
    }
}
