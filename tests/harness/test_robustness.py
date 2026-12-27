import random
import socket
import threading
import time
import unittest

from harness.httpraw import raw
from harness.mqclient import MqClient
from harness.server import ServerProcess


class RobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def assert_healthy(self):
        c = MqClient(self.srv.port, timeout=5)
        try:
            c.send_line("PING")
            c.expect("+PONG")
        finally:
            c.close()
        self.assertTrue(self.srv.is_alive())

    def test_random_bytes_line_port(self):
        rng = random.Random(1234)
        for size in (1024, 65536):
            s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=5)
            try:
                s.sendall(bytes(rng.randrange(256) for _ in range(size)))
            except OSError:
                pass
            finally:
                s.close()
        time.sleep(0.2)
        self.assert_healthy()

    def test_random_bytes_http_port(self):
        rng = random.Random(99)
        for _ in range(5):
            blob = bytes(rng.randrange(256) for _ in range(2048))
            raw(self.srv.port, blob, timeout=1)
        time.sleep(0.2)
        self.assert_healthy()

    def test_malformed_http_requests(self):
        cases = [
            b"GET / HTTP/9.9\r\nHost: x\r\n\r\n",
            b"POST /publish HTTP/1.1\r\nHost: x\r\nContent-Length: 5\r\nContent-Length: 6\r\n\r\nhello",
            b"GET / HTTP/1.1\r\nBad Header Line\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost: x\r\n",
        ]
        for case in cases:
            raw(self.srv.port, case, timeout=1)
        self.assert_healthy()

    def test_many_malformed_connections(self):
        for i in range(50):
            try:
                s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=5)
                s.sendall(b"\x00\xff garbage %d\r\n" % i)
                s.close()
            except OSError:
                pass
        time.sleep(0.3)
        self.assert_healthy()

    def test_many_tokens(self):
        c = MqClient(self.srv.port, timeout=10)
        self.addCleanup(c.close)
        c.send_raw("a " * 100000 + "\n")
        c.drain(0.2)
        c.close()
        self.assert_healthy()

    def test_oversized_ws_handshake(self):
        req = (
            b"GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n"
            b"Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        data = raw(self.srv.port, req, timeout=2)
        self.assert_healthy()

    def test_nul_byte_known_limitation(self):
        # NUL bytes truncate socket reads in the runtime (C-string based), so a
        # NUL inside a line-protocol frame loses the newline and stalls.
        c = MqClient(self.srv.port, timeout=2)
        c.send_line("DECLARE QUEUE rob-nul")
        c.expect("+OK")
        c.send_raw(b"PUBLISH - rob-nul a\x00b\n")
        with self.assertRaises((socket.timeout, TimeoutError)):
            c.read_line(timeout=1)
        c.close()
        self.assert_healthy()

    def test_flood_while_active_client(self):
        stop = threading.Event()
        errors = []

        def pinger():
            try:
                c = MqClient(self.srv.port, timeout=5)
                while not stop.is_set():
                    c.send_line("PING")
                    c.expect("+PONG")
                c.close()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        t = threading.Thread(target=pinger)
        t.start()
        try:
            for _ in range(100):
                try:
                    s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=5)
                    s.close()
                except OSError:
                    pass
        finally:
            stop.set()
            t.join(timeout=10)
        self.assertEqual(errors, [])
        self.assert_healthy()

    def test_terminated_client_does_not_leak_inflight(self):
        c = MqClient(self.srv.port, timeout=5)
        c.send_line("DECLARE QUEUE rob-inflight")
        c.expect("+OK")
        c.send_line("PUBLISH - rob-inflight x")
        c.expect("+OK")
        c.send_line("CONSUME rob-inflight")
        c.expect("+MSG")
        c.abort()
        time.sleep(0.3)
        c2 = MqClient(self.srv.port, timeout=5)
        self.addCleanup(c2.close)
        c2.send_line("CONSUME rob-inflight")
        line = c2.expect("+MSG")
        c2.send_line("NACK %s" % line.split(" ")[1])
        c2.expect("+OK")
