#!/usr/bin/env bash
set -euo pipefail
AEGIS="${AEGIS:-aegis}"

"$AEGIS" src/protocol.aegis src/broker.aegis tests/broker_test.aegis --main Tests::main --emit-exe broker_test
./broker_test

"$AEGIS" src/protocol.aegis tests/protocol_test.aegis --main Tests::main --emit-exe protocol_test
./protocol_test
