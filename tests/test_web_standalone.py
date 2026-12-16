from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import urlopen
from urllib.error import HTTPError

from ventilation_core.web.server import WebUiHttpServer
from ventilation_core.web.service_status import CommandResult, ServiceStatusProvider


class StandaloneTest(unittest.TestCase):
    def test_no_ai_probe_or_summary(self):
        class Core:
            def request(self, params):
                return {"ok": False}
        probes = []
        calls = []
        with tempfile.TemporaryDirectory() as temp:
            def run(command, timeout):
                calls.append(command)
                return CommandResult(1, "", "")
            provider = ServiceStatusProvider(
                Core(), telemetry_database=Path(temp) / "missing",
                alert_database=Path(temp) / "missing", standalone=True,
                command_runner=run, service_agent_reader=lambda *_: {},
                tcp_probe=lambda h, p, timeout: probes.append((h, p)) or False,
            )
            snap = provider.get_snapshot()
        self.assertEqual(len(probes), 1)
        self.assertNotIn("ai_server", snap["network"])
        self.assertEqual(snap["ai"], {"enabled": False})
        self.assertNotIn("ai", [r["key"] for r in snap["summary"]])
        self.assertFalse(any("wvc-ai-advisory.service" in c for c in calls))

    def test_web_preserves_history_and_disables_ai(self):
        root = Path(__file__).resolve().parents[1] / "src/ventilation_core/web/static"
        server = WebUiHttpServer(("127.0.0.1", 0), None, root, standalone=True)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        def get(path):
            with urlopen(base + path, timeout=5) as response:
                return response.read().decode()
        html = get("/")
        self.assertNotIn("AI · ANALIZA SYSTEMU", html)
        self.assertIn("HISTORIA", html)
        self.assertIn('id="alertsView"', html)
        assets = get("/ai-operator-view.js")
        self.assertNotIn("wireAiDetailInteraction();", assets)
        self.assertIn((root / "history.js").read_text().strip(), assets)
        with self.assertRaises(HTTPError) as err:
            get("/api/v1/ai/advisory")
        self.assertEqual(err.exception.code, 404)
