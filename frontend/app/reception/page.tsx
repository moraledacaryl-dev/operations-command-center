'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Drawer } from '@/components/Drawer';
import { Icon, type IconName } from '@/components/Icon';
import { OwnerNoticeInbox, useOwnerNoticeInbox } from '@/components/OwnerNoticeInbox';
import { ReceptionPhysicalCashControls } from '@/components/ReceptionPhysicalCashControls';
import { api, ApiError } from '@/lib/api';
import { useLatestRequest } from '@/lib/operation-hooks';
import { formatPropertyDateTime, propertyDateInput } from '@/lib/property-dates';
import type { ReceptionDrawerSummary, ReceptionSnapshot } from '@/lib/reception';
import { receptionShortcuts } from '@/lib/reception-shortcuts';
import { freshReceptionSource, ReceptionDepartmentDetails, ReceptionStaffDetails } from './source-details';
import { pendingBreakfastLabel, ReceptionPendingBreakfastDetails } from './pending-breakfast-details';
import { clearStoredUser, getStoredUser, setCurrentDepartmentId } from '@/lib/session';
import { loginPath } from '@/lib/auth-return';
import styles from './reception.module.css';

const REFRESH_MS = 60_000;
// Enable each shortcut only after Reception access to its destination is verified.
const receptionBeds24Url = process.env.NEXT_PUBLIC_RECEPTION_BEDS24_LINK_ENABLED === 'true' ? 'https://beds24.com/control2.php' : undefined;
// Verified against the authenticated Beds24 booking-list click-through. Construct
// the fixed host URL only from a validated canonical provider ID, never an
// Accounting BOOK- reference, guest name, OTA reference or supplied URL.
function beds24BookingUrl(id?: string) {
  return typeof id === 'string' && id === id.trim() && /^[1-9][0-9]{0,19}$/.test(id) ? `https://beds24.com/control2.php?ajax=bookedit&id=${id}&tab=1` : null;
}
const beds24BookingListUrl = 'https://beds24.com/control3.php?pagetype=bookingslist';
// Each destination requires its own verified flag; no generic app fallback.
const { accounting: receptionAccountingUrl, breakfast: receptionBreakfastUrl, tickets: receptionTicketsUrl } = receptionShortcuts({
  accounting: process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED,
  breakfast: process.env.NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED,
  tickets: process.env.NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED,
});
const receptionStaffUrl = process.env.NEXT_PUBLIC_RECEPTION_STAFF_LINK_ENABLED === 'true' ? process.env.NEXT_PUBLIC_STAFF_PAYROLL_APP_URL : undefined;

const time = new Intl.DateTimeFormat('en-PH', { timeZone: 'Asia/Manila', hour: 'numeric', minute: '2-digit' });
const date = new Intl.DateTimeFormat('en-PH', { timeZone: 'Asia/Manila', weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
const manilaCalendar = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit', day: '2-digit' });
function manilaDay(value: Date) {
  const parts = manilaCalendar.formatToParts(value);
  return ['year', 'month', 'day'].map(type => parts.find(part => part.type === type)?.value).join('-');
}
function compactBookingTime(value: string, now: Date | null) {
  const timestamp = new Date(value);
  return now && manilaDay(timestamp) === manilaDay(now) ? time.format(timestamp) : formatPropertyDateTime(value);
}
const roles: Record<string, string> = { owner: 'Owner', admin: 'Admin', manager: 'Manager', supervisor: 'Supervisor', lead: 'Team lead', staff: 'Staff' };

function useReception() {
  const beginRequest = useLatestRequest();
  const [snapshot, setSnapshot] = useState<ReceptionSnapshot | null>(null);
  const [status, setStatus] = useState<'loading' | 'current' | 'unavailable' | 'denied'>('loading');
  const refresh = useCallback(async () => {
    const request = beginRequest();
    try {
      const next = await api.reception(request.signal);
      if (request.isCurrent()) {
        setSnapshot(next);
        setStatus('current');
        return next;
      }
    } catch (error) {
      if (!request.isCurrent()) return;
      setSnapshot(null);
      setStatus(error instanceof ApiError && error.status === 403 ? 'denied' : 'unavailable');
    }
    return null;
  }, [beginRequest]);

  useEffect(() => {
    const refreshVisible = () => { if (!document.hidden) void refresh(); };
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) {
        setSnapshot(null);
        setStatus('loading');
        void refresh();
      }
    };
    const sessionChanged = (event: StorageEvent) => {
      if (event.key === 'cc_user' || event.key === null) {
        setSnapshot(null);
        setStatus('loading');
        void refresh();
      }
    };
    void refresh();
    const timer = window.setInterval(refreshVisible, REFRESH_MS);
    document.addEventListener('visibilitychange', refreshVisible);
    window.addEventListener('pageshow', restore);
    window.addEventListener('storage', sessionChanged);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshVisible);
      window.removeEventListener('pageshow', restore);
      window.removeEventListener('storage', sessionChanged);
    };
  }, [refresh]);

  return { snapshot, status, refresh };
}

