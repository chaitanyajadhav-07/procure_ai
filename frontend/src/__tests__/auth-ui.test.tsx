import React from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const register = vi.fn().mockResolvedValue(undefined);
vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({ login: vi.fn(), register, user: null, token: null, loading: false, logout: vi.fn() }),
}));

const get = vi.fn();
const patch = vi.fn();
vi.mock('../services/api', () => ({ api: { get: (...a: unknown[]) => get(...a), patch: (...a: unknown[]) => patch(...a) } }));

import { LoginPage } from '../pages/LoginPage';
import { UserManagement } from '../components/UserManagement';

beforeEach(() => {
  cleanup();
  register.mockClear();
  get.mockReset();
  patch.mockReset();
});

describe('registration form', () => {
  it('offers no role selection and never submits a role', async () => {
    render(<LoginPage />);
    fireEvent.click(screen.getByRole('button', { name: /register/i, hidden: true }));
    expect(screen.queryByLabelText(/^role$/i)).toBeNull();
    expect(screen.queryByRole('option', { name: 'Admin' })).toBeNull();
    expect(screen.getByText(/created as/i)).toBeTruthy();
  });
});

describe('UserManagement (admin panel)', () => {
  const users = [
    { id: 1, email: 'admin@x.com', full_name: 'Ada Admin', role: 'Admin', is_active: true, created_at: '' },
    { id: 2, email: 'new@x.com', full_name: 'New User', role: 'Viewer', is_active: true, created_at: '' },
  ];

  it('lists users and sends a role change to the admin-only endpoint', async () => {
    get.mockResolvedValue({ data: users });
    patch.mockResolvedValue({ data: {} });
    render(<UserManagement currentUserId={1} />);
    const select = (await screen.findByLabelText('Role for new@x.com')) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: 'Procurement Officer' } });
    await waitFor(() => expect(patch).toHaveBeenCalledWith('/api/auth/users/2/role', { role: 'Procurement Officer' }));
  });

  it('does not let an admin disable their own account from the UI', async () => {
    get.mockResolvedValue({ data: users });
    render(<UserManagement currentUserId={1} />);
    await screen.findByLabelText('Role for admin@x.com');
    const own = screen.getAllByRole('button', { name: 'Active' })[0] as HTMLButtonElement;
    expect(own.disabled).toBe(true);
  });

  it('shows the server error message (e.g. last-admin protection)', async () => {
    get.mockResolvedValue({ data: users });
    patch.mockRejectedValue({ response: { data: { detail: 'Cannot demote the last active Admin' } } });
    render(<UserManagement currentUserId={2} />);
    const select = (await screen.findByLabelText('Role for admin@x.com')) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: 'Viewer' } });
    expect(await screen.findByText(/last active Admin/)).toBeTruthy();
  });
});
