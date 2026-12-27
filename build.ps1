param(
    [string]$Aegis = "aegis"
)
$ErrorActionPreference = "Stop"
& $Aegis build
exit $LASTEXITCODE
