import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, AlertTriangle, Bot, CheckCircle2, PauseCircle, RefreshCw, Wrench } from 'lucide-react';
import { api } from '../services/api';
import type { AgentRun, PurchaseRequest } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const AgentMonitorPage: React.FC = () => {
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [selectedRun, setSelectedRun] = useState<AgentRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchData = async () => {
    try {
      const [runsRes, reqRes] = await Promise.all([
        api.get<AgentRun[]>('/api/agents/runs'),
        api.get<PurchaseRequest[]>('/api/requests'),
      ]);
      setRuns(runsRes.data);
      setRequests(reqRes.data);
      if (runsRes.data.length > 0) {
        setSelectedRun((prev) => {
          if (!prev) return runsRes.data[0];
          return runsRes.data.find((r) => r.id === prev.id) || runsRes.data[0];
        });
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load agent runs');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const timer = setInterval(fetchData, 3000);
    return () => clearInterval(timer);
  }, []);

  const launchDemoPR001 = async () => {
    setError('');
    const pr = requests.find((r) => r.request_code === 'PR-001') || requests[0];
    if (!pr) return;
    try {
      await api.post(`/api/requests/${pr.id}/execute`);
      await fetchData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to start TrueForge orchestration');
    }
  };

  if (loading) {
    return <div className="p-8 text-center text-sm text-slate-500">Connecting to Agent Activity Monitor...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Agent Activity Monitor</h1>
          <p className="text-sm text-slate-500 mt-1">
            Live TrueForge execution telemetry, sub-agent threads, MCP tool calls, and approval checkpoints.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={fetchData}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" /> Refresh
          </button>
          {requests.length > 0 && (
            <button
              onClick={launchDemoPR001}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium"
            >
              <Bot className="w-4 h-4" /> Run PR-001 in TrueForge
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-sm text-amber-800 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
          <div>
            <div>{error}</div>
            <Link to="/settings" className="text-blue-700 underline text-xs mt-1 inline-block">
              Configure Model API Key in Settings →
            </Link>
          </div>
        </div>
      )}

      {runs.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-10 text-center">
          <Activity className="w-10 h-10 text-slate-300 mx-auto mb-3" />
          <h3 className="text-sm font-semibold text-slate-900">No Agent Runs Recorded Yet</h3>
          <p className="text-xs text-slate-500 mt-1 max-w-md mx-auto">
            Only real execution events from TrueForge and procureai-mcp are shown here. Configure your model provider in
            Settings and launch a purchase request to stream live execution events.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Runs list */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2 h-fit">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 px-2 pb-2">Execution Runs</h2>
            {runs.map((r) => (
              <button
                key={r.id}
                onClick={() => setSelectedRun(r)}
                className={`w-full text-left p-3 rounded-lg border transition ${
                  selectedRun?.id === r.id
                    ? 'bg-blue-50 border-blue-200'
                    : 'bg-white border-slate-200 hover:bg-slate-50'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-900">{r.run_code}</span>
                  <StatusBadge status={r.status} />
                </div>
                <div className="text-xs text-slate-500 mt-1 truncate">{r.current_task}</div>
              </button>
            ))}
          </div>

          {/* Selected run telemetry */}
          {selectedRun && (
            <div className="lg:col-span-2 space-y-4">
              <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-slate-100">
                  <div>
                    <div className="text-lg font-bold text-slate-900">{selectedRun.run_code}</div>
                    <div className="text-xs text-slate-500">
                      Session: {selectedRun.trueforge_session_id || 'pending'} · Turn: {selectedRun.trueforge_turn_id || 'pending'}
                    </div>
                  </div>
                  <StatusBadge status={selectedRun.status} />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-4 text-sm">
                  <div>
                    <div className="text-xs text-slate-500">Active Agent</div>
                    <div className="font-medium text-slate-900 mt-0.5">{selectedRun.active_agent}</div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Current Orchestrator Task</div>
                    <div className="font-medium text-slate-900 mt-0.5">{selectedRun.current_task}</div>
                  </div>
                </div>

                {selectedRun.status === 'paused' && (
                  <div className="mt-4 p-3 rounded-lg bg-amber-50 border border-amber-200 flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs text-amber-800 font-medium">
                      <PauseCircle className="w-4 h-4" />
                      Paused at TrueForge Tool Approval Checkpoint
                    </div>
                    <Link
                      to="/approvals"
                      className="px-3 py-1 rounded bg-amber-600 text-white text-xs font-medium hover:bg-amber-700"
                    >
                      Review in Approval Center
                    </Link>
                  </div>
                )}

                {selectedRun.error_message && (
                  <div className="mt-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
                    {selectedRun.error_message}
                  </div>
                )}

                {selectedRun.subagents_summary && Object.keys(selectedRun.subagents_summary).length > 0 && (
                  <div className="mt-4 pt-4 border-t border-slate-100">
                    <div className="text-xs font-semibold text-slate-600 uppercase mb-2">
                      Sub-Agent Threads &amp; Contract Telemetry
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {Object.entries(selectedRun.subagents_summary).map(([threadId, info]: [string, any]) => (
                        <div key={threadId} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-800">{info?.name || threadId.slice(0, 12)}</span>
                            <StatusBadge status={info?.status || 'running'} />
                          </div>
                          {Array.isArray(info?.tools_called) && info.tools_called.length > 0 && (
                            <div className="text-[11px] text-slate-500 mt-1">
                              Tools: {info.tools_called.join(', ')}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Real Events Stream */}
              <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
                <h3 className="text-sm font-semibold text-slate-900 mb-3">TrueForge &amp; MCP Event Timeline</h3>
                <div className="space-y-2.5 max-h-[460px] overflow-y-auto">
                  {(selectedRun.events_log || []).map((ev, idx) => (
                    <div key={idx} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-blue-700 inline-flex items-center gap-1.5">
                          {String(ev.type).includes('tool') ? (
                            <Wrench className="w-3.5 h-3.5" />
                          ) : (
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          )}
                          {String(ev.type)}
                        </span>
                        <span className="text-slate-400">{String(ev.timestamp || '')}</span>
                      </div>
                      <pre className="mt-1.5 text-[11px] text-slate-700 whitespace-pre-wrap break-words font-mono">
                        {JSON.stringify(
                          Object.fromEntries(Object.entries(ev).filter(([k]) => k !== 'type' && k !== 'timestamp')),
                          null,
                          2,
                        )}
                      </pre>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
