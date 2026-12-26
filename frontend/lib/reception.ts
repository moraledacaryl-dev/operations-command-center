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
  booking_source_evidence?: {
    coverage: 'partial_mirror_evidence';
    complete_manifest_verified: false;
    source_heartbeat_at: null;
    latest_linked_successful_mirror_at: string | null;
    latest_mapped_error_attempt_at: string | null;
    fetched_at: string;
  } | null;
  work_session?: { active: ReceptionWorkSession | null; last_session_id: number | null } | null;
  accounting_cash?: { business_date: string; currency: string; opening_ledger: string; counted_cash: string; variance: string; fetched_at: string } | null;
  housekeeping: { needs_cleaning: number; cleaning: number; for_inspection: number; cleared: number } | null;
  tasks: { id: number; title: string }[];
  handover: { title: string; created_at: string } | null;
  can_receive: boolean;
};
