import React, { useEffect, useState } from 'react';
import { Download, FileText } from 'lucide-react';
import { api } from '../services/api';
import type { PurchaseRequest } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const ReportsPage: React.FC = () => {
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [selectedId, setSelectedId] = useState<number>(1);
  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get<PurchaseRequest[]>('/api/requests').then((res) => {
      setRequests(res.data);
      if (res.data.length > 0) {
        const pr1 = res.data.find((r) => r.request_code === 'PR-001') || res.data[0];
        setSelectedId(pr1.id);
      }
    });
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    setLoading(true);
    api
      .get(`/api/reports/${selectedId}`)
      .then((res) => setReport(res.data))
      .finally(() => setLoading(false));
  }, [selectedId]);

  const handleDownloadPdf = async () => {
    const res = await api.get(`/api/reports/${selectedId}/pdf`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `${report?.request?.request_code || 'procurement'}_report.pdf`;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Procurement Reports</h1>
          <p className="text-sm text-slate-500 mt-1">
            Audit-ready summaries, vendor comparison, risk findings, approval records, and ReportLab PDF export.
          </p>
        </div>
        <div className="flex gap-2">
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(Number(e.target.value))}
            className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
          >
            {requests.map((r) => (
              <option key={r.id} value={r.id}>
                {r.request_code} — {r.title}
              </option>
            ))}
          </select>
          <button
            onClick={handleDownloadPdf}
            disabled={!report}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium"
          >
            <Download className="w-4 h-4" /> Export PDF
          </button>
        </div>
      </div>

      {loading || !report ? (
        <div className="p-8 text-center text-sm text-slate-500">Generating report preview...</div>
      ) : (
        <div className="space-y-5">
          <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <FileText className="w-4 h-4 text-blue-600" />
                {report.request.request_code}: {report.request.title}
              </h2>
              <StatusBadge status={report.request.status} />
            </div>
            <p className="text-sm text-slate-600 mb-4">{report.request.raw_text}</p>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs bg-slate-50 p-4 rounded-lg border border-slate-200">
              <div>
                <div className="text-slate-500">Category / Qty</div>
                <div className="font-semibold mt-0.5">
                  {report.request.category} × {report.request.quantity}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Budget Ceiling</div>
                <div className="font-semibold mt-0.5">
                  {report.request.currency} {Number(report.request.budget).toLocaleString()}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Max Delivery</div>
                <div className="font-semibold mt-0.5">{report.request.delivery_days} days</div>
              </div>
              <div>
                <div className="text-slate-500">Min Warranty</div>
                <div className="font-semibold mt-0.5">{report.request.warranty_years} years</div>
              </div>
            </div>
          </div>

          {report.recommended_vendor && (
            <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-5">
              <div className="text-xs font-semibold uppercase text-emerald-800">Final Recommendation</div>
              <div className="text-lg font-bold text-emerald-950 mt-1">
                {report.recommended_vendor.vendor_name} — {report.recommended_vendor.product_name}
              </div>
              <div className="text-sm text-emerald-900 mt-1">{report.recommended_vendor.explanation}</div>
            </div>
          )}

          {report.purchase_orders.length > 0 && (
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">Issued Purchase Orders</h3>
              {report.purchase_orders.map((po: any) => (
                <div key={po.po_number} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex items-center justify-between text-xs">
                  <div>
                    <span className="font-bold text-slate-900">{po.po_number}</span> · {po.quantity} × {po.item_description}
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-semibold">₹{Number(po.total_amount).toLocaleString()}</span>
                    <StatusBadge status={po.status} />
                  </div>
                </div>
              ))}
            </div>
          )}

          {Array.isArray(report.audit_trail) && report.audit_trail.length > 0 && (
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">
                Audit Trail &amp; Provenance {report.request.evaluation_version ? `(Eval v${report.request.evaluation_version})` : ''}
              </h3>
              <div className="divide-y divide-slate-100 text-xs">
                {report.audit_trail.slice(0, 10).map((entry: any, idx: number) => (
                  <div key={idx} className="py-2 flex items-center justify-between">
                    <span className="font-medium text-slate-800">{entry.action}</span>
                    <span className="text-slate-500">{entry.actor} · {entry.timestamp}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
