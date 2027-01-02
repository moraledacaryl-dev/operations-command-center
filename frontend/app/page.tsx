'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { Icon } from '@/components/Icon';
import { Pill } from '@/components/Pill';
import { Top } from '@/components/Top';
import { WorkspaceStats } from '@/components/WorkspaceStats';
import { OwnerNoticeShortcut } from '@/components/OwnerNoticeShortcut';
import { api, Entity } from '@/lib/api';
import { getCurrentDepartmentId, getStoredUser } from '@/lib/session';
import { hasCapability } from '@/lib/capabilities';
import { formatPropertyDateTime } from '@/lib/property-dates';
import { useLatestRequest } from '@/lib/operation-hooks';

function verifiedCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

function verifiedRows(value: unknown): Entity[] | null {
  if (!Array.isArray(value) || !value.every(row => Number.isSafeInteger(row?.id) && row.id > 0)) return null;
  if (new Set(value.map(row => row.id)).size !== value.length) return null;
  return value;
}
function openHandovers(rows: unknown): Entity[] | null {
  const records = verifiedRows(rows);
  if (!records || !records.every(row => ['New', 'Seen', 'Follow'].includes(row.status))) return null;
  return records.map(row => ({
    ...row, href: `/shift?note=${row.id}`,
    status: row.status === 'Seen' ? 'Seen · still open' : row.status,
    updatedLabel: row.updated_at ? formatPropertyDateTime(row.updated_at) : 'Time unavailable',
  }));
}

function WorkList({ title, items, href, empty, loading, unavailable }: { title: string; items: Entity[]; href?: string; empty: string; loading: boolean; unavailable?: boolean }) {
  return <section className="today-list"><header><h2>{title}</h2>{href && <Link href={href} aria-label={`View ${title.toLowerCase()}`}>View all <Icon name="arrow" /></Link>}</header>
    <div className="today-list-body">{loading ? <div className="today-empty" role="status"><Icon name="refresh" /><span>Loading your workspace…</span></div> : unavailable ? <div className="today-empty"><Icon name="refresh" /><span>Couldn’t load this section. Try refreshing.</span></div> : items.length ? items.slice(0, 4).map((item, index) => <Link key={item.id || index} className="today-work-row" href={item.href || href || "/my-work"}><span className="today-row-icon"><Icon name={item.icon || 'tasks'} /></span><span><strong>{item.title || item.name || item.summary || 'Work item'}</strong><span className="today-row-meta">{item.status || item.review_status ? <Pill value={item.status || item.review_status} /> : null}{item.priority || item.urgency ? <Pill value={item.priority || item.urgency} /> : null}{item.updatedLabel ? <span>{item.updatedLabel}</span> : null}{item.department_name ? <span>{item.department_name}</span> : null}</span></span><Icon className="today-row-arrow" name="arrow" /></Link>) : <div className="today-empty"><span className="today-empty-icon"><Icon name="check" /></span><strong>{empty}</strong></div>}</div>
  </section>;
}

