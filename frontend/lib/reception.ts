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

export type ReceptionDrawerSummary = {
  business_date: string; currency: 'PHP'; opening_ledger: string;
  money_in: string; money_out: string; transfer_in: string; transfer_out: string;
  expected_cash: string;
  reconciliation_status: 'missing' | 'open' | 'counted' | 'reviewed' | 'discrepancy_flagged' | 'reversed' | 'closed' | 'ambiguous' | 'unavailable';
  counted_cash: string | null; variance: string | null; source_updated_at: string | null;
  retrieved_at: string; fetched_at: string;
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
    property_scope_only?: boolean;
  };
  booking_mirror_list?: {
    coverage: 'partial_booking_mirror'; complete_manifest_verified: false;
    business_date: string; fetched_at: string;
    rows: {guest_name: string | null; room_name: string | null; unit_name: string | null;
      arrival: string; departure: string; schedule: 'arrival' | 'checkout' | 'overnight';
      guest_count: number | null; mirrored_at: string; mirrored_balance_php: string | null;
      accounting_booking_ref?: string; accounting_status?: 'confirmed' | 'checked_in' | 'checked_out' | null;
      accounting_folio_balance_php?: string | null; beds24_booking_id?: string}[];
  } | null;
  booking_schedule?: {
    coverage: 'validated_paginated_scheduled_booking_groups';
    business_date: string;
    timezone: 'Asia/Manila';
    source_read_started_at: string; source_read_finished_at: string; fetched_at: string;
    scheduled_arrival_booking_groups: number;
    scheduled_checkout_booking_groups: number;
    scheduled_overnight_booking_groups: number;
    actual_arrival_booking_groups: null; actual_checkout_booking_groups: null; actual_in_house_guest_count: null;
  } | null;
  booking_source_evidence?: {
    coverage: 'partial_mirror_evidence';
    complete_manifest_verified: false;
    source_heartbeat_at: null;
    latest_linked_successful_mirror_at: string | null;
    latest_mapped_error_attempt_at: string | null;
    fetched_at: string;
  } | null;
  work_session?: { active: ReceptionWorkSession | null; last_session_id: number | null; unresolved_due_tasks?: number } | null;
  pending_breakfast?: ReceptionPendingBreakfast | null;
  pos_summary?: ReceptionPosSummary | null;
  staffing?: ReceptionStaffing | null;
  physical_cash?: PhysicalCashState | null;
  physical_cash_review_available?: boolean;
  accounting_cash?: { business_date: string; currency: string; opening_ledger: string; counted_cash: string; variance: string; fetched_at: string } | null;
  accounting_drawer_summary?: ReceptionDrawerSummary | null;
  housekeeping: { needs_cleaning: number; cleaning: number; for_inspection: number; cleared: number } | null;
  tasks: { id: number; title: string }[];
  handover: { title: string; created_at: string } | null;
  can_receive: boolean;
};

export type PhysicalCashReceipt = {
  id: number; kind: 'opening' | 'closing'; status: 'recorded_not_reconciled';
  recorded_at: string; property_day: string;
};
export type PhysicalCashState = {
  session_id: number; drawer_label: string; available: boolean;
  opening: PhysicalCashReceipt | null; closing: PhysicalCashReceipt | null;
};
export type PhysicalCashReview = PhysicalCashReceipt & {
  amount_php: string; currency: 'PHP'; session_id: number; drawer_code: string;
  drawer_label: string; employee_name: string; operations_user_id: number;
  staff_source_id: string; custody_released_at: string | null;
};
