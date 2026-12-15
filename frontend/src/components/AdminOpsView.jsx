import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bot,
  Cpu,
  Database,
  Flame,
  Gauge,
  Network,
  Server,
  Zap,
} from 'lucide-react';
import { api } from '../api';

function MiniSparkChart({ series, color, label, unit = '' }) {
  const width = 320;
  const height = 84;
  const maxVal = Math.max(1, ...series.map((v) => v || 0));
  const points =
    series.length > 1
      ? series
          .map((val, idx) => {
            const x = (idx / (series.length - 1)) * width;
            const y = height - 8 - ((val || 0) / maxVal) * (height - 16);
            return `${x.toFixed(1)},${y.toFixed(1)}`;
          })
          .join(' ')
      : `0,${height - 8} ${width},${height - 8}`;

  const latest = series.length ? series[series.length - 1] : 0;

  return (
    <div className="bg-slate-950/70 border border-slate-800/80 rounded-xl p-3.5">
      <div className="flex items-center justify-between text-xs mb-2">
        <span className="text-slate-400 font-medium">{label}</span>
        <span className="font-mono font-semibold text-slate-100">
          {typeof latest === 'number' ? latest.toFixed(1) : latest}
          {unit}
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-20 overflow-visible">
        <polyline
          fill="none"
          stroke={color}
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={points}
        />
      </svg>
    </div>
  );
}

