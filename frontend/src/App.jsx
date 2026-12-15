import React, { useEffect, useState } from 'react';
import { CloudCog, GraduationCap, Activity, Server } from 'lucide-react';
import LabPortalView from './components/LabPortalView';
import AdminOpsView from './components/AdminOpsView';
import { api } from './api';

export default function App() {
  const [activeTab, setActiveTab] = useState('portal');
  const [servingNode, setServingNode] = useState('initializing');
  const [clusterNodes, setClusterNodes] = useState([]);

  useEffect(() => {
    const loadNodes = async () => {
      try {
        const res = await api.getDashboardTelemetry();
        if (res.backendNode) setServingNode(res.backendNode);
        if (res.data?.load_balancer?.nodes) {
          setClusterNodes(res.data.load_balancer.nodes);
        }
      } catch {
        // Ignore transient startup polling errors
      }
    };
    loadNodes();
    const t = setInterval(loadNodes, 5000);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Command Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-gradient-to-br from-indigo-600 to-sky-500 shadow-lg shadow-indigo-500/20">
              <CloudCog className="w-6 h-6 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-white">
                  ACET-CloudScale
                </h1>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  HA ACTIVE
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Akshaya College of Engineering & Technology · Autonomous Campus Compute Orchestrator
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden sm:flex items-center gap-1.5 text-xs bg-slate-900 border border-slate-800 px-3 py-1.5 rounded-lg text-slate-300">
              <Server className="w-3.5 h-3.5 text-emerald-400" />
              <span>Served by:</span>
              <span className="font-mono font-semibold text-emerald-300">{servingNode}</span>
            </div>

            <nav className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1">
              <button
                onClick={() => setActiveTab('portal')}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === 'portal'
                    ? 'bg-indigo-600 text-white shadow'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <GraduationCap className="w-4 h-4" />
                Student / Faculty Portal
              </button>
              <button
                onClick={() => setActiveTab('admin')}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === 'admin'
                    ? 'bg-sky-600 text-white shadow'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Activity className="w-4 h-4" />
                DevOps & AI Telemetry
              </button>
            </nav>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
        {activeTab === 'portal' ? (
          <LabPortalView
            clusterNodes={clusterNodes}
            onNodeResponse={(node) => setServingNode(node)}
          />
        ) : (
          <AdminOpsView
            onTelemetrySync={(nodes) => setClusterNodes(nodes)}
            onNodeResponse={(node) => setServingNode(node)}
          />
        )}
      </main>
    </div>
  );
}
