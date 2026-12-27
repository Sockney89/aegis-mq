"""Integration harness for aegis-mq.

Stdlib-only. Each test module starts one broker process on free local ports in
a temporary working directory and talks to it over real sockets.
"""

import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"


def free_port(kind=socket.SOCK_STREAM):
    s = socket.socket(socket.AF_INET, kind)
    try:
        s.bind((HOST, 0))
        return s.getsockname()[1]
    finally:
        s.close()


class ServerProcess:
    def __init__(
        self,
        binary=None,
        *,
        workdir=None,
        db_path=None,
        port=None,
        udp_port=None,
        persist=True,
        max_clients=256,
        log_level=0,
        config_toml=None,
        env_skip=(),
        env_extra=None,
        args=None,
        host=HOST,
    ):
        self.binary = str(binary or os.environ.get("AEGIS_MQ_BINARY", "aegis-mq.exe"))
        self.workdir = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="aegis-mq-harness-"))
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else self.workdir / "aegis-mq.db"
        self.host = host
        self.port = port or free_port()
        self.udp_port = udp_port or free_port(socket.SOCK_DGRAM)
        self.persist = persist
        self.max_clients = max_clients
        self.log_level = log_level
        self.config_toml = config_toml
        self.args = list(args or [])
        self.out_path = self.workdir / "server.out.log"
        self.err_path = self.workdir / "server.err.log"
        self.proc = None
        self._out = None
        self._err = None

        config_path = None
        if config_toml is not None:
            config_path = self.workdir / "aegis-mq.toml"
            config_path.write_text(config_toml, encoding="utf-8")

        env = {k: v for k, v in os.environ.items() if not k.startswith("AEGIS_MQ_")}
        env.update(
            {
                "AEGIS_MQ_HOST": host,
                "AEGIS_MQ_PORT": str(self.port),
                "AEGIS_MQ_UDP_PORT": str(self.udp_port),
                "AEGIS_MQ_DB": str(self.db_path),
                "AEGIS_MQ_PERSIST": "true" if persist else "false",
                "AEGIS_MQ_MAX_CLIENTS": str(max_clients),
                "AEGIS_MQ_LOG_LEVEL": str(log_level),
            }
        )
        for key in env_skip:
            env.pop(key, None)
        if config_path is not None:
            env["AEGIS_MQ_CONFIG"] = str(config_path)
        if env_extra:
            env.update(env_extra)
        self.env = env

    # -- process lifecycle -------------------------------------------------

    def start(self, wait_ready=True, timeout=10.0):
        self._out = open(self.out_path, "wb")
        self._err = open(self.err_path, "wb")
        cmd = [self.binary] + self.args
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(self.workdir),
            env=self.env,
            stdout=self._out,
            stderr=self._err,
        )
        if wait_ready:
            self.wait_ready(timeout)
        return self

    def wait_ready(self, timeout=10.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    "server exited early with code %s\n%s"
                    % (self.proc.returncode, self.logs())
                )
            try:
                with socket.create_connection((self.host, self.port), timeout=0.25):
                    return self
            except OSError as exc:
                last = exc
                time.sleep(0.03)
        raise RuntimeError("server did not accept on %s:%s: %s\n%s" % (self.host, self.port, last, self.logs()))

    def wait_exit(self, timeout=10.0):
        return self.proc.wait(timeout=timeout)

    def stop(self, timeout=5.0):
        if self.proc is not None and self.proc.poll() is None:
            try:
                req = urllib.request.Request(
                    "http://%s:%d/shutdown" % (self.host, self.port), method="POST"
                )
                urllib.request.urlopen(req, timeout=2).read()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=3)
        code = self.proc.returncode if self.proc is not None else None
        for handle in (self._out, self._err):
            if handle is not None:
                handle.close()
        self._out = None
        self._err = None
        return code

    def restart(self, wait_ready=True):
        self.stop()
        self.proc = None
        return self.start(wait_ready=wait_ready)

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def logs(self):
        out = self.out_path.read_text(encoding="utf-8", errors="replace") if self.out_path.exists() else ""
        err = self.err_path.read_text(encoding="utf-8", errors="replace") if self.err_path.exists() else ""
        return "--- stdout ---\n%s\n--- stderr ---\n%s" % (out, err)

    def cleanup(self):
        import shutil

        shutil.rmtree(self.workdir, ignore_errors=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        if exc_type is not None:
            print(self.logs())
        self.cleanup()
        return False
