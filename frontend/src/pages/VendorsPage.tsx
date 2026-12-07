import React, { useEffect, useState } from 'react';
import { Building2, CheckCircle2, Plus, ShieldAlert } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import type { Vendor } from '../types';

export const VendorsPage: React.FC = () => {
  const { user } = useAuth();
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [categoryFilter, setCategoryFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({
    vendor_code: '',
    name: '',
    category: 'Laptop',
    city: '',
    email: '',
    reliability_score: 80,
    avg_delivery_days: 12,
    is_verified: true,
  });
  const [error, setError] = useState('');

  const canEdit = user?.role === 'Admin' || user?.role === 'Procurement Officer';

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.get<Vendor[]>('/api/vendors', {
        params: categoryFilter ? { category: categoryFilter } : undefined,
      });
      setVendors(res.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [categoryFilter]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      await api.post('/api/vendors', form);
      setShowAdd(false);
      setForm({
        vendor_code: '',
        name: '',
        category: 'Laptop',
        city: '',
        email: '',
        reliability_score: 80,
        avg_delivery_days: 12,
        is_verified: true,
      });
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to add vendor');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Vendor Management</h1>
          <p className="text-sm text-slate-500 mt-1">
            Supplier registry with historical reliability, on-time SLA rates, and synthetic demo badges.
          </p>
        </div>
        <div className="flex gap-2">
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
          >
            <option value="">All Categories</option>
            <option value="Laptop">Laptop</option>
            <option value="Server">Server</option>
            <option value="Networking">Networking</option>
            <option value="Monitor">Monitor</option>
            <option value="Workstation">Workstation</option>
            <option value="Projector">Projector</option>
          </select>
          {canEdit && (
            <button
              onClick={() => setShowAdd(!showAdd)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Add Vendor
            </button>
          )}
        </div>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>}

      {showAdd && (
        <form onSubmit={handleCreate} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 sm:grid-cols-4 gap-3">
          <input
            required
            placeholder="Code (e.g. VND-020)"
            value={form.vendor_code}
            onChange={(e) => setForm({ ...form, vendor_code: e.target.value })}
            className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
          <input
            required
            placeholder="Vendor Name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
          <input
            required
            placeholder="Category"
            value={form.category}
            onChange={(e) => setForm({ ...form, category: e.target.value })}
            className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
          <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium">
            Save Vendor
          </button>
        </form>
      )}

      {loading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading vendors...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {vendors.map((v) => (
            <div key={v.id} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-lg bg-slate-100 flex items-center justify-center text-slate-700">
                    <Building2 className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="text-sm font-bold text-slate-900">{v.name}</div>
                    <div className="text-xs text-slate-500">
                      {v.vendor_code} · {v.category} · {v.city || 'India'}
                    </div>
                  </div>
                </div>
                {v.is_verified ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                ) : (
                  <ShieldAlert className="w-4 h-4 text-rose-500 shrink-0" />
                )}
              </div>

              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-100 text-xs">
                <div>
                  <div className="text-slate-500">Reliability</div>
                  <div className="font-semibold text-slate-900">{v.reliability_score}/100</div>
                </div>
                <div>
                  <div className="text-slate-500">On-Time</div>
                  <div className="font-semibold text-slate-900">{v.on_time_rate}%</div>
                </div>
                <div>
                  <div className="text-slate-500">Avg Lead</div>
                  <div className="font-semibold text-slate-900">{v.avg_delivery_days}d</div>
                </div>
              </div>

              {v.is_demo_data && (
                <div className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1">
                  Simulated Demo Vendor
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
