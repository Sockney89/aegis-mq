param(
    [string]$Aegis = "aegis"
)
$ErrorActionPreference = "Stop"

& $Aegis src/protocol.aegis src/broker.aegis tests/broker_test.aegis --main Tests::main --emit-exe broker_test.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
.\broker_test.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $Aegis src/protocol.aegis tests/protocol_test.aegis --main Tests::main --emit-exe protocol_test.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
.\protocol_test.exe
exit $LASTEXITCODE
