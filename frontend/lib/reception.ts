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
  physical_cash?: PhysicalCashState | null;
  physical_cash_review_available?: boolean;
  accounting_cash?: { business_date: string; currency: string; opening_ledger: string; counted_cash: string; variance: string; fetched_at: string } | null;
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
