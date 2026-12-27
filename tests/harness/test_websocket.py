import json
import time
import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess
from harness.wsclient import OP_BINARY, OP_CLOSE, OP_PONG, OP_TEXT, WsClient


class WebSocketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, log_level=1).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def ws(self):
        ws = WsClient(self.srv.port, timeout=5)
        self.addCleanup(ws.close)
        return ws

    def mq(self):
        c = MqClient(self.srv.port, timeout=5)
        self.addCleanup(c.close)
        return c

    def test_ping_control_frame(self):
        ws = self.ws()
        ws.ping(b"hello")
        fin, op, payload = ws.recv_frame(timeout=3)
        self.assertEqual(op, OP_PONG)
        self.assertEqual(payload, b"hello")
        # the connection must survive a control frame
        ws.send_text('{"action":"ping"}')
        reply = json.loads(ws.recv_text(timeout=3))
        self.assertTrue(reply["ok"])

    def test_json_actions(self):
        ws = self.ws()
        ws.send_text('{"action":"declare_queue","queue":"ws-a","durable":false}')
        self.assertTrue(json.loads(ws.recv_text())["ok"])
        ws.send_text('{"action":"subscribe","queue":"ws-a"}')
        self.assertTrue(json.loads(ws.recv_text())["ok"])
        ws.send_text('{"action":"publish","exchange":"","routing_key":"ws-a","payload":"ws-hello"}')
        self.assertTrue(json.loads(ws.recv_text())["ok"])
        delivery = json.loads(ws.recv_text(timeout=3))
        self.assertEqual(delivery["type"], "deliver")
        self.assertEqual(delivery["payload"], "ws-hello")
        ws.send_text('{"action":"ack","tag":%d}' % delivery["tag"])
        self.assertTrue(json.loads(ws.recv_text())["ok"])
        ws.send_text('{"action":"list_queues"}')
        queues = json.loads(ws.recv_text())
        self.assertTrue(any(q["name"] == "ws-a" for q in queues))
        ws.send_text('{"action":"stats"}')
        stats = json.loads(ws.recv_text())
        self.assertIn("queues", stats)

    def test_large_text_frames(self):
        ws = self.ws()
        ws.send_text('{"action":"declare_queue","queue":"ws-big","durable":false}')
        ws.recv_text()
        payload = "p" * 70000
        ws.send_text(json.dumps({"action": "publish", "exchange": "", "routing_key": "ws-big", "payload": payload}))
        reply = json.loads(ws.recv_text(timeout=5))
        self.assertTrue(reply["ok"])
        ws.send_text('{"action":"ping"}')
        self.assertTrue(json.loads(ws.recv_text())["ok"])

    def test_fragmented_message_known_limitation(self):
        # Aegis 0.9.0's non-blocking WebSocket receive does not reassemble a
        # fragmented message across reads. The server must survive it either way.
        ws = self.ws()
        ws.send_fragments(['{"action":', '"ping"}'])
        try:
            ws.recv_text(timeout=1)
        except Exception:
            pass
        ws.close()
        healthy = self.ws()
        healthy.send_text('{"action":"ping"}')
        self.assertTrue(json.loads(healthy.recv_text(timeout=3))["ok"])

    def test_invalid_json(self):
        ws = self.ws()
        ws.send_text("not json")
        reply = json.loads(ws.recv_text())
        self.assertFalse(reply["ok"])
        ws.send_text('{"action":"nope"}')
        reply = json.loads(ws.recv_text())
        self.assertFalse(reply["ok"])

    def test_ack_without_tag_does_not_crash(self):
        ws = self.ws()
        ws.send_text('{"action":"ack"}')
        reply = json.loads(ws.recv_text())
        self.assertFalse(reply["ok"])
        ws.send_text('{"action":"ping"}')
        self.assertTrue(json.loads(ws.recv_text())["ok"])

    def test_binary_frame_tolerated(self):
        ws = self.ws()
        ws.send_frame(OP_BINARY, b"\x00\x01\x02")
        ws.send_text('{"action":"ping"}')
        self.assertTrue(json.loads(ws.recv_text(timeout=3))["ok"])

    def test_two_sessions(self):
        a = self.ws()
        b = self.ws()
        a.send_text('{"action":"declare_queue","queue":"ws-two","durable":false}')
        a.recv_text()
        a.send_text('{"action":"subscribe","queue":"ws-two"}')
        a.recv_text()
        b.send_text('{"action":"publish","exchange":"","routing_key":"ws-two","payload":"cross"}')
        b.recv_text()
        delivery = json.loads(a.recv_text(timeout=3))
        self.assertEqual(delivery["payload"], "cross")

    def test_close_handshake(self):
        ws = self.ws()
        ws.send_frame(OP_CLOSE, b"\x03\xe8")
        fin, op, payload = ws.recv_frame(timeout=3)
        self.assertEqual(op, OP_CLOSE)

    def test_ws_disconnect_requeues(self):
        ws = self.ws()
        ws.send_text('{"action":"declare_queue","queue":"ws-req","durable":false}')
        ws.recv_text()
        ws.send_text('{"action":"subscribe","queue":"ws-req"}')
        ws.recv_text()
        mq = self.mq()
        mq.send_line("PUBLISH - ws-req lost")
        mq.expect("+OK")
        delivery = json.loads(ws.recv_text(timeout=3))
        self.assertEqual(delivery["payload"], "lost")
        ws.abort()
        time.sleep(0.3)
        mq.send_line("CONSUME ws-req")
        line = mq.expect("+MSG", timeout=3)
        self.assertIn("lost", line)
