from dataclasses import dataclass
import json
from typing import Dict
import httpx

from app.anomaly_detector import AnomalyReport
from app.config import settings
from app.logging_config import logger
from app.prometheus_scraper import ClusterMetricsSnapshot


@dataclass
class AIDecision:
    recommended_action: str  # NOOP | SCALE_OUT | SCALE_IN | HEAL_NODE | REBALANCE_WEIGHTS
    root_cause_analysis: str
    llm_provider: str  # gemini | heuristic


class ReasoningAgent:
    """
    Hybrid AI reasoning agent:
    - Uses Google Gemini API when GEMINI_API_KEY is configured and anomalies/scaling events occur.
    - Falls back seamlessly to a deterministic SRE heuristic analyzer.
    """

    async def diagnose_and_decide(
        self,
        snap: ClusterMetricsSnapshot,
        report: AnomalyReport,
        active_node_count: int,
    ) -> AIDecision:
        # Fast-path deterministic check for routine healthy idle cycles to avoid unnecessary LLM calls
        if (
            not report.has_down_nodes
            and not report.is_saturated
            and not report.is_surge_predicted
            and report.anomaly_score < 0.25
        ):
            if (
                active_node_count > 3
                and snap.avg_cpu_utilization < 0.30
                and snap.rps < 8.0
                and snap.p95_latency_ms < 150.0
            ):
                return AIDecision(
                    recommended_action="SCALE_IN",
                    root_cause_analysis=(
                        f"Post-spike stabilization confirmed across {active_node_count} nodes "
                        f"(avg CPU {snap.avg_cpu_utilization * 100:.1f}%, RPS {snap.rps:.1f}). "
                        "Recommending graceful drain and scale-in to conserve campus compute capacity."
                    ),
                    llm_provider="heuristic",
                )
            return AIDecision(
                recommended_action="NOOP",
                root_cause_analysis=(
                    f"Cluster nominal across {active_node_count} active backend replicas "
                    f"(RPS {snap.rps:.1f}, P95 {snap.p95_latency_ms:.1f}ms, CPU {snap.avg_cpu_utilization * 100:.1f}%)."
                ),
                llm_provider="heuristic",
            )

        # If GEMINI_API_KEY is configured, invoke Gemini for deep Root-Cause Analysis
        if settings.gemini_api_key.strip():
            gemini_decision = await self._call_gemini(snap, report, active_node_count)
            if gemini_decision is not None:
                return gemini_decision

        return self._heuristic_decision(snap, report, active_node_count)

    async def _call_gemini(
        self,
        snap: ClusterMetricsSnapshot,
        report: AnomalyReport,
        active_node_count: int,
    ) -> AIDecision | None:
        prompt = (
            "You are the autonomous SRE controller for ACET-CloudScale at Akshaya College of Engineering and Technology.\n"
            "Analyze the telemetry snapshot and return ONLY valid JSON with keys: "
            '"recommended_action" (one of: NOOP, SCALE_OUT, SCALE_IN, HEAL_NODE, REBALANCE_WEIGHTS) '
            'and "root_cause_analysis" (2 concise technical sentences explaining root cause and action).\n\n'
            f"Telemetry:\n{json.dumps({'active_nodes': active_node_count, 'min_replicas': settings.min_replicas, 'max_replicas': settings.max_replicas, 'rps': snap.rps, 'predicted_rps_60s': report.predicted_rps, 'p95_latency_ms': snap.p95_latency_ms, 'avg_cpu': snap.avg_cpu_utilization, 'avg_mem': snap.avg_mem_utilization, 'error_rate_5xx': snap.error_rate_5xx, 'down_nodes': snap.down_nodes, 'per_node_cpu': snap.per_node_cpu, 'anomaly_score': report.anomaly_score, 'signals': report.signals}, indent=2)}"
        )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key.strip()}"
        )
        body: Dict = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.15,
                "maxOutputTokens": 250,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, json=body, timeout=8.0)
                resp.raise_for_status()
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
                action = str(parsed.get("recommended_action", "NOOP")).upper()
                if action not in {"NOOP", "SCALE_OUT", "SCALE_IN", "HEAL_NODE", "REBALANCE_WEIGHTS"}:
                    action = "NOOP"
                rca = str(parsed.get("root_cause_analysis", "")).strip()
                if rca:
                    return AIDecision(
                        recommended_action=action,
                        root_cause_analysis=rca,
                        llm_provider="gemini",
                    )
        except Exception as exc:
            logger.warning("Gemini API reasoning fallback triggered", extra={"error": str(exc)})
        return None

    def _heuristic_decision(
        self,
        snap: ClusterMetricsSnapshot,
        report: AnomalyReport,
        active_node_count: int,
    ) -> AIDecision:
        if report.has_down_nodes:
            return AIDecision(
                recommended_action="HEAL_NODE",
                root_cause_analysis=(
                    f"Node health probe failure detected on {', '.join(snap.down_nodes)} while serving "
                    f"{snap.rps:.1f} RPS. Initiating autonomous container recovery and Nginx pool resync."
                ),
                llm_provider="heuristic",
            )

        if (report.is_saturated or report.is_surge_predicted) and active_node_count < settings.max_replicas:
            reasons = "; ".join(report.signals) or "High workload trajectory"
            return AIDecision(
                recommended_action="SCALE_OUT",
                root_cause_analysis=(
                    f"Predictive/reactive threshold breach ({reasons}). Scaling backend pool from "
                    f"{active_node_count} to {active_node_count + 1} replicas and rebalancing Nginx weights."
                ),
                llm_provider="heuristic",
            )

        # Check CPU skew across nodes for dynamic weight rebalancing
        if len(snap.per_node_cpu) >= 2:
            max_cpu = max(snap.per_node_cpu.values())
            min_cpu = min(snap.per_node_cpu.values())
            if (max_cpu - min_cpu) > 0.25:
                return AIDecision(
                    recommended_action="REBALANCE_WEIGHTS",
                    root_cause_analysis=(
                        f"Cross-node CPU skew detected (max={max_cpu * 100:.1f}%, min={min_cpu * 100:.1f}%). "
                        "Adjusting Nginx upstream routing weights inversely to node CPU saturation."
                    ),
                    llm_provider="heuristic",
                )

        return AIDecision(
            recommended_action="NOOP",
            root_cause_analysis=(
                f"Anomaly score {report.anomaly_score:.2f} observed ({'; '.join(report.signals) or 'transient jitter'}); "
                "monitoring within safety bounds."
            ),
            llm_provider="heuristic",
        )