export default function Home() {
  const [dashboard, setDashboard] = useState<Entity>({});
  const [myWork, setMyWork] = useState<Entity>({});
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState({ dashboard: false, work: false });
  const beginRequest = useLatestRequest();
  const user = getStoredUser();
  const role = String(user?.role || 'staff').toLowerCase();
  const executive = ['owner', 'admin', 'manager'].includes(role);
  const canManageWork = hasCapability(user, 'manage_department');
  const load = useCallback(async () => {
    const request = beginRequest();
    setLoading(true);
    const [summary, work] = await Promise.allSettled([
      api.dashboard({ department_id: getCurrentDepartmentId(getStoredUser()) }), api.list('my-work'),
    ]);
    if (!request.isCurrent()) return;
    if (summary.status === 'fulfilled') setDashboard(summary.value ?? {});
    if (work.status === 'fulfilled') setMyWork((work.value ?? {}) as unknown as Entity);
    setErrors({ dashboard: summary.status === 'rejected', work: work.status === 'rejected' });
    setLoading(false);
  }, [beginRequest]);
  useEffect(() => { void load(); }, [load]);

  const counts = dashboard.counts || {}, groups = myWork.groups || {};
  const overdueRows = errors.work ? null : verifiedRows(groups.overdue);
  const overdue = overdueRows?.length ?? null;
  const reviewCount = errors.dashboard ? null : verifiedCount(counts.approve);
  const fixes = errors.dashboard ? null : verifiedCount(counts.fixes);
  const personalGroups = [overdueRows, ...['today', 'waiting', 'upcoming'].map(key =>
    errors.work ? null : verifiedRows(groups[key]))];
  const personal: Entity[] = [];
  const seen = new Set<number>();
  let personalIncomplete = personalGroups.some(group => group === null);
  for (const group of personalGroups) {
    for (const row of group ?? []) {
      if (seen.has(row.id)) { personalIncomplete = true; continue; }
      seen.add(row.id);
      personal.push(row);
    }
  }
  const reviewRows = errors.dashboard ? null : verifiedRows(dashboard.approvals);
  const approvals = reviewRows !== null && reviewRows.every(row => row.status == null || row.status === 'Pending') &&
    !(reviewCount !== null && reviewCount > 0 && reviewRows.length === 0) ? reviewRows : null;
  const review = executive && approvals?.length && reviewCount === 0 ? null : reviewCount;
  const handovers = executive ? [] : errors.dashboard ? null : openHandovers(dashboard.previous_shift);
  const attention: Entity[] = [];
  if (!errors.work && overdue) attention.push({ title: `${overdue} assigned task${overdue === 1 ? '' : 's'} past due`, status: 'Overdue', icon: 'clock', href: '/my-work' });
  if (!errors.dashboard && review) attention.push({ title: `${review} decision${review === 1 ? '' : 's'} waiting for review`, status: 'Pending', icon: 'review', href: '/review' });
  if (!errors.dashboard && fixes) attention.push({ title: `${fixes} open maintenance item${fixes === 1 ? '' : 's'}`, status: 'Open', icon: 'maintenance', href: '/fixes' });
  const reviewListIncomplete = executive ? approvals === null : handovers === null;
  const incomplete = personalIncomplete || review === null || fixes === null || reviewListIncomplete;
  const attentionHref = attention.length === 1 ? attention[0].href : undefined;
  const now = new Date();
  return <div className="today-workspace" aria-busy={loading}>
    <Top title="Today" right={<div className="today-heading-actions"><button className="ops-icon-button" aria-label="Refresh overview" title="Refresh" onClick={() => void load()} disabled={loading}><Icon name="refresh" /></button>{canManageWork ? <Link className="btn" href="/tasks?create=1"><Icon name="plus" />New task</Link> : null}</div>} />
    {incomplete && !loading ? <p role="alert" className="today-error">Some updates couldn’t be loaded. Refresh to try again.</p> : null}
    <section className="today-hero"><div><span className="today-date"><span className="ops-status-dot" />{now.toLocaleDateString('en-PH', { weekday: 'long', day: 'numeric', month: 'long' })}</span><h2>{loading ? 'Loading…' : incomplete ? 'Some updates are unavailable.' : attention.length ? `${attention.length} area${attention.length === 1 ? '' : 's'} need${attention.length === 1 ? 's' : ''} your attention.` : handovers?.length ? 'Open handover notes' : 'No items need attention.'}</h2></div><div className="today-hero-art" aria-hidden="true"><Icon name={attention.length ? 'leaf' : 'sun'} /></div></section>
    <OwnerNoticeShortcut user={user} />
    <WorkspaceStats items={[
      { label: 'My overdue tasks', value: loading ? null : overdue, detail: !loading && overdue === null ? 'Unavailable' : undefined, icon: 'clock', href: '/my-work', attention: true },
      { label: 'Waiting for review', value: loading ? null : review, detail: !loading && review === null ? 'Unavailable' : undefined, icon: 'review', href: '/review' },
      { label: 'Open maintenance', value: loading ? null : fixes, detail: !loading && fixes === null ? 'Unavailable' : undefined, icon: 'maintenance', href: '/fixes' },
    ]} />
    <div className="today-columns"><div className="today-main-lists">
      <WorkList title={attention.length ? 'Needs attention' : 'My work'} items={attention.length ? attention : personal} href={attention.length ? attentionHref : '/my-work'} empty="No assigned tasks" loading={loading} unavailable={!attention.length && personalIncomplete && !personal.length} />
      {attention.length > 0 && <WorkList title="My work" items={personal} href="/my-work" empty="No assigned tasks" loading={loading} unavailable={personalIncomplete && !personal.length} />}
      <WorkList title={executive ? 'Waiting for review' : 'Shift handover'} items={executive ? approvals ?? [] : handovers ?? []} href={executive ? '/review' : '/shift'} empty={executive ? 'No decisions waiting' : 'No handover notes'} loading={loading} unavailable={reviewListIncomplete} />
    </div><aside className="today-quick"><h2>Quick actions</h2><div className="today-shortcuts">{canManageWork ? <><Link href="/fixes?create=1"><Icon name="maintenance" /><strong>Report issue</strong></Link><Link href="/requests?create=1"><Icon name="request" /><strong>New request</strong></Link></> : <><Link href="/my-work"><Icon name="tasks" /><strong>My work</strong></Link><Link href="/shift"><Icon name="shift" /><strong>View handover</strong></Link></>}</div><div className="today-handover"><span className="today-handover-icon"><Icon name="shift" /></span><h3>Shift handover</h3><Link href={canManageWork ? "/shift?create=1" : "/shift"}>{canManageWork ? "Add a shift note" : "View shift handover"} <Icon name="arrow" /></Link></div></aside></div>
  </div>;
}
