"""HTTP helpers: http.client for normal calls, raw sockets for malformed ones."""

import http.client
import socket


def request(port, method, path, body=None, headers=None, timeout=3.0, host="127.0.0.1"):
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, dict(resp.getheaders()), data
    finally:
        conn.close()


def raw(port, data, timeout=2.0, host="127.0.0.1", read_all=True):
    """Send raw bytes and return everything received until EOF/timeout."""
    s = socket.create_connection((host, port), timeout=timeout)
    s.settimeout(timeout)
    try:
        if isinstance(data, str):
            data = data.encode("latin-1")
        try:
            s.sendall(data)
        except (BrokenPipeError, ConnectionResetError):
            pass
        chunks = []
        while True:
            try:
                chunk = s.recv(65536)
            except (socket.timeout, ConnectionResetError, OSError):
                break
            if not chunk:
                break
            chunks.append(chunk)
            if not read_all:
                break
        return b"".join(chunks)
    finally:
        s.close()


def parse_status(raw_response):
    first = raw_response.split(b"\r\n", 1)[0]
    parts = first.split(b" ")
    if len(parts) >= 2:
        try:
            return int(parts[1])
        except ValueError:
            return 0
    return 0
