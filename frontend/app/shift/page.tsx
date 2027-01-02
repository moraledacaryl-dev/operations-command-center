'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { api, ApiError, Entity } from '@/lib/api';
import { Drawer } from '@/components/Drawer';
import { Tabs } from '@/components/Tabs';
import { Pill } from '@/components/Pill';
import { Top } from '@/components/Top';
import { Icon } from '@/components/Icon';
import { WorkspaceStats } from '@/components/WorkspaceStats';

import { LoadingPanel } from '@/components/LoadingPanel';
import { useActiveDepartment, useCreateIntent, useLatestRequest } from '@/lib/operation-hooks';
import { getStoredUser, getCurrentDepartmentId } from '@/lib/session';
import { hasCapability } from '@/lib/capabilities';

const expectedStatus: Record<string, string> = {
  acknowledge: 'Seen', 'follow-up-new': 'Follow', 'follow-up-seen': 'Follow', reopen: 'Follow',
  'resolve-new': 'Done', 'resolve-seen': 'Done', 'resolve-follow': 'Done',
};

function formatStamp(value?: string) {
  if (!value) return 'Time not recorded';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('en-PH', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Manila' }).format(date);
}

export default function ShiftPage() {
  const [items, setItems] = useState<Entity[]>([]);
  const [selected, setSelected] = useState<Entity | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [title, setTitle] = useState('');
  const [shift, setShift] = useState('AM');
  const [category, setCategory] = useState('Other');
  const [urgency, setUrgency] = useState('Normal');
  const [note, setNote] = useState('');
  const [filter, setFilter] = useState('Unresolved');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [actionNote, setActionNote] = useState('');
  const [loading, setLoading] = useState(true);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [listFailed, setListFailed] = useState(false);
  const [publishUnconfirmed, setPublishUnconfirmed] = useState(false);
  const [checkedUnconfirmed, setCheckedUnconfirmed] = useState(false);
  const [actorId, setActorId] = useState<number | null>(null);
  const openedActor = useRef<number | null>(null);
  const creatingActor = useRef<number | null>(null);
  const creatingDepartment = useRef<number | null>(null);
  const requestSequence = useRef(0);
  const mutationPending = useRef(false);
  const handledLink = useRef<string | null>(null);
  const linkedNote = useSearchParams().get('note');
  const { departmentId, hydrated } = useActiveDepartment();
  const canManageWork = hasCapability(getStoredUser(), 'manage_department');
  const beginRequest = useLatestRequest();

  const openCreate = useCallback(() => {
    const user = getStoredUser();
    const actor = Number(user?.id);
    if (Number.isSafeInteger(actor) && actor > 0 && hasCapability(user, 'manage_department')) {
      creatingActor.current = actor;
      creatingDepartment.current = getCurrentDepartmentId(user);
      setShowAdd(true);
    }
  }, []);
  const closeNote = useCallback(() => {
    ++requestSequence.current;
    openedActor.current = null;
    setSelected(null); setActionNote(''); setNeedsRefresh(false);
  }, []);
  useEffect(() => {
    const sync = () => {
      const id = Number(getStoredUser()?.id);
      setActorId(Number.isSafeInteger(id) && id > 0 ? id : null);
      if (openedActor.current !== null && openedActor.current !== id) {
        closeNote(); setError('Your account changed. Open the handover again.');
      }
      if (creatingActor.current !== null && creatingActor.current !== id) {
        creatingActor.current = null; setShowAdd(false); setTitle(''); setNote(''); setPublishUnconfirmed(false); setCheckedUnconfirmed(false);
      }
    };
    sync();
    window.addEventListener('storage', sync);
    window.addEventListener('focus', sync);
    window.addEventListener('pageshow', sync);
    return () => {
      window.removeEventListener('storage', sync);
      window.removeEventListener('focus', sync);
      window.removeEventListener('pageshow', sync);
    };
  }, [closeNote]);
  useEffect(() => {
    closeNote(); setItems([]);
    if (creatingActor.current !== null && creatingDepartment.current !== departmentId) {
      creatingActor.current = null; setShowAdd(false); setTitle(''); setNote(''); setPublishUnconfirmed(false); setCheckedUnconfirmed(false);
    }
  }, [actorId, departmentId, closeNote]);
  useCreateIntent(openCreate);

  const load = useCallback(async (silent = false) => {
    if (!hydrated || !actorId) return false;
    const sameWorkspace = () => {
      const user = getStoredUser();
      return Number(user?.id) === actorId && getCurrentDepartmentId(user) === departmentId;
    };
    const request = beginRequest();
    if (!silent) setLoading(true);
    try {
      setError('');
      const rows: Entity[] = [];
      const cursors = new Set<string>();
      let cursor = '';
      while (true) {
        const page = await api.page('shift-notes', {
          active: true, department_id: departmentId || '', limit: 100, cursor,
        }, { signal: request.signal });
        if (!request.isCurrent() || !sameWorkspace()) return false;
        // Older endpoints return the entire list without a page envelope.
        if (!cursor && Array.isArray(page)) { rows.push(...page); break; }
        if (!Array.isArray(page?.items) || typeof page.has_more !== 'boolean') {
          throw new Error('Handover list could not be verified.');
        }
        rows.push(...page.items);
        if (!page.has_more) break;
        const next = page.next_cursor;
        if (typeof next !== 'string' || !next.trim() || cursors.has(next)) {
          throw new Error('Handover list is incomplete. Retry to check all notes.');
        }
        cursors.add(next);
        cursor = next;
      }
      if (request.isCurrent() && sameWorkspace()) { setItems(rows); setListFailed(false); return true; }
    } catch (err: any) {
      if (err?.name === 'AbortError') return false;
      if (request.isCurrent() && sameWorkspace()) {
        setItems([]);
        setListFailed(true);
        setError(err.message || 'Shift handover could not be loaded.');
      }
    } finally { if (request.isCurrent() && sameWorkspace() && !silent) setLoading(false); }
    return false;
  }, [beginRequest, departmentId, hydrated, actorId]);

  useEffect(() => { void load(); }, [load]);

  const openNote = useCallback(async (id: number) => {
    if (!Number.isSafeInteger(id) || id <= 0 || mutationPending.current) return;
    const actor = Number(getStoredUser()?.id);
    if (!Number.isSafeInteger(actor) || actor <= 0) return;
    const sequence = ++requestSequence.current;
    const department = getCurrentDepartmentId(getStoredUser());
    const same = () => {
      const user = getStoredUser();
      return sequence === requestSequence.current && Number(user?.id) === actor && getCurrentDepartmentId(user) === department;
    };
    setError(''); setActionNote(''); setSelected(null); setNeedsRefresh(false);
    try {
      const detail = await api.get('shift-notes', id);
      if (!same()) return;
      if (Number(detail.id) !== id) throw new Error('The handover could not be confirmed. Reopen it.');
      openedActor.current = actor; setSelected(detail);
    } catch (err: any) {
      if (same()) setError(err.message || 'Handover note could not be opened.');
    }
  }, []);
  useEffect(() => {
    if (linkedNote === null) { handledLink.current = null; return; }
    if (!hydrated || !actorId || handledLink.current === linkedNote) return;
    handledLink.current = linkedNote;
    if (!/^[1-9]\d*$/.test(linkedNote) || !Number.isSafeInteger(Number(linkedNote))) {
      setError('This handover link is invalid.'); return;
    }
    void openNote(Number(linkedNote));
  }, [hydrated, actorId, linkedNote, openNote, departmentId]);

  const visible = useMemo(() => items.filter(item => {
    if (filter === 'Unresolved') return !['Done'].includes(String(item.status));
    if (filter === 'Urgent') return item.urgency === 'Urgent' && item.status !== 'Done';
    if (filter === 'All') return true;
    return item.shift === filter;
  }).sort((a, b) => new Date(String(b.created_at || b.updated_at || 0)).getTime() - new Date(String(a.created_at || a.updated_at || 0)).getTime()), [items, filter]);

  async function createNote() {
    if (!title.trim() || !note.trim() || busy || !hydrated || publishUnconfirmed || mutationPending.current) return;
    const actor = creatingActor.current;
    const department = creatingDepartment.current;
    const sameWorkspace = () => {
      const user = getStoredUser();
      return Number(user?.id) === actor && getCurrentDepartmentId(user) === department;
    };
    if (!actor || department !== departmentId || !sameWorkspace() || !hasCapability(getStoredUser(), 'manage_department')) {
      setShowAdd(false); setError('Your account or department changed. Open a new handover again.'); return;
    }
    mutationPending.current = true; setBusy(true); setError('');
    try {
      const result = await api.createShiftNote(actor, { title: title.trim(), shift, category, urgency, note: note.trim(), status: 'New', department_id: department || null });
      if (!sameWorkspace()) return;
      if (!Number.isSafeInteger(Number(result?.id)) || Number(result?.id) <= 0 || Number(result?.submitted_by_id) !== actor) {
        throw new Error('Publication response could not be confirmed.');
      }
      setTitle(''); setNote(''); setCategory('Other'); setUrgency('Normal'); setShowAdd(false); await load();
    } catch (err: any) {
      if (sameWorkspace()) {
        if (!(err instanceof ApiError) || err.status >= 500 || err.status === 408) {
          // A response lost after commit must never result in a blind repeat.
          setPublishUnconfirmed(true); setCheckedUnconfirmed(false);
          setItems([]); setListFailed(true);
          setError('Publication not confirmed. Check saved handovers before starting another note.');
        } else setError(err.message || 'Handover note could not be created.');
      }
    } finally { mutationPending.current = false; setBusy(false); }
  }

  async function move(action: string) {
    if (!selected || busy || needsRefresh || mutationPending.current || !(selected.allowed_actions || []).includes(action)) return;
    const actor = openedActor.current;
    if (!actor || Number(getStoredUser()?.id) !== actor) {
      closeNote(); setError('Your account changed. Open the handover again.'); return;
    }
    if (typeof selected.updated_at !== 'string' || !selected.updated_at) {
      setNeedsRefresh(true); setError('Refresh this handover before updating.'); return;
    }
    const id = Number(selected.id), sequence = requestSequence.current;
    mutationPending.current = true; setBusy(true); setError('');
    try {
      const updated = await api.workflowAction('shift-notes', id, action, {
        note: actionNote.trim() || null, expected_actor_id: actor, expected_updated_at: selected.updated_at,
      });
      if (Number(getStoredUser()?.id) !== actor || sequence !== requestSequence.current) return;
      if (updated.id !== id || updated.department_id !== selected.department_id ||
          !expectedStatus[action] || updated.status !== expectedStatus[action] ||
          typeof updated.updated_at !== 'string' || !(Date.parse(updated.updated_at) > Date.parse(selected.updated_at)) ||
          (action === 'acknowledge' && (updated.seen_by_id !== actor || !updated.seen_at ||
            updated.note !== selected.note || updated.title !== selected.title ||
            updated.created_at !== selected.created_at || updated.created_by_id !== selected.created_by_id))) {
        throw new Error('The result could not be confirmed.');
      }
      // Keep the existing submit-and-return flow once the canonical write is
      // confirmed. The training coach and the next handover remain reachable.
      closeNote(); await load(true);
    } catch {
      if (Number(getStoredUser()?.id) === actor && sequence === requestSequence.current) {
        // Never auto-retry a mutation when its result was not confirmed. Read
        // the canonical record first; a successful response cannot be duplicated.
        setNeedsRefresh(true); setError('Update not confirmed. Refresh this handover before trying again.');
      }
    } finally { mutationPending.current = false; setBusy(false); }
  }

  const unresolved = items.filter(item => item.status !== 'Done').length;
  const urgent = items.filter(item => item.urgency === 'Urgent' && item.status !== 'Done').length;
  const follow = items.filter(item => item.status === 'Follow').length;

  if (!hydrated || loading) return <><Top title="Shift handover" /><LoadingPanel label="Loading shift handover…" /></>;

  return <div className="ops-module">
    <Top title="Shift handover" right={canManageWork ? <button data-testid="create-shift" className="btn" onClick={() => { if (showAdd) setShowAdd(false); else openCreate(); }}><Icon name="plus" />New handover</button> : null} />
    <WorkspaceStats items={[
      { label: 'Open notes', value: listFailed ? null : unresolved, icon: 'shift' },
      { label: 'Urgent', value: listFailed ? null : urgent, icon: 'clock', attention: true },
      { label: 'Follow-ups', value: listFailed ? null : follow, icon: 'tasks' },
    ]} />
    {error && !selected ? <div className="pill urgent" role="alert" style={{ marginBottom: 12 }}>{error}</div> : null}
    {listFailed ? <button className="btn secondary" type="button" disabled={busy} onClick={() => void load()}>Retry handover list</button> : null}
    {canManageWork && showAdd ? <section className="panel" style={{ marginBottom: 16 }} data-testid="create-shift-form">
      <h2>New handover note</h2>
      <div className="form-grid" style={{ marginTop: 12 }}>
        <label className="label">Title<input data-training-field="title" className="input" value={title} onChange={e => setTitle(e.target.value)} /></label>
        <label className="label">Shift<select className="select" value={shift} onChange={e => setShift(e.target.value)}><option>AM</option><option>PM</option><option>Night</option></select></label>
        <label className="label">Category<select data-training-field="category" className="select" value={category} onChange={e => setCategory(e.target.value)}>{['Guest','Room','Fix','Supply','Payment','Event','Staff','Other'].map(value => <option key={value}>{value}</option>)}</select></label>
        <label className="label">Priority<select data-training-field="urgency" className="select" value={urgency} onChange={e => setUrgency(e.target.value)}><option>Low</option><option>Normal</option><option>Urgent</option></select></label>
      </div>
      <label className="label">Handover detail<textarea data-training-field="note" className="textarea" value={note} onChange={e => setNote(e.target.value)} /></label>
      {publishUnconfirmed ? <div role="status"><p>Do not publish the same note again until you check whether it was already saved.</p><div className="toolbar"><button className="btn secondary" disabled={busy} onClick={async () => { if (await load(true)) setCheckedUnconfirmed(true); }}>Check saved handovers</button><button className="btn secondary" disabled={busy || !checkedUnconfirmed} onClick={() => { setTitle(''); setNote(''); setCategory('Other'); setUrgency('Normal'); setPublishUnconfirmed(false); setCheckedUnconfirmed(false); setError(''); }}>Start fresh draft</button></div></div> : null}
      <div className="toolbar"><button className="btn" disabled={busy || publishUnconfirmed || !title.trim() || !note.trim()} onClick={createNote}>{busy ? 'Saving…' : 'Publish handover'}</button><button className="btn secondary" onClick={() => setShowAdd(false)}>Cancel</button></div>
    </section> : null}
    <Tabs values={['Unresolved','Urgent','AM','PM','Night','All']} active={filter} onChange={setFilter} label="Shift note filters" />
    <div className="ops-handover-list">
      {visible.map(item => <button type="button" className="ops-handover-card" key={item.id} onClick={() => void openNote(Number(item.id))}>
        <span className={`ops-shift-stamp ${item.shift === 'Night' ? 'ops-shift-night' : ''}`}><Icon name={item.shift === 'Night' ? 'clock' : 'sun'} /><strong>{item.shift || 'Shift'}</strong></span>
        <span className="ops-handover-body"><span className="ops-handover-meta"><span>{formatStamp(item.created_at || item.updated_at)}</span><span><Pill value={item.status} />{item.urgency === 'Urgent' ? <Pill value="Urgent" /> : null}</span></span><strong>{item.title}</strong><span className="ops-work-card-description">{item.note || 'Open this handover for details.'}</span><span className="ops-handover-footer">{item.category || 'Other'}{item.created_by_name ? ` · ${item.created_by_name}` : ''}<span>Read handover <Icon name="arrow" /></span></span></span>
      </button>)}
      {!visible.length && !listFailed ? <div className="empty"><Icon name="shift" />No handover notes in this view.</div> : null}
    </div>
    <Drawer item={selected} title={selected?.title || "Handover note"} onClose={() => !busy && closeNote()}>
      {selected ? <>
        <section className="panel" style={{ marginBottom: 16 }}><div className="card-line"><Pill value={selected.shift || 'Shift'} /><Pill value={selected.category || 'Other'} /><Pill value={selected.status || 'New'} /></div><h2>{selected.title}</h2><p style={{ lineHeight: 1.6 }}>{selected.note}</p><p className="muted">Recorded {formatStamp(selected.created_at || selected.updated_at)}</p></section>
        <section className="panel"><h2>Handover action</h2>{error ? <p role="alert">{error}</p> : null}<div className="toolbar"><button className="btn secondary" disabled={busy} onClick={() => void openNote(Number(selected.id))}>Refresh handover</button></div>{(selected.allowed_actions || []).includes('reopen') ? <label className="label">Reopen reason<textarea className="textarea" value={actionNote} onChange={event => setActionNote(event.target.value)} /></label> : null}<div className="toolbar">
          {(selected.allowed_actions || []).map((action: string) => <button className={action === 'acknowledge' ? 'btn' : 'btn secondary'} disabled={busy || needsRefresh || (action === 'reopen' && !actionNote.trim())} key={action} onClick={() => move(action)}>{({ acknowledge: 'Acknowledge', 'follow-up-new': 'Carry forward', 'follow-up-seen': 'Carry forward', 'resolve-new': 'Resolve', 'resolve-seen': 'Resolve', 'resolve-follow': 'Resolve', reopen: 'Reopen' } as Record<string, string>)[action] || action}</button>)}
        </div>{!(selected.allowed_actions || []).length ? <p className="muted">Read-only handover</p> : null}</section>
      </> : null}
    </Drawer>
  </div>;
}
