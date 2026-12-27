import os
import socket
import ssl
import unittest

from harness.server import ServerProcess, free_port

PFX = os.environ.get("AEGIS_MQ_TEST_PFX")


@unittest.skipUnless(PFX, "TLS is opt-in: pass --tls-pfx cert.pfx")
class TlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tls_port = free_port()
        cls.srv = ServerProcess(
            persist=False,
            log_level=1,
            env_extra={
                "AEGIS_MQ_TLS_PORT": str(tls_port),
                "AEGIS_MQ_TLS_CERT": PFX,
                "AEGIS_MQ_TLS_KEY": "",
            },
        ).start()
        cls.tls_port = tls_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def tls_socket(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection(("127.0.0.1", self.tls_port), timeout=5)
        return ctx.wrap_socket(raw)

    def test_ping_over_tls(self):
        sock = self.tls_socket()
        try:
            sock.sendall(b"PING\n")
            data = sock.recv(4096)
            self.assertIn(b"+PONG", data)
        finally:
            sock.close()

    def test_publish_consume_over_tls(self):
        sock = self.tls_socket()
        try:
            sock.sendall(b"DECLARE QUEUE tls-q\n")
            sock.recv(4096)
            sock.sendall(b"PUBLISH - tls-q hello-tls\n")
            sock.recv(4096)
            sock.sendall(b"CONSUME tls-q\n")
            data = sock.recv(4096)
            self.assertIn(b"hello-tls", data)
        finally:
            sock.close()
