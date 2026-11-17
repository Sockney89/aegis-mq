#!/usr/bin/env bash
set -euo pipefail
STDLIB="${AEGIS_STDLIB:-$HOME/.aegis/stdlib}"
COMPILER="${AEGIS_COMPILER:-aegis}"
$COMPILER src/main.aegis src/netloop.aegis src/broker.aegis src/persist.aegis src/config.aegis \
  helper/sqlite_shim.c \
  "$STDLIB/net.aegis" "$STDLIB/http.aegis" "$STDLIB/mathstr.aegis" "$STDLIB/os.aegis" \
  "$STDLIB/toml.aegis" "$STDLIB/platform.aegis" "$STDLIB/strbuf.aegis" "$STDLIB/path.aegis" \
  "$STDLIB/json.aegis" "$STDLIB/encoding.aegis" "$STDLIB/time.aegis" \
  --stdlib "$STDLIB" --main App::main --emit-exe aegis-mq.exe
echo "Built aegis-mq.exe"
