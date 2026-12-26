import type { ReceptionPendingBreakfast, ReceptionPendingBreakfastDay } from '@/lib/reception';
import { formatPropertyDateTime } from '@/lib/property-dates';
import styles from './reception.module.css';

export function pendingBreakfastLabel(day?: ReceptionPendingBreakfastDay) {
  return day?.state === 'available' ? String(day.pending_planned_slots) + ' pending' : 'Unavailable';
}

export function ReceptionPendingBreakfastDetails({summary}: {summary: ReceptionPendingBreakfast | null}) {
  if (!summary) return <p>Pending breakfast choices unavailable.</p>;
  return <>
    <p className={styles.note}>Observed {formatPropertyDateTime(summary.observed_at)}. These are eligible recorded choices that have not yet been reserved or ticketed.</p>
    <ul className={styles.sourceList}>{summary.days.map((day, index) => <li key={day.service_date}>
      <strong>{index === 0 ? 'Today' : 'Tomorrow'} · {day.service_date}: {pendingBreakfastLabel(day)}</strong>
      {day.state === 'available' && <small>Brewed coffee: {day.drink_choices.brewed_coffee} · Sikwate: {day.drink_choices.sikwate}</small>}
    </li>)}</ul>
    <p>Zero pending means no eligible choices waiting for a ticket in this source. It does not mean no guests or no breakfasts.</p>
    <p className={styles.note}>Guest allowance, bookings and breakfast service completion remain separate and are not verified by this view.</p>
  </>;
}
