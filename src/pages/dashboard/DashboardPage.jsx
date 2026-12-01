import React, { useEffect, useState } from 'react';
import { Link, NavLink, useParams } from 'react-router-dom';
import Catalogue from '../../components/billing/Catalogue.jsx';
import useSessionRevision from '../../components/billing/useSessionRevision.js';
import { amount, billingRequest, button, card, date, secondary } from '../../components/billing/api.js';
import { BACKEND_BASE } from '../../utils/resolveMedia.js';

const sections = { overview: 'Overview', usage: 'Usage', renders: 'Renders', billing: 'Billing', credits: 'Buy credits' };

function Renders({ rows }) {
  const [error, setError] = useState('');
  async function download(id) {
    setError('');
    const token = localStorage.getItem('wpb_token');
    try {
      const response = await fetch(`${BACKEND_BASE}/api/editor/jobs/${encodeURIComponent(id)}/file/video`, {
        credentials: 'include', headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) throw new Error('This render is no longer available.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url; link.download = 'ovd-render.mp4'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (error) { setError(error.message); }
  }
  return <section className={`${card} space-y-3`}><h2 className="text-xl font-bold">Render history</h2>
    {error && <p role="alert">{error}</p>}
    {!rows.length && <p>No renders yet. <Link className="underline" to="/ai-video-editor">Start a video</Link></p>}
    {rows.map(row => <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3" key={row.id}>
      <div><strong className="capitalize">{row.status}</strong><p>{date(row.created_at)} · {row.resolution || '—'}p · {row.voice || 'Original audio'} · {row.credits ?? '—'} credits</p></div>
      {row.status === 'done' && <button className={secondary} onClick={() => download(row.id)}>Download video</button>}
    </div>)}
  </section>;
}

export default function DashboardPage() {
  return <DashboardSession key={useSessionRevision()} />;
}

function DashboardSession() {
  const { section = 'overview' } = useParams();
  const [state, setState] = useState({ section: null });
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    const apiSection = section === 'credits' ? 'overview' : section;
    billingRequest(`/api/dashboard/${apiSection}`).then(data => { if (active) setState({ section, data }); })
      .catch(error => { if (active) setState({ section, error }); });
    return () => { active = false; };
  }, [section]);
  const data = state.section === section ? state.data : null;
  const error = state.section === section ? state.error : null;
  const identity = data?.identity;
  const subscriptions = data?.subscriptions ?? [];

  async function manage(row, action) {
    if (action === 'cancel' && !window.confirm('Stop renewal at the end of this billing period?')) return;
    setBusy(true); setMessage('');
    try {
      const value = await billingRequest(`/api/billing/subscriptions/${encodeURIComponent(row.subscription_id)}/${action}`, {});
      if (value.url) window.location.assign(value.url);
      else {
        setMessage(value.notice);
        setState({ section, data: await billingRequest('/api/dashboard/billing') });
      }
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }

  return <div className="mx-auto max-w-6xl space-y-5 px-4 py-8">
    <header><p className="text-sm font-bold uppercase tracking-wider text-[var(--accent)]">Creator workspace</p>
      <h1 className="text-3xl font-black">{sections[section] || 'Dashboard'}</h1></header>
    <nav className="flex flex-wrap gap-2" aria-label="Creator dashboard">
      {Object.entries(sections).map(([key, label]) => <NavLink key={key} to={`/dashboard/${key}`}
        className={section === key ? button : secondary}>{label}</NavLink>)}
    </nav>
    {error ? <div className={card} role="alert">{error.message} {error.status === 401 &&
      <Link className="underline" to={`/login?return=/dashboard/${section}`}>Sign in</Link>}</div> :
      !data ? <p role="status">Loading workspace…</p> : <>
        {section === 'overview' && <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className={card}><p>Current plan</p><strong className="text-xl">{identity.plan_name}</strong></div>
            <div className={card}><p>Available credits</p><strong className="text-xl">{identity.entitlement?.unlimited ? 'Unlimited' : identity.credits}</strong></div>
            <div className={card}><p>Next renewal</p><strong className="text-xl">{date(subscriptions.find(s => s.status === 'active')?.next_billing_at)}</strong></div>
          </div>
          <div className="flex flex-wrap gap-2"><Link to="/ai-video-editor" className={button}>New video</Link>
            <Link to="/dashboard/credits" className={secondary}>Buy credits</Link><Link to="/dashboard/billing" className={secondary}>Explore plans</Link>
            {identity.entitlement?.unlimited && <Link to="/ovd-admin/billing/plans" className={secondary}>Owner console</Link>}</div>
          <Renders rows={data.renders} />
        </>}
        {section === 'renders' && <Renders rows={data.renders} />}
        {section === 'usage' && <section className={`${card} space-y-3`}><h2 className="text-xl font-bold">Credit activity</h2>
          {!data.ledger.length && <p>No credit activity yet.</p>}
          {data.ledger.map(row => <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3">
            <div><strong>{row.description || row.event_type.replaceAll('_', ' ')}</strong><p>{date(row.created_at)}</p></div>
            <p>{row.amount > 0 ? '+' : ''}{row.amount} · balance {row.balance_after}</p>
          </div>)}
        </section>}
        {section === 'billing' && <>
          <section className={`${card} space-y-3`}><h2 className="text-xl font-bold">Subscriptions</h2>
            {message && <p role="status">{message}</p>}
            {!subscriptions.length && <p>No subscriptions yet.</p>}
            {subscriptions.map(row => <div className="border-t border-[var(--border)] pt-3" key={row.subscription_id}>
              <p><strong>{row.plan_id}</strong> · {row.status}{row.status === 'active' && row.next_billing_at ? ` · renews ${date(row.next_billing_at)}` : ''}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {Boolean(row.portal) && <button className={secondary} disabled={busy} onClick={() => manage(row, 'portal')}>Manage in Dodo</button>}
                {['active', 'past_due'].includes(row.status) && <button className={secondary} disabled={busy} onClick={() => manage(row, 'cancel')}>Cancel renewal</button>}
              </div>
            </div>)}
          </section>
          <section className={`${card} space-y-3`}><h2 className="text-xl font-bold">Payment records</h2>
            {!data.payments.length && <p>No payments yet.</p>}
            {data.payments.map((row, index) => <p key={index}>{date(row.created_at)} · {row.plan_id} · {amount(row.amount_minor, row.currency || 'INR')} · {row.status}</p>)}
          </section>
          <Catalogue />
        </>}
        {section === 'credits' && <Catalogue onlyPacks />}
      </>}
  </div>;
}
