import socket
import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess


class UdpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def udp(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        self.addCleanup(s.close)
        return s

    def recv_reply(self, s):
        data, addr = s.recvfrom(4096)
        return data.decode("utf-8", "replace")

    def test_discovery(self):
        s = self.udp()
        s.sendto(b"who is there", ("127.0.0.1", self.srv.udp_port))
        reply = self.recv_reply(s)
        self.assertTrue(reply.startswith("AEGIS-MQ "))
        self.assertIn(str(self.srv.port), reply)

    def test_repeated_datagrams(self):
        s = self.udp()
        for i in range(50):
            s.sendto(("probe %d" % i).encode(), ("127.0.0.1", self.srv.udp_port))
            reply = self.recv_reply(s)
            self.assertTrue(reply.startswith("AEGIS-MQ "))

    def test_zero_length_datagram_known_limitation(self):
        # The runtime's udp_recvfrom reports an empty packet for a zero-length
        # datagram, which is indistinguishable from "no data"; it is dropped.
        s = self.udp()
        s.sendto(b"", ("127.0.0.1", self.srv.udp_port))
        with self.assertRaises(socket.timeout):
            self.recv_reply(s)
        # the server is still healthy for normal datagrams
        s.sendto(b"after-empty", ("127.0.0.1", self.srv.udp_port))
        self.assertTrue(self.recv_reply(s).startswith("AEGIS-MQ "))

    def test_udp_and_tcp_coexist(self):
        s = self.udp()
        c = MqClient(self.srv.port, timeout=5)
        self.addCleanup(c.close)
        for _ in range(5):
            s.sendto(b"ping", ("127.0.0.1", self.srv.udp_port))
            self.assertTrue(self.recv_reply(s).startswith("AEGIS-MQ "))
            c.send_line("PING")
            c.expect("+PONG")
