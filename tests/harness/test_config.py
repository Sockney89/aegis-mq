import socket
import unittest

from harness.mqclient import MqClient
from harness.server import ServerProcess, free_port


class ConfigTests(unittest.TestCase):
    def test_env_overrides_toml(self):
        port_file = free_port()
        port_env = free_port()
        srv = ServerProcess(
            persist=False,
            config_toml="port = %d\n" % port_file,
            env_skip=("AEGIS_MQ_PORT",),
            env_extra={"AEGIS_MQ_PORT": str(port_env)},
            port=port_env,
        ).start()
        try:
            c = MqClient(port_env, timeout=5)
            c.send_line("PING")
            c.expect("+PONG")
            c.close()
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", port_file), timeout=0.3).close()
        finally:
            srv.stop()
            srv.cleanup()

    def test_cli_config_overrides_env(self):
        port_env_file = free_port()
        port_cli_file = free_port()
        srv = ServerProcess(
            persist=False,
            env_skip=("AEGIS_MQ_PORT",),
            port=port_cli_file,
        )
        file_env = srv.workdir / "env.toml"
        file_cli = srv.workdir / "cli.toml"
        file_env.write_text("port = %d\n" % port_env_file, encoding="utf-8")
        file_cli.write_text("port = %d\n" % port_cli_file, encoding="utf-8")
        srv.env["AEGIS_MQ_CONFIG"] = str(file_env)
        srv.args = ["--config", str(file_cli)]
        srv.start()
        try:
            c = MqClient(port_cli_file, timeout=5)
            c.send_line("PING")
            c.expect("+PONG")
            c.close()
        finally:
            srv.stop()
            srv.cleanup()

    def _expect_exit(self, srv, code):
        srv.start(wait_ready=False)
        actual = srv.wait_exit(timeout=10)
        logs = srv.logs()
        srv.stop()
        srv.cleanup()
        self.assertEqual(actual, code, logs)
        return logs

    def test_invalid_port_exits_2(self):
        logs = self._expect_exit(ServerProcess(port=70000, persist=False), 2)
        self.assertIn("invalid port", logs)

    def test_invalid_max_clients_exits_2(self):
        logs = self._expect_exit(ServerProcess(max_clients=0, persist=False), 2)
        self.assertIn("max_clients", logs)

    def test_persist_false_creates_no_db(self):
        srv = ServerProcess(persist=False).start()
        try:
            self.assertFalse(srv.db_path.exists())
            c = MqClient(srv.port, timeout=5)
            c.send_line("DECLARE QUEUE cfg-mem DURABLE")
            c.expect("+OK")
            c.send_line("PUBLISH - cfg-mem x")
            c.expect("+OK")
            c.send_line("CONSUME cfg-mem")
            c.expect("+MSG")
            c.close()
        finally:
            srv.stop()
            srv.cleanup()
