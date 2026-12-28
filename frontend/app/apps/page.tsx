import { notFound } from 'next/navigation';
import { appSwitcherEnabled } from '@/lib/app-switcher';
import { AppShortcuts } from './AppShortcuts';

export default function AppsPage() {
  if (!appSwitcherEnabled) notFound();
  return <AppShortcuts />;
}
