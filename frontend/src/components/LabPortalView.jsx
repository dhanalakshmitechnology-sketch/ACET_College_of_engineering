import React, { useEffect, useState } from 'react';
import {
  Cpu,
  Terminal,
  CheckCircle2,
  Play,
  Trash2,
  FileCode2,
  Server,
  ShieldCheck,
  Clock,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api';

const DEFAULT_CODE = `def dijkstra(graph, start):
    import heapq
    dist = {node: float('inf') for node in graph}
    dist[start] = 0
    pq = [(0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        for v, w in graph[u]:
            if d + w < dist[v]:
                dist[v] = d + w
                heapq.heappush(pq, (dist[v], v))
    return dist`;

export default function LabPortalView({ clusterNodes, onNodeResponse }) {
  const [catalog, setCatalog] = useState({});
  const [sessions, setSessions] = useState([]);
  const [submissions, setSubmissions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [examLoading, setExamLoading] = useState(false);
  const [banner, setBanner] = useState(null);

  const [labForm, setLabForm] = useState({
    student_id: 'ACET26CS104',
    student_name: 'Priya Dharshini',
    department: 'CSE',
    lab_type: 'python-ds',
    workload_intensity: 2,
  });

  const [examForm, setExamForm] = useState({
    exam_code: 'CS3401-MIDSEM',
    student_id: 'ACET26CS104',
    question_id: 'Q1-SHORTEST-PATH',
    language: 'python',
    code_payload: DEFAULT_CODE,
    simulate_heavy_compile: false,
  });

  const refreshData = async () => {
    try {
      const [catRes, labsRes, subRes] = await Promise.all([
        api.getCatalog(),
        api.getLabs(),
        api.getExamSubmissions(),
      ]);
      setCatalog(catRes.data.catalog || {});
      setSessions(labsRes.data.sessions || []);
      setSubmissions(subRes.data.submissions || []);
      if (labsRes.backendNode) onNodeResponse(labsRes.backendNode);
    } catch (err) {
      setBanner({ type: 'error', text: `API error: ${err.message}` });
    }
  };

  useEffect(() => {
    refreshData();
    const timer = setInterval(refreshData, 6000);
    return () => clearInterval(timer);
  }, []);

  const handleLaunchLab = async (e) => {
    e.preventDefault();
    setLoading(true);
    setBanner(null);
    try {
      const res = await api.launchLab(labForm);
      if (res.backendNode) onNodeResponse(res.backendNode);
      setBanner({
        type: 'success',
        text: `Container ${res.data.session_id} provisioned in ${res.data.provision_time_ms}ms by ${res.data.served_by_node}`,
      });
      await refreshData();
    } catch (err) {
      setBanner({ type: 'error', text: `Launch failed: ${err.message}` });
    } finally {
      setLoading(false);
    }
  };

  const handleTerminate = async (sessionId) => {
    try {
      const res = await api.terminateLab(sessionId);
      if (res.backendNode) onNodeResponse(res.backendNode);
      setBanner({ type: 'info', text: `Terminated lab container ${sessionId}` });
      await refreshData();
    } catch (err) {
      setBanner({ type: 'error', text: `Terminate failed: ${err.message}` });
    }
  };

  const handleSubmitExam = async (e) => {
    e.preventDefault();
    setExamLoading(true);
    setBanner(null);
    try {
      const res = await api.submitExam(examForm);
      if (res.backendNode) onNodeResponse(res.backendNode);
      setBanner({
        type: 'success',
        text: `Exam ${res.data.submission_id} graded (${res.data.score}/100) in ${res.data.execution_time_ms}ms on ${res.data.served_by_node}`,
      });
      await refreshData();
    } catch (err) {
      setBanner({ type: 'error', text: `Submission failed: ${err.message}` });
    } finally {
      setExamLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-sm flex items-center justify-between ${
            banner.type === 'error'
              ? 'bg-rose-950/60 border-rose-700/60 text-rose-200'
              : banner.type === 'success'
                ? 'bg-emerald-950/60 border-emerald-700/60 text-emerald-200'
                : 'bg-sky-950/60 border-sky-700/60 text-sky-200'
          }`}
        >
          <span>{banner.text}</span>
          <button
            onClick={() => setBanner(null)}
            className="text-xs opacity-70 hover:opacity-100 ml-4"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Cluster Health Status Strip */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
            <h2 className="text-sm font-semibold text-slate-200">
              Campus Compute Backend Pool Status (Zero-Downtime Layer-7 LB)
            </h2>
          </div>
          <button
            onClick={refreshData}
            className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 px-3 py-1.5 rounded-lg transition"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {clusterNodes.length === 0 ? (
            <div className="col-span-full text-xs text-slate-400">
              Discovering active backend replicas...
            </div>
          ) : (
            clusterNodes.map((n) => (
              <div
                key={n.node_id}
                className={`rounded-xl border px-3 py-2.5 flex items-center justify-between ${
                  n.healthy
                    ? 'bg-emerald-950/25 border-emerald-800/50'
                    : 'bg-rose-950/35 border-rose-800/60'
                }`}
              >
                <div>
                  <div className="text-xs font-semibold text-slate-100 flex items-center gap-1.5">
                    <Server className="w-3.5 h-3.5 text-slate-400" />
                    {n.node_id}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    CPU {(n.cpu_utilization * 100).toFixed(0)}% · W:{n.weight}
                  </div>
                </div>
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    n.healthy ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-rose-500'
                  }`}
                  title={n.healthy ? 'Healthy' : 'Unhealthy'}
                />
              </div>
            ))
          )}
        </div>
      </div>

      {/* Main Two-Column Portal */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Lab Container Launcher */}
        <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-5">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-indigo-500/15 text-indigo-400">
              <Terminal className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white">
                Provision Isolated Lab Container
              </h3>
              <p className="text-xs text-slate-400">
                Redis-backed distributed session state across all ACET compute nodes
              </p>
            </div>
          </div>

          <form onSubmit={handleLaunchLab} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Student / Faculty ID
                </label>
                <input
                  type="text"
                  required
                  value={labForm.student_id}
                  onChange={(e) => setLabForm({ ...labForm, student_id: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Full Name
                </label>
                <input
                  type="text"
                  required
                  value={labForm.student_name}
                  onChange={(e) => setLabForm({ ...labForm, student_name: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Department
                </label>
                <select
                  value={labForm.department}
                  onChange={(e) => setLabForm({ ...labForm, department: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
                >
                  <option value="CSE">CSE</option>
                  <option value="AI-DS">AI & Data Science</option>
                  <option value="ECE">ECE</option>
                  <option value="IT">Information Technology</option>
                  <option value="EEE">EEE</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Lab Environment
                </label>
                <select
                  value={labForm.lab_type}
                  onChange={(e) => setLabForm({ ...labForm, lab_type: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
                >
                  {Object.keys(catalog).length > 0 ? (
                    Object.entries(catalog).map(([key, item]) => (
                      <option key={key} value={key}>
                        {item.name} ({item.cpu_cores} vCPU / {item.memory_mb}MB)
                      </option>
                    ))
                  ) : (
                    <>
                      <option value="python-ds">Python & Data Science Sandbox</option>
                      <option value="cuda-ml">Deep Learning & PyTorch Lab</option>
                      <option value="cyber-range">Network Security & Cyber Range</option>
                      <option value="cloud-devops">Kubernetes & Docker DevOps Lab</option>
                      <option value="vlsi-verilog">VLSI & Embedded Systems Lab</option>
                    </>
                  )}
                </select>
              </div>
            </div>

            <div>
              <label className="flex items-center justify-between text-xs font-medium text-slate-400 mb-1">
                <span>Provisioning Workload Intensity</span>
                <span className="text-indigo-400 font-semibold">Level {labForm.workload_intensity}</span>
              </label>
              <input
                type="range"
                min="1"
                max="5"
                value={labForm.workload_intensity}
                onChange={(e) =>
                  setLabForm({ ...labForm, workload_intensity: Number(e.target.value) })
                }
                className="w-full accent-indigo-500"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2.5 text-sm font-semibold text-white transition"
            >
              <Play className="w-4 h-4" />
              {loading ? 'Provisioning Container...' : 'Launch Isolated Lab Container'}
            </button>
          </form>
        </section>

        {/* Online Exam Code Evaluator */}
        <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-5">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-emerald-500/15 text-emerald-400">
              <FileCode2 className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white">
                Campus Online Lab Exam Submission
              </h3>
              <p className="text-xs text-slate-400">
                High-concurrency auto-grading routed via Nginx least-connections pool
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmitExam} className="space-y-3.5">
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Exam Code
                </label>
                <input
                  type="text"
                  required
                  value={examForm.exam_code}
                  onChange={(e) => setExamForm({ ...examForm, exam_code: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Student ID
                </label>
                <input
                  type="text"
                  required
                  value={examForm.student_id}
                  onChange={(e) => setExamForm({ ...examForm, student_id: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Language
                </label>
                <select
                  value={examForm.language}
                  onChange={(e) => setExamForm({ ...examForm, language: e.target.value })}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500"
                >
                  <option value="python">Python 3.12</option>
                  <option value="cpp">C++20</option>
                  <option value="java">Java 21</option>
                  <option value="verilog">Verilog HDL</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">
                Solution Source Code
              </label>
              <textarea
                rows={6}
                required
                value={examForm.code_payload}
                onChange={(e) => setExamForm({ ...examForm, code_payload: e.target.value })}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 font-mono text-xs text-emerald-300 focus:outline-none focus:border-emerald-500"
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={examForm.simulate_heavy_compile}
                onChange={(e) =>
                  setExamForm({ ...examForm, simulate_heavy_compile: e.target.checked })
                }
                className="rounded border-slate-700 bg-slate-950 text-emerald-500"
              />
              Simulate heavy test-suite compilation workload
            </label>

            <button
              type="submit"
              disabled={examLoading}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-4 py-2.5 text-sm font-semibold text-white transition"
            >
              <CheckCircle2 className="w-4 h-4" />
              {examLoading ? 'Grading on Compute Node...' : 'Submit Exam Solution'}
            </button>
          </form>
        </section>
      </div>

      {/* Active Lab Containers & Recent Submissions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
            <Cpu className="w-4 h-4 text-indigo-400" /> Active & Recent Lab Containers
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="pb-2">Session</th>
                  <th className="pb-2">Student</th>
                  <th className="pb-2">Lab</th>
                  <th className="pb-2">Node</th>
                  <th className="pb-2">Status</th>
                  <th className="pb-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {sessions.length === 0 ? (
                  <tr>
                    <td colSpan="6" className="py-6 text-center text-slate-500">
                      No lab containers launched yet. Use the launcher above.
                    </td>
                  </tr>
                ) : (
                  sessions.map((s) => (
                    <tr key={s.session_id} className="hover:bg-slate-800/30">
                      <td className="py-2.5 font-mono text-indigo-300">{s.session_id}</td>
                      <td className="py-2.5 text-slate-200">{s.student_id}</td>
                      <td className="py-2.5 text-slate-300">{s.lab_type}</td>
                      <td className="py-2.5 font-mono text-emerald-300">{s.served_by_node}</td>
                      <td className="py-2.5">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                            s.status === 'RUNNING'
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : 'bg-slate-700/60 text-slate-400'
                          }`}
                        >
                          {s.status}
                        </span>
                      </td>
                      <td className="py-2.5 text-right">
                        {s.status === 'RUNNING' && (
                          <button
                            onClick={() => handleTerminate(s.session_id)}
                            className="text-rose-400 hover:text-rose-300 inline-flex items-center gap-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" /> Stop
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
            <Clock className="w-4 h-4 text-emerald-400" /> Recent Exam Submissions
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="pb-2">ID</th>
                  <th className="pb-2">Student</th>
                  <th className="pb-2">Exam</th>
                  <th className="pb-2">Node</th>
                  <th className="pb-2">Latency</th>
                  <th className="pb-2 text-right">Score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {submissions.length === 0 ? (
                  <tr>
                    <td colSpan="6" className="py-6 text-center text-slate-500">
                      No exam submissions recorded yet.
                    </td>
                  </tr>
                ) : (
                  submissions.map((sub) => (
                    <tr key={sub.submission_id} className="hover:bg-slate-800/30">
                      <td className="py-2.5 font-mono text-slate-300">{sub.submission_id}</td>
                      <td className="py-2.5 text-slate-200">{sub.student_id}</td>
                      <td className="py-2.5 text-slate-400">{sub.exam_code}</td>
                      <td className="py-2.5 font-mono text-sky-300">{sub.served_by_node}</td>
                      <td className="py-2.5 text-slate-300">{sub.execution_time_ms}ms</td>
                      <td className="py-2.5 text-right font-semibold text-emerald-400">
                        {sub.score}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
