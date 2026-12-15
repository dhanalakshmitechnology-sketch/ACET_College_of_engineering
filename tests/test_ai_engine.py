"""Tests for the AI Predictive Anomaly Detector and Self-Healing Reasoning Agent."""

import sys
from pathlib import Path
import pytest

AI_ROOT = str(Path(__file__).resolve().parent.parent / "ai-engine")
for mod_name in [k for k in list(sys.modules) if k == "app" or k.startswith("app.")]:
    sys.modules.pop(mod_name, None)
if AI_ROOT in sys.path:
    sys.path.remove(AI_ROOT)
sys.path.insert(0, AI_ROOT)

from app.anomaly_detector import TimeSeriesAnomalyDetector
from app.llm_agent import ReasoningAgent
from app.prometheus_scraper import ClusterMetricsSnapshot


def test_nominal_cluster_stays_noop():
    detector = TimeSeriesAnomalyDetector(window_size=15)
    snap = ClusterMetricsSnapshot(
        rps=4.0,
        p95_latency_ms=42.0,
        avg_cpu_utilization=0.18,
        avg_mem_utilization=0.25,
        error_rate_5xx=0.0,
        up_nodes=["backend-1", "backend-2", "backend-3"],
        down_nodes=[],
        per_node_cpu={"backend-1": 0.17, "backend-2": 0.19, "backend-3": 0.18},
    )
    report = detector.evaluate(snap)
    assert report.anomaly_score < 0.25
    assert not report.is_saturated
    assert not report.has_down_nodes
    assert report.severity == "INFO"


@pytest.mark.asyncio
async def test_cpu_saturation_triggers_scale_out():
    detector = TimeSeriesAnomalyDetector(window_size=15)
    agent = ReasoningAgent()

    snap = ClusterMetricsSnapshot(
        rps=95.0,
        p95_latency_ms=520.0,
        avg_cpu_utilization=0.88,
        avg_mem_utilization=0.72,
        error_rate_5xx=0.0,
        up_nodes=["backend-1", "backend-2", "backend-3"],
        down_nodes=[],
        per_node_cpu={"backend-1": 0.89, "backend-2": 0.87, "backend-3": 0.88},
    )
    report = detector.evaluate(snap)
    assert report.is_saturated
    assert report.anomaly_score >= 0.6

    decision = await agent.diagnose_and_decide(snap, report, active_node_count=3)
    assert decision.recommended_action == "SCALE_OUT"
    assert decision.llm_provider == "heuristic"


@pytest.mark.asyncio
async def test_down_node_triggers_heal_node():
    detector = TimeSeriesAnomalyDetector(window_size=15)
    agent = ReasoningAgent()

    snap = ClusterMetricsSnapshot(
        rps=40.0,
        p95_latency_ms=110.0,
        avg_cpu_utilization=0.35,
        avg_mem_utilization=0.40,
        error_rate_5xx=0.01,
        up_nodes=["backend-1", "backend-3"],
        down_nodes=["backend-2"],
        per_node_cpu={"backend-1": 0.36, "backend-3": 0.34},
    )
    report = detector.evaluate(snap)
    assert report.has_down_nodes
    assert report.severity == "CRITICAL"

    decision = await agent.diagnose_and_decide(snap, report, active_node_count=2)
    assert decision.recommended_action == "HEAL_NODE"
    assert "backend-2" in decision.root_cause_analysis


@pytest.mark.asyncio
async def test_traffic_surge_trend_forecasts_higher_rps():
    detector = TimeSeriesAnomalyDetector(window_size=20)
    agent = ReasoningAgent()

    for rps in [5.0, 10.0, 18.0, 28.0, 42.0, 60.0]:
        snap = ClusterMetricsSnapshot(
            rps=rps,
            p95_latency_ms=120.0,
            avg_cpu_utilization=0.45,
            avg_mem_utilization=0.40,
            up_nodes=["backend-1", "backend-2", "backend-3"],
            per_node_cpu={"backend-1": 0.45, "backend-2": 0.45, "backend-3": 0.45},
        )
        report = detector.evaluate(snap)

    assert report.rps_slope > 2.0
    assert report.predicted_rps > snap.rps
    assert report.is_surge_predicted
    decision = await agent.diagnose_and_decide(snap, report, active_node_count=3)
    assert decision.recommended_action == "SCALE_OUT"


@pytest.mark.asyncio
async def test_post_spike_stabilization_triggers_scale_in():
    detector = TimeSeriesAnomalyDetector(window_size=15)
    agent = ReasoningAgent()

    snap = ClusterMetricsSnapshot(
        rps=3.2,
        p95_latency_ms=35.0,
        avg_cpu_utilization=0.14,
        avg_mem_utilization=0.22,
        up_nodes=["backend-1", "backend-2", "backend-3", "backend-4"],
        per_node_cpu={
            "backend-1": 0.14,
            "backend-2": 0.14,
            "backend-3": 0.14,
            "backend-4": 0.14,
        },
    )
    report = detector.evaluate(snap)
    decision = await agent.diagnose_and_decide(snap, report, active_node_count=4)
    assert decision.recommended_action == "SCALE_IN"
