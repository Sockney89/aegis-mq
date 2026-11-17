# Aegis MQ

A small message-broker showcase written in [Aegis](https://github.com/Sockney89/aegis-dist).

> **Showcase, not a clone.** Aegis MQ is **not** a mockery or reimplementation of
> RabbitMQ. It is a compact demonstration of what the Aegis language can do:
> native TCP/UDP/TLS listeners, HTTP and WebSocket handling, SQLite persistence
> via FFI, structured configuration, and a clean multi-file project layout. It
> exists to show Aegis's capabilities, not to compete with production brokers.

## What it demonstrates

- Blocking and non-blocking TCP accept loops with timeouts
- UDP discovery beacons
- Optional TLS listeners
- HTTP/1.1 management endpoints and WebSocket upgrade
- SQLite persistence through an `extern "C"` shim
- Configuration from environment variables and a TOML file
- Cross-platform build scripts (Windows / POSIX)

## Prerequisites

Install Aegis from the official distribution:

- https://github.com/Sockney89/aegis-dist

Follow the install instructions there (Windows PowerShell installer or Linux
`install.sh`), then install a clang-compatible C compiler and point
`AEGIS_CC` at it, e.g.

```powershell
[Environment]::SetEnvironmentVariable('AEGIS_CC','C:\LLVM\bin\clang.exe','User')
```

```sh
export AEGIS_CC=/usr/bin/clang
```

## Build

Windows:

```powershell
.\build.ps1
```

Linux / macOS:

```sh
chmod +x build.sh
./build.sh
```

Both produce `aegis-mq.exe` (or `aegis-mq` on POSIX).

## Run

```sh
./aegis-mq.exe
```

Default listener: `0.0.0.0:5672`, UDP discovery on `5674`, SQLite file
`aegis-mq.db`.

### Configuration

Environment variables override `aegis-mq.toml`:

| Variable | Meaning |
|---|---|
| `AEGIS_MQ_HOST` | bind host (default `0.0.0.0`) |
| `AEGIS_MQ_PORT` | TCP/HTTP/WS port (default `5672`) |
| `AEGIS_MQ_TLS_PORT` | TLS port (default `5673`) |
| `AEGIS_MQ_TLS_CERT` / `AEGIS_MQ_TLS_KEY` | TLS material (enables TLS listener when set) |
| `AEGIS_MQ_DB` | SQLite database path |
| `AEGIS_MQ_PERSIST` | `true`/`false` |
| `AEGIS_MQ_UDP_PORT` | UDP discovery port |
| `AEGIS_MQ_CONFIG` | path to a TOML config file |

Example `aegis-mq.toml`:

```toml
host = "0.0.0.0"
port = 5672
tls_port = 5673
db_path = "aegis-mq.db"
persist = true
udp_port = 5674
```

## Usage examples

### TCP protocol

Connect and create a durable queue, publish, subscribe:

```text
$ nc 127.0.0.1 5672
CONNECT alice
OK alice
DECLARE_QUEUE tasks durable
OK
PUBLISH  tasks hello world
OK published 1
SUBSCRIBE tasks
OK subscribed tasks
DELIVER tasks 2|hello world
```

### HTTP management

```sh
curl http://127.0.0.1:5672/health
curl http://127.0.0.1:5672/queues
curl http://127.0.0.1:5672/stats
```

### WebSocket (JSON)

```json
{"action":"publish","exchange":"","routing_key":"tasks","payload":"hi"}
{"action":"subscribe","queue":"tasks"}
{"action":"list_queues"}
```

### UDP discovery

Send any datagram to port `5674`; the broker replies with
`AEGIS-MQ <host> <port>`.

## Project layout

```
src/
  main.aegis      entry point, config loading
  broker.aegis    queues, exchanges, routing, ack/nack
  persist.aegis   SQLite FFI persistence
  config.aegis    env + TOML configuration
  netloop.aegis   TCP/HTTP/WS/UDP/TLS event loop
helper/
  sqlite_shim.c   cross-platform SQLite dynamic loader
```

## License

See the Aegis distribution license at https://github.com/Sockney89/aegis-dist.
