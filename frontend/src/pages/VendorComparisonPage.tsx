import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertCircle, ArrowUpDown, Calculator, CheckCircle2, Info, ShieldCheck, XCircle } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../services/api';
import type { Evaluation, PurchaseRequest } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const VendorComparisonPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [selectedRequestId, setSelectedRequestId] = useState<number>(Number(searchParams.get('requestId')) || 1);
  const [evaluations, setEvaluations] = useState<Evaluation[]>([]);
  const [conflictWarning, setConflictWarning] = useState<string | null>(null);
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [sortBy, setSortBy] = useState<'rank' | 'final_score' | 'total_cost'>('rank');
  const [selectedEval, setSelectedEval] = useState<Evaluation | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get<PurchaseRequest[]>('/api/requests').then((res) => {
      setRequests(res.data);
      if (!searchParams.get('requestId') && res.data.length > 0) {
        const pr1 = res.data.find((r) => r.request_code === 'PR-001') || res.data[0];
        setSelectedRequestId(pr1.id);
      }
    });
  }, [searchParams]);

  const loadEvaluations = async (reqId: number) => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get<Evaluation[]>(`/api/evaluations/${reqId}`);
      setEvaluations(res.data);
      setSelectedEval(res.data[0] || null);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load evaluations');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedRequestId) {
      loadEvaluations(selectedRequestId);
    }
  }, [selectedRequestId]);

  const handleGenerate = async () => {
    setGenerating(true);
    setError('');
    try {
      const res = await api.post(`/api/evaluations/${selectedRequestId}/generate`);
      setEvaluations(res.data.evaluations || []);
      setConflictWarning(res.data.conflict_warning || null);
      setSelectedEval((res.data.evaluations || [])[0] || null);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to run deterministic evaluation');
    } finally {
      setGenerating(false);
    }
  };

  const filteredSorted = useMemo(() => {
    let rows = [...evaluations];
    if (eligibleOnly) rows = rows.filter((r) => r.is_eligible);
    rows.sort((a, b) => {
      if (sortBy === 'final_score') return b.final_score - a.final_score;
      if (sortBy === 'total_cost') return (a.total_cost || 1e12) - (b.total_cost || 1e12);
      return (a.rank || 999) - (b.rank || 999);
    });
    return rows;
  }, [evaluations, eligibleOnly, sortBy]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Vendor Comparison &amp; Scoring</h1>
          <p className="text-sm text-slate-500 mt-1">
            Deterministic weighted evaluation: Spec (35%) + Cost (30%) + Delivery (20%) + Reliability (15%).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedRequestId}
            onChange={(e) => setSelectedRequestId(Number(e.target.value))}
            className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
          >
            {requests.map((r) => (
              <option key={r.id} value={r.id}>
                {r.request_code} — {r.title}
              </option>
            ))}
          </select>
          <button
            onClick={handleGenerate}
            disabled={generating}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium"
          >
            <Calculator className="w-4 h-4" />
            {generating ? 'Evaluating...' : 'Run Deterministic Evaluation'}
          </button>
          <Link
            to="/approvals"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium"
          >
            <ShieldCheck className="w-4 h-4 text-emerald-600" /> Approval Center
          </Link>
        </div>
      </div>

      {error && <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>}
      {conflictWarning && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-sm text-amber-800 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{conflictWarning}</span>
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading vendor evaluations...</div>
      ) : evaluations.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-10 text-center">
          <p className="text-sm text-slate-600">No evaluations generated for this purchase request yet.</p>
          <button
            onClick={handleGenerate}
            className="mt-3 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
          >
            Generate Vendor Evaluation
          </button>
        </div>
      ) : (
        <>
          {/* Score Visualization */}
          <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900 mb-4">Weighted Score Breakdown</h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={filteredSorted.map((e) => ({ name: (e.vendor_name || '').slice(0, 18), ...e }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="final_score" name="Final Score" fill="#1e3a8a" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="spec_score" name="Spec Score" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="cost_score" name="Cost Score" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Controls + Comparison Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="p-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={eligibleOnly}
                  onChange={(e) => setEligibleOnly(e.target.checked)}
                  className="rounded border-slate-300"
                />
                Show Eligible Vendors Only
              </label>
              <div className="flex items-center gap-2 text-xs">
                <ArrowUpDown className="w-3.5 h-3.5 text-slate-500" />
                <span className="text-slate-500">Sort by:</span>
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as any)}
                  className="px-2.5 py-1.5 rounded border border-slate-300 bg-white text-xs"
                >
                  <option value="rank">Rank</option>
                  <option value="final_score">Final Score</option>
                  <option value="total_cost">Total Cost</option>
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Rank</th>
                    <th className="px-4 py-3 font-semibold">Vendor</th>
                    <th className="px-4 py-3 font-semibold">Product</th>
                    <th className="px-4 py-3 font-semibold">Unit Price</th>
                    <th className="px-4 py-3 font-semibold">Total Cost</th>
                    <th className="px-4 py-3 font-semibold">Spec</th>
                    <th className="px-4 py-3 font-semibold">Delivery</th>
                    <th className="px-4 py-3 font-semibold">Warranty</th>
                    <th className="px-4 py-3 font-semibold">Reliability</th>
                    <th className="px-4 py-3 font-semibold">Final Score</th>
                    <th className="px-4 py-3 font-semibold">Risk</th>
                    <th className="px-4 py-3 font-semibold">Eligible</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredSorted.map((ev) => (
                    <tr
                      key={ev.id}
                      onClick={() => setSelectedEval(ev)}
                      className={`cursor-pointer transition ${
                        selectedEval?.id === ev.id ? 'bg-blue-50/60' : 'hover:bg-slate-50'
                      }`}
                    >
                      <td className="px-4 py-3 font-semibold">#{ev.rank}</td>
                      <td className="px-4 py-3 font-medium text-slate-900">{ev.vendor_name}</td>
                      <td className="px-4 py-3 text-slate-600">{ev.product_name || '-'}</td>
                      <td className="px-4 py-3">{ev.unit_price ? `₹${ev.unit_price.toLocaleString()}` : 'N/A'}</td>
                      <td className="px-4 py-3 font-medium">
                        {ev.total_cost ? `₹${ev.total_cost.toLocaleString()}` : 'N/A'}
                      </td>
                      <td className="px-4 py-3">{ev.spec_score.toFixed(1)}</td>
                      <td className="px-4 py-3">{ev.delivery_days ? `${ev.delivery_days}d` : '-'}</td>
                      <td className="px-4 py-3">{ev.warranty_years !== undefined && ev.warranty_years !== null ? `${ev.warranty_years}y` : '-'}</td>
                      <td className="px-4 py-3">{ev.reliability_score.toFixed(0)}</td>
                      <td className="px-4 py-3 font-bold text-blue-700">{ev.final_score.toFixed(2)}</td>
                      <td className="px-4 py-3">
                        <StatusBadge status={ev.risk_level} />
                      </td>
                      <td className="px-4 py-3">
                        {ev.is_eligible ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                        ) : (
                          <XCircle className="w-4 h-4 text-rose-500" />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Vendor Detail Panel */}
          {selectedEval && (
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <Info className="w-4 h-4 text-blue-600" />
                  Evaluation &amp; Risk Evidence: {selectedEval.vendor_name}
                </h3>
                <StatusBadge status={selectedEval.risk_level} />
              </div>
              <p className="text-sm text-slate-700">{selectedEval.explanation}</p>
              {selectedEval.risk_findings.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-slate-600 uppercase">Risk Findings</div>
                  {selectedEval.risk_findings.map((rf, i) => (
                    <div key={i} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                      <div className="font-semibold text-slate-800">
                        [{rf.severity}] {rf.category}: {rf.message}
                      </div>
                      <div className="text-slate-500 mt-0.5">Evidence: {rf.evidence}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
