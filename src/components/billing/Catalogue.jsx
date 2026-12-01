import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { BACKEND_BASE } from '../../utils/resolveMedia.js';
import { amount, billingRequest, button, card, secondary } from './api.js';

export default function Catalogue({ initial = 'monthly', onlyPacks = false, optional = false }) {
  const [catalogue, setCatalogue] = useState(null);
  const [cadence, setCadence] = useState(initial);
  const [currency, setCurrency] = useState(() => {
    const saved = localStorage.getItem('ovd_currency');
    return ['INR', 'USD'].includes(saved) ? saved : navigator.language === 'en-IN' ? 'INR' : 'USD';
  });
  const [pending, setPending] = useState('');
  const [error, setError] = useState(null);
  const location = useLocation();
  useEffect(() => {
    let active = true;
    billingRequest('/api/billing/catalog')
      .then(data => { if (active) setCatalogue(data); })
      .catch(error => { if (active) setError(error); });
    return () => { active = false; };
  }, []);

  async function buy(offer) {
    setPending(offer.id); setError(null);
    try {
      const data = await billingRequest('/api/payments/dodo/checkout', {
        plan_id: offer.id, offer_version: offer.version, currency, return_url: `${window.location.origin}/dashboard/billing`,
      });
      if (!data.checkout_url) throw new Error('Checkout did not return a link.');
      window.location.assign(new URL(data.checkout_url, BACKEND_BASE).href);
    } catch (error) {
      setError(error);
      if (error.status === 409) {
        try { setCatalogue(await billingRequest('/api/billing/catalog')); } catch { /* Keep the checkout error. */ }
      }
      setPending('');
    }
  }

  if (optional && !catalogue?.enabled) return null;
  if (!catalogue && !error) return <p role="status">Loading offers…</p>;
  if (!catalogue?.enabled) return <p>{error?.message || 'The new catalogue is not available yet.'} <Link className="underline" to="/pricing">View existing plans</Link></p>;
  const tabs = [['monthly', 'Monthly'], ['yearly', 'Yearly'], ['pass', 'One-time pass'], ['pack', 'Credit packs']];
  const offers = catalogue.offers.filter(offer => offer.cadence === (onlyPacks ? 'pack' : cadence))
    .sort((a, b) => a.price_inr_minor - b.price_inr_minor);
  return <section className="space-y-4" aria-label="OVD Studio catalogue">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="text-2xl font-black">OVD Studio plans</h2>
        <p className="text-[var(--text-muted)]">Choose an export plan or top up without a subscription.</p></div>
      <label>Currency <select className={secondary} value={currency} onChange={e => setCurrency(e.target.value)}>
        <option>INR</option><option>USD</option>
      </select></label>
    </div>
    {!onlyPacks && <div className="flex flex-wrap gap-2" aria-label="Billing interval">
      {tabs.map(([id, label]) => <button key={id} type="button" aria-pressed={id === cadence}
        className={id === cadence ? button : secondary} onClick={() => setCadence(id)}>{label}</button>)}
    </div>}
    {error && <p role="alert" className="text-[var(--negative)]">{error.message} {error.status === 401 &&
      <Link className="underline" to={`/login?return=${encodeURIComponent(location.pathname)}`}>Sign in</Link>}</p>}
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {offers.map(offer => <article key={offer.id} className={`${card} flex flex-col items-start gap-2`}>
        <h3 className="text-lg font-bold">{offer.name} {offer.id.startsWith('v2_creator_') && offer.cadence !== 'pass' &&
          <span className="rounded-full bg-[var(--accent-bg)] px-2 py-1 text-xs text-[var(--accent)]">Popular</span>}</h3>
        <p className="text-xl font-black">{amount(offer[`price_${currency.toLowerCase()}_minor`], currency)}
          <span className="text-sm font-normal"> / {({ monthly: 'month', yearly: 'year', pack: 'pack', pass: 'once' })[offer.cadence]}</span></p>
        <p>{offer.credits} credits{['monthly', 'yearly'].includes(offer.cadence) ? ' / month' : ' · no expiry'}</p>
        {offer.cadence !== 'pack' && <p className="text-[var(--text-muted)]">{offer.max_res}p exports · {offer.voices_tier} voices</p>}
        <button type="button" className={`${button} mt-auto`} disabled={Boolean(pending) || !offer.available.includes(currency)}
          onClick={() => buy(offer)}>{pending === offer.id ? 'Opening checkout…' : offer.available.includes(currency) ? 'Continue to checkout' : 'Not available yet'}</button>
      </article>)}
    </div>
    {!offers.length && <p>No offers are available for this interval.</p>}
  </section>;
}
