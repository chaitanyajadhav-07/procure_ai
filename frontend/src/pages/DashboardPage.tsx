import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  IndianRupee,
  RotateCcw,
  ShoppingBag,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { StatusBadge } from '../components/StatusBadge';

interface DashboardData {
  kpis: {
    total_requests: number;
    pending_approvals: number;
    completed_procurements: number;
    total_estimated_expenditure: number;
    active_vendors: number;
    purchase_orders_count: number;
    active_runs?: number;
  };
  supplier_performance: Array<{ name: string; reliability: number; on_time_rate: number }>;
  monthly_expenditure: Array<{ month: string; estimated: number; committed: number }>;
  recent_runs: Array<{
    id: number;
    run_code: string;
    request_id: number;
    status: string;
    current_task: string;
    active_agent: string;
    started_at: string;
  }>;
  recent_activities: Array<{
    id: number;
    action: string;
    entity_type: string;
    entity_id: string;
    actor_email: string;
    created_at: string;
  }>;
}

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const canResetDemo = user?.role === 'Admin' || user?.role === 'Procurement Officer';

  const loadSummary = () => {
    setLoading(true);
    api
      .get<DashboardData>('/api/dashboard/summary')
      .then((res) => setData(res.data))
      .catch((err) => setError(err?.response?.data?.detail || 'Failed to load dashboard'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const handleDemoReset = async () => {
    if (!window.confirm('Reset synthetic demo requests/POs back to clean baseline? User accounts and non-demo requests are preserved.')) {
      return;
    }
    setResetting(true);
    setError('');
    setNotice('');
    try {
      await api.post('/api/demo/reset');
      setNotice('Synthetic demo workspace restored cleanly.');
      loadSummary();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to reset demo workspace');
    } finally {
      setResetting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-8 w-72 bg-slate-200 rounded-lg" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-28 bg-slate-200 rounded-xl" />
          ))}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="h-72 bg-slate-200 rounded-xl" />
          <div className="h-72 bg-slate-200 rounded-xl" />
        </div>
      </div>
    );
  }
  if (error || !data) {
    return <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>;
  }

  const kpiCards = [
    {
      label: 'Total Purchase Requests',
      value: data.kpis.total_requests,
      icon: FileText,
      color: 'text-blue-600 bg-blue-50',
    },
    {
      label: 'Pending Approvals',
      value: data.kpis.pending_approvals,
      icon: Clock,
      color: 'text-amber-600 bg-amber-50',
    },
    {
      label: 'Completed Procurements',
      value: data.kpis.completed_procurements,
      icon: CheckCircle2,
      color: 'text-emerald-600 bg-emerald-50',
    },
    {
      label: 'Estimated / Committed Spend',
      value: `₹${(data.kpis.total_estimated_expenditure / 100000).toFixed(2)}L`,
      icon: IndianRupee,
      color: 'text-indigo-600 bg-indigo-50',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Procurement Intelligence Overview</h1>
          <p className="text-sm text-slate-500 mt-1">
            From Purchase Request to Purchase Decision — Autonomously, Intelligently, and Safely.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canResetDemo && (
            <button
              onClick={handleDemoReset}
              disabled={resetting}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium transition disabled:opacity-50"
            >
              <RotateCcw className="w-4 h-4" />
              {resetting ? 'Resetting Demo...' : 'Reset Demo Data'}
            </button>
          )}
          <Link
            to="/requests/new"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium transition"
          >
            <ShoppingBag className="w-4 h-4" />
            New Purchase Request
          </Link>
        </div>
      </div>

      {notice && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{notice}</div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpiCards.map(({ label, value, icon: Icon, color }) => (
          <div key={label} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">{label}</span>
              <div className={`w-9 h-9 rounded-lg flex items-center justify-center ${color}`}>
                <Icon className="w-4 h-4" />
              </div>
            </div>
            <div className="mt-3 text-2xl font-bold text-slate-900">{value}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
        <span>Active Vendors: <strong className="text-slate-700">{data.kpis.active_vendors}</strong></span>
        <span>·</span>
        <span>Active Agent Runs: <strong className="text-blue-700">{data.kpis.active_runs ?? 0}</strong></span>
        <span>·</span>
        <span>Issued PO Drafts: <strong className="text-slate-700">{data.kpis.purchase_orders_count}</strong></span>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">
            Supplier Reliability &amp; On-Time Delivery (Demo Vendors)
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.supplier_performance}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="reliability" name="Reliability" fill="#1e40af" radius={[4, 4, 0, 0]} />
                <Bar dataKey="on_time_rate" name="On-Time %" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">Monthly Procurement Expenditure (INR)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.monthly_expenditure}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line type="monotone" dataKey="estimated" name="Estimated" stroke="#64748b" strokeWidth={2} />
                <Line type="monotone" dataKey="committed" name="Committed" stroke="#1d4ed8" strokeWidth={2.5} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Agent Runs & Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Activity className="w-4 h-4 text-blue-600" />
              TrueForge Agent Execution Status
            </h2>
            <Link to="/monitor" className="text-xs font-medium text-blue-600 hover:underline inline-flex items-center gap-1">
              Open Monitor <ArrowRight className="w-3 h-3" />
            </Link>
          </div>
          {data.recent_runs.length === 0 ? (
            <p className="text-sm text-slate-500 py-6 text-center">
              No agent executions yet. Launch PR-001 or submit a new purchase request.
            </p>
          ) : (
            <div className="space-y-3">
              {data.recent_runs.map((run) => (
                <div key={run.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex items-center justify-between">
                  <div>
                    <div className="text-sm font-medium text-slate-900">{run.run_code}</div>
                    <div className="text-xs text-slate-500">{run.active_agent} · {run.current_task}</div>
                  </div>
                  <StatusBadge status={run.status} />
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">Recent Audit &amp; Procurement Activity</h2>
          {data.recent_activities.length === 0 ? (
            <p className="text-sm text-slate-500 py-6 text-center">No recent audit logs recorded.</p>
          ) : (
            <div className="divide-y divide-slate-100">
              {data.recent_activities.slice(0, 6).map((act) => (
                <div key={act.id} className="py-2.5 flex items-center justify-between text-xs">
                  <div>
                    <span className="font-medium text-slate-800">{act.action}</span>
                    <span className="text-slate-500"> · {act.entity_type} #{act.entity_id}</span>
                  </div>
                  <span className="text-slate-400">{act.actor_email}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
