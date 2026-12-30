'use client';

import { useEffect, useRef, useState } from 'react';
import { ParentResortOverview, type ParentOverview } from '@/components/ParentResortOverview';
import { API_BASE, api } from '@/lib/api';
import { clearStoredUser } from '@/lib/session';

export default function ResortOverviewPage() {
  const [data, setData] = useState<ParentOverview | null>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'unavailable' | 'denied'>('loading');
  const [signoutError, setSignoutError] = useState(false);
  const request = useRef<AbortController | null>(null);
  const refreshNow = useRef<() => void>(() => {});
  const signingOut = useRef(false);
  useEffect(() => {
    let disposed = false;
    const clear = () => {
      request.current?.abort();
      setData(null);
      setStatus('loading');
    };
    async function load(opened = false) {
      clear();
      if (document.hidden || disposed || signingOut.current) return;
      const controller = new AbortController();
      request.current = controller;
      const timeout = window.setTimeout(() => {
        if (controller.signal.aborted || disposed) return;
        controller.abort();
        setStatus('unavailable');
      }, 15_000);
      try {
        const response = await fetch(API_BASE + '/parent-resort-overview', {
          cache: 'no-store', credentials: 'same-origin', signal: controller.signal,
          headers: opened ? {'X-Parent-Overview-Open':'true'} : undefined,
        });
        if (controller.signal.aborted || disposed) return;
        if (response.status === 401) { clearStoredUser(); window.location.replace('/login'); return; }
        if (response.status === 428) { window.location.replace('/change-password'); return; }
        if (!response.ok) { setStatus(response.status === 403 ? 'denied' : 'unavailable'); return; }
        const payload: ParentOverview = await response.json();
        if (!controller.signal.aborted && !disposed) { setData(payload); setStatus('ready'); }
      } catch {
        if (!controller.signal.aborted && !disposed) setStatus('unavailable');
      } finally {
        window.clearTimeout(timeout);
      }
    }
    const refresh = () => { if (!document.hidden) void load(false); else clear(); };
    const reopened = () => { if (!document.hidden) void load(true); else clear(); };
    const restored = (event: PageTransitionEvent) => { if (event.persisted) reopened(); };
    refreshNow.current = refresh;
    void load(true);
    const timer = window.setInterval(refresh, 60_000);
    document.addEventListener('visibilitychange', reopened);
    window.addEventListener('storage', refresh);
    window.addEventListener('pageshow', restored);
    window.addEventListener('pagehide', clear);
    return () => {
      disposed = true;
      request.current?.abort();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', reopened);
      window.removeEventListener('storage', refresh);
      window.removeEventListener('pageshow', restored);
      window.removeEventListener('pagehide', clear);
    };
  }, []);
  async function signOut() {
    signingOut.current = true;
    request.current?.abort();
    setData(null);
    setStatus('loading');
    try {
      await api.logout();
      clearStoredUser();
      window.location.replace('/login');
    } catch {
      setSignoutError(true);
      setStatus('unavailable');
    }
  }
  return <>
    <header style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, flexWrap: 'wrap', padding: '12px 24px', background: '#f3f7f4' }}>
      {status === 'ready' && <button type="button" className="btn secondary" onClick={() => refreshNow.current()}>Refresh overview</button>}
      <button type="button" className="btn secondary" onClick={() => void signOut()}>Sign out</button>
    </header>
    {signoutError && <p role="alert">Could not sign out. Please try again.</p>}
    {data && status === 'ready' ? <ParentResortOverview data={data} /> :
      <main className="login-screen"><section className="login-card"><h1>Resort overview</h1>
        <p role="status">{status === 'denied' ? 'This account cannot view the resort overview.' :
          status === 'unavailable' ? 'Overview unavailable. Please try again shortly.' : 'Loading overview…'}</p>
        {status === 'unavailable' && !signoutError &&
          <button type="button" className="btn" onClick={() => refreshNow.current()}>Try again</button>}
      </section></main>}
  </>;
}
