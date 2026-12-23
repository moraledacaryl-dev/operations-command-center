'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { API_BASE } from '@/lib/api';
import { Top } from '@/components/Top';
import { getStoredUser } from '@/lib/session';
import './housekeeping.css';

type Check = { key: string; label: string; checked: boolean };
type Turnover = {
  id: number | null; room_area_id: number; room_name: string;
  service_date: string; status: string; source: string | null;
  vacated_confirmed: boolean; vacated_at?: string | null; checklist: Check[];
  started_by_id?: number | null; submitted_by_id?: number | null;
  inspected_by_id?: number | null; inspected_at?: string | null;
  rework_note?: string | null;
  guest_stay?: { id: number; checked_in_at: string; checked_out_at: string | null } | null;
  needs_another_clean?: boolean;
  booking_updates?: { status: string; origin: string; check_in: string | null; check_out: string | null; reported_at: string }[];
};
type Board = { date: string; rooms: Turnover[]; can_schedule: boolean; can_clean: boolean; can_inspect: boolean; accounting_connected?: boolean; room_usage_enabled?: boolean };
const STATUS_TEXT: Record<string,string> = {
  'No cleaning request': 'No cleaning request for this date',
  'Needs cleaning': 'Waiting to be cleaned',
  'Cleaning': 'Cleaning in progress',
  'For inspection': 'Needs supervisor inspection',
  'Cleared': 'Inspected and cleared',
  'Needs rework': 'Return for cleaning',
};

function previousGuestClean(row: Turnover) {
  return Boolean(['Cleaning', 'For inspection', 'Cleared'].includes(row.status) && row.vacated_at && row.guest_stay && (!row.guest_stay.checked_out_at || new Date(row.vacated_at).getTime() <= Math.max(new Date(row.guest_stay.checked_in_at).getTime(), new Date(row.guest_stay.checked_out_at).getTime())));
}

function roomPlans(row: Turnover, day: string) {
  const planned = (row.booking_updates || []).filter(update => ['confirmed', 'checked_in', 'checked_out'].includes(update.status));
  return {
    arrival: planned.some(update => update.check_in === day),
    departure: planned.some(update => update.check_out === day),
  };
}

