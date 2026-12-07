import React, { useEffect, useState } from 'react';
import { Upload } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import type { PurchaseRequest, Quotation, Vendor } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const DocumentsPage: React.FC = () => {
  const { user } = useAuth();
  const [quotations, setQuotations] = useState<Quotation[]>([]);
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [requestId, setRequestId] = useState<string>('1');
  const [vendorId, setVendorId] = useState<string>('');
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const canUpload = user?.role === 'Admin' || user?.role === 'Procurement Officer';

  const load = async () => {
    const [qRes, rRes, vRes] = await Promise.all([
      api.get<Quotation[]>('/api/quotations'),
      api.get<PurchaseRequest[]>('/api/requests'),
      api.get<Vendor[]>('/api/vendors'),
    ]);
    setQuotations(qRes.data);
    setRequests(rRes.data);
    setVendors(vRes.data);
  };

  useEffect(() => {
    load();
  }, []);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    setError('');
    setMessage('');
    try {
      const formData = new FormData();
      formData.append('file', file);
      if (requestId) formData.append('request_id', requestId);
      if (vendorId) formData.append('vendor_id', vendorId);
      const res = await api.post<Quotation>('/api/quotations/upload', formData);
      setMessage(`Processed ${res.data.quotation_code} (${res.data.parse_status})`);
      setFile(null);
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Upload failed');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Document &amp; Quotation Management</h1>
        <p className="text-sm text-slate-500 mt-1">
          Upload PDF, Excel (.xlsx), or CSV vendor quotations for automated extraction, total verification, and prompt-injection protection.
        </p>
      </div>

      {canUpload && (
        <form onSubmit={handleUpload} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-wrap items-end gap-4">
          <div className="flex-1 min-w-[200px]">
            <label className="block text-xs font-medium text-slate-700 mb-1">Quotation File (.pdf, .xlsx, .csv)</label>
            <input
              type="file"
              accept=".pdf,.xlsx,.csv"
              required
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="w-full text-xs text-slate-600"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Purchase Request</label>
            <select
              value={requestId}
              onChange={(e) => setRequestId(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 text-xs bg-white"
            >
              {requests.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.request_code}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Vendor (Optional Auto-Match)</label>
            <select
              value={vendorId}
              onChange={(e) => setVendorId(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 text-xs bg-white"
            >
              <option value="">Auto-detect from file</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            disabled={uploading || !file}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-xs font-medium"
          >
            <Upload className="w-4 h-4" />
            {uploading ? 'Parsing...' : 'Upload & Extract'}
          </button>
        </form>
      )}

      {message && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-700">{message}</div>}
      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
              <tr>
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Vendor</th>
                <th className="px-4 py-3">Product</th>
                <th className="px-4 py-3">Unit Price</th>
                <th className="px-4 py-3">Total Cost</th>
                <th className="px-4 py-3">Parse Status</th>
                <th className="px-4 py-3">Flags / Missing</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {quotations.map((q) => (
                <tr key={q.id}>
                  <td className="px-4 py-3 font-semibold">{q.quotation_code}</td>
                  <td className="px-4 py-3">{q.vendor_name}</td>
                  <td className="px-4 py-3">{q.product_name}</td>
                  <td className="px-4 py-3">{q.unit_price ? `₹${q.unit_price.toLocaleString()}` : '-'}</td>
                  <td className="px-4 py-3 font-medium">
                    {q.total_cost ? `₹${q.total_cost.toLocaleString()}` : q.is_estimated_total ? 'Tax Unverified' : '-'}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={q.parse_status} />
                  </td>
                  <td className="px-4 py-3 text-slate-500">
                    {q.total_mismatch_flag && <span className="text-rose-600 font-medium mr-2">Total Mismatch!</span>}
                    {q.quantity_mismatch_flag && <span className="text-amber-700 font-medium mr-2">Qty Mismatch!</span>}
                    {q.is_estimated_total && <span className="text-amber-700 font-medium mr-2">Tax Unconfirmed!</span>}
                    {q.missing_fields.length > 0 ? `Missing: ${q.missing_fields.join(', ')}` : 'Complete'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
