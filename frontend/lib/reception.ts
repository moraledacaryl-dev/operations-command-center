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
  };
  work_session?: { active: ReceptionWorkSession | null; last_session_id: number | null } | null;
  accounting_cash?: { business_date: string; currency: string; opening_ledger: string; counted_cash: string; variance: string; fetched_at: string } | null;
  accounting_drawer_summary?: ReceptionDrawerSummary | null;
  housekeeping: { needs_cleaning: number; cleaning: number; for_inspection: number; cleared: number } | null;
  tasks: { id: number; title: string }[];
  handover: { title: string; created_at: string } | null;
  can_receive: boolean;
};