function recordedTime(value: string) {
  return new Intl.DateTimeFormat('en-PH', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Manila' }).format(new Date(value));
}

function propertyDay() {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
}

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(API_BASE + '/housekeeping' + path, {
    ...options, credentials: 'same-origin', cache: 'no-store',
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(res.status >= 500 ? 'Room cleaning is unavailable. Refresh or ask your manager for help.' : typeof body?.detail === 'string' ? body.detail : 'Could not complete this action.');
  }
  return res.json();
}

export default function HousekeepingPage() {
  const [day, setDay] = useState(propertyDay);
  const [data, setData] = useState<Board | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('All');
  const [plans, setPlans] = useState('All');
  const [missingGuestStatus, setMissingGuestStatus] = useState(false);
  const [correcting, setCorrecting] = useState<number | null>(null);
  const [correctionReason, setCorrectionReason] = useState('');
  const [rework, setRework] = useState<Record<number,string>>({});
  const latestRequest = useRef(0);
  const selfId = Number(getStoredUser()?.id || 0);

  const load = useCallback(async () => {
    const requestId = ++latestRequest.current;
    if (!day) {
      setData(null);
      setLoading(false);
      setError('Choose a date to see rooms.');
      return;
    }
    setLoading(true);
    try {
      const value = await call<Board>('/turnovers?service_date=' + encodeURIComponent(day));
      if (requestId !== latestRequest.current) return;
      setData(value);
      setCorrecting(null); setCorrectionReason('');
      setError('');
    } catch (err) {
      if (requestId !== latestRequest.current) return;
      setData(null);
      setError(err instanceof Error ? err.message : 'Could not load room cleaning.');
    } finally { if (requestId === latestRequest.current) setLoading(false); }
  }, [day]);
  useEffect(() => { void load(); }, [load]);

  async function act(row: Turnover, path: string, payload?: object, method = 'POST') {
    setBusy(row.room_area_id);
    setError('');
    try {
      await call(path, { method, ...(payload ? { body: JSON.stringify(payload) } : {}) });
      if (process.env.NEXT_PUBLIC_TRAINING_MODE === 'true' && /\/(check-in|check-out|correct)$/.test(path)) {
        window.dispatchEvent(new CustomEvent('ho-room-status-saved', { detail: { roomId: row.room_area_id } }));
      }
      if (path.endsWith('/correct')) { setCorrecting(null); setCorrectionReason(''); }
      await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save the cleaning update.'); }
    finally { setBusy(null); }
  }

  const board = data?.date === day ? data : null;
  const visible = useMemo(() => (board?.rooms || []).filter(room => {
    const matched = room.room_name.toLowerCase().includes(search.trim().toLowerCase());
    const plan = roomPlans(room, day);
    const matchesPlan = plans === 'All' || (plans === 'Arrivals' && plan.arrival)
      || (plans === 'Departures' && plan.departure) || (plans === 'Both' && plan.arrival && plan.departure);
    const needsStatus = !room.guest_stay && (plan.arrival || plan.departure);
    return matched && matchesPlan && (!missingGuestStatus || day !== propertyDay() || needsStatus) && (status === 'All' || room.status === status);
  }), [board, search, status, plans, day, missingGuestStatus]);
  const missingStatusCount = (board?.rooms || []).filter(room => { const plan = roomPlans(room, day); return !room.guest_stay && (plan.arrival || plan.departure); }).length;
  const counts = useMemo(() => {
    const rooms = board?.rooms || [];
    return {
      waiting: rooms.filter(room => room.status === 'Needs cleaning' || room.status === 'Needs rework' || room.needs_another_clean).length,
      cleaning: rooms.filter(room => room.status === 'Cleaning' && !previousGuestClean(room)).length,
      inspection: rooms.filter(room => room.status === 'For inspection' && !previousGuestClean(room)).length,
      cleared: rooms.filter(room => room.status === 'Cleared' && !previousGuestClean(room)).length,
    };
  }, [board]);

  return <div className="housekeeping-board" aria-busy={loading}>
    <Top title="Room cleaning" right={<Link href="/rooms" className="btn secondary">All rooms</Link>} />
    <p className="hk-intro">This page is for cleaning after checkout. If a guest is staying and asks for cleaning, ask your lead to arrange a time with them.</p>
    <div className="hk-tools">
      <label>Date <input aria-label="Cleaning date" className="input" type="date" value={day} disabled={busy !== null} onChange={e => setDay(e.target.value)} /></label>
      <label>Find room <input aria-label="Find room" className="input" value={search} onChange={e => setSearch(e.target.value)} placeholder="Solace, Perch 1…" /></label>
      <label>Room plans <select aria-label="Room plans" className="select" value={plans} onChange={e => setPlans(e.target.value)}>
        <option value="All">All rooms</option><option>Arrivals</option><option>Departures</option><option value="Both">Arrival and departure</option>
      </select></label>
      <label>Show <select aria-label="Cleaning status" className="select" value={status} onChange={e => setStatus(e.target.value)}>
        <option>All</option>{Object.keys(STATUS_TEXT).map(key => <option key={key} value={key}>{STATUS_TEXT[key]}</option>)}
      </select></label>
      <button type="button" className="btn secondary" disabled={loading} onClick={() => void load()}>Refresh</button>
    </div>
    {board && day === propertyDay() && missingStatusCount > 0 && <p><button type="button" className="btn secondary" aria-pressed={missingGuestStatus} onClick={() => setMissingGuestStatus(value => !value)}>{missingGuestStatus ? "Show all rooms" : `Show ${missingStatusCount} planned room${missingStatusCount === 1 ? "" : "s"} with no guest status`}</button> Ask Front Desk to check the status. No status does not mean the room is empty.</p>}
    {error ? <p role="alert" className="hk-error">{error}</p> : null}
    {board && <div className="hk-counts" aria-label="Cleaning progress">
      <div><strong>{counts.waiting}</strong><span>To clean</span></div>
      <div><strong>{counts.cleaning}</strong><span>Cleaning</span></div>
      <div><strong>{counts.inspection}</strong><span>Inspection</span></div>
      <div><strong>{counts.cleared}</strong><span>Cleared</span></div>
    </div>}
    {!board && loading && <p role="status">Loading rooms…</p>}
    <div className="hk-room-grid">
      {visible.map(row => {
        const { arrival, departure } = roomPlans(row, day);
        const isBusy = loading || busy !== null;
        const guestHere = day === propertyDay() && Boolean(row.guest_stay && !row.guest_stay.checked_out_at);
        const previousClean = previousGuestClean(row);
        const mine = Number(row.started_by_id) === selfId;
        const checks = row.checklist.filter(item => item.checked).length;
        return <article key={row.room_area_id} className="hk-room-card" data-testid={'cleaning-room-' + row.room_area_id}>
          <header><h2>{row.room_name}</h2><span className="hk-status">Cleaning: {previousClean ? "Previous guest’s cleaning" : STATUS_TEXT[row.status] || row.status}</span></header>
          <div className="hk-guest-status">
            <strong>Plans for this date</strong>
            {day < propertyDay() ? <p>Past plans are not shown. Check with Front Desk.</p>
              : arrival || departure ? <p>{arrival && <span>Arrival</span>}{arrival && departure && ' · '}{departure && <span>Departure</span>}</p>
              : <p>No arrival or departure shown. Check with Front Desk.</p>}
            {(arrival || departure) && <p>Planned dates can change. Check guest status before cleaning.</p>}
            <strong>Guest status</strong>
            {day !== propertyDay() ? <p>Guest status is shown for today only.</p>
              : !row.guest_stay ? <p>Not recorded. Check with Front Desk.</p>
              : guestHere ? <p>Checked in. Do not start a checkout clean. <br />Recorded {recordedTime(row.guest_stay.checked_in_at)}.</p>
              : <p>Last checkout recorded. Check with Front Desk before entering. <br />Recorded {recordedTime(row.guest_stay.checked_out_at!)}.</p>}
            {day === propertyDay() && board?.can_schedule && <button type="button" className="btn secondary" disabled={isBusy}
              onClick={() => {
                const action = guestHere ? 'checkout' : 'check-in';
                if (window.confirm(`Record ${action} for ${row.room_name}?`)) {
                  void act(row, guestHere ? `/rooms/${row.room_area_id}/stays/${row.guest_stay!.id}/check-out` : `/rooms/${row.room_area_id}/check-in`);
                }
              }}>{guestHere ? 'Record checkout' : 'Record check-in'}</button>}
            {day === propertyDay() && board?.can_schedule && row.guest_stay && <button type="button" className="btn secondary" disabled={isBusy}
              onClick={() => {
                setCorrecting(row.room_area_id); setCorrectionReason('');
              }}>{guestHere ? 'Correct check-in' : 'Correct checkout'}</button>}
            {correcting === row.room_area_id && row.guest_stay && board?.can_schedule && day === propertyDay() && <form className="hk-correction"
              onSubmit={event => { event.preventDefault(); if (correctionReason.trim().length >= 5) void act(row, `/rooms/${row.room_area_id}/stays/${row.guest_stay!.id}/correct`, { reason: correctionReason.trim(), action: guestHere ? 'void_checkin' : 'undo_checkout' }); }}>
              <p>{guestHere ? 'Remove this check-in if it was recorded by mistake.' : 'Undoing checkout shows the guest as checked in again. Tell Housekeeping if cleaning has started.'}</p>
              <label>What was recorded incorrectly?
                <textarea className="textarea" value={correctionReason} maxLength={400} disabled={isBusy}
                  onChange={event => setCorrectionReason(event.target.value)} placeholder="Example: I selected the wrong room." />
              </label>
              <small>Add a short reason, at least 5 characters. The correction stays in the record.</small>
              <button className="btn" type="submit" disabled={isBusy || correctionReason.trim().length < 5}>{guestHere ? 'Remove check-in record' : 'Undo checkout'}</button>
              <button className="btn secondary" type="button" disabled={isBusy} onClick={() => setCorrecting(null)}>Cancel correction</button>
            </form>}
            {process.env.NEXT_PUBLIC_TRAINING_MODE === 'true' && <div data-room-practice-check={row.room_area_id} />}
            {guestHere && ['Cleaning', 'For inspection'].includes(row.status) && <p>Cleaning was already in progress. Tell your lead and check with Front Desk.</p>}
            {previousClean && <p>This cleaning was for an earlier guest. {guestHere ? 'Tell your lead and wait until checkout.' : 'Schedule another clean.'}</p>}
            {row.needs_another_clean && board?.can_schedule && <button type="button" className="btn" disabled={isBusy}
              onClick={() => void act(row, '/turnovers', { room_area_id: row.room_area_id, service_date: day })}>Schedule another clean</button>}
          </div>
          {!previousClean && (row.id === null ? <>
            {board?.can_schedule && <button type="button" className="btn" disabled={isBusy}
              onClick={() => void act(row, '/turnovers', { room_area_id: row.room_area_id, service_date: day })}>Schedule cleaning</button>}
          </> : <>
            {!row.vacated_confirmed && !guestHere ? <div className="hk-warning">
              <strong>Waiting for Front Desk.</strong>
              <p>{day > propertyDay() ? 'Front Desk can confirm the room is empty on the cleaning date.' : 'Front Desk needs to confirm the guest has left.'}</p>
              {day <= propertyDay() && board?.can_schedule && <button type="button" className="btn" disabled={isBusy}
                onClick={() => { if (window.confirm('Has the guest left and is the room empty?')) void act(row, '/turnovers/' + row.id + '/confirm-vacated'); }}>
                Confirm guest has left</button>}
            </div> : null}
            {row.status === 'Needs rework' && <p className="hk-warning"><strong>Check again:</strong> {row.rework_note || 'The supervisor asked for another clean.'}</p>}
            {day <= propertyDay() && !guestHere && row.vacated_confirmed && ['Needs cleaning', 'Needs rework'].includes(row.status) && board?.can_clean && <button type="button"
              className="btn" disabled={isBusy} onClick={() => void act(row, '/turnovers/' + row.id + '/start')}>Start cleaning</button>}
            {['Cleaning', 'For inspection', 'Cleared'].includes(row.status) && <>
              <div className="hk-check-progress"><strong>Checklist</strong><span>{checks} of {row.checklist.length} finished</span></div>
              <div className="hk-checklist">
                {row.checklist.map(item => <label key={item.key}>
                  <input type="checkbox" checked={item.checked} disabled={isBusy || row.status !== 'Cleaning' || !mine || !board?.can_clean}
                    onChange={event => void act(row, '/turnovers/' + row.id + '/items/' + item.key, { checked: event.target.checked }, 'PATCH')} />
                  <span>{item.label}</span>
                </label>)}
              </div>
            </>}
            {board?.room_usage_enabled && board.can_clean && row.id && ['Cleaning', 'For inspection', 'Cleared', 'Needs rework'].includes(row.status) && <RoomSupplies turnoverId={row.id} />}
            {row.status === 'Cleaning' && mine && board?.can_clean && <button className="btn" type="button"
              disabled={isBusy || checks !== row.checklist.length}
              onClick={() => void act(row, '/turnovers/' + row.id + '/submit')}>Send for inspection</button>}
            {row.status === 'For inspection' && <div className="hk-inspect">
              <p><strong>Waiting for inspection.</strong> A different supervisor must check this room.</p>
              {board?.can_inspect && row.started_by_id !== selfId && <>
                <button className="btn" disabled={isBusy} onClick={() => void act(row, '/turnovers/' + row.id + '/inspect', { cleared: true })}>Approve cleaning</button>
                <label>What needs fixing? <textarea className="textarea" value={rework[row.id!] || ''} onChange={event => setRework(v => ({ ...v, [row.id!]: event.target.value }))} placeholder="Example: Bathroom mirror still has water marks." /></label>
                <button className="btn secondary" disabled={isBusy || (rework[row.id!] || '').trim().length < 5}
                  onClick={() => void act(row, '/turnovers/' + row.id + '/inspect', { cleared: false, note: rework[row.id!] })}>Return for cleaning</button>
              </>}
            </div>}
            {row.status === 'Cleared' && !previousClean && <p className="hk-cleared">Cleaning approved. Check the booking before assigning the room.</p>}
          </>)}
        </article>;
      })}
    </div>
    {board && !visible.length && <p role="status">No rooms match this view.</p>}
  </div>;
}

type SupplyOption = { id: string; name: string; unit: string };
type SupplyState = { status: string; lines: { item_id: string; quantity: string }[]; catalog: { location: string; items: SupplyOption[] }; can_record: boolean; can_approve: boolean; submitted_by_name?: string };
function RoomSupplies({ turnoverId }: { turnoverId: number }) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<SupplyState | null>(null);
  const [quantities, setQuantities] = useState<Record<string,string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const path = '/turnovers/' + turnoverId + '/supplies';
  async function load() {
    setBusy(true); setError('');
    try {
      const value = await call<SupplyState>(path);
      setState(value);
      setQuantities(Object.fromEntries(value.lines.map(line => [line.item_id, String(line.quantity)])));
    } catch { setError('Room supplies are unavailable. Ask your lead for help.'); }
    finally { setBusy(false); }
  }
  async function submit(approve: boolean) {
    setBusy(true); setError('');
    try {
      const lines = Object.entries(quantities).filter(([,quantity]) => Number(quantity)>0).map(([item_id,quantity])=>({item_id,quantity}));
      await call(path+(approve?'/approve':''), {method:approve?'POST':'PUT', ...(approve?{}:{body:JSON.stringify({lines})})});
      await load();
    } catch(e) { setError(e instanceof Error?e.message:'Could not save supplies.'); }
    finally {setBusy(false);}
  }
  return <div className="hk-supplies">
    <button type="button" className="btn secondary" aria-expanded={open} onClick={()=>{setOpen(!open);if(!open) void load();}}>{open?'Hide supplies':'Record supplies used'}</button>
    {open && <>
      {busy && <p role="status">Checking supplies…</p>}
      {error && <p role="alert">{error}</p>}
      {state && <>
        <p><strong>{state.status}</strong> · {state.catalog.location}</p>
        <p>Actual consumables only. Reusable towels and linen are separate.</p>
        {state.submitted_by_name && <p>Recorded by {state.submitted_by_name}</p>}
        {state.catalog.items.filter(item=>state.can_record || Number(quantities[item.id])>0).map(item=><label key={item.id} className="hk-supply-line">{item.name} ({item.unit})
          <input aria-label={item.name+' ('+item.unit+')'} className="input" inputMode="decimal" type="number" min="0" step="any" value={quantities[item.id]||''} disabled={busy||!state.can_record} onChange={e=>setQuantities(v=>({...v,[item.id]:e.target.value}))}/>
        </label>)}
        {state.can_record && <button className="btn" disabled={busy||!Object.values(quantities).some(v=>Number(v)>0)} onClick={()=>void submit(false)}>Save for lead review</button>}
        {state.can_approve && <button className="btn" disabled={busy} onClick={()=>void submit(true)}>{state.status==='Posting'?'Retry same approval':'Approve actual supplies used'}</button>}
        {state.status==='Posted' && <p>Stock usage recorded. Ask your lead to reconcile any correction or rework supplies.</p>}
      </>}
    </>}
  </div>;
}
