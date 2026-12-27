import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess


class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def client(self):
        c = MqClient(self.srv.port)
        self.addCleanup(c.close)
        return c

    def test_ping(self):
        c = self.client()
        c.send_line("PING")
        c.expect("+PONG")

    def test_connect(self):
        c = self.client()
        c.send_line("CONNECT alice")
        self.assertEqual(c.expect("+OK"), "+OK alice mq=2")
        c.send_line("CONNECT")
        self.assertEqual(c.expect("+OK"), "+OK anon mq=2")

    def test_declare_publish_consume(self):
        c = self.client()
        c.send_line("DECLARE QUEUE proto-basic")
        c.expect("+OK")
        c.send_line("PUBLISH - proto-basic hello world")
        self.assertEqual(c.expect("+OK"), "+OK published 1")
        c.send_line("CONSUME proto-basic")
        line = c.expect("+MSG")
        parts = line.split(" ", 2)
        tag = parts[1]
        self.assertEqual(parts[2], "hello world")
        c.send_line("ACK %s" % tag)
        c.expect("+OK")
        c.send_line("CONSUME proto-basic")
        c.expect("+EMPTY")

    def test_nack_requeues(self):
        c = self.client()
        c.send_line("DECLARE QUEUE proto-nack")
        c.expect("+OK")
        c.send_line("PUBLISH - proto-nack again")
        c.expect("+OK")
        c.send_line("CONSUME proto-nack")
        tag = c.expect("+MSG").split(" ")[1]
        c.send_line("NACK %s" % tag)
        c.expect("+OK")
        c.send_line("CONSUME proto-nack")
        c.expect("+MSG")
        c.send_line("QUIT")
        c.expect("+BYE")

    def test_bad_tags(self):
        c = self.client()
        for cmd in ("ACK 0", "NACK 0", "ACK nope", "ACK 999999", "NACK 999999"):
            c.send_line(cmd)
            c.expect("-ERR")
        c.send_line("PING")
        c.expect("+PONG")

    def test_unknown(self):
        c = self.client()
        c.send_line("NOPE")
        self.assertEqual(c.expect("-ERR"), "-ERR unknown command")

    def test_missing_names(self):
        c = self.client()
        c.send_line("DECLARE QUEUE")
        c.expect("-ERR")
        c.send_line("DECLARE EXCHANGE")
        c.expect("-ERR")
        c.send_line("PING")
        c.expect("+PONG")

    def test_partial_line(self):
        c = self.client()
        c.send_raw("PI")
        c.send_raw("N")
        c.send_raw("G\n")
        c.expect("+PONG")

    def test_pipelined_commands(self):
        c = self.client()
        c.send_raw("PING\nPING\nPING\n")
        for _ in range(3):
            c.expect("+PONG")

    def test_crlf_and_blank_lines(self):
        c = self.client()
        c.send_raw("\r\n\r\n")
        c.send_raw("  PING  \r\n")
        c.expect("+PONG")

    def test_subscribe_live(self):
        sub = self.client()
        pub = self.client()
        sub.send_line("DECLARE QUEUE proto-live")
        sub.expect("+OK")
        sub.send_line("SUBSCRIBE proto-live")
        sub.expect("+OK")
        pub.send_line("PUBLISH - proto-live live-message")
        pub.expect("+OK")
        lines = sub.read_until(">DELIVER", timeout=3)
        self.assertIn("live-message", lines[-1])

    def test_subscribe_unknown(self):
        c = self.client()
        c.send_line("SUBSCRIBE nope-nope")
        c.expect("-ERR")

    def test_quit(self):
        c = self.client()
        c.send_line("QUIT")
        c.expect("+BYE")
        self.assertTrue(c.is_eof(timeout=2))
