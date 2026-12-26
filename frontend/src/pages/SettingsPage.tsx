import React, { useEffect, useState } from 'react';
import { CheckCircle2, Plus, RefreshCw, Server, ShieldCheck, Trash2, XCircle } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { UserManagement } from '../components/UserManagement';

type ProviderOption = 'google-gemini' | 'router' | 'openai' | 'anthropic' | 'custom';
type RouterTargetProvider = 'google-gemini' | 'groq' | 'openrouter' | 'freeai' | 'openai' | 'custom';

interface RouterTargetDraft {
  provider: RouterTargetProvider;
  api_key: string;
  base_url: string;
  model: string;
  label: string;
}

const ROUTER_PRESETS: Record<RouterTargetProvider, { label: string; baseUrl: string; model: string }> = {
  'google-gemini': {
    label: 'Google Gemini (Free / Standard)',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai',
    model: 'gemini-2.5-flash',
  },
  groq: {
    label: 'Groq (Free Tier Tool-Calling)',
    baseUrl: 'https://api.groq.com/openai/v1',
    model: 'llama-3.3-70b-versatile',
  },
  openrouter: {
    label: 'OpenRouter (Free Auto Router)',
    baseUrl: 'https://openrouter.ai/api/v1',
    model: 'openrouter/free',
  },
  freeai: {
    label: 'FreeAI (freeai.com)',
    baseUrl: 'https://www.freeai.com/api/v1',
    model: 'cheaperinference/toolcall',
  },
  openai: {
    label: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
  },
  custom: {
    label: 'Custom OpenAI-Compatible',
    baseUrl: '',
    model: '',
  },
};

