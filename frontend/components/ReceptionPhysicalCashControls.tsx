'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from '@/lib/api';
import { useLatestRequest } from '@/lib/operation-hooks';
import { formatPropertyDateTime } from '@/lib/property-dates';
import type { PhysicalCashReview, PhysicalCashState } from '@/lib/reception';
import { Drawer } from './Drawer';
import styles from './ReceptionPhysicalCashControls.module.css';

type CapturedCount = {
  employeeId: number; sessionId: number; kind: 'opening' | 'closing'; requestId: string;
};

export function ReceptionPhysicalCashControls({ employeeId, state, canReview, refresh }: {
  employeeId?: number; state?: PhysicalCashState | null; canReview: boolean;
  refresh: () => Promise<void>;
}) {
  const [count, setCount] = useState<CapturedCount | null>(null);
  const [amount, setAmount] = useState('');
  const [review, setReview] = useState(false);
  const [rows, setRows] = useState<PhysicalCashReview[]>([]);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [before, setBefore] = useState<number>();
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [working, setWorking] = useState(false);
  const busy = useRef(false);
  const beginReview = useLatestRequest();
  const previousEmployee = useRef(employeeId);
  const countValid = Boolean(count && employeeId === count.employeeId && state?.session_id === count.sessionId
    && state.available && (count.kind === 'opening' ? !state.opening : Boolean(state.opening && !state.closing)));

  useEffect(() => {
    if (previousEmployee.current !== employeeId) {
      previousEmployee.current = employeeId;
      setCount(null); setReview(false); setRows([]); setAmount(''); setError(''); setSaved(false); setBefore(undefined);
      beginReview();
    }
  }, [employeeId, beginReview]);
  useEffect(() => {
    if (count && !countValid && !working) {
      setCount(null); setAmount(''); setError('');
    }
  }, [count, countValid, working]);

  useEffect(() => {
    if (!review || !canReview) {
      beginReview(); setRows([]); setNextBefore(null); setReviewLoading(false);
      if (!canReview) setReview(false);
      return;
    }
    const request = beginReview();
    setRows([]); setNextBefore(null); setError(''); setReviewLoading(true);
    api.reviewReceptionPhysicalCash(before, request.signal).then(data => {
      if (request.isCurrent()) {
        setRows(data.items); setNextBefore(data.next_before_id);
      }
    }).catch(() => {
      if (request.isCurrent()) setError('Could not load the owner review. Close and reopen to retry.');
    }).finally(() => { if (request.isCurrent()) setReviewLoading(false); });
  }, [review, canReview, before, beginReview]);

  function openCount(kind: 'opening' | 'closing') {
    if (!employeeId || !state?.available || busy.current) return;
    setAmount(''); setError(''); setSaved(false);
    setCount({employeeId, sessionId:state.session_id, kind, requestId:crypto.randomUUID()});
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!count || !countValid || busy.current) return;
    busy.current = true; setWorking(true); setError(''); setSaved(false);
    try {
      await api.observeReceptionPhysicalCash(count.sessionId, {
        expected_employee_id: count.employeeId, request_id: count.requestId,
        kind: count.kind, amount_php: amount,
      });
      setCount(null); setAmount(''); setSaved(true);
      await refresh();
    } catch (cause) {
      setError(cause instanceof ApiError && cause.status === 409
        ? 'Drawer or count changed. Check the latest status before entering another count.'
        : 'Could not confirm recording. Retry the same count or refresh first.');
    } finally {
      busy.current = false; setWorking(false);
    }
  }

  if (!state && !canReview) return null;
  return <div className={styles.controls}>
    {state && <>
      <div className={styles.summary}><p><strong>Physical counts:</strong> {state.opening ? 'Opening recorded' : 'Opening not recorded'} · {state.closing ? 'Closing recorded' : 'Closing not recorded'}</p>
      {!state.available && <p>Drawer already in use.</p>}</div>
      {state.available && !state.opening && <button type="button" aria-label="Claim drawer and count opening cash" className={styles.control} onClick={() => openCount('opening')}>Count opening cash</button>}
      {state.available && state.opening && !state.closing && <button type="button" aria-label="Record closing cash" id="record-closing-cash" className={styles.control} onClick={() => openCount('closing')}>Count closing cash</button>}
      <small className={styles.hint}>Actual cash only. Not reconciled in Accounting.</small>
      {saved && <p role="status" className={styles.notice}>Count recorded, not reconciled.</p>}
    </>}
    {canReview && <button type="button" className={styles.control} onClick={() => { setBefore(undefined); setReview(true); }}>Review physical counts</button>}
    <Drawer item={countValid ? {} : null} title={count?.kind === 'opening' ? 'Opening cash count' : 'Closing cash count'} onClose={() => {
      if (!working) {setCount(null); setAmount(''); setError('');}
    }} showSupplemental={false}>
      <p>{state?.drawer_label}</p>
      <p>Enter only the money you physically counted. This is not a ledger balance or a cash reconciliation. Do not enter this count again in Accounting. Complete the assigned Accounting workflow separately.</p>
      <form onSubmit={save}>
        <label className="label">Actual cash counted (PHP)
          <input className="input" type="text" inputMode="decimal" pattern="(0|[1-9][0-9]{0,9})([.][0-9]{1,2})?" maxLength={13} required
            value={amount} disabled={working} onChange={event => setAmount(event.target.value)} />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className="btn primary" disabled={working || !countValid}>{working ? 'Recording…' : 'Record actual count'}</button>
      </form>
    </Drawer>
    <Drawer item={review && canReview ? {} : null} title="Owner physical cash review" onClose={() => {setReview(false); setRows([]); setBefore(undefined);}} showSupplemental={false}>
      <p>Recorded physical observations, not Accounting reconciliations or payments.</p>
      {error && <p role="alert">{error}</p>}
      {rows.map(row => <div className="panel" key={row.id}>
        <strong>{row.kind === 'opening' ? 'Opening' : 'Closing'} · PHP {row.amount_php}</strong>
        <p>{row.employee_name} · Staff ID {row.staff_source_id}</p>
        <p>{row.drawer_label} · Work session {row.session_id}</p>
        <small>{row.property_day} (Manila) · {formatPropertyDateTime(row.recorded_at)} · Recorded, not reconciled</small>
      </div>)}
      {reviewLoading && <p role="status">Loading recorded observations…</p>}
      {!reviewLoading && !rows.length && !error && <p>No recorded observations on this page.</p>}
      {before && <button type="button" className="btn secondary" onClick={() => setBefore(undefined)}>Newest</button>}
      {nextBefore && <button type="button" className="btn secondary" onClick={() => setBefore(nextBefore)}>Older</button>}
    </Drawer>
  </div>;
}
