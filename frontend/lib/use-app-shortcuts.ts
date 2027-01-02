'use client';

import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { appSwitcherEnabled, type AppShortcut } from './app-switcher';
import { useLatestRequest } from './operation-hooks';
import { getStoredUser } from './session';
import { receptionShortcuts } from './reception-shortcuts';

// The switcher must also honor existing build gates for these destinations.
const existing = receptionShortcuts({
  accounting: process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED,
  breakfast: process.env.NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED,
  tickets: process.env.NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED,
});
function visible({href}: AppShortcut) {
  if (href === 'https://accounting.hiddenoasis.app/reception-transactions') return Boolean(existing.accounting);
  if (href === 'https://pos.hiddenoasis.app/breakfast') return Boolean(existing.breakfast);
  if (href === 'https://pos.hiddenoasis.app/kitchen?view=active') return Boolean(existing.tickets);
  return true;
}

// Binding a response to the visible Operations account prevents a stale tab
// from showing another employee's choices while their session is changing.
export function useAppShortcuts(account?: number, requireSnapshot = false) {
  const [result, setResult] = useState<{ account: number; items?: AppShortcut[] }>();
  const begin = useLatestRequest();
  const refresh = useCallback(() => {
    if (!appSwitcherEnabled) return;
    const current = begin();
    setResult(undefined);
    const id = getStoredUser()?.id;
    if (document.hidden || !Number.isSafeInteger(id) || id <= 0 || (requireSnapshot && account !== id)) return;
    const matches = () => current.isCurrent() && id === getStoredUser()?.id;
    api.appShortcuts(current.signal, id).then(items => {
      const allowed = Array.isArray(items) ? items.filter(visible) : [];
      if (matches()) setResult({account:id, items:allowed.length ? allowed : undefined});
    }).catch(() => {
      if (matches()) setResult({account:id});
    });
  }, [account, begin, requireSnapshot]);
  useEffect(() => {
    if (!appSwitcherEnabled || (requireSnapshot && !account)) return;
    const accountChanged = (event: StorageEvent) => {
      if (event.key === 'cc_user' || event.key === null) refresh();
    };
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) refresh();
    };
    refresh();
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('storage', accountChanged);
    window.addEventListener('focus', refresh);
    window.addEventListener('pageshow', restored);
    return () => {
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener('storage', accountChanged);
      window.removeEventListener('focus', refresh);
      window.removeEventListener('pageshow', restored);
    };
  }, [account, refresh, requireSnapshot]);
  const active = requireSnapshot && (!account || result?.account !== account) ? undefined : result;
  return {links: active?.items, unavailable: Boolean(active && !active.items), refresh};
}
