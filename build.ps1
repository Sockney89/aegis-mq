param(
    [string]$Stdlib = "C:\Users\b-admin\AppData\Local\Aegis\stdlib",
    [string]$Compiler = "C:\Users\b-admin\AppData\Local\Aegis\bin\compiler.exe"
)
$ErrorActionPreference = "Stop"
$src = Get-ChildItem -Path "src" -Filter "*.aegis" | ForEach-Object { $_.FullName }
$cfiles = Get-ChildItem -Path "helper" -Filter "*.c" | ForEach-Object { $_.FullName }
$stdlibFiles = @(
    "net.aegis","http.aegis","mathstr.aegis","os.aegis","toml.aegis","platform.aegis",
    "strbuf.aegis","path.aegis","json.aegis","encoding.aegis","time.aegis"
) | ForEach-Object { Join-Path $Stdlib $_ }
$args = $src + $cfiles + $stdlibFiles + @("--stdlib", $Stdlib, "--main", "App::main", "--emit-exe", "aegis-mq.exe")
& $Compiler @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Built aegis-mq.exe"
