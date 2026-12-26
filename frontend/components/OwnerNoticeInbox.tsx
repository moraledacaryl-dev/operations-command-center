'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useLatestRequest } from '@/lib/operation-hooks';
import type { InboxNotice, NoticeInbox } from '@/lib/owner-notices';
import { formatPropertyDateTime } from '@/lib/property-dates';
import { Icon } from './Icon';
import styles from './OwnerNoticeInbox.module.css';

export function useOwnerNoticeInbox(userId?: number) {
  const start = useLatestRequest();
  const [result, setResult] = useState<{ userId: number; inbox: NoticeInbox } | null>(null);
  const [failure, setFailure] = useState(false);
  const refresh = useCallback(async () => {
    if (userId === undefined) return;
    const request = start();
    try {
      const inbox = await api.ownerNoticeInbox(request.signal);
      if (request.isCurrent()) {
        setResult({ userId, inbox });
        setFailure(false);
      }
    } catch {
      if (request.isCurrent()) {
        setResult(null);
        setFailure(true);
      }
    }
  }, [start, userId]);
  useEffect(() => {
    if (userId === undefined) {
      start();
      setResult(null);
      setFailure(false);
      return;
    }
    const refreshVisible = () => { if (!document.hidden) void refresh(); };
    void refresh();
    const interval = window.setInterval(refreshVisible, 30_000);
    document.addEventListener('visibilitychange', refreshVisible);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener('visibilitychange', refreshVisible);
    };
  }, [refresh, start, userId]);
  // Hide notices as soon as they expire, even before the next network refresh.
  const active = result?.userId === userId ? result?.inbox.items.filter(item => Date.parse(item.expires_at) > Date.now()) : undefined;
  return { inbox: active ? { items: active, unread: active.filter(item => !item.seen_at).length } : null, failure, refresh };
}

function NoticeActions({ notice, refresh }: { notice: InboxNotice; refresh: () => Promise<void> }) {
  const [checked, setChecked] = useState<number[]>([]);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState(false);
  const busy = useRef(false);

  async function save(action: () => Promise<unknown>) {
    if (busy.current) return;
    busy.current = true;
    setWorking(true);
    setError(false);
    try {
      await action();
      await refresh();
    } catch {
      setError(true);
    } finally {
      busy.current = false;
      setWorking(false);
    }
  }

  return <article className={styles.notice}>
    <div className={styles.noticeTitle}>
      <h3>{notice.title}</h3>
      {notice.urgent && <span className="pill urgent">Urgent</span>}
      {notice.seen_at && <span className="pill ok">Seen</span>}
    </div>
    <p className={styles.message}>{notice.message}</p>
    <p className={styles.time}>{notice.due_on ? `Due ${notice.due_on} · ` : ''}Expires {formatPropertyDateTime(notice.expires_at)}</p>
    {notice.checklist.length > 0 && <fieldset className={styles.checklist} disabled={working || Boolean(notice.completed_at)}>
      <legend>Checklist</legend>
      {notice.checklist.map((item, index) => <label key={index}>
        <input type="checkbox" checked={Boolean(notice.completed_at) || checked.includes(index)} onChange={event => {
          setChecked(event.target.checked ? [...checked, index] : checked.filter(value => value !== index));
        }} />
        {item}
      </label>)}
      {notice.completed_at
        ? <span>Checklist completed {formatPropertyDateTime(notice.completed_at)}</span>
        : <button type="button" className="btn secondary" disabled={checked.length !== notice.checklist.length || working}
          onClick={() => void save(() => api.completeOwnerNoticeChecklist(notice.id, checked))}>Complete checklist</button>}
    </fieldset>}
    <div className={styles.actions}>
      {!notice.seen_at && <button type="button" className="btn secondary" disabled={working}
        onClick={() => void save(() => api.markOwnerNoticeSeen(notice.id))}>Mark seen</button>}
      {notice.video_url && <a href={notice.video_url} target="_blank" rel="noopener noreferrer"><Icon name="external" />Open video</a>}
      {notice.link_url && <a href={notice.link_url} target="_blank" rel="noopener noreferrer"><Icon name="external" />Open link</a>}
    </div>
    {error && <p role="alert">Could not save your response. Refresh and try again.</p>}
  </article>;
}

export function OwnerNoticeInbox({ inbox, failure, refresh }: ReturnType<typeof useOwnerNoticeInbox>) {
  if (failure) return <p role="alert">Owner notices are unavailable. <button type="button" className="btn secondary" onClick={() => void refresh()}>Retry</button></p>;
  if (!inbox) return <p role="status">Loading owner notices…</p>;
  if (!inbox.items.length) return <p>No active owner notices.</p>;
  return <div className={styles.inbox}>
    <p className={styles.time}>Marking a notice seen is optional.</p>
    {inbox.items.map(notice => <NoticeActions key={notice.id} notice={notice} refresh={refresh} />)}
  </div>;
}
