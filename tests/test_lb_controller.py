"""Tests for Nginx Load Balancer UpstreamManager (100% stdlib, pytest & unittest compatible)."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

LB_CONTROLLER_PATH = Path(__file__).resolve().parent.parent / "load-balancer" / "lb_controller.py"
spec = importlib.util.spec_from_file_location("lb_controller", LB_CONTROLLER_PATH)
lb_controller = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(lb_controller)


class TestUpstreamManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = lb_controller.UPSTREAM_INC_PATH
        lb_controller.UPSTREAM_INC_PATH = str(Path(self._tmp.name) / "upstream_nodes.inc")

    def tearDown(self) -> None:
        lb_controller.UPSTREAM_INC_PATH = self._orig_path
        self._tmp.cleanup()

    def test_initial_upstream_rendering_and_status(self) -> None:
        mgr = lb_controller.UpstreamManager(["backend-1:8000", "backend-2:8000", "backend-3:8000"])
        status = mgr.get_status()

        self.assertEqual(status["algorithm"], "least_conn")
        self.assertEqual(status["total_count"], 3)
        self.assertEqual(status["healthy_count"], 3)

        rendered = Path(lb_controller.UPSTREAM_INC_PATH).read_text(encoding="utf-8")
        self.assertIn("server backend-1:8000 weight=1 max_fails=2 fail_timeout=4s;", rendered)
        self.assertIn("server backend-2:8000 weight=1 max_fails=2 fail_timeout=4s;", rendered)
        self.assertIn("server backend-3:8000 weight=1 max_fails=2 fail_timeout=4s;", rendered)

    def test_unhealthy_node_excluded_from_rendered_upstream(self) -> None:
        mgr = lb_controller.UpstreamManager(["backend-1:8000", "backend-2:8000"])
        mgr._nodes["backend-2:8000"]["healthy"] = False
        rendered = mgr._render_upstream_conf()

        self.assertIn("server backend-1:8000", rendered)
        self.assertNotIn("server backend-2:8000", rendered)

    def test_prometheus_metrics_output(self) -> None:
        mgr = lb_controller.UpstreamManager(["backend-1:8000", "backend-2:8000"])
        metrics_text = mgr.get_prometheus_metrics()

        self.assertIn("acet_lb_healthy_upstreams 2", metrics_text)
        self.assertIn("acet_lb_total_upstreams 2", metrics_text)
        self.assertIn('acet_lb_upstream_health{upstream="backend-1:8000"} 1', metrics_text)


if __name__ == "__main__":
    unittest.main()
