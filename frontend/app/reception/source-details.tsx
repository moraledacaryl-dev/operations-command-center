import type { ReceptionPosSummary, ReceptionStaffing } from '@/lib/reception';
import { formatPropertyDateTime } from '@/lib/property-dates';
import styles from './reception.module.css';

const dayFormat = new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit', day: '2-digit'});
function manilaDay(value: Date) {
  const parts = dayFormat.formatToParts(value);
  const get = (type: string) => parts.find(part => part.type === type)?.value ?? '';
  return get('year') + '-' + get('month') + '-' + get('day');
}
export function freshReceptionSource<T extends {business_date: string; observed_at: string}>(source: T | null | undefined, now: Date | null): T | null {
  if (!source || !now || source.business_date !== manilaDay(now)) return null;
  const age = now.getTime() - Date.parse(source.observed_at);
  return age >= -20_000 && age < 120_000 ? source : null;
}

const stations = [['kitchen', 'Kitchen'], ['cafe', 'Café'], ['bar', 'Bar'], ['unclassified', 'Other stations']] as const;

export function ReceptionDepartmentDetails({summary}: {summary: ReceptionPosSummary | null}) {
  if (!summary) return <p>Ticket counts unavailable. Open POS when you have access.</p>;
  const drinks = summary.breakfast_drinks;
  return <>
    <p className={styles.note}>Observed {formatPropertyDateTime(summary.observed_at)}. Includes unfinished tickets from earlier days. An order may appear at more than one station.</p>
    <ul className={styles.sourceList}>{stations.map(([key, label]) => {
      const station = summary.stations[key];
      const status = station.line_statuses;
      return <li key={key}><strong>{label}: {station.active_orders} active orders</strong>
        <small>{station.active_lines} active lines · {status.queued} queued · {status.acknowledged} acknowledged · {status.in_progress} in progress · {status.ready} ready</small>
      </li>;
    })}</ul>
    <h3>Breakfast beverage preparation</h3>
    {drinks.state === 'available'
      ? <p>{drinks.active_tasks} active drink tasks in {drinks.station === 'cafe' ? 'Café' : 'Bar'} today.</p>
      : <p>Drink task counts unavailable.</p>}
    <p className={styles.note}>Drink tasks are not the guest breakfast allowance or tomorrow’s choices.</p>
  </>;
}

export function ReceptionStaffDetails({staffing}: {staffing: ReceptionStaffing | null}) {
  if (!staffing) return <p>Staffing data unavailable.</p>;
  return <>
    <p className={styles.note}>Observed {formatPropertyDateTime(staffing.observed_at)}. Planned shifts and recorded attendance are separate.</p>
    <h3>Published schedule</h3>
    {staffing.schedule.state === 'partial' && <p>Partial schedule. An earlier publication is missing.</p>}
    {staffing.schedule.shifts_today
      ? staffing.schedule.shifts_today.length === 0
        ? <p>No shifts in the available publication.</p>
        : <ul className={styles.sourceList}>{staffing.schedule.shifts_today.map((shift, index) => <li key={index}>
          <strong>{shift.display_name}{shift.scheduled_now ? ' · Scheduled now' : ''}</strong>
          <small>{shift.department}{shift.position ? ' · ' + shift.position : ''}</small>
          <small>{formatPropertyDateTime(shift.scheduled_start)} to {formatPropertyDateTime(shift.scheduled_end)}</small>
        </li>)}</ul>
      : <p>Today’s published schedule unavailable.</p>}
    <h3>Approved attendance records today</h3>
    <p>Recorded log entries only. Physical presence and live clock-ins are not verified.</p>
    {staffing.attendance.records
      ? <ul className={styles.sourceList}>{staffing.attendance.records.map((entry, index) => <li key={index}>
        <strong>{entry.display_name}</strong>
        <small>Recorded in: {formatPropertyDateTime(entry.recorded_in)}</small>
        <small>{entry.recorded_out ? 'Recorded out: ' + formatPropertyDateTime(entry.recorded_out) : 'No recorded end. Presence unverified.'}</small>
      </li>)}</ul>
      : <p>Attendance unverified.</p>}
  </>;
}
