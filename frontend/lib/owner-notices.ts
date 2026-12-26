export type Notice = {
  id: number;
  title: string;
  message: string;
  checklist: string[];
  link_url: string | null;
  video_url: string | null;
  urgent: boolean;
  due_on: string | null;
  expires_at: string;
  status: 'Active' | 'Expired' | 'Archived';
};

export type InboxNotice = Notice & { seen_at: string | null; completed_at: string | null };
export type NoticeInbox = { unread: number; items: InboxNotice[] };
export type NoticeAudience = {
  departments: { id: number; name: string }[];
  employees: { id: number; name: string }[];
  roles: string[];
};
export type NoticeRecipient = {
  user_id: number;
  name: string;
  tracked: boolean;
  seen_name: string | null;
  seen_at: string | null;
  seen_staff_id: string | null;
  completed_name: string | null;
  completed_at: string | null;
  completed_staff_id: string | null;
};
export type ManagedNotice = Notice & {
  target_label: string;
  created_at: string;
  archived_at: string | null;
  recipients: NoticeRecipient[];
};
export type ManagedNotices = { items: ManagedNotice[]; next_before_id: number | null };
