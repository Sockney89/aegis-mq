"""Buffered MQ/2 line-protocol client used by the harness."""

import socket
import struct


class MqClient:
    def __init__(self, port, host="127.0.0.1", timeout=2.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buf = b""

    # -- raw io ------------------------------------------------------------

    def send_raw(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8", "surrogateescape")
        self.sock.sendall(data)

    def send_line(self, line):
        self.send_raw(line + "\n")

    def _fill(self):
        chunk = self.sock.recv(65536)
        if not chunk:
            raise EOFError("connection closed")
        self.buf += chunk

    def read_line(self, timeout=None):
        old = self.sock.gettimeout()
        if timeout is not None:
            self.sock.settimeout(timeout)
        try:
            while b"\n" not in self.buf:
                self._fill()
        finally:
            if timeout is not None:
                self.sock.settimeout(old)
        line, self.buf = self.buf.split(b"\n", 1)
        return line.rstrip(b"\r").decode("utf-8", "surrogateescape")

    def expect(self, prefix, timeout=None):
        line = self.read_line(timeout)
        if not line.startswith(prefix):
            raise AssertionError("expected %r, got %r" % (prefix, line))
        return line

    def read_until(self, prefix, timeout=2.0):
        lines = []
        deadline = _now() + timeout
        while True:
            remaining = max(0.01, deadline - _now())
            line = self.read_line(timeout=remaining)
            lines.append(line)
            if line.startswith(prefix):
                return lines
            if _now() > deadline:
                raise AssertionError("never saw %r, got %r" % (prefix, lines))

    def drain(self, seconds=0.15):
        old = self.sock.gettimeout()
        self.sock.settimeout(seconds)
        chunks = [self.buf]
        try:
            while True:
                chunk = self.sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        except socket.timeout:
            pass
        finally:
            self.sock.settimeout(old)
        data = b"".join(chunks)
        self.buf = b""
        return data.decode("utf-8", "surrogateescape")

    def is_eof(self, timeout=2.0):
        self.sock.settimeout(timeout)
        try:
            return self.sock.recv(1) == b""
        except socket.timeout:
            return False
        except OSError:
            return True

    # -- lifecycle ---------------------------------------------------------

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def abort(self):
        """Abrupt RST close (SO_LINGER 0)."""
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.sock.close()

    def half_close(self):
        self.sock.shutdown(socket.SHUT_WR)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def _now():
    import time

    return time.monotonic()
