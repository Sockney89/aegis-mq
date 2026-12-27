import socket
import threading
import time
import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess


class ConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, max_clients=64, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def client(self):
        c = MqClient(self.srv.port, timeout=5)
        self.addCleanup(c.close)
        return c

    # -- multiplexing / fairness ------------------------------------------

    def test_many_clients_concurrent(self):
        errors = []
        lock = threading.Lock()

        def worker(i):
            try:
                c = MqClient(self.srv.port, timeout=5)
                try:
                    for _ in range(20):
                        c.send_line("PING")
                        c.expect("+PONG")
                finally:
                    c.close()
            except Exception as exc:  # noqa: BLE001 - reported below
                with lock:
                    errors.append((i, exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertTrue(self.srv.is_alive())

    def test_stalled_partial_does_not_block_others(self):
        stalled = self.client()
        stalled.send_raw("DECLARE QUEUE half-open")
        other = self.client()
        start = time.monotonic()
        for _ in range(10):
            other.send_line("PING")
            other.expect("+PONG")
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 2.0)
        stalled.send_raw("\n")
        stalled.expect("+OK")

    def test_idle_connection_stays_usable(self):
        idle = self.client()
        time.sleep(1.0)
        idle.send_line("PING")
        idle.expect("+PONG")

    def test_connection_churn(self):
        for _ in range(100):
            c = MqClient(self.srv.port, timeout=5)
            c.send_line("PING")
            c.expect("+PONG")
            c.close()
        c = self.client()
        c.send_line("PING")
        c.expect("+PONG")
        self.assertTrue(self.srv.is_alive())

    def test_abrupt_closes_do_not_kill_server(self):
        for _ in range(20):
            c = MqClient(self.srv.port, timeout=5)
            c.send_line("PING")
            c.abort()
        time.sleep(0.2)
        c = self.client()
        c.send_line("PING")
        c.expect("+PONG")
        self.assertTrue(self.srv.is_alive())

    # -- limits ------------------------------------------------------------

    def test_max_clients(self):
        srv = ServerProcess(persist=False, max_clients=3, log_level=1).start()
        try:
            held = []
            for _ in range(3):
                c = MqClient(srv.port, timeout=5)
                c.send_line("PING")
                c.expect("+PONG")
                held.append(c)
            extra = MqClient(srv.port, timeout=5)
            self.assertTrue(extra.is_eof(timeout=3), "over-limit connection should be closed")
            extra.close()
            # one slot is freed
            held[0].close()
            deadline = time.time() + 3
            worked = False
            while time.time() < deadline and not worked:
                try:
                    c = MqClient(srv.port, timeout=5)
                    c.send_line("PING")
                    c.expect("+PONG")
                    c.close()
                    worked = True
                except Exception:
                    time.sleep(0.05)
            self.assertTrue(worked, "a freed slot should be reusable")
            for c in held[1:]:
                c.close()
        finally:
            srv.stop()
            srv.cleanup()

    def test_buffer_cap_closes_runaway_line(self):
        c = self.client()
        c.send_raw("x" * (1024 * 1024 + 4096))
        self.assertTrue(c.is_eof(timeout=5), "oversized unterminated line should be closed")
        other = self.client()
        other.send_line("PING")
        other.expect("+PONG")

    # -- framing / sizes ---------------------------------------------------

    def test_large_payload_roundtrip(self):
        c = self.client()
        payload = "y" * (900 * 1024)
        c.send_line("DECLARE QUEUE conn-big")
        c.expect("+OK")
        c.send_line("PUBLISH - conn-big " + payload)
        c.expect("+OK")
        c.send_line("CONSUME conn-big")
        line = c.expect("+MSG", timeout=5)
        parts = line.split(" ", 2)
        self.assertEqual(parts[2], payload)

    def test_many_commands_one_connection(self):
        c = self.client()
        n = 2000
        c.send_raw("PING\n" * n)
        for _ in range(n):
            c.expect("+PONG", timeout=10)

    def test_final_line_without_newline(self):
        c = self.client()
        c.send_raw("PING")
        c.half_close()
        try:
            c.expect("+PONG", timeout=2)
        except (EOFError, socket.timeout):
            self.fail("a final command without a trailing newline was dropped")
        self.assertTrue(c.is_eof(timeout=2))

    def test_half_close(self):
        c = self.client()
        c.send_line("PING")
        c.half_close()
        c.expect("+PONG")
        self.assertTrue(c.is_eof(timeout=2))

    # -- delivery / ack ----------------------------------------------------

    def test_abrupt_disconnect_requeues_inflight(self):
        c = MqClient(self.srv.port, timeout=5)
        c.send_line("DECLARE QUEUE conn-requeue")
        c.expect("+OK")
        c.send_line("PUBLISH - conn-requeue payload-1")
        c.expect("+OK")
        c.send_line("CONSUME conn-requeue")
        c.expect("+MSG")
        c.abort()
        time.sleep(0.3)
        c2 = self.client()
        c2.send_line("CONSUME conn-requeue")
        line = c2.expect("+MSG")
        self.assertIn("payload-1", line)
        c2.send_line("NACK %s" % line.split(" ")[1])
        c2.expect("+OK")

    def test_slow_reader_does_not_block_others(self):
        sub = MqClient(self.srv.port, timeout=10)
        self.addCleanup(sub.close)
        sub.send_line("DECLARE QUEUE conn-slow")
        sub.expect("+OK")
        sub.send_line("SUBSCRIBE conn-slow")
        sub.expect("+OK")
        pub = MqClient(self.srv.port, timeout=10)
        self.addCleanup(pub.close)
        body = "z" * 4096
        total = 500
        for _ in range(total):
            pub.send_line("PUBLISH - conn-slow " + body)
            pub.expect("+OK")
        # the subscriber is not reading yet; others must still be served
        other = self.client()
        start = time.monotonic()
        for _ in range(5):
            other.send_line("PING")
            other.expect("+PONG")
        self.assertLess(time.monotonic() - start, 2.0)
        # now drain; deliveries may be throttled, so keep draining with ticks
        seen = 0
        deadline = time.time() + 20
        while seen < total and time.time() < deadline:
            try:
                line = sub.read_line(timeout=1)
            except socket.timeout:
                continue
            except EOFError:
                break
            if line.startswith(">DELIVER"):
                seen += 1
        self.assertEqual(seen, total)


class RestartTests(unittest.TestCase):
    def test_restart_on_same_port(self):
        srv = ServerProcess(persist=False, log_level=1).start()
        port = srv.port
        srv.stop()
        srv.proc = None
        try:
            srv.start()
            c = MqClient(srv.port, timeout=5)
            c.send_line("PING")
            c.expect("+PONG")
            c.close()
        finally:
            srv.stop()
            srv.cleanup()
