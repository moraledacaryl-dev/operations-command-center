'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { OwnerNoticeInbox, useOwnerNoticeInbox } from '@/components/OwnerNoticeInbox';
import { Top } from '@/components/Top';
import { api, ApiError, type Entity } from '@/lib/api';
import { useLatestRequest } from '@/lib/operation-hooks';
import type { ManagedNotices, NoticeAudience } from '@/lib/owner-notices';
import { formatPropertyDateTime } from '@/lib/property-dates';

function OwnerNoticeManager({ onAccessLost }: { onAccessLost: () => void }) {
  const [options, setOptions] = useState<NoticeAudience | null>(null);
  const [page, setPage] = useState<ManagedNotices | null>(null);
  const [before, setBefore] = useState<number | undefined>();
  const [audience, setAudience] = useState('all');
  const [tracking, setTracking] = useState('none');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [historyError, setHistoryError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const busyRef = useRef(false);
  const beginHistoryRequest = useLatestRequest();

  useEffect(() => {
    let live = true;
    api.ownerNoticeAudiences().then(data => { if (live) setOptions(data); })
      .catch(cause => {
        if (!live) return;
        if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) onAccessLost();
        else setError('Recipient options could not be loaded.');
      });
    return () => { live = false; };
  }, [onAccessLost]);

  const refreshHistory = useCallback(async (cursor?: number) => {
    const request = beginHistoryRequest();
    setRefreshing(true);
    try {
      const data = await api.managedNotices(cursor);
      if (!request.isCurrent()) return;
      setPage(data);
      setHistoryError(false);
    } catch (cause) {
      if (!request.isCurrent()) return;
      // Do not keep potentially private or stale response history on a failed read.
      setPage(null);
      setHistoryError(true);
      if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) onAccessLost();
    } finally {
      if (request.isCurrent()) setRefreshing(false);
    }
  }, [beginHistoryRequest, onAccessLost]);

  useEffect(() => {
    setPage(null);
    void refreshHistory(before);
    const refreshVisible = () => {
      if (!document.hidden && !busyRef.current) void refreshHistory(before);
    };
    const timer = window.setInterval(refreshVisible, 30_000);
    document.addEventListener('visibilitychange', refreshVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshVisible);
    };
  }, [before, refreshHistory]);

  async function change(action: () => Promise<unknown>, message: string, firstPage = false) {
    if (busyRef.current) return;
    busyRef.current = true;
    // An older poll must not overwrite the post-mutation history.
    beginHistoryRequest();
    setRefreshing(false);
    setBusy(true);
    setError('');
    try {
      await action();
      if (firstPage) setBefore(undefined);
      await refreshHistory(firstPage ? undefined : before);
    } catch (cause) {
      if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) onAccessLost();
      else setError(cause instanceof Error && cause.message ? cause.message : message);
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const text = (key: string) => String(values.get(key) ?? '').trim();
    const ids = (key: string) => values.getAll(key).map(Number);
    const due = text('due_on');
    const expiry = text('expiry');
    const payload = {
      title: text('title'), message: text('message'),
      checklist: text('checklist').split('\n').map(item => item.trim()).filter(Boolean),
      link_url: text('link_url') || null, video_url: text('video_url') || null,
      target_kind: audience,
      department_id: audience === 'department' && text('department_id') ? Number(text('department_id')) : null,
      role: audience === 'role' ? text('role') || null : null,
      employee_ids: audience === 'employees' ? ids('employee_ids') : [],
      tracked_employee_ids: tracking === 'selected' ? ids('tracked_employee_ids') : [],
      track_recipients: tracking === 'all',
      urgent: values.has('urgent'),
      due_on: due || null,
      expires_at: expiry ? `${expiry}:00+08:00` : null,
    };
    void change(async () => {
      await api.publishOwnerNotice(payload);
      form.reset();
      setAudience('all');
      setTracking('none');
    }, 'Could not publish the notice.', true);
  }

  return <>
    {error && <p role="alert">{error}</p>}
    <section className="panel">
      <h2>Publish a notice</h2>
      <form onSubmit={publish}>
        <fieldset disabled={busy || !options}>
          <div className="form-grid">
            <label className="label">Title<input className="input" name="title" maxLength={160} required /></label>
            <label className="label">Recipients<select className="select" value={audience} onChange={event => setAudience(event.target.value)}>
              <option value="all">All staff</option><option value="department">Department</option>
              <option value="role">Role</option><option value="employees">Selected employees</option>
            </select></label>
            {audience === 'department' && <label className="label">Department<select className="select" name="department_id" required>
              <option value="">Choose a department</option>{options?.departments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>}
            {audience === 'role' && <label className="label">Role<select className="select" name="role" required>
              <option value="">Choose a role</option>{options?.roles.map(role => <option key={role}>{role}</option>)}
            </select></label>}
            {audience === 'employees' && <EmployeePicker label="Employees to notify" name="employee_ids" options={options} />}
            <label className="label">Acknowledgement tracking<select className="select" value={tracking} onChange={event => setTracking(event.target.value)}>
              <option value="none">Informational</option><option value="all">Track all recipients</option><option value="selected">Track selected recipients</option>
            </select></label>
            {tracking === 'selected' && <EmployeePicker label="Employees to track" name="tracked_employee_ids" options={options} />}
            <label className="label">Due date (optional)<input className="input" name="due_on" type="date" /></label>
            <label className="label">Expiry in Manila time<input className="input" name="expiry" type="datetime-local" /><small>Leave blank to expire at the end of today.</small></label>
            <label className="label">Link (optional)<input className="input" type="url" name="link_url" maxLength={800} /></label>
            <label className="label">Video link (optional)<input className="input" type="url" name="video_url" maxLength={800} /></label>
          </div>
          <label className="label">Message<textarea className="textarea" name="message" maxLength={1200} required /></label>
          <label className="label">Checklist (one item per line)<textarea className="textarea" name="checklist" maxLength={2172} /></label>
          <label><input type="checkbox" name="urgent" /> Urgent</label>
          <div className="toolbar"><button type="submit" className="btn">Publish notice</button></div>
        </fieldset>
      </form>
    </section>
    <section className="panel">
      <h2>Notice history</h2>
      <div className="toolbar">
        <button type="button" className="btn secondary" disabled={busy || refreshing}
          onClick={() => void refreshHistory(before)}>Refresh responses</button>
        <small>Updates automatically while this page is open.</small>
      </div>
      {historyError && <p role="alert">Could not load the latest responses. Try refreshing.</p>}
      {page && !page.items.length && <p>No notices published.</p>}
      {page?.items.map(notice => <details key={notice.id} className="panel">
        <summary><strong>{notice.title}</strong> · {notice.status} · {notice.target_label} · {notice.recipients.length} recipients · {notice.recipients.some(recipient => recipient.seen_at)
          ? `${notice.recipients.filter(recipient => recipient.seen_at).length} seen` : 'Not yet acknowledged'}</summary>
        <p>{notice.message}</p>
        <p>Expires {formatPropertyDateTime(notice.expires_at)}{notice.archived_at && ` · Archived ${formatPropertyDateTime(notice.archived_at)}`}</p>
        <ul>
          {notice.recipients.map(recipient => <li key={recipient.user_id}>
            {recipient.seen_at ? <>Seen by {recipient.seen_name ?? recipient.name} · {formatPropertyDateTime(recipient.seen_at)}
              {recipient.seen_staff_id ? ` · Staff ID ${recipient.seen_staff_id}` : ` · Operations account ${recipient.user_id}`}</>
              : <>{recipient.name}{recipient.tracked ? ' · Not yet acknowledged' : ''}</>}
            {notice.checklist.length > 0 && (recipient.completed_at
              ? ` · Checklist completed by ${recipient.completed_name ?? recipient.name} · ${formatPropertyDateTime(recipient.completed_at)}`
              : ' · Checklist open')}
          </li>)}
        </ul>
        {notice.status === 'Active' && <button type="button" className="btn secondary" disabled={busy}
          onClick={() => void change(() => api.archiveOwnerNotice(notice.id), 'Could not archive the notice.')}>Archive notice</button>}
      </details>)}
      <div className="toolbar">
        {before && <button type="button" className="btn secondary" disabled={busy} onClick={() => setBefore(undefined)}>Newest notices</button>}
        {page?.next_before_id && <button type="button" className="btn secondary" disabled={busy} onClick={() => setBefore(page.next_before_id ?? undefined)}>Older notices</button>}
      </div>
    </section>
  </>;
}

