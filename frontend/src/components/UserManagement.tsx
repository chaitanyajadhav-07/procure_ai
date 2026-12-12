import React, { useCallback, useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { api } from '../services/api';
import type { User, UserRole } from '../types';

const ROLES: UserRole[] = ['Viewer', 'Procurement Officer', 'Admin'];

/** Admin-only: list accounts, change roles, activate/deactivate. Every change is audit-logged server-side. */
export const UserManagement: React.FC<{ currentUserId?: number }> = ({ currentUserId }) => {
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(() => {
    api
      .get<User[]>('/api/auth/users')
      .then((res) => setUsers(res.data))
      .catch((e) => setError(e?.response?.data?.detail || 'Failed to load users'));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const mutate = async (id: number, path: 'role' | 'active', body: object) => {
    setBusyId(id);
    setError('');
    try {
      await api.patch(`/api/auth/users/${id}/${path}`, body);
      load();
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Update failed');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-3">
      <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
        <Users className="w-4 h-4" /> User &amp; Role Management
      </h2>
      <p className="text-xs text-slate-500">
        Self-registered users are Viewers. Only Admins can grant roles. Procurement Officers cannot approve requests they created.
      </p>
      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>}
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-slate-500 border-b border-slate-200">
              <th className="py-2 pr-3">User</th>
              <th className="py-2 pr-3">Role</th>
              <th className="py-2 pr-3">Status</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-b border-slate-100">
                <td className="py-2 pr-3">
                  <div className="font-medium text-slate-900">{u.full_name}</div>
                  <div className="text-slate-500">{u.email}</div>
                </td>
                <td className="py-2 pr-3">
                  <select
                    aria-label={`Role for ${u.email}`}
                    value={u.role}
                    disabled={busyId === u.id}
                    onChange={(e) => mutate(u.id, 'role', { role: e.target.value })}
                    className="px-2 py-1 rounded border border-slate-300"
                  >
                    {ROLES.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-2 pr-3">
                  <button
                    disabled={busyId === u.id || u.id === currentUserId}
                    onClick={() => mutate(u.id, 'active', { is_active: !u.is_active })}
                    className={`px-2 py-1 rounded border text-xs ${
                      u.is_active ? 'border-emerald-300 text-emerald-700' : 'border-rose-300 text-rose-700'
                    } disabled:opacity-50`}
                  >
                    {u.is_active ? 'Active' : 'Disabled'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
