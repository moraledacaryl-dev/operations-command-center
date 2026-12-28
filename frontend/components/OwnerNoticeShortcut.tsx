'use client';

import Link from 'next/link';
import { Icon } from './Icon';
import type { Entity } from '@/lib/api';
import styles from './OwnerNoticeShortcut.module.css';

// This shortcut adds no grants, records or inbox copies. The existing
// /owner-notices page verifies the operator and applies the audience rules.
export function OwnerNoticeShortcut({ user }: { user: Entity | null }) {
  if (!user || user.role === 'resort_viewer') return null;
  return <Link href="/owner-notices" className={styles.shortcut} aria-label="From the Owner: open notices">
    <span className={styles.symbol}><Icon name="review" /></span>
    <span className={styles.copy}><strong>From the Owner</strong><small>Notices, checklists and important updates</small></span>
    <Icon name="arrow" />
  </Link>;
}
