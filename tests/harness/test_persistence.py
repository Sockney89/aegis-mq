import json
import unittest

from harness.httpraw import request
from harness.mqclient import MqClient
from harness.server import ServerProcess


class PersistenceTests(unittest.TestCase):
    def make(self):
        srv = ServerProcess(persist=True, log_level=1).start()
        self.addCleanup(srv.cleanup)
        self.addCleanup(srv.stop)
        return srv

    def mq(self, srv):
        c = MqClient(srv.port, timeout=5)
        self.addCleanup(c.close)
        return c

    def queues(self, srv):
        status, headers, body = request(srv.port, "GET", "/queues")
        self.assertEqual(status, 200)
        return json.loads(body)

    def pending(self, srv, name):
        for q in self.queues(srv):
            if q["name"] == name:
                return q["pending"]
        return -1

    def restart(self, srv):
        srv.restart()
        return srv

    def test_durable_messages_survive_restart(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-durable DURABLE")
        c.expect("+OK")
        c.send_line("PUBLISH - p-durable one")
        c.expect("+OK")
        c.send_line("PUBLISH - p-durable two")
        c.expect("+OK")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-durable"), 2)
        c = self.mq(srv)
        c.send_line("CONSUME p-durable")
        c.expect("+MSG")

    def test_nondurable_not_persisted(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-volatile")
        c.expect("+OK")
        c.send_line("PUBLISH - p-volatile transient")
        c.expect("+OK")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-volatile"), -1)

    def test_exchange_and_binding_reload(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-bound DURABLE")
        c.expect("+OK")
        c.send_line("DECLARE EXCHANGE p-events topic")
        c.expect("+OK")
        c.send_line("BIND p-bound p-events order.#")
        c.expect("+OK")
        c.close()
        self.restart(srv)
        c = self.mq(srv)
        c.send_line("PUBLISH p-events order.created after-restart")
        c.expect("+OK")
        c.send_line("CONSUME p-bound")
        line = c.expect("+MSG")
        self.assertIn("after-restart", line)

    def test_ack_and_nack_survive_restart(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-ack DURABLE")
        c.expect("+OK")
        c.send_line("PUBLISH - p-ack first")
        c.expect("+OK")
        c.send_line("PUBLISH - p-ack second")
        c.expect("+OK")
        c.send_line("CONSUME p-ack")
        tag1 = c.expect("+MSG").split(" ")[1]
        c.send_line("CONSUME p-ack")
        tag2 = c.expect("+MSG").split(" ")[1]
        c.send_line("ACK %s" % tag1)
        c.expect("+OK")
        c.send_line("NACK %s" % tag2)
        c.expect("+OK")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-ack"), 1)

    def test_inflight_reset_on_restart(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-inflight DURABLE")
        c.expect("+OK")
        c.send_line("PUBLISH - p-inflight stuck")
        c.expect("+OK")
        c.send_line("CONSUME p-inflight")
        c.expect("+MSG")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-inflight"), 1)
        c = self.mq(srv)
        c.send_line("CONSUME p-inflight")
        self.assertIn("stuck", c.expect("+MSG"))

    def test_delete_queue_clears_rows(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-delete DURABLE")
        c.expect("+OK")
        c.send_line("PUBLISH - p-delete gone")
        c.expect("+OK")
        c.send_line("DELETE QUEUE p-delete")
        c.expect("+OK")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-delete"), -1)

    def test_many_messages_reload(self):
        srv = self.make()
        c = self.mq(srv)
        c.send_line("DECLARE QUEUE p-many DURABLE")
        c.expect("+OK")
        for i in range(200):
            c.send_line("PUBLISH - p-many msg-%d" % i)
            c.expect("+OK")
        c.close()
        self.restart(srv)
        self.assertEqual(self.pending(srv, "p-many"), 200)

    def test_unopenable_db_disables_persistence(self):
        srv = ServerProcess(persist=True, log_level=1)
        srv.db_path = srv.workdir  # a directory cannot be opened as SQLite
        srv.env["AEGIS_MQ_DB"] = str(srv.db_path)
        srv.start()
        try:
            c = MqClient(srv.port, timeout=5)
            c.send_line("DECLARE QUEUE p-nodb")
            c.expect("+OK")
            c.send_line("PUBLISH - p-nodb memory-only")
            c.expect("+OK")
            c.send_line("CONSUME p-nodb")
            c.expect("+MSG")
            c.close()
            self.assertTrue(srv.is_alive())
        finally:
            srv.stop()
            srv.cleanup()
