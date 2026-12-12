import React, { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';

export const LoginPage: React.FC = () => {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState(import.meta.env.DEV ? 'officer@procureai.demo' : '');
  const [password, setPassword] = useState(import.meta.env.DEV ? 'Officer@123' : '');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(email, password);
      } else {
        await register(email, fullName, password);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  const quickFill = (demoEmail: string, demoPassword: string) => {
    setMode('login');
    setEmail(demoEmail);
    setPassword(demoPassword);
    setError('');
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-sm border border-slate-200 p-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-blue-600 flex items-center justify-center">
            <ShieldCheck className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-900">ProcureAI</h1>
            <p className="text-xs text-slate-500">Autonomous Procurement &amp; Vendor Intelligence</p>
          </div>
        </div>

        <div className="flex gap-2 mb-6 bg-slate-100 p-1 rounded-lg">
          <button
            type="button"
            onClick={() => setMode('login')}
            className={`flex-1 py-1.5 text-sm font-medium rounded-md transition ${
              mode === 'login' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode('register')}
            className={`flex-1 py-1.5 text-sm font-medium rounded-md transition ${
              mode === 'register' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
            }`}
          >
            Register
          </button>
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-sm text-rose-700">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <p className="text-[11px] text-slate-500">
                New accounts are created as <strong>Viewer</strong> (read-only). An Admin can grant the Procurement Officer role.
                Passwords need 8+ characters with a letter and a digit.
              </p>
            </>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-medium rounded-lg transition"
          >
            {submitting ? 'Authenticating...' : mode === 'login' ? 'Sign In' : 'Create Account'}
          </button>
        </form>

        {import.meta.env.DEV ? (
          <div className="mt-6 pt-5 border-t border-slate-200">
            <div className="text-xs font-medium text-slate-500 mb-2">Demo Accounts (Synthetic Environment):</div>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => quickFill('admin@procureai.demo', 'Admin@123')}
                className="px-2 py-1.5 text-xs bg-slate-100 hover:bg-slate-200 rounded-md text-slate-700 font-medium"
              >
                Admin
              </button>
              <button
                type="button"
                onClick={() => quickFill('officer@procureai.demo', 'Officer@123')}
                className="px-2 py-1.5 text-xs bg-blue-50 hover:bg-blue-100 rounded-md text-blue-700 font-medium"
              >
                Officer
              </button>
              <button
                type="button"
                onClick={() => quickFill('viewer@procureai.demo', 'Viewer@123')}
                className="px-2 py-1.5 text-xs bg-slate-100 hover:bg-slate-200 rounded-md text-slate-700 font-medium"
              >
                Viewer
              </button>
            </div>
          </div>
        ) : (
          <p className="mt-6 pt-5 border-t border-slate-200 text-xs text-slate-500">
            Demo accounts (synthetic data) use credentials set by the deployment owner. Self-registered accounts are read-only Viewers.
          </p>
        )}
      </div>
    </div>
  );
};
