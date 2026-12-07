import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ShieldAlert, XCircle } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import type { Approval, PurchaseRequest } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const ApprovalCenterPage: React.FC = () => {
  const { user } = useAuth();
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);
  const [actingId, setActingId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const canApprove = user?.role === 'Admin' || user?.role === 'Procurement Officer';

  const loadData = async () => {
    try {
      const [apRes, reqRes] = await Promise.all([
        api.get<Approval[]>('/api/approvals'),
        api.get<PurchaseRequest[]>('/api/requests'),
      ]);
      setApprovals(apRes.data);
      setRequests(reqRes.data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load approvals');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleDecision = async (approvalId: number, decision: 'approved' | 'rejected') => {
    const label = decision === 'approved' ? 'APPROVE this purchase and generate the PO draft' : 'REJECT this purchase request';
    if (!window.confirm(`Confirm decision: Are you sure you want to ${label}?`)) {
      return;
    }
    setActingId(approvalId);
    setError('');
    setSuccess('');
    try {
      const reason = reasons[approvalId] || (decision === 'approved' ? 'Approved by Procurement Officer' : '');
      const res = await api.post(`/api/approvals/${approvalId}/respond`, { decision, reason });
      const data = res.data;
      if (data.resume_status === 'resume_failed') {
        setError(
          `Decision saved, but TrueForge resume failed: ${data.resume_error || 'unknown error'}. Use Retry TrueForge Resume below.`,
        );
      } else {
        setSuccess(
          decision === 'approved'
            ? 'Approval recorded and TrueForge resumed to generate Purchase Order draft.'
            : 'Approval rejected. Purchase Order creation halted safely.',
        );
      }
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit approval decision');
    } finally {
      setActingId(null);
    }
  };

  const handleRetryResume = async (approvalId: number) => {
    setActingId(approvalId);
    setError('');
    setSuccess('');
    try {
      const res = await api.post(`/api/approvals/${approvalId}/retry-resume`);
      if (res.data.resume_status === 'resume_failed') {
        setError(`Retry failed: ${res.data.resume_error || 'TrueForge unavailable'}`);
      } else {
        setSuccess(`TrueForge checkpoint resumed (${res.data.resume_status}).`);
      }
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Retry resume failed');
    } finally {
      setActingId(null);
    }
  };

  const handlePrepareFromEvaluated = async (requestId: number) => {
    setError('');
    try {
      await api.post(`/api/approvals/prepare/${requestId}`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Cannot prepare approval checkpoint');
    }
  };

  if (loading) {
    return <div className="p-8 text-center text-sm text-slate-500">Loading Approval Center...</div>;
  }

  const pending = approvals.filter((a) => a.status === 'pending');
  const history = approvals.filter((a) => a.status !== 'pending');
  const readyRequests = requests.filter((r) => r.status === 'Evaluation Complete');

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Human-in-the-Loop Approval Center</h1>
        <p className="text-sm text-slate-500 mt-1">
          TrueForge pauses sensitive MCP tool executions (`create_purchase_order`, `send_purchase_order`) until an
          authorized Procurement Officer approves or rejects.
        </p>
      </div>

      {error && <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>}
      {success && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-sm text-emerald-700">{success}</div>
      )}

      {!canApprove && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-sm text-amber-800 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          Signed in as <strong>{user?.role}</strong>. Only Admin or Procurement Officer roles can approve or reject.
        </div>
      )}

      {readyRequests.length > 0 && canApprove && (
        <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-blue-900">
            <strong>{readyRequests.length} evaluated request(s)</strong> ready to submit for PO approval checkpoint:
          </div>
          <div className="flex flex-wrap gap-2">
            {readyRequests.map((r) => (
              <button
                key={r.id}
                onClick={() => handlePrepareFromEvaluated(r.id)}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700"
              >
                Submit {r.request_code} for Approval
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Pending Approvals */}
      <div className="space-y-4">
        <h2 className="text-sm font-semibold text-slate-800 uppercase tracking-wider">
          Pending Checkpoints ({pending.length})
        </h2>
        {pending.length === 0 ? (
          <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
            No pending approval checkpoints right now.
          </div>
        ) : (
          pending.map((ap) => (
            <div key={ap.id} className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-lg font-bold text-slate-900">
                      {ap.request_code || `Request #${ap.request_id}`} — {ap.vendor_name}
                    </span>
                    <StatusBadge status={ap.risk_level} />
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {ap.request_title} · Gated MCP Tool: <code className="text-blue-700">{ap.tool_name}</code>
                    {ap.evaluation_version ? ` · Eval v${ap.evaluation_version}` : ''}
                    {ap.expires_at ? ` · Expires: ${new Date(ap.expires_at).toLocaleString()}` : ''}
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-xs text-slate-500">Total Purchase Amount</div>
                  <div className="text-xl font-bold text-slate-900">₹{ap.total_amount.toLocaleString()}</div>
                  {(() => {
                    const req = requests.find((r) => r.id === ap.request_id);
                    if (!req) return null;
                    const diff = req.budget - ap.total_amount;
                    return (
                      <div className={`text-[11px] font-medium ${diff >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>
                        {diff >= 0
                          ? `₹${diff.toLocaleString()} under budget`
                          : `Exceeds budget by ₹${Math.abs(diff).toLocaleString()}`}
                      </div>
                    );
                  })()}
                </div>
              </div>

              <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700">
                <div className="font-semibold text-slate-900 mb-1">Evaluation Explanation</div>
                {ap.evaluation_summary}
              </div>

              {ap.risk_warnings.length > 0 && (
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 space-y-1">
                  <div className="text-xs font-semibold text-amber-900 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" /> Risk Assessment Notes
                  </div>
                  {ap.risk_warnings.map((w, idx) => (
                    <div key={idx} className="text-xs text-amber-800">• {w}</div>
                  ))}
                </div>
              )}

              <div className="pt-2 flex flex-col sm:flex-row gap-3">
                <input
                  type="text"
                  placeholder="Approval note or mandatory rejection reason..."
                  value={reasons[ap.id] || ''}
                  onChange={(e) => setReasons((prev) => ({ ...prev, [ap.id]: e.target.value }))}
                  className="flex-1 px-3 py-2 rounded-lg border border-slate-300 text-sm"
                  disabled={!canApprove}
                />
                <button
                  disabled={!canApprove || actingId === ap.id}
                  onClick={() => handleDecision(ap.id, 'approved')}
                  className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white text-sm font-medium"
                >
                  <CheckCircle2 className="w-4 h-4" /> Approve &amp; Create PO
                </button>
                <button
                  disabled={!canApprove || actingId === ap.id}
                  onClick={() => handleDecision(ap.id, 'rejected')}
                  className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 disabled:opacity-40 text-white text-sm font-medium"
                >
                  <XCircle className="w-4 h-4" /> Reject
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Approval History */}
      {history.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold text-slate-800 uppercase tracking-wider">Decision History</h2>
          <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Request</th>
                  <th className="px-4 py-3">Vendor</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Resume State</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {history.map((h) => (
                  <tr key={h.id}>
                    <td className="px-4 py-3 font-medium">{h.request_code}</td>
                    <td className="px-4 py-3">{h.vendor_name}</td>
                    <td className="px-4 py-3">₹{h.total_amount.toLocaleString()}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={h.status} />
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <span className="text-slate-600">{h.resume_status || 'not_started'}</span>
                        {h.resume_status === 'resume_failed' && canApprove && (
                          <button
                            onClick={() => handleRetryResume(h.id)}
                            disabled={actingId === h.id}
                            className="px-2 py-1 rounded bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-medium"
                          >
                            Retry Resume
                          </button>
                        )}
                      </div>
                      {h.resume_error && <div className="text-[11px] text-rose-600 mt-0.5">{h.resume_error}</div>}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{h.decision_reason || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
