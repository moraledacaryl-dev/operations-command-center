'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { api, Entity } from '@/lib/api';
import { Drawer } from '@/components/Drawer';
import { Tabs } from '@/components/Tabs';
import { Pill } from '@/components/Pill';
import { Top } from '@/components/Top';
import { Icon } from '@/components/Icon';
import { WorkspaceStats } from '@/components/WorkspaceStats';

import { LoadingPanel } from '@/components/LoadingPanel';
import { useActiveDepartment, useCreateIntent, useLatestRequest } from '@/lib/operation-hooks';
import { getStoredUser } from '@/lib/session';
import { hasCapability } from '@/lib/capabilities';

function formatStamp(value?: string) {
  if (!value) return 'Time not recorded';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('en-PH', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(date);
}

export default function ShiftPage() {
  const requested = useSearchParams().get('dept');
  if (requested !== null && (!/^[1-9]\d*$/.test(requested) || !Number.isSafeInteger(Number(requested)))) {
    return <><Top title="Shift handover" /><p role="alert">This handover link has an invalid department.</p></>;
  }
  return <ShiftHandover key={requested ?? 'current'} requestedDepartment={requested === null ? null : Number(requested)} />;
}

function ShiftHandover({ requestedDepartment }: { requestedDepartment: number | null }) {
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
  const { departmentId: activeDepartment, hydrated } = useActiveDepartment();
  const departmentId = requestedDepartment ?? activeDepartment;
  const user = getStoredUser();
  const canManageWork = hasCapability(user, 'manage_department');
  const requestedName = Array.isArray(user?.departments)
    ? user.departments.find((department: Entity) => Number(department.id) === requestedDepartment)?.name
    : null;
  const beginRequest = useLatestRequest();

  const openCreate = useCallback(() => {
    if (hasCapability(getStoredUser(), 'manage_department')) setShowAdd(true);
  }, []);
  useCreateIntent(openCreate);

  const load = useCallback(async () => {
    if (!hydrated) return;
    const request = beginRequest();
    setLoading(true);
    try {
      setError('');
      const rows = await api.listAll('shift-notes', { active: true, department_id: departmentId || '' }, { signal: request.signal });
      if (request.isCurrent()) setItems(rows);
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      if (request.isCurrent()) setError(err.message || 'Shift handover could not be loaded.');
    } finally { if (request.isCurrent()) setLoading(false); }
  }, [beginRequest, departmentId, hydrated]);

  useEffect(() => { void load(); }, [load]);

  const visible = useMemo(() => items.filter(item => {
    if (filter === 'Unresolved') return !['Done'].includes(String(item.status));
    if (filter === 'Urgent') return item.urgency === 'Urgent' && item.status !== 'Done';
    if (filter === 'All') return true;
    return item.shift === filter;
  }).sort((a, b) => new Date(String(b.created_at || b.updated_at || 0)).getTime() - new Date(String(a.created_at || a.updated_at || 0)).getTime()), [items, filter]);

  async function createNote() {
    if (!title.trim() || !note.trim() || busy || !hydrated) return;
    setBusy(true);
    try {
      await api.create('shift-notes', { title: title.trim(), shift, category, urgency, note: note.trim(), status: 'New', department_id: departmentId || null });
      setTitle(''); setNote(''); setCategory('Other'); setUrgency('Normal'); setShowAdd(false); await load();
    } catch (err: any) { setError(err.message || 'Handover note could not be created.'); }
    finally { setBusy(false); }
  }

  async function move(action: string) {
    if (!selected || busy) return;
    setBusy(true);
    try {
      await api.workflowAction('shift-notes', selected.id, action, { note: actionNote.trim() || null });
      setActionNote('');
      setSelected(null); await load();
    } catch (err: any) { setError(err.message || 'Handover note could not be updated.'); }
    finally { setBusy(false); }
  }

  const unresolved = items.filter(item => item.status !== 'Done').length;
  const urgent = items.filter(item => item.urgency === 'Urgent' && item.status !== 'Done').length;
  const follow = items.filter(item => item.status === 'Follow').length;

  if (!hydrated || loading) return <><Top title="Shift handover" /><LoadingPanel label="Loading shift handover…" /></>;

  return <div className="ops-module">
    <Top title="Shift handover" right={canManageWork ? <button data-testid="create-shift" className="btn" onClick={() => setShowAdd(value => !value)}><Icon name="plus" />New handover</button> : null} />
    {requestedDepartment !== null && !error ? <p className="muted">Viewing handover for {requestedName || `department ${requestedDepartment}`}.</p> : null}
    <WorkspaceStats items={[
      { label: 'Open notes', value: error ? null : unresolved, icon: 'shift' },
      { label: 'Urgent', value: error ? null : urgent, icon: 'clock', attention: true },
      { label: 'Follow-ups', value: error ? null : follow, icon: 'tasks' },
    ]} />
    {error ? <div className="pill urgent" role="alert" style={{ marginBottom: 12 }}>{error}</div> : null}
    {canManageWork && showAdd ? <section className="panel" style={{ marginBottom: 16 }} data-testid="create-shift-form">
      <h2>New handover note</h2>
      <div className="form-grid" style={{ marginTop: 12 }}>
        <label className="label">Title<input data-training-field="title" className="input" value={title} onChange={e => setTitle(e.target.value)} /></label>
        <label className="label">Shift<select className="select" value={shift} onChange={e => setShift(e.target.value)}><option>AM</option><option>PM</option><option>Night</option></select></label>
        <label className="label">Category<select data-training-field="category" className="select" value={category} onChange={e => setCategory(e.target.value)}>{['Guest','Room','Fix','Supply','Payment','Event','Staff','Other'].map(value => <option key={value}>{value}</option>)}</select></label>
        <label className="label">Priority<select data-training-field="urgency" className="select" value={urgency} onChange={e => setUrgency(e.target.value)}><option>Low</option><option>Normal</option><option>Urgent</option></select></label>
      </div>
      <label className="label">Handover detail<textarea data-training-field="note" className="textarea" value={note} onChange={e => setNote(e.target.value)} /></label>
      <div className="toolbar"><button className="btn" disabled={busy || !title.trim() || !note.trim()} onClick={createNote}>{busy ? 'Saving…' : 'Publish handover'}</button><button className="btn secondary" onClick={() => setShowAdd(false)}>Cancel</button></div>
    </section> : null}
    <Tabs values={['Unresolved','Urgent','AM','PM','Night','All']} active={filter} onChange={setFilter} label="Shift note filters" />
    <div className="ops-handover-list">
      {visible.map(item => <button type="button" className="ops-handover-card" key={item.id} onClick={async () => { try { setActionNote(''); setSelected(await api.get('shift-notes', item.id)); } catch (err: any) { setError(err.message || 'Handover note could not be opened.'); } }}>
        <span className={`ops-shift-stamp ${item.shift === 'Night' ? 'ops-shift-night' : ''}`}><Icon name={item.shift === 'Night' ? 'clock' : 'sun'} /><strong>{item.shift || 'Shift'}</strong></span>
        <span className="ops-handover-body"><span className="ops-handover-meta"><span>{formatStamp(item.created_at || item.updated_at)}</span><span><Pill value={item.status} />{item.urgency === 'Urgent' ? <Pill value="Urgent" /> : null}</span></span><strong>{item.title}</strong><span className="ops-work-card-description">{item.note || 'Open this handover for details.'}</span><span className="ops-handover-footer">{item.category || 'Other'}{item.created_by_name ? ` · ${item.created_by_name}` : ''}<span>Read handover <Icon name="arrow" /></span></span></span>
      </button>)}
      {!visible.length ? <div className="empty"><Icon name="shift" />No handover notes in this view.</div> : null}
    </div>
    <Drawer item={selected} title={selected?.title || "Handover note"} onClose={() => !busy && setSelected(null)}>
      {selected ? <>
        <section className="panel" style={{ marginBottom: 16 }}><div className="card-line"><Pill value={selected.shift || 'Shift'} /><Pill value={selected.category || 'Other'} /><Pill value={selected.status || 'New'} /></div><h2>{selected.title}</h2><p style={{ lineHeight: 1.6 }}>{selected.note}</p><p className="muted">Recorded {formatStamp(selected.created_at || selected.updated_at)}</p></section>
        <section className="panel"><h2>Handover action</h2>{(selected.allowed_actions || []).includes('reopen') ? <label className="label">Reopen reason<textarea className="textarea" value={actionNote} onChange={event => setActionNote(event.target.value)} /></label> : null}<div className="toolbar">
          {(selected.allowed_actions || []).map((action: string) => <button className={action === 'acknowledge' ? 'btn' : 'btn secondary'} disabled={busy || (action === 'reopen' && !actionNote.trim())} key={action} onClick={() => move(action)}>{({ acknowledge: 'Acknowledge', 'follow-up-new': 'Carry forward', 'follow-up-seen': 'Carry forward', 'resolve-new': 'Resolve', 'resolve-seen': 'Resolve', 'resolve-follow': 'Resolve', reopen: 'Reopen' } as Record<string, string>)[action] || action}</button>)}
        </div></section>
      </> : null}
    </Drawer>
  </div>;
}