export default function AdminOpsView({ onTelemetrySync, onNodeResponse }) {
  const [telemetry, setTelemetry] = useState(null);
  const [history, setHistory] = useState({
    rps: [],
    predictedRps: [],
    cpuPct: [],
    latencyMs: [],
  });
  const [spikeBusy, setSpikeBusy] = useState(false);
  const [spikeStatus, setSpikeStatus] = useState('');

  const fetchTelemetry = async () => {
    try {
      const res = await api.getDashboardTelemetry();
      const data = res.data;
      setTelemetry(data);
      if (res.backendNode) onNodeResponse(res.backendNode);
      if (data.load_balancer?.nodes) {
        onTelemetrySync(data.load_balancer.nodes);
      }
      setHistory((prev) => ({
        rps: [...prev.rps.slice(-24), data.cluster?.rps || 0],
        predictedRps: [
          ...prev.predictedRps.slice(-24),
          data.ai_engine?.predicted_rps || data.cluster?.rps || 0,
        ],
        cpuPct: [
          ...prev.cpuPct.slice(-24),
          (data.cluster?.avg_cpu_utilization || 0) * 100,
        ],
        latencyMs: [...prev.latencyMs.slice(-24), data.cluster?.p95_latency_ms || 0],
      }));
    } catch (err) {
      console.error('Telemetry fetch failed:', err);
    }
  };

  useEffect(() => {
    fetchTelemetry();
    const interval = setInterval(fetchTelemetry, 3000);
    return () => clearInterval(interval);
  }, []);

  const handleInjectSpike = async () => {
    setSpikeBusy(true);
    setSpikeStatus('');
    try {
      const res = await api.triggerWorkloadSpike({
        duration_seconds: 35,
        cpu_target: 0.88,
        memory_mb: 64,
      });
      setSpikeStatus(
        `Synthetic exam-day spike injected on ${res.data.target_node} (88% CPU for 35s). Watch AI Engine auto-scale!`
      );
      await fetchTelemetry();
    } catch (err) {
      setSpikeStatus(`Spike injection error: ${err.message}`);
    } finally {
      setSpikeBusy(false);
    }
  };

  if (!telemetry) {
    return (
      <div className="rounded-2xl bg-slate-900/70 border border-slate-800 p-10 text-center text-sm text-slate-400">
        Connecting to ACET-CloudScale Prometheus, Nginx LB & AI Telemetry streams...
      </div>
    );
  }

  const { cluster, load_balancer: lb, ai_engine: ai, redis_cache: redis, ai_events, audit_logs } =
    telemetry;

  const anomalyScore = ai?.anomaly_score ?? 0;

  return (
    <div className="space-y-6">
      {/* Top KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Live Throughput</span>
            <Activity className="w-4 h-4 text-sky-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white font-mono">
            {cluster.rps} <span className="text-xs font-normal text-slate-400">RPS</span>
          </div>
          <div className="mt-1 text-[11px] text-sky-400">
            60s AI Forecast: {ai?.predicted_rps ?? cluster.rps} RPS
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Active Replicas</span>
            <Server className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white font-mono">
            {lb.healthy_nodes}/{lb.total_nodes}
          </div>
          <div className="mt-1 text-[11px] text-emerald-400">
            Algorithm: {lb.algorithm}
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>P95 Latency</span>
            <Gauge className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white font-mono">
            {cluster.p95_latency_ms} <span className="text-xs font-normal text-slate-400">ms</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            5xx Error Rate: {(cluster.error_rate_5xx * 100).toFixed(2)}%
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Cluster CPU / RAM</span>
            <Cpu className="w-4 h-4 text-amber-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white font-mono">
            {(cluster.avg_cpu_utilization * 100).toFixed(1)}%
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            RAM Saturation: {(cluster.avg_mem_utilization * 100).toFixed(1)}%
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>AI Anomaly Score</span>
            <Bot className="w-4 h-4 text-purple-400" />
          </div>
          <div
            className={`mt-2 text-2xl font-bold font-mono ${
              anomalyScore >= 0.7
                ? 'text-rose-400'
                : anomalyScore >= 0.4
                  ? 'text-amber-400'
                  : 'text-emerald-400'
            }`}
          >
            {anomalyScore.toFixed(2)}
          </div>
          <div className="mt-1 text-[11px] text-purple-300">
            Engine: {ai?.llm_provider || (ai?.llm_enabled ? 'gemini' : 'heuristic')}
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Redis & Labs</span>
            <Database className="w-4 h-4 text-cyan-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white font-mono">
            {cluster.active_labs}
          </div>
          <div className="mt-1 text-[11px] text-cyan-300">
            Redis: {redis.connected ? `${redis.total_keys} keys` : 'offline'}
          </div>
        </div>
      </div>

      {/* Live Telemetry Sparklines */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-sm font-semibold text-white">
              Real-Time Prometheus & AI Forecast Streams
            </h3>
            <p className="text-xs text-slate-400">
              3-second live sampling window across load-balanced FastAPI replicas
            </p>
          </div>
          <button
            onClick={handleInjectSpike}
            disabled={spikeBusy}
            className="inline-flex items-center gap-2 rounded-xl bg-amber-600 hover:bg-amber-500 disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-white transition"
          >
            <Flame className="w-4 h-4" />
            {spikeBusy ? 'Injecting Spike...' : 'Simulate Exam-Day CPU Spike'}
          </button>
        </div>

        {spikeStatus && (
          <div className="mb-4 rounded-xl bg-amber-950/50 border border-amber-700/60 px-3.5 py-2 text-xs text-amber-200">
            {spikeStatus}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          <MiniSparkChart series={history.rps} color="#38bdf8" label="Cluster RPS" unit=" r/s" />
          <MiniSparkChart
            series={history.predictedRps}
            color="#c084fc"
            label="AI 60s Predicted RPS"
            unit=" r/s"
          />
          <MiniSparkChart
            series={history.cpuPct}
            color="#fbbf24"
            label="Avg CPU Saturation"
            unit="%"
          />
          <MiniSparkChart
            series={history.latencyMs}
            color="#34d399"
            label="P95 Latency"
            unit="ms"
          />
        </div>
      </div>

      {/* Load Balancer Routing Weights + AI Root Cause Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Network className="w-4 h-4 text-sky-400" /> Nginx Layer-7 Upstream Routing Table
            </h3>
            <span className="text-xs px-2.5 py-1 rounded-full bg-slate-800 text-slate-300 font-mono">
              {lb.algorithm} · active health probes
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="pb-2.5">Backend Node</th>
                  <th className="pb-2.5">Health</th>
                  <th className="pb-2.5">LB Weight</th>
                  <th className="pb-2.5">CPU</th>
                  <th className="pb-2.5">Memory</th>
                  <th className="pb-2.5 text-right">Node RPS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {lb.nodes.map((node) => (
                  <tr key={node.node_id} className="hover:bg-slate-800/30">
                    <td className="py-3 font-mono font-semibold text-slate-100">
                      {node.node_id}
                      <span className="block text-[10px] font-normal text-slate-500">
                        {node.address}
                      </span>
                    </td>
                    <td className="py-3">
                      <span
                        className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          node.healthy
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-rose-500/20 text-rose-300'
                        }`}
                      >
                        <span
                          className={`w-1.5 h-1.5 rounded-full ${
                            node.healthy ? 'bg-emerald-400' : 'bg-rose-400'
                          }`}
                        />
                        {node.healthy ? 'HEALTHY' : 'DOWN'}
                      </span>
                    </td>
                    <td className="py-3">
                      <div className="flex items-center gap-2">
                        <div className="w-20 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-sky-400"
                            style={{ width: `${Math.min(100, (node.weight || 1) * 10)}%` }}
                          />
                        </div>
                        <span className="font-mono text-slate-200">{node.weight}</span>
                      </div>
                    </td>
                    <td className="py-3 font-mono text-slate-200">
                      {(node.cpu_utilization * 100).toFixed(1)}%
                    </td>
                    <td className="py-3 font-mono text-slate-200">
                      {(node.memory_utilization * 100).toFixed(1)}%
                    </td>
                    <td className="py-3 text-right font-mono text-sky-300">{node.rps}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* AI Reasoning Box */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between space-y-4">
          <div>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                <Bot className="w-4 h-4 text-purple-400" /> AI Autonomous Reasoning
              </h3>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-purple-500/15 text-purple-300">
                {ai?.last_action || 'NOOP'}
              </span>
            </div>
            <div className="rounded-xl bg-slate-950 border border-slate-800 p-3.5 text-xs text-slate-300 leading-relaxed">
              {ai?.last_rca || 'Waiting for Prometheus 10-second telemetry cycle...'}
            </div>
          </div>

          <div className="space-y-2 text-xs border-t border-slate-800 pt-3">
            <div className="flex justify-between text-slate-400">
              <span>Orchestration Target</span>
              <span className="font-mono text-slate-200">
                {ai?.orchestration_mode || 'docker'}
              </span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Gemini LLM Status</span>
              <span className="font-mono text-slate-200">
                {ai?.llm_enabled ? `Enabled (${ai.llm_model})` : 'Heuristic Fallback'}
              </span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Last Cycle</span>
              <span className="font-mono text-slate-200">
                {ai?.last_cycle_at ? new Date(ai.last_cycle_at).toLocaleTimeString() : 'Pending'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* AI Predictions & Auto-Remediation Audit Logs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
            <Zap className="w-4 h-4 text-purple-400" /> AI Anomaly & Forecast Decision Log
          </h3>
          <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
            {ai_events.length === 0 ? (
              <div className="text-xs text-slate-500 py-6 text-center">
                AI engine telemetry records will appear here after the first 10s cycle.
              </div>
            ) : (
              ai_events.map((ev) => (
                <div
                  key={ev.event_id}
                  className="rounded-xl bg-slate-950/70 border border-slate-800/80 p-3 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-purple-300">
                      {ev.executed_action} (score: {ev.anomaly_score.toFixed(2)})
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {new Date(ev.created_at).toLocaleTimeString()} · {ev.llm_provider}
                    </span>
                  </div>
                  <p className="text-slate-300 leading-relaxed">{ev.root_cause_analysis}</p>
                  <div className="text-[11px] text-slate-500 font-mono">
                    RPS: {ev.current_rps} → Pred: {ev.predicted_rps} · CPU:{' '}
                    {(ev.avg_cpu_utilization * 100).toFixed(0)}% · P95: {ev.p95_latency_ms}ms ·
                    Nodes: {ev.active_nodes}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-400" /> Auto-Remediation & Audit Log
          </h3>
          <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
            {audit_logs.length === 0 ? (
              <div className="text-xs text-slate-500 py-6 text-center">
                No audit log events recorded yet.
              </div>
            ) : (
              audit_logs.map((log) => (
                <div
                  key={log.event_id}
                  className="rounded-xl bg-slate-950/70 border border-slate-800/80 p-3 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                          log.severity === 'CRITICAL'
                            ? 'bg-rose-500/20 text-rose-300'
                            : log.severity === 'WARNING'
                              ? 'bg-amber-500/20 text-amber-300'
                              : 'bg-sky-500/20 text-sky-300'
                        }`}
                      >
                        {log.severity}
                      </span>
                      <span className="font-mono font-semibold text-slate-200">{log.action}</span>
                    </div>
                    <span className="text-[11px] text-slate-500">
                      {new Date(log.created_at).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="text-slate-300">{log.summary}</p>
                  <div className="text-[11px] text-slate-500 font-mono">
                    Source: {log.source} {log.target_node ? `· Target: ${log.target_node}` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
