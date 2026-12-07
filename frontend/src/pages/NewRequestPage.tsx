import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Play, Sparkles } from 'lucide-react';
import { api } from '../services/api';
import type { PurchaseRequest } from '../types';

const DEMO_PROMPT =
  'We need 20 laptops for our college computer laboratory. Our total budget is ₹12,00,000. Minimum requirements are 16 GB RAM, 512 GB SSD, at least two years warranty and delivery within 15 days.';

export const NewRequestPage: React.FC = () => {
  const navigate = useNavigate();
  const [rawText, setRawText] = useState(DEMO_PROMPT);
  const [title, setTitle] = useState('College Computer Lab Laptops (20 Units)');
  const [category, setCategory] = useState('Laptop');
  const [quantity, setQuantity] = useState('20');
  const [budget, setBudget] = useState('1200000');
  const [ramGb, setRamGb] = useState('16');
  const [storageGb, setStorageGb] = useState('512');
  const [deliveryDays, setDeliveryDays] = useState('15');
  const [warrantyYears, setWarrantyYears] = useState('2');
  const [preferences, setPreferences] = useState('Prefer verified institutional vendors');
  const [parsing, setParsing] = useState(false);
  const [parsedReview, setParsedReview] = useState<{
    confidence?: number;
    missing_fields?: string[];
    ambiguous_requirements?: string[];
  } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleAnalyzeNL = async () => {
    setParsing(true);
    setError('');
    try {
      const res = await api.post('/api/requests/parse-nl', { raw_text: rawText });
      const d = res.data;
      if (d.category) setCategory(d.category);
      if (d.quantity) setQuantity(String(d.quantity));
      if (d.budget) setBudget(String(d.budget));
      if (d.delivery_days) setDeliveryDays(String(d.delivery_days));
      if (d.warranty_years !== null && d.warranty_years !== undefined) setWarrantyYears(String(d.warranty_years));
      if (d.mandatory_specs?.ram_gb) setRamGb(String(d.mandatory_specs.ram_gb));
      if (d.mandatory_specs?.storage_gb) setStorageGb(String(d.mandatory_specs.storage_gb));
      setParsedReview({
        confidence: d.confidence,
        missing_fields: d.missing_fields || [],
        ambiguous_requirements: d.ambiguous_requirements || [],
      });
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to parse natural language request');
    } finally {
      setParsing(false);
    }
  };

  const handleSubmitAndExecute = async (e: React.FormEvent, runAgent: boolean) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    try {
      const mandatorySpecs: Record<string, unknown> = {};
      if (ramGb) mandatorySpecs.ram_gb = Number(ramGb);
      if (storageGb) mandatorySpecs.storage_gb = Number(storageGb);

      const createRes = await api.post<PurchaseRequest>('/api/requests', {
        title,
        raw_text: rawText,
        category,
        quantity: Number(quantity),
        budget: Number(budget),
        delivery_days: Number(deliveryDays),
        warranty_years: Number(warrantyYears),
        mandatory_specs: mandatorySpecs,
        preferences: preferences ? { notes: preferences } : {},
      });

      const pr = createRes.data;
      if (runAgent) {
        try {
          await api.post(`/api/requests/${pr.id}/execute`);
          navigate(`/monitor?requestId=${pr.id}`);
          return;
        } catch (execErr: any) {
          // If TrueForge model key is not yet configured, surface clear message + still create deterministic evaluation
          setError(
            execErr?.response?.data?.detail ||
              'TrueForge orchestration could not start. Check Settings to configure an LLM API key.',
          );
          return;
        }
      } else {
        await api.post(`/api/evaluations/${pr.id}/generate`);
        navigate(`/comparison?requestId=${pr.id}`);
      }
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : detail?.message || 'Failed to create purchase request');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">New Purchase Request</h1>
        <p className="text-sm text-slate-500 mt-1">
          Enter requirements in natural language or structured fields, then launch TrueForge autonomous orchestration.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>
      )}

      <form onSubmit={(e) => handleSubmitAndExecute(e, true)} className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-5">
        <div>
          <div className="flex items-center justify-between mb-1.5">
            <label className="text-sm font-semibold text-slate-800">Natural-Language Purchase Request</label>
            <button
              type="button"
              onClick={handleAnalyzeNL}
              disabled={parsing}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium bg-blue-50 text-blue-700 hover:bg-blue-100 transition"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {parsing ? 'Extracting...' : 'Extract Structured Specs'}
            </button>
          </div>
          <textarea
            rows={3}
            required
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Describe what you need, quantity, budget, mandatory specs, warranty, and deadline..."
          />
          {parsedReview && (
            <div className="mt-2 p-3 rounded-lg bg-blue-50 border border-blue-200 text-xs text-blue-900 space-y-1">
              <div className="font-semibold">
                Parsed Requirements Review (Confidence: {Math.round((parsedReview.confidence ?? 0.9) * 100)}%) — verify fields below before submitting
              </div>
              {(parsedReview.missing_fields?.length ?? 0) > 0 && (
                <div className="text-amber-800">Missing fields detected: {parsedReview.missing_fields?.join(', ')}</div>
              )}
              {(parsedReview.ambiguous_requirements?.length ?? 0) > 0 && (
                <div className="text-amber-800">Clarify: {parsedReview.ambiguous_requirements?.join('; ')}</div>
              )}
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Request Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Product Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            >
              <option value="Laptop">Laptop</option>
              <option value="Server">Server</option>
              <option value="Networking">Networking</option>
              <option value="Monitor">Monitor</option>
              <option value="Workstation">Workstation</option>
              <option value="Projector">Projector</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Quantity</label>
            <input
              type="number"
              min={1}
              required
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Maximum Budget (INR)</label>
            <input
              type="number"
              min={1}
              required
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Minimum RAM (GB)</label>
            <input
              type="number"
              min={0}
              value={ramGb}
              onChange={(e) => setRamGb(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Minimum Storage SSD (GB)</label>
            <input
              type="number"
              min={0}
              value={storageGb}
              onChange={(e) => setStorageGb(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Delivery Deadline (Days)</label>
            <input
              type="number"
              min={1}
              required
              value={deliveryDays}
              onChange={(e) => setDeliveryDays(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Minimum Warranty (Years)</label>
            <input
              type="number"
              min={0}
              required
              value={warrantyYears}
              onChange={(e) => setWarrantyYears(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Additional Preferences</label>
          <input
            type="text"
            value={preferences}
            onChange={(e) => setPreferences(e.target.value)}
            className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
        </div>

        <div className="flex flex-wrap gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-medium transition"
          >
            <Play className="w-4 h-4" />
            {submitting ? 'Starting...' : 'Submit & Start TrueForge Agent'}
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={(e) => handleSubmitAndExecute(e, false)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 text-sm font-medium transition"
          >
            Save &amp; Run Deterministic Evaluation Only
          </button>
        </div>
      </form>
    </div>
  );
};
