'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { API_BASE } from '@/lib/api';
import { getStoredUser } from '@/lib/session';
import styles from './pool.module.css';

const LABELS = {
  chargeable_adult: 'Adults',
  chargeable_child: 'Kids',
  other_chargeable: 'Other chargeable admission',
  included_guest: 'Hotel guest (included)',
  complimentary: 'Complimentary',
  reentry: 'Re-entry',
  non_chargeable_visitor: 'Non-chargeable visitor',
  unknown: 'Unsure',
} as const;
type Category = keyof typeof LABELS;
type Side = 'security' | 'reception';
type Counts = Record<Category, number>;
type StaffWindow = {
  window: string; business_date: string; side: Side; revision: number;
  submitted: boolean; counts: Counts; can_count: boolean; can_submit: boolean;
  starts_at: string; ends_at: string;
};
type Review = {
  window: string; status: string; business_date: string; independent: boolean;
  security_submitted: boolean; reception_submitted: boolean;
  security_revision: number; reception_revision: number;
  security_original: Counts; reception_original: Counts;
  security_corrected: Counts; reception_corrected: Counts; count_difference: Counts;
  payment_unavailable_reason: string | null;
  payment_evidence: {
    quantities: Partial<Counts>; net_cash_centavos: number; net_online_centavos: number;
    tender_centavos: { cash_refunded: number; online_refunded: number };
  } | null;
  security_minus_paid: Partial<Counts> | null; reception_minus_paid: Partial<Counts> | null;
  history: { side: Side; name: string; action: string; category: Category | null; delta: number; reason: string; recorded_at: string }[];
};
type Current = { name: string; account_id: number; role: Side | 'owner'; windows?: StaffWindow[]; business_date?: string };
type Pending = {
  path: string; payload: Record<string, unknown>;
};
const CATEGORIES = Object.keys(LABELS) as Category[];
const CHARGEABLE = ['chargeable_adult','chargeable_child','other_chargeable'] as const;
const chargeableTotal = (counts: Counts) => CHARGEABLE.reduce((n, key) => n + counts[key], 0);
const confirmedPaidTotal = (counts: Partial<Counts> | undefined) => counts && CHARGEABLE.every(key => Number.isSafeInteger(counts[key]) && Number(counts[key]) >= 0)
  ? CHARGEABLE.reduce((n,key) => n + Number(counts[key]),0) : null;