function EmployeePicker({ label, name, options }: { label: string; name: string; options: NoticeAudience | null }) {
  return <fieldset>
    <legend>{label}</legend>
    <div className="form-grid">
      {options?.employees.map(person => <label key={person.id}>
        <input type="checkbox" name={name} value={person.id} /> {person.name} · {person.id}
      </label>)}
    </div>
  </fieldset>;
}

export default function OwnerNoticesPage() {
  const [user, setUser] = useState<Entity | null>(null);
  const [failed, setFailed] = useState(false);
  const startIdentityRequest = useLatestRequest();
  const accessLost = useCallback(() => {
    startIdentityRequest();
    setUser(null);
    setFailed(true);
  }, [startIdentityRequest]);
  useEffect(() => {
    const verify = () => {
      // Shared workstation: hide the previous person's history immediately.
      setUser(null);
      setFailed(false);
      const request = startIdentityRequest();
      api.me().then(data => {
        if (request.isCurrent()) setUser(data);
      }).catch(() => { if (request.isCurrent()) setFailed(true); });
    };
    const sessionChanged = (event: StorageEvent) => {
      if (event.key === 'cc_user' || event.key === null) verify();
    };
    const restore = (event: PageTransitionEvent) => { if (event.persisted) verify(); };
    verify();
    window.addEventListener('storage', sessionChanged);
    window.addEventListener('pageshow', restore);
    return () => {
      window.removeEventListener('storage', sessionChanged);
      window.removeEventListener('pageshow', restore);
    };
  }, [startIdentityRequest]);
  const inbox = useOwnerNoticeInbox(user?.id);
  const canPublish = user?.role === 'owner';

  return <div className="ops-module">
    <Top title="From the Owner" right={<Link href="/reception" className="btn secondary">Reception</Link>} />
    {failed && <p role="alert">Your account could not be verified.</p>}
    {user && canPublish && <OwnerNoticeManager key={user.id} onAccessLost={accessLost} />}
    {user && <section className="panel"><h2>My inbox</h2><OwnerNoticeInbox {...inbox} /></section>}
  </div>;
}