export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const [status, setStatus] = useState<any>(null);
  const [provider, setProvider] = useState<ProviderOption>('google-gemini');
  const [apiKey, setApiKey] = useState('');
  const [modelId, setModelId] = useState('gemini-3.5-flash');
  const [modelName, setModelName] = useState('gemini-3-5-flash');
  const [customBaseUrl, setCustomBaseUrl] = useState('');
  const [routerTargets, setRouterTargets] = useState<RouterTargetDraft[]>([
    {
      provider: 'google-gemini',
      api_key: '',
      base_url: ROUTER_PRESETS['google-gemini'].baseUrl,
      model: ROUTER_PRESETS['google-gemini'].model,
      label: 'google-gemini-1',
    },
    {
      provider: 'groq',
      api_key: '',
      base_url: ROUTER_PRESETS.groq.baseUrl,
      model: ROUTER_PRESETS.groq.model,
      label: 'groq-2',
    },
  ]);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const load = () => {
    api.get('/api/settings/trueforge').then((res) => {
      setStatus(res.data);
      if (res.data?.default_provider) {
        const dp = res.data.default_provider as ProviderOption;
        if (['google-gemini', 'router', 'openai', 'anthropic', 'custom'].includes(dp)) {
          setProvider(dp);
        }
      }
      const existingTargets = res.data?.llm_router?.targets;
      if (Array.isArray(existingTargets) && existingTargets.length > 0) {
        setRouterTargets(
          existingTargets.map((t: any) => ({
            provider: (t.provider || 'custom') as RouterTargetProvider,
            api_key: '',
            base_url: t.base_url || '',
            model: t.model || '',
            label: t.id || '',
          }))
        );
      }
    });
  };

  useEffect(() => {
    load();
  }, []);

  const updateTarget = (index: number, patch: Partial<RouterTargetDraft>) => {
    setRouterTargets((prev) =>
      prev.map((item, idx) => {
        if (idx !== index) return item;
        const next = { ...item, ...patch };
        if (patch.provider && patch.provider !== item.provider) {
          const preset = ROUTER_PRESETS[patch.provider];
          next.base_url = preset.baseUrl;
          next.model = preset.model;
          next.label = `${patch.provider}-${idx + 1}`;
        }
        return next;
      })
    );
  };

  const addTarget = () => {
    setRouterTargets((prev) => [
      ...prev,
      {
        provider: 'freeai',
        api_key: '',
        base_url: ROUTER_PRESETS.freeai.baseUrl,
        model: ROUTER_PRESETS.freeai.model,
        label: `freeai-${prev.length + 1}`,
      },
    ]);
  };

  const removeTarget = (index: number) => {
    setRouterTargets((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg('');
    setErr('');
    try {
      const payload =
        provider === 'router'
          ? {
              provider: 'router',
              model_id: 'procureai-router',
              model_name: 'procureai-router',
              router_targets: routerTargets,
            }
          : {
              provider,
              api_key: apiKey,
              model_id: modelId,
              model_name: modelName,
              custom_base_url: customBaseUrl,
            };
      const res = await api.post('/api/settings/trueforge', payload);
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
          Inspect live TrueForge Harness connectivity, custom MCP server registration, and configure model providers or auto-failover keys.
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
            <RefreshCw className="w-5 h-5 text-slate-600" />
            <div>
              <div className="font-semibold text-slate-900">Failover Router &amp; Sandbox</div>
              <div className="text-slate-500">
                Router:{' '}
                {status.llm_router?.target_count
                  ? `${status.llm_router.healthy_count}/${status.llm_router.target_count} healthy`
                  : 'Not configured'}{' '}
                · Daytona: {status.daytona_configured ? 'Active' : 'Python Sandbox'} · Zep:{' '}
                {status.zep_configured ? 'Active' : 'SQLite Memory'}
              </div>
            </div>
          </div>
        </div>
      )}

      {status?.llm_router?.targets?.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-2">
          <h2 className="text-sm font-semibold text-slate-900">Failover Router Health</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-slate-500 border-b border-slate-200">
                  <th className="py-1.5 pr-3">Target</th>
                  <th className="py-1.5 pr-3">Model</th>
                  <th className="py-1.5 pr-3">Key</th>
                  <th className="py-1.5 pr-3">Status</th>
                  <th className="py-1.5 pr-3">OK / Err</th>
                </tr>
              </thead>
              <tbody>
                {status.llm_router.targets.map((t: any) => (
                  <tr key={t.id} className="border-b border-slate-100">
                    <td className="py-1.5 pr-3 font-medium text-slate-800">{t.id}</td>
                    <td className="py-1.5 pr-3 text-slate-600">{t.model}</td>
                    <td className="py-1.5 pr-3 font-mono text-slate-500">{t.masked_key || 'none'}</td>
                    <td className="py-1.5 pr-3">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                          t.healthy ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'
                        }`}
                      >
                        {t.healthy ? 'Healthy' : `Cooldown (${t.cooldown_remaining_seconds}s)`}
                      </span>
                    </td>
                    <td className="py-1.5 pr-3 text-slate-600">
                      {t.success_count} / {t.failure_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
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
            <div className={provider === 'router' ? 'sm:col-span-2' : ''}>
              <label className="block text-xs font-medium text-slate-700 mb-1">Provider</label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value as ProviderOption)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              >
                <option value="google-gemini">Google Gemini</option>
                <option value="router">Auto-Failover Router (Multi-Key / Free Providers)</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="custom">Custom (OpenAI-compatible / FreeAI / Ollama)</option>
              </select>
            </div>

            {provider !== 'router' && (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    API Key (Stored only in TrueForge backend)
                  </label>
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
                    placeholder={provider === 'custom' ? 'cheaperinference/toolcall' : 'gemini-3.5-flash'}
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Model Name (slug)</label>
                  <input
                    type="text"
                    required
                    value={modelName}
                    onChange={(e) => setModelName(e.target.value)}
                    placeholder={provider === 'custom' ? 'custom-model' : 'gemini-3-5-flash'}
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                  />
                </div>
              </>
            )}
          </div>

          {provider === 'custom' && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Custom OpenAI-Compatible Base URL</label>
              <input
                type="url"
                value={customBaseUrl}
                onChange={(e) => setCustomBaseUrl(e.target.value)}
                placeholder="https://www.freeai.com/api/v1"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
          )}

          {provider === 'router' && (
            <div className="space-y-3 pt-2 border-t border-slate-200">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-xs font-semibold text-slate-800">Failover Target Chain</h3>
                  <p className="text-[11px] text-slate-500">
                    Requests try targets top-to-bottom. On 429 rate-limit, quota exhaustion, or upstream errors, the router puts that target on cooldown and automatically retries the next one.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={addTarget}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Plus className="w-3.5 h-3.5" /> Add Target
                </button>
              </div>

              {routerTargets.map((target, idx) => (
                <div key={idx} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold text-slate-600">Priority #{idx + 1}</span>
                    {routerTargets.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeTarget(idx)}
                        className="text-rose-600 hover:text-rose-700 p-1"
                        title="Remove target"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">Provider Preset</label>
                      <select
                        value={target.provider}
                        onChange={(e) => updateTarget(idx, { provider: e.target.value as RouterTargetProvider })}
                        className="w-full px-2.5 py-1.5 rounded border border-slate-300 text-xs bg-white"
                      >
                        {Object.entries(ROUTER_PRESETS).map(([k, info]) => (
                          <option key={k} value={k}>
                            {info.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">API Key</label>
                      <input
                        type="password"
                        value={target.api_key}
                        onChange={(e) => updateTarget(idx, { api_key: e.target.value })}
                        placeholder="Paste key (blank keeps existing)"
                        className="w-full px-2.5 py-1.5 rounded border border-slate-300 text-xs bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">Base URL</label>
                      <input
                        type="url"
                        required
                        value={target.base_url}
                        onChange={(e) => updateTarget(idx, { base_url: e.target.value })}
                        className="w-full px-2.5 py-1.5 rounded border border-slate-300 text-xs bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">Model ID</label>
                      <input
                        type="text"
                        required
                        value={target.model}
                        onChange={(e) => updateTarget(idx, { model: e.target.value })}
                        className="w-full px-2.5 py-1.5 rounded border border-slate-300 text-xs bg-white"
                      />
                    </div>
                  </div>
                </div>
              ))}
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