const pesos = (centavos: number) => new Intl.NumberFormat('en-PH', { style: 'currency', currency: 'PHP' }).format(centavos / 100);
const timeLabel = (value: string) => new Date(value).toLocaleTimeString('en-PH', {
  timeZone: 'Asia/Manila', hour: 'numeric', minute: '2-digit',
});
function currentId() {
  const value = Number(getStoredUser()?.id);
  return Number.isSafeInteger(value) && value > 0 ? value : null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}/pool-admissions${path}`, {
    ...init, cache: 'no-store', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = typeof data.detail === 'string' && response.status < 500 ? data.detail : '';
    throw new Error(detail || (response.status === 401 ? 'Sign in to Operations first.' : 'Pool count is unavailable.'));
  }
  return response.json();
}

function StaffCounter({ data, pending, blocked, onSend }:{
  data: StaffWindow; pending: Pending | null; blocked: boolean;
  onSend: (window: StaffWindow, action: 'change' | 'submit', category?: Category, delta?: number, reason?: string) => void;
}) {
  const [quantity, setQuantity] = useState(1);
  const [correction, setCorrection] = useState(false);
  const [category, setCategory] = useState<Category>('chargeable_adult');
  const [reason, setReason] = useState('');
  const validQuantity = Number.isSafeInteger(quantity) && quantity >= 1 && quantity <= 100;
  return <section className={styles.card} aria-label="Independent count">
    <div className={styles.row}><div><h2>{data.window.split(':').slice(1).join(':').replaceAll('-', ' ')}</h2>
      <span>{data.business_date} · {timeLabel(data.starts_at)}–{timeLabel(data.ends_at)}</span></div>
      <strong>{data.submitted ? 'Submitted' : data.can_count ? 'Counting' : 'Ready to submit'}</strong></div>
    <p className={styles.muted}>{data.side === 'security' ? 'Count each actual first entry; classify re-entry separately.' : 'Count admissions issued at Reception; enter payments in the existing payment form once.'}</p>
    <label className={styles.quantity}>Group size <input type="number" min={1} max={100} value={quantity}
      disabled={!data.can_count || blocked || !!pending} onChange={event => setQuantity(Number(event.target.value))}/></label>
    <div className={styles.grid}>{CATEGORIES.map(key =>
      <button type="button" key={key} className={styles.tally} disabled={!data.can_count || !validQuantity || blocked || !!pending}
        onClick={() => onSend(data, 'change', key, quantity)}>
        <span>{LABELS[key]}</span><strong>{data.counts[key]}</strong>
        <span>{data.can_count ? `+${validQuantity ? quantity : ''}` : ''}</span>
      </button>)}</div>
    <div className={styles.row}><div><strong>Chargeable admissions: {chargeableTotal(data.counts)}</strong><br/><span className={styles.muted}>Total observations: {Object.values(data.counts).reduce((a,b) => a+b,0)}</span></div>
      {data.can_count && <button type="button" disabled={blocked || !!pending} onClick={() => setCorrection(!correction)}>Correct count</button>}</div>
    {correction && data.can_count && <div className={styles.correction}>
      <label>Category <select value={category} onChange={e => setCategory(e.target.value as Category)}>
        {CATEGORIES.map(key => <option key={key} value={key}>{LABELS[key]}</option>)}</select></label>
      <label>Reason <input value={reason} maxLength={500} placeholder="Why was the entry counted twice?" onChange={e => setReason(e.target.value)}/></label>
      <button type="button" disabled={blocked || !!pending || !validQuantity || !reason.trim() || data.counts[category] < quantity}
        onClick={() => onSend(data, 'change', category, -quantity, reason)}>Remove {quantity} from count</button>
    </div>}
    {data.can_submit && <button type="button" className={styles.primary} disabled={blocked || !!pending}
      onClick={() => { if (window.confirm('Submit your independent count? Corrections after this need owner review.')) onSend(data, 'submit'); }}>Submit count</button>}
  </section>;
}

function MobileComparisonRow({ label, security, reception, difference, paid, total = false }:{
  label: string; security: number; reception: number; difference: number; paid: number | string; total?: boolean;
}) {
  return <section aria-label={label} className={styles.mobileCategory + (total ? ' ' + styles.mobileTotal : '')}>
    <h3>{label}</h3><dl><div><dt>Security</dt><dd>{security}</dd></div><div><dt>Reception</dt><dd>{reception}</dd></div>
      <div><dt>Difference</dt><dd>{difference}</dd></div><div><dt>Paid guests</dt><dd>{paid}</dd></div></dl>
  </section>;
}

function OwnerReviewCard({ data, blocked, onCorrect }:{
  data: Review; blocked: boolean;
  onCorrect: (data: Review, side: Side, category: Category, delta: number, reason: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [side, setSide] = useState<Side>('security');
  const [category, setCategory] = useState<Category>('chargeable_adult');
  const [delta, setDelta] = useState(-1);
  const [reason, setReason] = useState('');
  const closed = side === 'security' ? data.security_submitted : data.reception_submitted;
  const current = side === 'security' ? data.security_corrected[category] : data.reception_corrected[category];
  const valid = Number.isSafeInteger(delta) && delta !== 0 && Math.abs(delta) <= 100 && current + delta >= 0;
  return <section className={styles.card}>
    <div className={styles.row}><h2>{data.window}</h2><strong>{data.status === 'matched' ? 'Matched' : 'Review needed'}</strong></div>
    <div className={styles.row}><span>Security: {data.security_submitted ? 'Submitted' : 'Not submitted'}</span>
      <span>Reception: {data.reception_submitted ? 'Submitted' : 'Not submitted'}</span></div>
    {!data.independent && <p role="alert" className={styles.notice}>The same staff identity counted on both sides. Review assignments.</p>}
    {!data.payment_evidence && <p role="status" className={styles.notice}>Payments unavailable: {data.payment_unavailable_reason || 'Verify the pool receipt source first.'} No amount or paid quantity is assumed.</p>}
    {data.payment_evidence && <div className={styles.row}><span>Confirmed net cash {pesos(data.payment_evidence.net_cash_centavos)}</span>
      <span>Confirmed net online {pesos(data.payment_evidence.net_online_centavos)}</span></div>}
    <div className={styles.tableWrap + ' ' + styles.desktopComparison}><table><thead><tr><th scope="col">Category</th><th scope="col">Security</th><th scope="col">Reception</th><th scope="col">Difference</th><th scope="col">Paid guests</th></tr></thead>
      <tbody>{CATEGORIES.map(key => <tr key={key}><th scope="row">{LABELS[key]}</th>
        <td title={`Original: ${data.security_original[key]}`}>{data.security_corrected[key]}</td>
        <td title={`Original: ${data.reception_original[key]}`}>{data.reception_corrected[key]}</td>
        <td>{data.count_difference[key]}</td><td>{data.payment_evidence?.quantities[key] ?? '—'}</td></tr>)}</tbody>
      <tfoot><tr><th scope="row">Total chargeable</th><td>{chargeableTotal(data.security_corrected)}</td><td>{chargeableTotal(data.reception_corrected)}</td><td>{chargeableTotal(data.count_difference)}</td><td>{confirmedPaidTotal(data.payment_evidence?.quantities) ?? '—'}</td></tr></tfoot>
    </table></div>
    <div className={styles.mobileComparison} data-pool-mobile-comparison aria-label="Pool admission comparison by category">
      {CATEGORIES.map(key => <MobileComparisonRow key={key} label={LABELS[key]} security={data.security_corrected[key]} reception={data.reception_corrected[key]}
        difference={data.count_difference[key]} paid={data.payment_evidence?.quantities[key] ?? '—'}/>)}
      <MobileComparisonRow label="Total chargeable" security={chargeableTotal(data.security_corrected)} reception={chargeableTotal(data.reception_corrected)}
        difference={chargeableTotal(data.count_difference)} paid={confirmedPaidTotal(data.payment_evidence?.quantities) ?? '—'} total/>
    </div>
    {data.security_minus_paid && data.reception_minus_paid && <details><summary>Paid admission differences</summary>
      <ul>{CATEGORIES.filter(key => key in (data.security_minus_paid || {})).map(key => <li key={key}>{LABELS[key]}: Security {data.security_minus_paid?.[key]}, Reception {data.reception_minus_paid?.[key]}</li>)}</ul></details>}
    <details><summary>Original count and named history ({data.history.length})</summary>
      <div className={styles.tableWrap + ' ' + styles.desktopComparison}><table><thead><tr><th scope="col">Category</th><th scope="col">Original Security</th><th scope="col">Original Reception</th></tr></thead>
        <tbody>{CATEGORIES.map(key => <tr key={key}><th scope="row">{LABELS[key]}</th><td>{data.security_original[key]}</td><td>{data.reception_original[key]}</td></tr>)}</tbody></table></div>
      <div className={styles.mobileComparison} aria-label="Original admission counts">
        {CATEGORIES.map(key => <section key={key} className={styles.mobileCategory} aria-label={'Original ' + LABELS[key]}><h3>{LABELS[key]}</h3>
          <dl><div><dt>Original Security</dt><dd>{data.security_original[key]}</dd></div><div><dt>Original Reception</dt><dd>{data.reception_original[key]}</dd></div></dl></section>)}
      </div>
      <ul className={styles.history}>{data.history.map((entry, index) => <li key={index}>
        {new Date(entry.recorded_at).toLocaleString('en-PH', { timeZone: 'Asia/Manila' })} · {entry.name} · {entry.side} · {entry.action.replaceAll('_',' ')}
        {entry.category ? ` · ${LABELS[entry.category]} ${entry.delta > 0 ? '+' : ''}${entry.delta}` : ''}{entry.reason ? ` · ${entry.reason}` : ''}
      </li>)}</ul></details>
    {(data.security_submitted || data.reception_submitted) && <button type="button" disabled={blocked} onClick={() => setEditing(!editing)}>Record correction</button>}
    {editing && <div className={styles.correction}>
      <label>Original count <select value={side} onChange={e => setSide(e.target.value as Side)}>
        <option value="security">Security</option><option value="reception">Reception</option>
      </select></label>
      <label>Category <select value={category} onChange={e => setCategory(e.target.value as Category)}>
        {CATEGORIES.map(key => <option key={key} value={key}>{LABELS[key]}</option>)}</select></label>
      <label>Change (+/−) <input type="number" min={-100} max={100} value={delta} onChange={event => setDelta(Number(event.target.value))}/></label>
      <label>Review reason <input maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/></label>
      <button type="button" disabled={blocked || !closed || !valid || !reason.trim()} onClick={() => onCorrect(data,side,category,delta,reason)}>Save correction</button>
    </div>}
  </section>;
}

export default function PoolAdmissionsPage() {
  const expected = useRef<number | null>(null);
  const generation = useRef(0);
  const [current, setCurrent] = useState<Current | null>(null);
  const [review, setReview] = useState<Review[]>([]);
  const [selectedDate, setSelectedDate] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState('');
  const [blocked, setBlocked] = useState(true);
  const dateRef = useRef('');
  const same = useCallback(() => expected.current !== null && currentId() === expected.current, []);
  const cancelReads = useCallback(() => { ++generation.current; }, []);
  const invalidate = useCallback(() => {
    cancelReads();
    setCurrent(null); setReview([]); setBlocked(true);
    setError('Account changed. Reopen Pool Count under your own login.');
  }, [cancelReads]);
  const refresh = useCallback(async () => {
    const attempt = ++generation.current;
    setBlocked(true);
    if (!same()) { invalidate(); return; }
    if (document.hidden) { setCurrent(null); setReview([]); return; }
    try {
      const data = await request<Current>(`?expected_account_id=${expected.current}`);
      if (attempt !== generation.current) return;
      if (!same() || data.account_id !== expected.current) { invalidate(); return; }
      if (data.role === 'owner') {
        const selected = dateRef.current || data.business_date || '';
        dateRef.current = selected;
        const result = await request<{ windows: Review[] }>(`/review?business_date=${encodeURIComponent(selected)}&expected_account_id=${expected.current}`);
        if (attempt !== generation.current) return;
        if (!same()) { invalidate(); return; }
        setReview(result.windows);
        setSelectedDate(selected);
      } else {
        setReview([]);
      }
      setCurrent(data); setBlocked(false); setError('');
    } catch (e) {
      if (attempt !== generation.current) return;
      setCurrent(null); setReview([]); setError((e as Error).message);
    }
  }, [same, invalidate]);

  useEffect(() => {
    expected.current = currentId();
    if (!expected.current) {
      setError('Sign in to Operations and reopen Pool Count.');
      return;
    }
    const check = () => { if (!same()) invalidate(); else void refresh(); };
    const storage = (e: StorageEvent) => { if (e.key === 'cc_user' || e.key === null) check(); };
    const restore = (e: PageTransitionEvent) => { if (e.persisted) check(); };
    void refresh();
    window.addEventListener('storage', storage);
    window.addEventListener('focus', check);
    window.addEventListener('pageshow', restore);
    document.addEventListener('visibilitychange', check);
    return () => {
      cancelReads();
      window.removeEventListener('storage', storage);
      window.removeEventListener('focus', check);
      window.removeEventListener('pageshow', restore);
      document.removeEventListener('visibilitychange', check);
    };
  }, [same, invalidate, refresh, cancelReads]);

  async function send(command: Pending) {
    if (!same()) { invalidate(); return; }
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setPending(command); setError('');
    try {
      await request<unknown>(command.path, { method: 'POST', body: JSON.stringify(command.payload) });
      if (!same()) { invalidate(); return; }
      setPending(null); await refresh();
    } catch (e) {
      if (!same()) { invalidate(); return; }
      const message = (e as Error).message;
      if (message.toLowerCase().includes('account changed')) { invalidate(); return; }
      setBlocked(true); setCurrent(null); setReview([]);
      setError(message + ' Check the count before entering again.');
      // Preserve the original UUID for an uncertain network response.
    } finally { busyRef.current = false; setBusy(false); }
  }

  function command(path: string, revision: number, payload: Record<string, unknown>) {
    if (blocked || pending || busyRef.current || !same()) return;
    void send({ path, payload: { ...payload, request_id: crypto.randomUUID(),
                              expected_account_id: expected.current, expected_revision: revision } });
  }
  return <main className={styles.page}>
    <header className={styles.row}><div><p className={styles.kicker}>Hidden Oasis</p><h1>Pool Count</h1></div><Link href="/">Back to Operations</Link></header>
    {error && <p role="alert" className={styles.notice}>{error}</p>}
    {!current && <div className={styles.row}><Link href="/login">Sign in</Link><button type="button" disabled={!same() || busy} onClick={() => void refresh()}>Check again</button></div>}
    {current && <p className={styles.muted}>{current.name} · {current.role === 'owner' ? 'Owner review' : current.role === 'security' ? 'Security' : 'Reception'}</p>}
    {pending && same() && <section className={styles.card}>
      <p>Entry not yet confirmed. Retry the exact entry, or refresh and check the recorded total before entering anything else.</p>
      <button type="button" disabled={busy} onClick={() => void send(pending)}>Retry same entry</button>
      <button type="button" disabled={busy} onClick={() => { if(window.confirm('Refresh and check the recorded total before counting again?')) { setPending(null); void refresh(); } }}>Refresh count</button>
    </section>}
    {!blocked && current?.role !== 'owner' && current?.windows?.map(data =>
      <StaffCounter key={data.window} data={data} pending={pending} blocked={blocked || busy} onSend={(item, action, category, delta=0, reason='') =>
        command(`/windows/${encodeURIComponent(item.window)}/events`,item.revision,{ action, category:category || null, delta, reason })}/>)}
    {!blocked && current?.role !== 'owner' && current?.windows?.length === 0 && <p>No pool counting window is open.</p>}
    {!blocked && current?.role === 'owner' && <>
      <label>Business date <input type="date" value={selectedDate} disabled={busy || !!pending} onChange={e => {
        const value=e.target.value; if (!value) return; dateRef.current=value; setSelectedDate(value); void refresh();
      }}/></label>
      <p className={styles.muted}>Differences require review, not a presumed cash shortage.</p>
      {review.map(data => <OwnerReviewCard key={data.window} data={data} blocked={busy || !!pending} onCorrect={(item,side,category,delta,reason) =>
        command(`/review/${encodeURIComponent(item.window)}/${side}/corrections`,side==='security'?item.security_revision:item.reception_revision,
                {category,delta,reason})}/>)}
      {!review.length && <p>No recorded pool count for this business date.</p>}
    </>}
    {blocked && current && <p role="status">Checking current account…</p>}
  </main>;
}
