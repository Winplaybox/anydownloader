export const BACKEND_BASE = typeof window !== 'undefined' && window.location.hostname === 'localhost'
  ? 'http://localhost:8000'
  : 'https://api.winplaybox.in';

let pending;
let synced;

export function loadSession() {
  const token = localStorage.getItem('wpb_token');
  if (pending) {
    if (pending.token === token) return pending.request;
    return pending.request.catch(() => {}).then(loadSession);
  }

  const guestId = localStorage.getItem('wpb_guest_id');
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (guestId) headers['x-guest-id'] = guestId;

  const request = fetch(`${BACKEND_BASE}/api/auth/session`, {
    credentials: 'include',
    cache: 'no-store',
    headers,
  }).then(async (response) => {
    const data = await response.json();
    const identity = data.identity || data.session;
    if (!response.ok || !data.ok || !identity) throw new Error('Could not load your session.');
    if (token === localStorage.getItem('wpb_token')) {
      if (identity.guest_id) localStorage.setItem('wpb_guest_id', identity.guest_id);
      synced = { token, guestId: localStorage.getItem('wpb_guest_id') };
    }
    return identity;
  }).finally(() => { pending = undefined; });
  pending = { token, request };
  return request;
}

export function ensureSession() {
  if (!pending && synced && synced.token === localStorage.getItem('wpb_token')
      && synced.guestId === localStorage.getItem('wpb_guest_id')) return Promise.resolve();
  return loadSession();
}