function useInventory(employeeId: number | undefined, canReceive: boolean) {
  const [deliveries, setDeliveries] = useState<{ employeeId: number; count: number } | null>(null);
  const [stockEmployeeId, setStockEmployeeId] = useState<number | null>(null);
  useEffect(() => {
    setDeliveries(null);
    setStockEmployeeId(null);
    if (employeeId === undefined) return;
    let request: AbortController | undefined;
    const refresh = () => {
      if (document.hidden || (request && !request.signal.aborted)) return;
      const controller = new AbortController();
      request = controller;
      const stock = api.stockRequestAccess(controller.signal).then(
        result => { if (!controller.signal.aborted) setStockEmployeeId(result.enabled ? employeeId : null); },
        () => { if (!controller.signal.aborted) setStockEmployeeId(null); },
      );
      const incoming = canReceive ? api.expectedDeliveries(controller.signal).then(
        rows => { if (!controller.signal.aborted) setDeliveries({ employeeId, count: rows.length }); },
        () => { if (!controller.signal.aborted) setDeliveries(null); },
      ) : Promise.resolve();
      void Promise.allSettled([stock, incoming]).then(() => { if (request === controller) request = undefined; });
    };
    refresh();
    const timer = window.setInterval(refresh, REFRESH_MS);
    return () => {
      window.clearInterval(timer);
      request?.abort();
    };
  }, [employeeId, canReceive]);
  return {
    deliveryCount: canReceive && deliveries && deliveries.employeeId === employeeId ? deliveries.count : null,
    canRequestStock: employeeId !== undefined && stockEmployeeId === employeeId,
  };
}

function Card({ title, icon, children, actions, headerAction }: {
  title: string; icon: IconName; children: ReactNode; actions?: ReactNode; headerAction?: ReactNode;
}) {
  return <section className={styles.card}>
    <div className={styles.cardHeading}><h2><span className={styles.cardIcon}><Icon name={icon} /></span>{title}</h2>{headerAction && <div className={styles.headerAction}>{headerAction}</div>}</div>
    <div className={styles.cardBody}>{children}</div>
    {actions && <div className={styles.cardActions}>{actions}</div>}
  </section>;
}

function Metric({ label, value }: { label: string; value: number | null | undefined }) {
  return <div className={styles.metric}><dt>{label}</dt><dd>{value ?? <span aria-label="Unavailable">—</span>}</dd></div>;
}

function RouteLink({ href, children, onClick }: { href: string; children: ReactNode; onClick?: () => void }) {
  return <Link href={href} onClick={onClick} className={styles.route}><span>{children}</span><Icon name="arrow" /></Link>;
}
function ExternalLink({ href, children }: { href: string | undefined; children: ReactNode }) { return href ? <a href={href} className={styles.route} target="_blank" rel="noopener noreferrer"><span>{children} (new tab)</span><Icon name="arrow" /></a> : null; }


function StatusRow({ label, value }: { label: string; value: ReactNode }) {
  return <div className={styles.line}><dt>{label}</dt><dd>{value}</dd></div>;
}

function freshAccounting<T extends { business_date: string; currency: string; fetched_at: string }>(
  candidate: T | null | undefined, ready: Date | null,
): T | null {
  if (!candidate || !ready || candidate.currency !== 'PHP') return null;
  // Use the current browser time, not a clock tick from before the request.
  const current = new Date();
  const age = current.getTime() - Date.parse(candidate.fetched_at);
  return age >= 0 && age < 120_000 && propertyDateInput(current.toISOString()) === candidate.business_date
    ? candidate : null;
}

function drawerAmount(value: string): string {
  // Present exact decimal strings with familiar pesos; never convert to float.
  const negative = value.startsWith('-');
  const [whole, fraction = ''] = (negative ? value.slice(1) : value).split('.');
  const decimals = fraction.replace(/0+$/, '').padEnd(2, '0');
  return `${negative ? '−' : ''}₱${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${decimals}`;
}

function DrawerSummary({ summary }: { summary: ReceptionDrawerSummary }) {
  const countAvailable = summary.reconciliation_status === 'closed' &&
    summary.counted_cash !== null && summary.variance !== null;
  const countStatus = summary.reconciliation_status === 'missing' ? 'Not counted' :
    ['open', 'counted', 'reviewed', 'discrepancy_flagged'].includes(summary.reconciliation_status) ?
      'Not closed' : 'Unavailable';
  const pair = (first: string, second: string) => `${drawerAmount(first)} / ${drawerAmount(second)}`;
  return <>
    <p className={styles.caption}>Reception drawer · updated {time.format(new Date(summary.fetched_at))}</p>
    <dl className={`${styles.rows} ${styles.drawerRows}`}>
      <StatusRow label="Opening / expected ledger" value={pair(summary.opening_ledger, summary.expected_cash)} />
      <StatusRow label="Money in / out" value={pair(summary.money_in, summary.money_out)} />
      <StatusRow label="Transfers in / out" value={pair(summary.transfer_in, summary.transfer_out)} />
      <StatusRow label="Counted cash / variance" value={countAvailable
        ? pair(summary.counted_cash!, summary.variance!) : countStatus} />
    </dl>
    <p className={`${styles.note} ${styles.drawerNote}`}>Drawer movement, not sales. Online &amp; physical opening unavailable.</p>
  </>;
}

