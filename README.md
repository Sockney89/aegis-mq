# Aegis MQ

[![CI](https://github.com/Sockney89/aegis-mq/actions/workflows/ci.yml/badge.svg)](https://github.com/Sockney89/aegis-mq/actions/workflows/ci.yml)

A small message-broker showcase written in [Aegis](https://github.com/Sockney89/aegis-dist).

> **Showcase, not a clone.** Aegis MQ is **not** a mockery or reimplementation of
> RabbitMQ. It is a compact demonstration of what the Aegis language can do:
> native TCP/UDP/TLS listeners, HTTP and WebSocket handling, SQLite persistence
> through the Aegis database facade, structured configuration, and a clean
> multi-file project layout. It exists to show Aegis's capabilities, not to
> compete with production brokers.

**Built and verified with Aegis 0.9.0 on Windows and Linux (Ubuntu 24.04 under
WSL2).** The toolchain version matters: this project targets the 0.9.0 language
and standard library (prelude auto-loading, `aegis.toml` project builds, the
`Db`/`DbDriver` facade, the SQLite driver, `net.poll`, the JSON/HTTP/WebSocket
modules). Check yours with:

```sh
aegis version
```

## What it demonstrates

- A single-threaded, non-blocking TCP accept/read/write loop built on `net.poll`
- UDP discovery beacons
- Optional TLS listeners
- HTTP/1.1 management endpoints and a WebSocket JSON API
- SQLite persistence through the Aegis `Db`/`Stmt`/`Rows` facade and the
  `SqliteDriver` reference driver (SQLite amalgamation vendored)
- Typed protocol parsing with enums and exhaustive `match`
- Design-by-contract broker methods (`requires`)
- Configuration from environment variables and a TOML file, with validation
- A manifest build (`aegis.toml`), executable unit suites, and a Python
  integration harness that drives real sockets (CI on GitHub Actions)

## What changed in this refactor

This is the "aegis-mq 0.2.0" pass: the project was rewritten for Aegis 0.9.0.

### Upgrades

| Area | Before | Now |
|---|---|---|
| Toolchain | Aegis ~0.1.x, hand-listed stdlib files | Aegis 0.9.0, prelude auto-loading, `aegis build/check/run` |
| Build | Hard-coded `C:\Users\b-admin\...` paths | `aegis.toml` manifest; no machine-specific paths |
| SQLite | Bespoke `extern "C"` shim + string-built SQL | `Db`/`Stmt`/`Rows` facade + `SqliteDriver`, bound parameters |
| Networking | One blocking connection at a time | Non-blocking multiplexed loop over `net.poll` |
| Protocol | `if/else` over string tokens, ad-hoc `"ERR ..."` strings | `MqCommand` enum + exhaustive `match`, `Result`/`Option` |
| WebSocket | Received JSON, replied `OK`, ignored it | Real JSON dispatch (publish, subscribe, ack, declare, stats...) |
| HTTP | Three read-only routes | Full JSON API, publish/delete, metrics, shutdown |
| Broker | `status: Int`, list rebuilds | Stable ids, `Map`-keyed messages, contracts, `Map.remove` |
| Tests | None | Aegis unit suites + 82-test Python integration harness |

### Fixes

- **The project did not compile on Aegis 0.9.0.** `struct Server` collided with
  the prelude's HTTP `Server`, and `struct Queue` with the prelude's `Queue[T]`.
  Every application type now carries an `Mq*` name.
- Environment variables now really override the TOML file (the old loader
  applied the file last, despite the README).
- `max_clients` is actually read and enforced.
- Default-exchange bindings are no longer silently dropped.
- Message ids no longer start at 2.
- Persistence now reloads exchanges and bindings at startup, keeps message ids
  and in-flight state, maps ack/nack to the right rows, and cleans up rows when
  a queue is deleted.
- `SUBSCRIBE` now records the subscription and delivers later publishes
  (previously it only drained whatever was queued at subscribe time).
- The WebSocket endpoint no longer discards its payload.
- Dead `Client`/`outbuf` bookkeeping and the mismatched indentation in the
  connection loop are gone.
- Stale `b-admin` toolchain paths in `aegis.toml` and the build scripts are gone.
- The integration harness found and drove fixes for:
  - a split HTTP request being misdetected as line protocol when it contained a
    newline before the header terminator,
  - WebSocket control frames: ping, pong, close and binary are now dispatched by
    opcode via `Ws.recv_frame` instead of treating any empty read as a close,
  - a final command without a trailing newline being dropped at EOF,
  - an unbounded per-client output buffer (deliveries now pause at a 1 MiB
    high-water mark and a 4 MiB hard cap closes the client),
  - oversized HTTP headers (431) and malformed HTTP requests (400) falling
    through to the line parser,
  - `HEAD` responses carrying a body.

### Behaviour changes

- The line protocol was redesigned as **MQ/2** (see below). It is not
  compatible with the old ad-hoc commands.
- A bad configuration value is a startup error (exit code 2), not a silent
  fallback.
- A delivery tag **is** the message id, so ack/nack survive a restart.
- Only durable queues are persisted.
- In-flight messages are requeued when their connection closes.

## Prerequisites

- Aegis 0.9.0: <https://github.com/Sockney89/aegis-dist> (Windows x64 or Linux
  x86_64). Run `aegis version` to confirm.
- A clang-compatible C compiler for the final link step, selected with
  `AEGIS_CC`.

Windows:

```powershell
[Environment]::SetEnvironmentVariable('AEGIS_CC','C:\LLVM\bin\clang.exe','User')
```

Linux / macOS:

```sh
export AEGIS_CC=/usr/bin/clang
```

On Ubuntu without clang installed: `sudo apt install clang` (the WSL2 setup
used here already had LLVM 22 at `/usr/bin/clang-22`).

SQLite is **not** an external dependency: `vendor/sqlite3.c` (SQLite 3.50.2
amalgamation) is compiled at link time. The driver sources in
`vendor/aegis-db/` are copies of the Aegis 0.9.0 stdlib `db.aegis` and
`sqlite.aegis` (opt-in modules, not part of the prelude).

## Build

```sh
aegis build                          # reads aegis.toml
aegis vendor/aegis-db src --check     # type-check only (no C link step)
aegis run                            # build and run
```

`aegis build` emits `aegis-mq.exe` on Windows and `aegis-mq` on Linux.

`aegis check` on the manifest is not usable because the manifest also lists the
SQLite C source, and C inputs are only accepted for linking builds. Use the
directory form above for a check-only pass.

`build.ps1` / `build.sh` are thin wrappers around `aegis build`.

## Run

```powershell
.\aegis-mq.exe      # Windows
```

```sh
./aegis-mq          # Linux / macOS
```

Defaults: TCP/HTTP/WS on `0.0.0.0:5672`, TLS on `5673` when a certificate is
configured, UDP discovery on `5674`, SQLite at `aegis-mq.db`.

### Configuration

Precedence: built-in defaults, then `aegis-mq.toml`, then environment variables.

| Variable | Meaning |
|---|---|
| `AEGIS_MQ_HOST` | bind host (default `0.0.0.0`) |
| `AEGIS_MQ_PORT` | TCP/HTTP/WS port (default `5672`) |
| `AEGIS_MQ_TLS_PORT` | TLS port (default `5673`) |
| `AEGIS_MQ_TLS_CERT` / `AEGIS_MQ_TLS_KEY` | TLS material (enables the TLS listener when set) |
| `AEGIS_MQ_DB` | SQLite database path |
| `AEGIS_MQ_PERSIST` | `true`/`false` |
| `AEGIS_MQ_UDP_PORT` | UDP discovery port |
| `AEGIS_MQ_MAX_CLIENTS` | maximum simultaneous connections |
| `AEGIS_MQ_LOG_LEVEL` | 0 debug, 1 info, 2 warn, 3 error |
| `AEGIS_MQ_CONFIG` | path to a TOML config file |

Command line: `--config <path>` overrides `AEGIS_MQ_CONFIG`.

Example `aegis-mq.toml`:

```toml
host = "0.0.0.0"
port = 5672
tls_port = 5673
tls_cert = ""
tls_key = ""
db_path = "aegis-mq.db"
persist = true
udp_port = 5674
max_clients = 256
log_level = 1
```

On Windows the TLS backend is SChannel, so the server certificate must be a
PKCS#12 (`.pfx`) bundle; `tls_key` is ignored there. On POSIX pass a PEM chain
and key.

## MQ/2 line protocol

Connect with `nc`, `telnet`, or any TCP client. Commands are one per line.

```text
$ nc 127.0.0.1 5672
CONNECT alice
+OK alice mq=2
DECLARE QUEUE tasks DURABLE
+OK declared
DECLARE EXCHANGE logs fanout
+OK declared
BIND tasks logs x
+OK bound
PUBLISH logs x hello
+OK published 1
SUBSCRIBE tasks
+OK subscribed tasks
>DELIVER tasks 1 hello
ACK 1
+OK acked
```

| Command | Reply |
|---|---|
| `MQ/2` or `HELLO` | `+OK AEGIS-MQ/2` |
| `CONNECT <name>` | `+OK <name> mq=2` (`anon` when omitted) |
| `DECLARE QUEUE <name> [DURABLE]` | `+OK declared` / `+OK queue exists` |
| `DECLARE EXCHANGE <name> <direct\|fanout\|topic>` | `+OK declared` / `-ERR ...` |
| `BIND <queue> <exchange> <routing-key>` | `+OK bound` |
| `PUBLISH <exchange\|-> <routing-key> <payload...>` | `+OK published <n>` |
| `SUBSCRIBE <queue>` | `+OK subscribed <queue>`, then `>DELIVER <queue> <tag> <payload>` |
| `CONSUME <queue>` | `+MSG <tag> <payload>` or `+EMPTY` |
| `ACK <tag>` | `+OK acked` / `-ERR unknown tag` |
| `NACK <tag>` | `+OK requeued` / `-ERR unknown tag` |
| `DELETE QUEUE <name>` | `+OK deleted` / `-ERR unknown queue` |
| `LIST QUEUES` | `+QUEUES a,b,c` |
| `STATS` | `+STATS queues=... pending=... inflight=... exchanges=... bindings=... delivered=...` |
| `PING` | `+PONG` |
| `QUIT` | `+BYE` |

`-` means the default exchange, which routes directly to the queue named by the
routing key. A delivery tag is the message id; unacknowledged deliveries are
requeued when the connection closes. One subscription is kept per connection.

## HTTP management API

```sh
curl http://127.0.0.1:5672/health
curl http://127.0.0.1:5672/queues
curl http://127.0.0.1:5672/stats
curl -X POST http://127.0.0.1:5672/publish \
     -d '{"exchange":"","routing_key":"tasks","payload":"hi"}'
curl -X DELETE http://127.0.0.1:5672/queues/tasks
```

| Route | Purpose |
|---|---|
| `GET /` | API index |
| `GET /health` | liveness |
| `GET /queues` | queue list with depth and durability |
| `GET /exchanges` | exchange list with kind and binding counts |
| `GET /bindings` | flattened bindings |
| `GET /stats` | broker counters |
| `GET /metrics` | metrics-style counters (uptime, clients, delivered) |
| `POST /publish` | JSON `{exchange, routing_key, payload}` |
| `DELETE /queues/{name}` | delete a queue and its persisted rows |
| `POST /shutdown` | stop the server |
| `WS /ws` | WebSocket upgrade |

## WebSocket JSON API

```json
{"action":"publish","exchange":"","routing_key":"tasks","payload":"hi"}
{"action":"subscribe","queue":"tasks"}
{"action":"ack","tag":1}
{"action":"declare_queue","queue":"tasks","durable":true}
{"action":"list_queues"}
{"action":"stats"}
{"action":"ping"}
```

Replies are JSON objects such as `{"ok":true,"message":"published 1"}`;
deliveries arrive asynchronously as
`{"type":"deliver","queue":"tasks","tag":1,"payload":"hi"}`.

## UDP discovery

Send any datagram to port `5674`; the broker replies with
`AEGIS-MQ <host> <port>`.

## Project layout

```
aegis.toml            project manifest (sources, main)
aegis-mq.toml         runtime configuration
src/
  main.aegis          entry point, config loading, listeners
  config.aegis        defaults, TOML, environment, validation
  protocol.aegis      MQ/2 command enum and parser
  broker.aegis        queues, exchanges, routing, ack/nack, contracts
  session.aegis       per-connection buffers and subscription state
  persist.aegis       Db facade + SQLite persistence
  http_api.aegis      JSON views shared by HTTP and WebSocket
  netloop.aegis       poll loop, HTTP, WebSocket, delivery
tests/
  broker_test.aegis   broker unit suite
  protocol_test.aegis parser unit suite
  harness/            Python integration harness (stdlib only)
    server.py         broker process fixture (ports, temp dir, logs)
    mqclient.py       MQ/2 line client
    wsclient.py       minimal RFC 6455 client
    httpraw.py        HTTP helpers for malformed/partial requests
    test_*.py         protocol, connections, HTTP, WebSocket, UDP,
                      persistence, config, robustness, soak, TLS
    run.py            discovery + options
.github/workflows/
  ci.yml              build, unit suites, harness on windows-latest + ubuntu-latest
vendor/
  aegis-db/           db.aegis + sqlite.aegis from Aegis 0.9.0
  sqlite3.c/.h        SQLite 3.50.2 amalgamation
build.ps1 / build.sh  wrappers around `aegis build`
test.ps1 / test.sh    build and run the unit suites
```

## Tests

### Aegis unit suites

```powershell
.\test.ps1
```

```sh
./test.sh
```

These compile and run `tests/broker_test.aegis` and
`tests/protocol_test.aegis`. The broker suite covers
declare/publish/consume/ack/nack, fanout, topic matching (`*` and `#`),
deletion, and stats. The protocol suite covers every command shape, defaults,
and malformed arguments.

### Integration harness

A stdlib-only Python 3 harness that starts the real broker on free local ports
and drives it over TCP, UDP and WebSocket sockets:

```sh
python tests/harness/run.py                  # full matrix (82 tests)
python tests/harness/run.py --soak           # + 15s mixed load, ping latency
python tests/harness/run.py --tls-pfx c.pfx  # + TLS (opt-in)
python tests/harness/run.py -k WebSocket -v  # filter
```

On Linux use `python3` instead of `python`. On Windows this runs from
PowerShell; for the Linux build run the same command inside WSL from the
mounted repo (`cd /mnt/d/dev/opencode/aegis-mq`).

It builds the server with `aegis build` when the binary is missing
(`--no-build` disables that). Coverage:

- **Connections**: 20 concurrent clients, stalled partial lines, max_clients,
  abrupt RSTs, half-close, 100-connection churn, idle clients, slow readers,
  1 MiB runaway-line cap, 900 KiB payloads, 2 000 pipelined commands, final
  line at EOF, in-flight requeue on disconnect, restart on the same port.
- **HTTP**: every route, publish/delete, 400/404/431, partial requests, HEAD,
  one request per connection, 1 MiB body cap, concurrent HTTP + MQ.
- **WebSocket**: handshake accept, ping/pong, text frames up to 70 KB,
  fragmentation, binary tolerance, JSON actions and deliveries, two sessions,
  close handshake, disconnect requeue.
- **Protocol, UDP, persistence, config, robustness** (random byte fuzzing,
  malformed HTTP, 50 malformed connections, 100k tokens, NUL boundary), plus
  optional soak and TLS suites.

The harness needs no third-party packages. TLS is skipped unless a PKCS#12
bundle is supplied (SChannel on Windows), and soak is skipped unless `--soak`
is passed. CI runs the unit suites and the full non-soak harness on both
`windows-latest` and `ubuntu-latest`.

## Architecture notes

- **One process, one thread, many clients.** The listener and connections are
  non-blocking; `net.poll` decides who is readable/writable each tick. Slow
  clients keep their own buffers and never block the accept loop.
- **Messages are keyed by id.** Each queue is a `Map[Int, MqMessage]`, so ack,
  nack, and removal are direct operations. The delivery tag equals the id.
- **Persistence mirrors the broker.** Queue, exchange, binding, and message rows
  are written through the `Db` facade with bound parameters; on startup the
  broker is rebuilt from them. Only durable queues are stored.
- **Two codegen limits in 0.9.0 are worked around deliberately:** enum-typed
  struct fields and a nested handle-bearing struct inside `MqServer` hit LLVM
  verification errors, so structs store scalar representations (`Int`/`Str`/
  `Bool`) and enum values are reconstructed for local `match` dispatch. The
  comments in `session.aegis` and `broker.aegis` point at this.

## Limitations

- Single process, no clustering, no replication.
- No authentication or authorization.
- Durability is best-effort: SQLite writes are synchronous per operation but
  there is no fsync/policy tuning or crash-recovery journal beyond SQLite's own.
- One subscription per connection; no prefetch/QoS controls.
- WebSocket binary frames are ignored (not dispatched), frames are capped at
  1 MiB, and fragmented client messages are not reassembled across reads by the
  0.9.0 runtime - send complete messages.
- NUL bytes truncate socket reads at the runtime boundary, so they are not
  supported inside line-protocol frames.
- Zero-length UDP datagrams are dropped by the runtime's receive path.
- No idle timeout: an idle connection holds a `max_clients` slot until it
  closes.
- Slow consumers are throttled at a 1 MiB output high-water mark; a client that
  exceeds the 4 MiB hard cap is disconnected.
- HTTP keep-alive is not implemented: one request per connection.
- TLS on Windows needs a `.pfx`; the key file is POSIX-only.

## License

See the Aegis distribution license at https://github.com/Sockney89/aegis-dist.
