import { BACKEND_BASE } from '../../utils/resolveMedia.js';

export async function billingRequest(path, body) {
  const token = localStorage.getItem('wpb_token');
  const response = await fetch(`${BACKEND_BASE}${path}`, {
    credentials: 'include',
    ...(body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) }),
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw Object.assign(new Error(data.error?.message || data.error || 'Billing is temporarily unavailable.'), { status: response.status });
  }
  return data;
}

export const amount = (minor, currency = 'INR') => minor == null ? '—' :
  new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { style: 'currency', currency }).format(minor / 100);
export const date = (seconds) => seconds ? new Date(seconds * 1000).toLocaleDateString() : '—';
export const card = 'rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5';
export const button = 'inline-flex rounded-xl bg-[var(--primary)] text-[var(--on-primary)] px-4 py-2 font-bold disabled:opacity-50';
export const secondary = 'inline-flex rounded-xl border border-[var(--border)] px-4 py-2 font-semibold hover:bg-[var(--bg-alt)]';
export const field = 'w-full rounded-xl border border-[var(--border)] bg-[var(--bg)] px-3 py-2';