export default function ReceptionPage() {
  const { snapshot, status, refresh } = useReception();
  const [sessionHint, setSessionHint] = useState<number>();
  const [now, setNow] = useState<Date | null>(null);
  const cash = freshAccounting(snapshot?.accounting_cash, now);
  const drawerSummary = freshAccounting(snapshot?.accounting_drawer_summary, now);
  const posSummary = freshReceptionSource(snapshot?.pos_summary, now);
  const pendingBreakfast = freshReceptionSource(snapshot?.pending_breakfast, now);
  const staffing = freshReceptionSource(snapshot?.staffing, now);
  const scheduledNames = Array.from(new Set(staffing?.schedule.shifts_today?.filter(s => s.scheduled_now).map(s => s.display_name) ?? []));
  const [drawer, setDrawer] = useState<'start' | 'end' | 'notices' | 'departments' | 'staff' | 'breakfast' | 'rooms' | null>(null);
  const [shiftSubmitting, setShiftSubmitting] = useState(false);
  const shiftInFlight = useRef(false);
  const shiftRequest = useRef<string | null>(null);
  // In-memory only: an intentional visit to the closing count can return
  // to the exact same named work-session draft, never another staff member.
  const resumeClosingAfterCash = useRef(false);
  const shiftIntent = useRef<{employeeId:number; mode:'start'|'end'; previousId:number|null; activeId:number|null} | null>(null);
  const [closedShiftNotice, setClosedShiftNotice] = useState(false);
  const [shiftError, setShiftError] = useState('');
  const [shiftReadbackRequired, setShiftReadbackRequired] = useState(false);
  const [firstReview, setFirstReview] = useState(false);
  const [secondReview, setSecondReview] = useState(false);
  const [handoverNote, setHandoverNote] = useState('');
  const workSession = snapshot?.work_session;
  const activeShift = workSession?.active;
  const physicalCash = snapshot?.physical_cash;
  const closingCountPending = Boolean(physicalCash?.available && physicalCash.opening && !physicalCash.closing);
  const openingCountPending = Boolean(activeShift && physicalCash?.available && !physicalCash.opening);
  const [signingOut, setSigningOut] = useState(false);
  const [signoutError, setSignoutError] = useState(false);
  const signoutInFlight = useRef(false);
  const employee = snapshot?.employee;
  const ownerInbox = useOwnerNoticeInbox(status === 'denied' ? undefined : employee?.id ?? sessionHint);
  const featuredNotice = ownerInbox.inbox?.items[0];
  const { deliveryCount, canRequestStock } = useInventory(employee?.id, Boolean(snapshot?.can_receive));

  useEffect(() => {
    const readSession = () => {
      const id = getStoredUser()?.id;
      setSessionHint(typeof id === 'number' ? id : undefined);
    };
    readSession();
    window.addEventListener('storage', readSession);
    setNow(new Date());
    const interval = window.setInterval(() => setNow(new Date()), 15_000);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener('storage', readSession);
    };
  }, []);

  const selectFrontDesk = () => {
    if (snapshot?.front_desk_id) setCurrentDepartmentId(snapshot.front_desk_id);
  };

  async function signOut() {
    if (signoutInFlight.current) return;
    signoutInFlight.current = true;
    setSignoutError(false);
    setSigningOut(true);
    try {
      await api.logout();
      clearStoredUser();
      window.location.replace(loginPath('/reception'));
    } catch {
      signoutInFlight.current = false;
      setSigningOut(false);
      setSignoutError(true);
    }
  }

  function openShiftDrawer(mode: 'start' | 'end') {
    if (shiftInFlight.current || shiftReadbackRequired) return;
    const previous = shiftIntent.current;
    const resume = mode === 'end' && resumeClosingAfterCash.current && employee && workSession && activeShift &&
      previous?.mode === 'end' && previous.employeeId === employee.id &&
      previous.previousId === workSession.last_session_id && previous.activeId === activeShift.id;
    resumeClosingAfterCash.current = false;
    if (resume) {
      setDrawer('end');
      return;
    }
    setFirstReview(false);
    setSecondReview(false);
    setHandoverNote('');
    setShiftError('');
    setShiftReadbackRequired(false);
    shiftRequest.current = null;
    shiftIntent.current = employee && workSession ? {
      employeeId: employee.id, mode, previousId: workSession.last_session_id,
      activeId: activeShift?.id ?? null,
    } : null;
    setClosedShiftNotice(false);
    setDrawer(mode);
  }

  const visibleEmployeeId = useRef<number | undefined>(employee?.id);
  useEffect(() => {
    if (visibleEmployeeId.current !== employee?.id) {
      visibleEmployeeId.current = employee?.id;
      setDrawer(current => current === 'start' || current === 'end' || current === 'staff' || current === 'departments' || current === 'breakfast' || current === 'rooms' ? null : current);
      setFirstReview(false);
      setSecondReview(false);
      setHandoverNote('');
      setShiftError('');
      setShiftReadbackRequired(false);
      shiftRequest.current = null;
      shiftIntent.current = null;
      resumeClosingAfterCash.current = false;
      setClosedShiftNotice(false);
    }
  }, [employee?.id]);

  // Discard abandoned cash-return drafts on any identity/session transition,
  // including an unavailable snapshot. Never retain or submit them to a new
  // session even if the same staff account later returns.
  useEffect(() => {
    const intent = shiftIntent.current;
    if (resumeClosingAfterCash.current && (!intent ||
        intent.employeeId !== employee?.id || intent.previousId !== workSession?.last_session_id ||
        intent.activeId !== (activeShift?.id ?? null))) {
      resumeClosingAfterCash.current = false;
      shiftIntent.current = null;
      setFirstReview(false);
      setSecondReview(false);
      setHandoverNote('');
      setShiftError('');
    }
  }, [employee?.id, workSession?.last_session_id, activeShift?.id]);

  function goToClosingCash() {
    const intent = shiftIntent.current;
    resumeClosingAfterCash.current = Boolean(intent?.mode === 'end' && employee && workSession && activeShift &&
      intent.employeeId === employee.id && intent.previousId === workSession.last_session_id &&
      intent.activeId === activeShift.id);
    setDrawer(null);
    window.setTimeout(() => document.getElementById('record-closing-cash')?.focus(), 0);
  }

  async function checkShiftResult() {
    const intent = shiftIntent.current;
    if (!intent || shiftInFlight.current) return;
    shiftInFlight.current = true;
    setShiftSubmitting(true);
    try {
      const current = await refresh();
      // Never accept another request or a later employee's work as this result.
      if (!current || shiftIntent.current !== intent) return;
      if (current.employee?.id !== intent.employeeId || getStoredUser()?.id !== intent.employeeId || !current.work_session) {
        setDrawer(null);
        shiftRequest.current = null;
        shiftIntent.current = null;
        resumeClosingAfterCash.current = false;
        setShiftReadbackRequired(false);
        return;
      }
      const session = current.work_session;
      if (session.last_session_id === intent.previousId && (session.active?.id ?? null) === intent.activeId) {
        setShiftReadbackRequired(false);
        setShiftError('The same work session is still current. Review the checklist before trying again.');
        return;
      }
      setDrawer(null);
      shiftRequest.current = null;
      shiftIntent.current = null;
      resumeClosingAfterCash.current = false;
      setShiftReadbackRequired(false);
      // The current source confirms the previous session is closed, not that
      // this specific handover write succeeded. No automatic logout or repeat.
      if (intent.mode === 'end' && !session.active && session.last_session_id === intent.activeId) setClosedShiftNotice(true);
    } finally {
      shiftInFlight.current = false;
      setShiftSubmitting(false);
    }
  }

  async function saveShift() {
    if (shiftReadbackRequired || !employee || !workSession || !firstReview || !secondReview || shiftInFlight.current || (drawer === 'end' && closingCountPending)) return;
    const intent = shiftIntent.current;
    if (!intent || intent.employeeId !== employee.id || intent.mode !== drawer ||
        intent.previousId !== workSession.last_session_id || intent.activeId !== (activeShift?.id ?? null)) {
      setShiftError('The work session changed. Close this checklist and open it again.');
      return;
    }
    const expectedEmployee = intent.employeeId;
    const mode = intent.mode;
    shiftInFlight.current = true;
    setShiftSubmitting(true);
    setShiftError('');
    try {
      if (mode === 'start' && !activeShift) {
        shiftRequest.current ??= crypto.randomUUID();
        await api.startReceptionWorkSession({
          expected_employee_id: expectedEmployee,
          request_id: shiftRequest.current,
          previous_session_id: intent.previousId,
          handover_reviewed: firstReview, priorities_reviewed: secondReview,
        });
      } else if (mode === 'end' && intent.activeId !== null) {
        await api.endReceptionWorkSession(intent.activeId, {
          expected_employee_id: expectedEmployee, tasks_reviewed: firstReview,
          handover_reviewed: secondReview, handover_note: handoverNote,
        });
      } else return;
      setDrawer(null);
      shiftRequest.current = null;
      shiftIntent.current = null;
      resumeClosingAfterCash.current = false;
      // Logout revokes all sessions for the account. Never auto-revoke a
      // newer work session from a delayed/retried close in another tab.
      if (mode === 'end' && getStoredUser()?.id === expectedEmployee) setClosedShiftNotice(true);
      await refresh();
    } catch (error) {
      setShiftReadbackRequired(true);
      setShiftError(error instanceof ApiError && error.status === 409
        ? 'The session changed. Refresh and check your shift before trying again.'
        : 'Could not confirm the work session. Refresh to check whether it was saved, then try again.');
    } finally {
      shiftInFlight.current = false;
      setShiftSubmitting(false);
    }
  }

  const lastBookingUpdate = snapshot?.bookings.last_update_at;
  const scheduleCandidate = snapshot?.booking_schedule;
  const scheduleAge = now && scheduleCandidate ? now.getTime() - Date.parse(scheduleCandidate.fetched_at) : NaN;
  const sourceAge = now && scheduleCandidate ? now.getTime() - Date.parse(scheduleCandidate.source_read_finished_at) : NaN;
  const bookingSchedule = now && scheduleCandidate && scheduleCandidate.business_date === manilaDay(now)
    && scheduleAge >= -20_000 && scheduleAge < 120_000
    && sourceAge >= -20_000 && sourceAge < 120_000 ? scheduleCandidate : null;
  const candidateEvidence = snapshot?.booking_source_evidence;
  const evidenceAge = now && candidateEvidence ? now.getTime() - Date.parse(candidateEvidence.fetched_at) : NaN;
  const bookingEvidence = evidenceAge >= -20_000 && evidenceAge < 120_000 ? candidateEvidence : null;
  const listCandidate = snapshot?.booking_mirror_list;
  const listAge = now && listCandidate ? now.getTime() - Date.parse(listCandidate.fetched_at) : NaN;
  const bookingList = now && listCandidate && listCandidate.business_date === manilaDay(now)
    && listAge >= -20_000 && listAge < 120_000 ? listCandidate : null;
  // A refreshed list can drop earlier rows while a booking link has focus.
  // Keep each validated destination stable, including repeated mirror rows.
  const linkOccurrences = new Map<string, number>();
  const knownBookingCounts = bookingList?.rows.reduce((counts, row) => {
    counts[row.schedule]++;
    return counts;
  }, { arrival: 0, checkout: 0, overnight: 0 });
  const housekeeping = snapshot?.housekeeping;
  const loadedAt = snapshot?.read_at;
  return <main className={styles.page} id="workspace-main" tabIndex={-1}>
    <header className={styles.header}>
      <div className={styles.brand}>
        <span className={styles.brandMark}><Icon name="leaf" /></span>
        <div><p>Hidden Oasis</p><h1>Reception Command Center</h1></div>
      </div>
      <div className={styles.headerInfo}>
        <div className={styles.headerLine}><strong>{now ? time.format(now) : '—'}</strong><span>Manila time</span></div>
        <span>{now ? date.format(now) : 'Asia/Manila'}</span>
      </div>
      <div className={styles.headerInfo}>
        <div className={styles.headerLine}><strong>{employee?.name ?? 'Session'}</strong>{employee && <span>{roles[employee.role] ?? employee.role}</span>}</div>
        <span>{activeShift ? <>Started {formatPropertyDateTime(activeShift.started_at)}</> : workSession ? 'No work session open' : 'Shift start unavailable'}</span>
      </div>
      <div className={styles.headerActions}>
        {employee && <>
          {(!workSession || !activeShift) && <button type="button" className={styles.lightButton} onClick={() => openShiftDrawer('start')}>Start Shift</button>}
          {(!workSession || activeShift) && <button type="button" className={styles.lightButton} onClick={() => openShiftDrawer('end')}>End Shift</button>}
        </>}
        <button type="button" className={styles.signout} aria-label="Sign out" title="Sign out" onClick={signOut} disabled={signingOut}><Icon name="logout" /></button>
      </div>
    </header>

    <div className={styles.statusBar}>
      <div role="status" className={styles.connection}>
        <span className={status === 'current' ? styles.online : styles.offline} />
        {loadedAt ? <>Operations updated {time.format(new Date(loadedAt))}</> :
          status === 'loading' ? 'Checking Operations…' : status === 'denied' ? 'Reception access required' : 'Operations unavailable'}
      </div>
      {status !== 'denied' && <section className={styles.ownerPanel} aria-label="From the Owner">
        <button type="button" className={styles.ownerInbox} aria-haspopup="dialog" onClick={() => setDrawer('notices')}>
          <Icon name="bell" /><strong>From the Owner</strong>
          {ownerInbox.inbox && <span className={styles.unread}>{ownerInbox.inbox.unread} unread</span>}
          {featuredNotice?.urgent && <span className="pill urgent">Urgent</span>}
          <span className={styles.ownerPreview}>{featuredNotice?.title ?? (ownerInbox.failure ? 'Unavailable' : ownerInbox.inbox ? 'No active notices' : 'Loading…')}</span>
        </button>
      </section>}
      {closedShiftNotice && workSession && !activeShift && <span role="status">Work session closed. Sign out before leaving.</span>}
      {signoutError && <span role="alert">Sign-out failed. Try again.</span>}
      <button type="button" className={styles.refresh} onClick={() => void refresh()} aria-label="Refresh Operations"><Icon name="refresh" />Refresh</button>
    </div>

    {snapshot ? <div className={styles.grid}>
            <Card title="Rooms & Guests" icon="rooms" actions={<><ExternalLink href={receptionBeds24Url}>Open Beds24</ExternalLink><RouteLink href="/housekeeping">Room readiness</RouteLink></>}>
        {bookingSchedule ? <>
          <p className={styles.caption}>Beds24 scheduled booking groups today</p>
          <dl className={styles.metrics}>
            <Metric label="Scheduled arrivals" value={bookingSchedule.scheduled_arrival_booking_groups} />
            <Metric label="Scheduled checkouts" value={bookingSchedule.scheduled_checkout_booking_groups} />
            <Metric label="Overnight groups" value={bookingSchedule.scheduled_overnight_booking_groups} />
          </dl>
          <p className={`${styles.note} ${styles.bookingNote}`}>Read {compactBookingTime(bookingSchedule.source_read_finished_at, now)}. Actual checkouts and in-house guests unverified.</p>
        </> : bookingList && knownBookingCounts ? <>
          <p className={styles.caption}>Known Accounting bookings · partial schedule</p>
          <dl className={styles.metrics}>
            <Metric label="Known scheduled arrivals" value={knownBookingCounts.arrival} />
            <Metric label="Known scheduled checkouts" value={knownBookingCounts.checkout} />
            <Metric label="Known overnight groups" value={knownBookingCounts.overnight} />
          </dl>
          <p className={`${styles.note} ${styles.bookingNote}`}>Actual arrivals, departures and in-house guests unverified. Not a complete list.
            {bookingEvidence?.latest_linked_successful_mirror_at && <> Last booking sync: {compactBookingTime(bookingEvidence.latest_linked_successful_mirror_at, now)}.</>}
            {bookingEvidence?.latest_mapped_error_attempt_at && <> A mapped sync error was recorded {compactBookingTime(bookingEvidence.latest_mapped_error_attempt_at, now)}.</>}
          </p>
        </> : <>
          <p className={styles.caption}>{snapshot.bookings.property_scope_only ? "Property sync · not a full schedule" : "Partial Accounting reports · not a full schedule"}</p>
          <dl className={styles.metrics}>
            <Metric label="Reported arrivals" value={snapshot.bookings.arrivals} />
            <Metric label="Reported checkouts" value={snapshot.bookings.checkouts} />
            <Metric label="In-house guests" value={null} />
          </dl>
          <p className={`${styles.note} ${styles.bookingNote}`}>{lastBookingUpdate
            ? <>{snapshot.bookings.stale ? 'Older reports. ' : ''}Last report {compactBookingTime(lastBookingUpdate, now)}. </>
            : snapshot.bookings.property_scope_only ? "Unscoped counts hidden. " : "Accounting reports unavailable. "}
            {bookingEvidence && <>
              {bookingEvidence.latest_linked_successful_mirror_at
                ? <>Last linked booking sync: {compactBookingTime(bookingEvidence.latest_linked_successful_mirror_at, now)}. </>
                : 'No linked booking sync time. '}
              {bookingEvidence.latest_mapped_error_attempt_at && <>A mapped sync error was recorded {compactBookingTime(bookingEvidence.latest_mapped_error_attempt_at, now)}. </>}
            </>}
            Full schedule and live source status unverified.
          </p>
        </>}
        {bookingList && <button type="button" className={styles.summaryButton} onClick={() => setDrawer('rooms')}>View known rooms &amp; guests ({bookingList.rows.length})</button>}
      </Card>

      <Card title="My Shift" icon="shift" actions={<>
        <RouteLink href="/my-work">Open My Work</RouteLink>
        {snapshot.front_desk_id && <RouteLink href={Number.isSafeInteger(snapshot.handover?.id) && Number(snapshot.handover?.id) > 0 ? `/shift?note=${snapshot.handover?.id}` : "/shift"} onClick={selectFrontDesk}>Handover</RouteLink>}
      </>}>
        <dl className={styles.rows}>
          <StatusRow label="Opening checklist" value={openingCountPending ? 'Opening cash count pending' : activeShift ? '✓ Operations opened' : workSession ? 'Not started' : 'Unavailable'} />
          <StatusRow label="Latest open handover" value={snapshot.handover
            ? <><span className={styles.truncate}>{snapshot.handover.title}</span><small>{formatPropertyDateTime(snapshot.handover.created_at)}</small></>
            : 'No open notes'} />
        </dl>
        <p className={styles.caption}>Today’s tasks</p>
        {snapshot.tasks.length > 0 ? <ul className={styles.tasks}>{snapshot.tasks.map(task => <li key={task.id}>{task.title}</li>)}</ul>
          : <p className={styles.note}>No tasks due today.</p>}
      </Card>

      <Card title="Breakfast" icon="sun" actions={receptionBreakfastUrl && <ExternalLink href={receptionBreakfastUrl}>Open POS</ExternalLink>}>
        <dl className={styles.rows}>
          <StatusRow label="Today’s pending choices" value={pendingBreakfastLabel(pendingBreakfast?.days[0])} />
          <StatusRow label="Tomorrow’s pending choices" value={pendingBreakfastLabel(pendingBreakfast?.days[1])} />
        </dl>
        {pendingBreakfast && <button type="button" className={styles.summaryButton} onClick={() => setDrawer('breakfast')}>View breakfast choices</button>}
        <p className={styles.note}>Pending choices only. Guest allowance and service status are unavailable.</p>
      </Card>

      <Card title="Daily Transactions" icon="review" headerAction={receptionAccountingUrl && <ExternalLink href={receptionAccountingUrl}>Open Accounting</ExternalLink>}>
        {drawerSummary ? <DrawerSummary summary={drawerSummary} /> : <>
        {cash && <p className={styles.caption}>One closed cash reconciliation for {cash.business_date} · fetched {time.format(new Date(cash.fetched_at))}. Not a daily total.</p>}
        <dl className={styles.rows}>
          <StatusRow label="Opening ledger balance" value={cash ? `${cash.currency} ${cash.opening_ledger}` : 'Unavailable'} />
          <StatusRow label="Cash and online collections" value="Unavailable" />
          <StatusRow label="Counted cash and variance" value={cash ? `${cash.currency} ${cash.counted_cash} / ${cash.variance}` : 'Unavailable'} />
        </dl>
        </>}
        <ReceptionPhysicalCashControls employeeId={employee?.id} state={snapshot.physical_cash} canReview={Boolean(snapshot.physical_cash_review_available) && employee?.role === 'owner'} refresh={async () => { await refresh(); }} />
      </Card>

      <Card title="Live Departments" icon="health" headerAction={receptionTicketsUrl && <ExternalLink href={receptionTicketsUrl}>Open POS</ExternalLink>} actions={<>
        <RouteLink href="/housekeeping">Room cleaning</RouteLink>
        {snapshot.can_receive && <RouteLink href="/expected-deliveries">Expected deliveries</RouteLink>}
        {canRequestStock && <RouteLink href="/stock-requests">Request stock</RouteLink>}
      </>}>
        <p className={styles.caption}>Housekeeping today</p>
        <dl className={styles.metrics}>
          <Metric label="To clean" value={housekeeping?.needs_cleaning} />
          <Metric label="Cleaning" value={housekeeping?.cleaning} />
          <Metric label="For inspection" value={housekeeping?.for_inspection} />
          <Metric label="Cleared" value={housekeeping?.cleared} />
        </dl>
        <dl className={styles.rows}>
          <StatusRow label="Kitchen, café & bar tickets" value={posSummary
            ? <button type="button" className={styles.summaryButton} onClick={() => setDrawer('departments')} aria-label="View department tickets">
              {posSummary.stations.kitchen.active_orders} / {posSummary.stations.cafe.active_orders} / {posSummary.stations.bar.active_orders} orders
            </button>
            : 'Unavailable'} />
          {snapshot.can_receive && <StatusRow label="Expected deliveries" value={deliveryCount ?? 'Unavailable'} />}
        </dl>
      </Card>

      <Card title="Staff On Duty" icon="guests" actions={receptionStaffUrl && <ExternalLink href={receptionStaffUrl}>Open Staff & Payroll</ExternalLink>}>
        <dl className={styles.rows}>
          <StatusRow label="Today’s schedule" value={staffing?.schedule.shifts_today
            ? <><button type="button" className={styles.summaryButton} onClick={() => setDrawer('staff')} aria-label="View published schedule">
                {staffing.schedule.state === 'partial' ? 'Partial schedule' : `${staffing.schedule.scheduled_now_count} scheduled now`}
              </button>
              {scheduledNames.length > 0 && <small className={styles.truncate}>{scheduledNames.slice(0, 2).join(', ')}{scheduledNames.length > 2 ? ' + more' : ''}</small>}
            </>
            : 'Unavailable'} />
          <StatusRow label="Approved attendance records" value={staffing?.attendance.records
            ? <button type="button" className={styles.summaryButton} onClick={() => setDrawer('staff')} aria-label="View recorded attendance">{staffing.attendance.recorded_people} with records</button>
            : 'Unverified'} />
        </dl>
      </Card>
    </div> : <div className={styles.message}>
      <h2>{status === 'denied' ? 'You don’t have access to Reception' : status === 'loading' ? 'Loading Reception…' : 'Reception data is unavailable'}</h2>
      {status === 'unavailable' && <button type="button" className="btn secondary" onClick={() => void refresh()}>Try again</button>}
    </div>}

    <nav className={styles.shortcuts} aria-label="Reception shortcuts">
      <RouteLink href="/">Operations home</RouteLink>
      {snapshot && <><RouteLink href="/my-work">My Work</RouteLink><RouteLink href="/housekeeping">Housekeeping</RouteLink></>}
    </nav>
    <Drawer item={drawer === 'rooms' && snapshot ? {} : null} title="Today's known room bookings" onClose={() => setDrawer(null)} showSupplemental={false}>
      <p>Room labels and guest details from Accounting. This is a partial booking schedule, not live occupancy. The displayed room label is from Accounting; check Beds24 if a physical assignment has not been verified. Accounting folio balances are local ledger amounts, not Beds24 totals. A missing balance is not zero.</p>
      {!bookingList ? <p>Booking list unavailable. Refresh Operations.</p> : bookingList.rows.length === 0
        ? <p>No matching mirrored bookings. This does not mean rooms are vacant.</p>
        : bookingList.rows.map((row, index) => {
          const href = beds24BookingUrl(row.beds24_booking_id);
          const occurrence = href ? (linkOccurrences.get(href) ?? 0) : 0;
          if (href) linkOccurrences.set(href, occurrence + 1);
          return <section key={href ? `${href}:${occurrence}` : index} className={styles.bookingRow}>
          <h3>{row.unit_name ?? row.room_name ?? 'Room assignment unavailable'}</h3>
          {row.unit_name && row.room_name && row.room_name !== row.unit_name && <p className={styles.note}>Accounting room: {row.room_name}</p>}
          <p><strong>{href ? <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Open Beds24 booking for ${row.guest_name ?? 'this guest'}`} style={{color:'var(--accent, #176b57)',textDecoration:'underline'}}>{row.guest_name ?? 'Open booking in Beds24'}</a> : row.guest_name ?? 'Guest name unavailable'}</strong> · {row.guest_count === null ? 'Guest count unavailable' : row.guest_count + ' booked guests'}</p>
          {!href && <p><a href={beds24BookingListUrl} target="_blank" rel="noopener noreferrer">Find booking in Beds24 (new tab)</a></p>}
          <p>{row.schedule === 'arrival' ? 'Scheduled arrival' : row.schedule === 'checkout' ? 'Scheduled checkout' : 'Scheduled overnight stay'} · {row.arrival} to {row.departure}</p>
          {row.accounting_booking_ref && <p>{row.accounting_booking_ref}{row.accounting_status && <> · Accounting status: {row.accounting_status.replaceAll('_', ' ')}</>}</p>}
          {row.accounting_folio_balance_php !== undefined && <p><strong>{row.accounting_folio_balance_php === null ? 'Accounting folio balance unavailable' : 'Accounting folio balance: ' + drawerAmount(row.accounting_folio_balance_php)}</strong></p>}
          {(row.accounting_folio_balance_php === undefined || row.mirrored_balance_php !== null) && <p>{row.mirrored_balance_php === null ? 'Mirror balance unavailable (no verified PHP balance)' : 'Beds24 mirror balance: ' + drawerAmount(row.mirrored_balance_php)}</p>}
          <p>Booking sync {compactBookingTime(row.mirrored_at, now)}</p>
          </section>;
        })}
    </Drawer>
    <Drawer item={drawer === 'breakfast' && snapshot ? {} : null} title="Pending breakfast choices" onClose={() => setDrawer(null)} showSupplemental={false}>
      <ReceptionPendingBreakfastDetails summary={pendingBreakfast} />
    </Drawer>
    <Drawer item={drawer === 'departments' && snapshot ? {} : null} title="Department ticket counts" onClose={() => setDrawer(null)} showSupplemental={false}>
      <ReceptionDepartmentDetails summary={posSummary} />
    </Drawer>
    <Drawer item={drawer === 'staff' && snapshot ? {} : null} title="Schedule and attendance" onClose={() => setDrawer(null)} showSupplemental={false}>
      <ReceptionStaffDetails staffing={staffing} />
    </Drawer>
    <Drawer item={drawer === 'notices' && status !== 'denied' ? {} : null} title="From the Owner" onClose={() => setDrawer(null)} showSupplemental={false}>
      {employee?.role === 'owner' && <RouteLink href="/owner-notices">Publish and review notices</RouteLink>}
      <OwnerNoticeInbox {...ownerInbox} />
    </Drawer>
    <Drawer item={(drawer === 'start' || drawer === 'end') && snapshot ? {} : null} title={drawer === 'start' ? 'Open your shift' : 'Close your shift'} onClose={() => { if (!shiftSubmitting && !shiftReadbackRequired) { resumeClosingAfterCash.current = false; setDrawer(null); } }} showSupplemental={false}>
      <div className={styles.checklist}>
        {workSession ? <>
          <p>Record your Operations work session. This does not clock payroll or confirm Accounting cash.</p>
          <label><input type="checkbox" checked={firstReview} disabled={shiftSubmitting} onChange={e => setFirstReview(e.target.checked)} /> {drawer === 'start' ? 'Reviewed the prior handover' : 'Reviewed today’s tasks'}</label>
          <label><input type="checkbox" checked={secondReview} disabled={shiftSubmitting} onChange={e => setSecondReview(e.target.checked)} /> {drawer === 'start' ? 'Reviewed today’s arrivals and priorities' : 'Reviewed the handover for the next staff member'}</label>
          {drawer === 'end' && <label>Handover note (optional)<textarea maxLength={2000} value={handoverNote} disabled={shiftSubmitting} onChange={e => setHandoverNote(e.target.value)} /></label>}
          <p className={styles.note}>Physical counts are separate from Accounting reconciliation. Complete the assigned Accounting workflow separately.</p>
          {drawer === 'end' && closingCountPending && <p role="status">Record closing cash under Daily Transactions. Return to End Shift; your checklist stays here for this session. <button type="button" className="btn secondary" onClick={goToClosingCash}>Go to closing cash</button></p>}
          {shiftError && <p role="alert">{shiftError}</p>}
          {shiftReadbackRequired && <button type="button" className="btn secondary" disabled={shiftSubmitting} onClick={() => void checkShiftResult()}>Check work session</button>}
          <button type="button" className="btn primary" disabled={shiftReadbackRequired || shiftSubmitting || !firstReview || !secondReview || (drawer === 'end' ? (!activeShift || closingCountPending) : Boolean(activeShift))} onClick={() => void saveShift()}>{shiftSubmitting ? 'Saving…' : drawer === 'start' ? 'Confirm opening' : 'Confirm closing'}</button>
        </> : <>
        <p>{drawer === 'start' ? 'Shift opening is unavailable here.' : 'Shift closing is unavailable here.'}</p>
        <dl className={styles.rows}>
          {drawer === 'start' ? <>
            <StatusRow label="Opening requirements" value="Unavailable" />
            <StatusRow label="Opening cash count" value="Unavailable" />
          </> : <>
            <StatusRow label="Record daily transactions" value="Unavailable" />
            <StatusRow label="Count closing cash" value="Unavailable" />
            <StatusRow label="Explain and review any variance" value="Unavailable" />
          </>}
        </dl>
        </>}
        {drawer === 'end' && <RouteLink href="/my-work">Review unresolved tasks</RouteLink>}
        {snapshot?.front_desk_id && <RouteLink href="/shift" onClick={selectFrontDesk}>{drawer === 'start' ? 'Review prior handover' : 'Open shift handover'}</RouteLink>}
      </div>
    </Drawer>
  </main>;
}
