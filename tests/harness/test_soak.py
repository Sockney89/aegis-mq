import os
import threading
import time
import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess

SOAK = os.environ.get("AEGIS_MQ_SOAK") == "1"


@unittest.skipUnless(SOAK, "soak tests: pass --soak or set AEGIS_MQ_SOAK=1")
class SoakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ServerProcess(persist=False, max_clients=64, log_level=2).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.srv.cleanup()

    def test_mixed_load(self):
        duration = float(os.environ.get("AEGIS_MQ_SOAK_SECONDS", "15"))
        workers = int(os.environ.get("AEGIS_MQ_SOAK_WORKERS", "8"))
        errors = []
        lock = threading.Lock()
        ops = [0]

        def worker(i):
            try:
                c = MqClient(self.srv.port, timeout=10)
                qname = "soak-%d" % i
                c.send_line("DECLARE QUEUE " + qname)
                c.expect("+OK")
                n = 0
                local = 0
                deadline = time.monotonic() + duration
                while time.monotonic() < deadline:
                    c.send_line("PING")
                    c.expect("+PONG")
                    c.send_line("PUBLISH - %s body-%d" % (qname, n))
                    c.expect("+OK")
                    c.send_line("CONSUME " + qname)
                    tag = c.expect("+MSG").split(" ")[1]
                    c.send_line("ACK " + tag)
                    c.expect("+OK")
                    n += 1
                    local += 4
                c.close()
                with lock:
                    ops[0] += local
            except Exception as exc:  # noqa: BLE001
                with lock:
                    errors.append((i, exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=duration + 30)
        self.assertEqual(errors, [])
        self.assertGreater(ops[0], 0)
        self.assertTrue(self.srv.is_alive())

    def test_ping_latency(self):
        c = MqClient(self.srv.port, timeout=5)
        samples = []
        for _ in range(2000):
            start = time.perf_counter()
            c.send_line("PING")
            c.expect("+PONG")
            samples.append((time.perf_counter() - start) * 1000.0)
        c.close()
        samples.sort()
        p50 = samples[len(samples) // 2]
        p95 = samples[int(len(samples) * 0.95)]
        print("\nping latency: p50=%.2fms p95=%.2fms max=%.2fms" % (p50, p95, samples[-1]))
        self.assertLess(p95, 100.0)
