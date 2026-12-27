import json
import socket
import time
import unittest

from harness.httpraw import parse_status, raw, request
from harness.mqclient import MqClient
from harness.server import ServerProcess


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def mq(self):
        c = MqClient(self.srv.port, timeout=5)
        self.addCleanup(c.close)
        return c

    def test_root_and_health(self):
        status, headers, body = request(self.srv.port, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ok")
        status, headers, body = request(self.srv.port, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"HTTP API", body)

    def test_queues_exchanges_bindings(self):
        c = self.mq()
        c.send_line("DECLARE QUEUE http-q")
        c.expect("+OK")
        c.send_line("DECLARE EXCHANGE http-x topic")
        c.expect("+OK")
        c.send_line("BIND http-q http-x a.*")
        c.expect("+OK")

        status, headers, body = request(self.srv.port, "GET", "/queues")
        self.assertEqual(status, 200)
        queues = json.loads(body)
        names = [q["name"] for q in queues]
        self.assertIn("http-q", names)
        entry = [q for q in queues if q["name"] == "http-q"][0]
        self.assertIn("pending", entry)
        self.assertIn("durable", entry)

        status, headers, body = request(self.srv.port, "GET", "/exchanges")
        self.assertEqual(status, 200)
        exchanges = json.loads(body)
        self.assertIn("http-x", [e["name"] for e in exchanges])

        status, headers, body = request(self.srv.port, "GET", "/bindings")
        self.assertEqual(status, 200)
        bindings = json.loads(body)
        self.assertTrue(any(b["queue"] == "http-q" and b["routing_key"] == "a.*" for b in bindings))

    def test_stats_and_metrics(self):
        status, headers, body = request(self.srv.port, "GET", "/stats")
        self.assertEqual(status, 200)
        stats = json.loads(body)
        for key in ("queues", "pending", "inflight", "exchanges", "bindings", "delivered"):
            self.assertIn(key, stats)
        status, headers, body = request(self.srv.port, "GET", "/metrics")
        self.assertEqual(status, 200)
        metrics = json.loads(body)
        self.assertIn("mq_uptime_ms", metrics)
        self.assertIn("mq_clients", metrics)

    def test_publish_and_consume(self):
        c = self.mq()
        c.send_line("DECLARE QUEUE http-pub")
        c.expect("+OK")
        body = json.dumps({"exchange": "", "routing_key": "http-pub", "payload": "via-http"})
        status, headers, resp = request(self.srv.port, "POST", "/publish", body=body)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(resp)["ok"])
        c.send_line("CONSUME http-pub")
        line = c.expect("+MSG")
        self.assertIn("via-http", line)

    def test_delete_queue(self):
        c = self.mq()
        c.send_line("DECLARE QUEUE http-del")
        c.expect("+OK")
        status, headers, body = request(self.srv.port, "DELETE", "/queues/http-del")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])
        status, headers, body = request(self.srv.port, "DELETE", "/queues/http-del")
        self.assertEqual(status, 404)

    def test_404(self):
        status, headers, body = request(self.srv.port, "GET", "/definitely-not-here")
        self.assertEqual(status, 404)

    def test_bad_json_400(self):
        status, headers, body = request(self.srv.port, "POST", "/publish", body="{")
        self.assertEqual(status, 400)

    def test_partial_request(self):
        s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=5)
        try:
            s.sendall(b"GET /heal")
            time.sleep(0.1)
            s.sendall(b"th HTTP/1.1\r\nHost: x\r\n\r\n")
            data = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
        finally:
            s.close()
        self.assertEqual(parse_status(data), 200)
        self.assertIn(b"ok", data)

    def test_oversized_header_431(self):
        req = b"GET / HTTP/1.1\r\nHost: x\r\nX-Big: " + b"a" * 20000 + b"\r\n\r\n"
        data = raw(self.srv.port, req)
        self.assertEqual(parse_status(data), 431)

    def test_conflicting_content_length_400(self):
        req = (
            b"POST /publish HTTP/1.1\r\nHost: x\r\n"
            b"Content-Length: 5\r\nContent-Length: 6\r\n\r\nhello"
        )
        data = raw(self.srv.port, req)
        self.assertEqual(parse_status(data), 400)

    def test_one_request_per_connection(self):
        req = b"GET /health HTTP/1.1\r\nHost: x\r\n\r\nGET /health HTTP/1.1\r\nHost: x\r\n\r\n"
        data = raw(self.srv.port, req)
        self.assertEqual(data.count(b"HTTP/1.1 200"), 1)

    def test_head_has_no_body(self):
        data = raw(self.srv.port, b"HEAD /health HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual(parse_status(data), 200)
        head, _, body = data.partition(b"\r\n\r\n")
        self.assertEqual(body, b"")

    def test_http_and_mq_concurrently(self):
        c = self.mq()
        for _ in range(5):
            status, headers, body = request(self.srv.port, "GET", "/health")
            self.assertEqual(status, 200)
            c.send_line("PING")
            c.expect("+PONG")

    def test_large_body_closes(self):
        big = b"x" * (1024 * 1024 + 4096)
        req = b"POST /publish HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(big) + big
        data = raw(self.srv.port, req, timeout=3)
        # the 1 MiB read cap closes the connection; no HTTP response is owed
        self.assertTrue(data == b"" or parse_status(data) >= 400)
        c = self.mq()
        c.send_line("PING")
        c.expect("+PONG")


class ShutdownTests(unittest.TestCase):
    def test_shutdown_endpoint(self):
        srv = ServerProcess(persist=False, log_level=1).start()
        try:
            status, headers, body = request(srv.port, "POST", "/shutdown")
            self.assertEqual(status, 200)
            code = srv.wait_exit(timeout=10)
            self.assertEqual(code, 0)
        finally:
            srv.stop()
            srv.cleanup()
