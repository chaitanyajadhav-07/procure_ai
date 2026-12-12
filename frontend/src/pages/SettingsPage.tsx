import React, { useEffect, useState } from 'react';
import { CheckCircle2, Server, ShieldCheck, XCircle } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { UserManagement } from '../components/UserManagement';

export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const [status, setStatus] = useState<any>(null);
  const [provider, setProvider] = useState<'google-gemini' | 'openai' | 'anthropic' | 'custom'>('google-gemini');
  const [apiKey, setApiKey] = useState('');
  const [modelId, setModelId] = useState('gemini-3.5-flash');
  const [modelName, setModelName] = useState('gemini-3-5-flash');
  const [customBaseUrl, setCustomBaseUrl] = useState('');
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const load = () => {
    api.get('/api/settings/trueforge').then((res) => setStatus(res.data));
  };

  useEffect(() => {
    load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg('');
    setErr('');
    try {
      const res = await api.post('/api/settings/trueforge', {
        provider,
        api_key: apiKey,
        model_id: modelId,
        model_name: modelName,
        custom_base_url: customBaseUrl,
      });
      setMsg(`Synced TrueForge agent '${res.data.agent_name}' with model '${res.data.model_fqn}'.`);
      setApiKey('');
      load();
    } catch (e2: any) {
      setErr(e2?.response?.data?.detail || 'Failed to sync TrueForge configuration');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">TrueForge &amp; System Settings</h1>
        <p className="text-sm text-slate-500 mt-1">
          Inspect live TrueForge Harness connectivity, custom MCP server registration, and configure model providers.
        </p>
      </div>

      {status && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <div className="flex items-center gap-2.5">
            {status.reachable ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-600" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-500" />
            )}
            <div>
              <div className="font-semibold text-slate-900">TrueForge Server ({status.base_url})</div>
              <div className="text-slate-500">{status.reachable ? 'Connected' : status.error || 'Offline'}</div>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            <Server className="w-5 h-5 text-blue-600" />
            <div>
              <div className="font-semibold text-slate-900">MCP Server ({status.mcp_server_name})</div>
              <div className="text-slate-500">{status.mcp_server_url}</div>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="w-5 h-5 text-indigo-600" />
            <div>
              <div className="font-semibold text-slate-900">Configured Models</div>
              <div className="text-slate-500">
                {status.configured_models?.length ? status.configured_models.join(', ') : 'None configured yet'}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="w-5 h-5 text-slate-600" />
            <div>
              <div className="font-semibold text-slate-900">Daytona / Zep Optional Keys</div>
              <div className="text-slate-500">
                Daytona: {status.daytona_configured ? 'Active' : 'Fallback Python Sandbox'} · Zep:{' '}
                {status.zep_configured ? 'Active' : 'SQLite Memory'}
              </div>
            </div>
          </div>
        </div>
      )}

      {user?.role !== 'Admin' ? (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800">
          Only Admin users can modify TrueForge model provider credentials.
        </div>
      ) : (
        <form onSubmit={handleSave} className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">Configure TrueForge Model Provider</h2>
          {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-700">{msg}</div>}
          {err && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{err}</div>}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Provider</label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value as any)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              >
                <option value="google-gemini">Google Gemini</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="custom">Custom (OpenAI-compatible / Ollama)</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">API Key (Stored only in TrueForge backend)</label>
              <input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="Paste provider API key"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Model ID</label>
              <input
                type="text"
                required
                value={modelId}
                onChange={(e) => setModelId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Model Name</label>
              <input
                type="text"
                required
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
          </div>

          {provider === 'custom' && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Custom OpenAI-Compatible Base URL</label>
              <input
                type="url"
                value={customBaseUrl}
                onChange={(e) => setCustomBaseUrl(e.target.value)}
                placeholder="http://localhost:11434/v1"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={saving}
            className="px-5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium"
          >
            {saving ? 'Syncing with TrueForge...' : 'Save & Sync TrueForge Agent'}
          </button>
        </form>
      )}

      {user?.role === 'Admin' && <UserManagement currentUserId={user.id} />}
    </div>
  );
};
