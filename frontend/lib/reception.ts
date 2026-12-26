export type ReceptionPendingBreakfastDay =
  {state:'available'; service_date:string; pending_planned_slots:number; drink_choices:{brewed_coffee:number; sikwate:number}} |
  {state:'disabled' | 'unavailable'; service_date:string};
export type ReceptionPendingBreakfast = {
  business_date:string; observed_at:string; scope:'eligible_unreserved_planned_slots_only';
  days:[ReceptionPendingBreakfastDay, ReceptionPendingBreakfastDay];
};

export type ReceptionPosStation = {
  active_lines: number; active_orders: number;
  line_statuses: {queued: number; acknowledged: number; in_progress: number; ready: number};
};
export type ReceptionPosSummary = {
  business_date: string; observed_at: string;
  stations: Record<'kitchen' | 'cafe' | 'bar' | 'unclassified', ReceptionPosStation>;
  breakfast_drinks: {state: 'available'; station: 'cafe' | 'bar'; active_tasks: number;
    task_statuses: {queued: number; in_progress: number; ready: number}} |
    {state: 'disabled' | 'unavailable'};
};
type ReceptionStaffIdentity = {display_name: string; department: string; position: string};
type ReceptionScheduledShift = ReceptionStaffIdentity & {scheduled_start: string; scheduled_end: string; scheduled_now: boolean};
type ReceptionAttendanceRecord = ReceptionStaffIdentity & {recorded_in: string; recorded_out: string | null; record_state: 'closed_record' | 'open_record'};
export type ReceptionStaffing = {
  business_date: string; observed_at: string;
  schedule: {state: 'published' | 'partial' | 'unavailable'; scheduled_now_count: number | null; shifts_today: ReceptionScheduledShift[] | null};
  attendance: {state: 'records_available' | 'unverified'; recorded_people: number | null; physical_presence_verified: false; records: ReceptionAttendanceRecord[] | null};
};

export type ReceptionWorkSession = {
  id: number; started_at: string; ended_at: string | null;
  staff_id_linked: boolean; handover_recorded: boolean;
};

export type ReceptionSnapshot = {
  employee: { id: number; name: string; role: string };
  read_at: string;
  front_desk_id: number | null;
  bookings: {
    last_update_at: string | null;
    stale: boolean;
    arrivals: number | null;
    checkouts: number | null;
  };
  work_session?: { active: ReceptionWorkSession | null; last_session_id: number | null } | null;
  pending_breakfast?: ReceptionPendingBreakfast | null;
  pos_summary?: ReceptionPosSummary | null;
  staffing?: ReceptionStaffing | null;
  accounting_cash?: { business_date: string; currency: string; opening_ledger: string; counted_cash: string; variance: string; fetched_at: string } | null;
  housekeeping: { needs_cleaning: number; cleaning: number; for_inspection: number; cleared: number } | null;
  tasks: { id: number; title: string }[];
  handover: { title: string; created_at: string } | null;
  can_receive: boolean;
};
