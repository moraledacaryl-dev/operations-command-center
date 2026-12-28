'use client';

import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { AppShell } from './AppShell';
import { getStoredUser } from '@/lib/session';

const pathToOverview = '/resort-overview';

export function ResortViewerBoundary({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [viewer, setViewer] = useState(false);
  useEffect(() => {
    function resolve() {
      const viewer = String(getStoredUser()?.role || '').toLowerCase() === 'resort_viewer';
      setViewer(viewer);
      if (viewer && ![pathToOverview, '/login', '/change-password'].includes(path)) router.replace(pathToOverview);
    }
    resolve();
    window.addEventListener('storage', resolve);
    return () => window.removeEventListener('storage', resolve);
  }, [path, router]);
  if (path === pathToOverview) return <>{children}</>;
  if (path === '/login' || path === '/change-password') return <AppShell>{children}</AppShell>;
  // Preserve the same AppShell instance across ordinary workspace navigation:
  // training coaches and in-progress work depend on its persistent state.
  if (viewer) return null;
  return <AppShell>{children}</AppShell>;
}
