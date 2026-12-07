import React from 'react';

const STATUS_STYLES: Record<string, string> = {
  Draft: 'bg-slate-100 text-slate-700 border-slate-200',
  Running: 'bg-blue-50 text-blue-700 border-blue-200',
  'Evaluation Complete': 'bg-indigo-50 text-indigo-700 border-indigo-200',
  'Awaiting Approval': 'bg-amber-50 text-amber-800 border-amber-200',
  Approved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Rejected: 'bg-rose-50 text-rose-700 border-rose-200',
  Completed: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  Failed: 'bg-red-50 text-red-700 border-red-200',
  queued: 'bg-slate-100 text-slate-700 border-slate-200',
  running: 'bg-blue-50 text-blue-700 border-blue-200',
  paused: 'bg-amber-50 text-amber-800 border-amber-200',
  completed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  failed: 'bg-red-50 text-red-700 border-red-200',
  pending: 'bg-amber-50 text-amber-800 border-amber-200',
  approved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  rejected: 'bg-rose-50 text-rose-700 border-rose-200',
  Low: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Medium: 'bg-amber-50 text-amber-800 border-amber-200',
  High: 'bg-rose-50 text-rose-700 border-rose-200',
  valid: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  incomplete: 'bg-amber-50 text-amber-800 border-amber-200',
  corrupted: 'bg-rose-50 text-rose-700 border-rose-200',
  invalid: 'bg-rose-50 text-rose-700 border-rose-200',
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const cls = STATUS_STYLES[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${cls}`}>
      {status}
    </span>
  );
};
