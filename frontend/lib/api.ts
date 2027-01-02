import type { ManagedNotices, NoticeAudience, NoticeInbox } from './owner-notices';
import type { ReceptionSnapshot, ReceptionWorkSession, PhysicalCashReceipt, PhysicalCashReview } from './reception';
import { workErrorText } from './work-display';
import type { AppShortcut } from './app-switcher';
import { loginPath, passwordChangePath, workspaceReturnFromLocation } from './auth-return';

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';

export type Entity = Record<string, any>;
export type CursorPage = { items: Entity[]; next_cursor?: string | null; has_more: boolean };

export class ApiError extends Error {
  status: number;
  requestId?: string;
  detail?: string;

  constructor(message: string, status: number, requestId?: string, detail?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.requestId = requestId;
    this.detail = detail;
  }
}

function endpointFailureMessage(path: string, status: number) {
  if (path.startsWith('/review/queue')) return 'Review could not be loaded.';
  if (status === 403) return 'You do not have permission to complete this action.';
  if (status === 404) return 'This item could not be found.';
  if (status === 429) return 'Please wait a moment, then try again.';
  if (status === 422) return 'Check the form and try again.';
  if (status >= 500) return 'The app is unavailable. Please try again in a moment.';
  return 'The request could not be completed.';
}

function validationDetail(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail;
  if (!Array.isArray(detail)) return undefined;
  const messages = detail
    .map(item => {
      if (!item || typeof item !== 'object') return '';
      const record = item as Record<string, any>;
      const location = Array.isArray(record.loc) ? record.loc.slice(1).join(' ') : '';
      return [location, record.msg].filter(Boolean).join(': ');
    })
    .filter(Boolean);
  return messages.length ? messages.join('; ') : undefined;
}

async function normalizedError(res: Response, path: string) {
  const requestId = res.headers.get('X-Request-Id') || undefined;
  let detail: string | undefined;

  try {
    const payload = await res.clone().json();
    detail = validationDetail(payload?.detail) || validationDetail(payload?.message);
  } catch {
    const text = (await res.text()).trim();
    if (text && !text.startsWith('{') && !text.startsWith('[') && text.length <= 240) detail = text;
  }

  const safeMessage = detail && res.status < 500 && res.status !== 422
    ? workErrorText(detail)
    : endpointFailureMessage(path, res.status);
  return new ApiError(safeMessage, res.status, requestId, detail);
}

async function request<T>(path: string, init?: RequestInit, responseType: 'json' | 'blob' = 'json'): Promise<T> {
  const headers = init?.body instanceof FormData
    ? { ...(init.headers || {}) }
    : { 'Content-Type': 'application/json', ...(init?.headers || {}) };
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: 'no-store',
    credentials: 'same-origin',
  });
  if (!res.ok) {
    if (res.status === 428 && typeof window !== 'undefined' && window.location.pathname !== '/change-password') {
      const body = await res.clone().json().catch(() => null);
      if (body?.code === 'password_change_required') window.location.href = passwordChangePath(workspaceReturnFromLocation(window.location.pathname, window.location.search));
    }
    if (res.status === 401 && typeof window !== 'undefined' && !path.startsWith('/auth/login')) {
      window.localStorage.removeItem('cc_user');
      window.localStorage.removeItem('cc_department_id');
      window.location.href = loginPath(workspaceReturnFromLocation(window.location.pathname, window.location.search));
    }
    throw await normalizedError(res, path);
  }
  if (res.status === 204) return undefined as T;
  return responseType === 'blob' ? res.blob() : res.json();
}

async function download(path: string, filename: string) {
  const res = await fetch(`${API_BASE}${path}`, {
    cache: 'no-store',
    credentials: 'same-origin',
  });
  if (!res.ok) throw await normalizedError(res, path);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename || 'download';
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function allCursorPages(path: string, params: Record<string, any> = {}): Promise<Entity[]> {
  const items: Entity[] = [];
  let cursor = '';
  do {
    const qs = new URLSearchParams({ paginated: 'true', limit: '100' });
    Object.entries({ ...params, cursor }).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') qs.set(key, String(value));
    });
    const response = await request<CursorPage | Entity[]>(`${path}?${qs}`);
    if (Array.isArray(response)) {
      items.push(...response);
      break;
    }
    const page = response;
    items.push(...page.items);
    cursor = page.has_more && page.next_cursor ? page.next_cursor : '';
  } while (cursor);
  return items;
}

function stockFormHeaders(actorId:number) {
  return { 'X-Stock-Request-Actor': String(actorId) };
}

export const api = {
  ownerNoticeInbox: (signal?: AbortSignal) => request<NoticeInbox>('/owner-notices/inbox', { signal }),
  ownerNoticeAudiences: () => request<NoticeAudience>('/owner-notices/audiences'),
  managedNotices: (before?: number) => request<ManagedNotices>(`/owner-notices/manage${before ? '?before_id=' + before : ''}`),
  publishOwnerNotice: (payload: Record<string, unknown>) => request('/owner-notices/manage', { method: 'POST', body: JSON.stringify(payload) }),
  archiveOwnerNotice: (id: number) => request(`/owner-notices/manage/${id}/archive`, { method: 'POST' }),
  markOwnerNoticeSeen: (id: number) => request(`/owner-notices/${id}/seen`, { method: 'POST' }),
  completeOwnerNoticeChecklist: (id: number, checked: number[]) => request(`/owner-notices/${id}/complete`, { method: 'POST', body: JSON.stringify({ checked }) }),
  reception: (signal?: AbortSignal) => request<ReceptionSnapshot>("/reception", { signal }),
  startReceptionWorkSession: (payload: {expected_employee_id:number; request_id:string; previous_session_id:number|null; handover_reviewed:boolean; priorities_reviewed:boolean}) =>
    request<ReceptionWorkSession>('/reception/work-session/start', { method:'POST', body:JSON.stringify(payload) }),
  endReceptionWorkSession: (id:number, payload: {expected_employee_id:number; tasks_reviewed:boolean; handover_reviewed:boolean; handover_note:string}) =>
    request<ReceptionWorkSession>(`/reception/work-session/${id}/end`, { method:'POST', body:JSON.stringify(payload) }),
  observeReceptionPhysicalCash: (sessionId: number, payload: {expected_employee_id: number; request_id: string; kind: 'opening' | 'closing'; amount_php: string}) =>
    request<PhysicalCashReceipt>(`/reception/work-session/${sessionId}/cash-observations`, {method:'POST', body:JSON.stringify(payload)}),
  reviewReceptionPhysicalCash: (beforeId?: number, signal?: AbortSignal) =>
    request<{items:PhysicalCashReview[]; next_before_id:number|null}>(`/reception/cash-observations/review${beforeId ? '?before_id=' + beforeId : ''}`, {signal}),
  stockRequestResumeLink: (actorId:number, reference:string) => request<{url:string}>(`/stock-requests/resume-link?client_reference=${encodeURIComponent(reference)}`, {headers:stockFormHeaders(actorId)}),
  stockRequestAccess: (signal?: AbortSignal) => request<{enabled:boolean}>("/stock-requests/access", { signal }),
  stockRequestCatalog: (actorId:number, locationId?:string) => request<{locations:{id:string;name:string;grant_revision:number}[];location_id:string|null;items:{id:string;name:string;unit:string;precision:number}[]}>(`/stock-requests/catalog${locationId?"?location_id="+encodeURIComponent(locationId):""}`, {headers:stockFormHeaders(actorId)}),
  stockRequestResumeNative: (actorId:number, requestId:string) => request<{id:string;reference:string;status:string;location_id:string;location_name:string;note:string;lines:{item_id:string;item_name:string;unit:string;quantity:string}[]}>(`/stock-requests/resume-native?request_id=${encodeURIComponent(requestId)}`, {headers:stockFormHeaders(actorId)}),
  stockRequestHistory: (actorId:number) => request<{id:string;reference:string;status:string;location_id:string;location_name:string;note:string;lines:{item_id:string;item_name:string;unit:string;quantity:string}[]}[]>("/stock-requests",{headers:stockFormHeaders(actorId)}),
  submitStockRequest: (actorId:number, payload:Entity) => request<Entity>("/stock-requests",{headers:stockFormHeaders(actorId),method:"POST",body:JSON.stringify(payload)}),
  staffSupplyPurchases: () => request<Entity[]>('/staff-supply-purchases'),
  submitStaffSupplyPurchase: (payload:Entity) => request<Entity>('/staff-supply-purchases',{method:'POST',body:JSON.stringify(payload)}),
  reviewStaffSupplyPurchase: (id:number,payload:Entity) => request<Entity>(`/staff-supply-purchases/${id}/review`,{method:'POST',body:JSON.stringify(payload)}),
  deliveryGrant: () => request<{operations_user_id:number}>('/delivery-receiver-me'),
  deliverySettings: () => request<{operations_user_id:number;display_name:string;eligible:boolean;enabled:boolean;ready:boolean}[]>('/delivery-receiver-settings'),
  setDeliveryGrant: (id:number,enabled:boolean) => request<Entity>(`/delivery-receiver-settings/${id}`,{method:'PUT',body:JSON.stringify({enabled})}),
  expectedDeliveries: (signal?: AbortSignal) => request<any[]>('/expected-deliveries', { signal }),
  reportDeliveryCOD: (id:string,actor:string,payload:Entity) => request<Entity>(`/expected-deliveries/${id}/cod-payment`,{method:'POST',headers:{'X-Delivery-Actor':actor},body:JSON.stringify(payload)}),
  confirmExpectedDelivery: (id:string,actor:string,payload:Entity) => request<Entity>(`/expected-deliveries/${id}/receipt`,{method:'POST',headers:{'X-Delivery-Actor':actor},body:JSON.stringify(payload)}),
  trainingProfile: () => request<{profile_id:string;restore_id?:string;storage:Record<string,string>}>('/training-transfer/profile'),
  exportTrainingCopy: (password:string,learning_state:Record<string,string>) => request<Blob>('/training-transfer/export',{method:'POST',body:JSON.stringify({password,learning_state})},'blob'),
  importTrainingCopy: (form:FormData) => request<{ready:boolean;message:string}>('/training-transfer/import',{method:'POST',body:form}),
  prepareTrainingReview: (reference:string,department_id:number) => request<{reference:string;record_id:number;related_record_id:number}>('/training-practice/review-case',{method:'POST',body:JSON.stringify({reference,department_id})}),
  staffGuideImportHandbook: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    return request<Entity>('/staff-guide/import-handbook', { method: 'POST', body });
  },
  staffGuideList: (q = '') => request<Entity[]>('/staff-guide?q=' + encodeURIComponent(q)),
  staffGuideMine: () => request<Entity[]>('/staff-guide/mine'),
  staffGuideManage: () => request<Entity[]>('/staff-guide/manage'),
  staffGuideGet: (id: number) => request<Entity>('/staff-guide/' + id),
  staffGuideCreate: (payload: Entity) => request<Entity>('/staff-guide', { method: 'POST', body: JSON.stringify(payload) }),
  staffGuideEdit: (id: number, payload: Entity) => request<Entity>('/staff-guide/' + id, { method: 'PATCH', body: JSON.stringify(payload) }),
  staffGuideSubmit: (id: number) => request<Entity>('/staff-guide/' + id + '/submit', { method: 'POST' }),
  staffGuideApprove: (id: number) => request<Entity>('/staff-guide/' + id + '/approve', { method: 'POST' }),
  staffGuidePublish: (id: number) => request<Entity>('/staff-guide/' + id + '/publish', { method: 'POST', body: JSON.stringify({ due_days: 7 }) }),
  staffGuideAcknowledge: (id: number) => request<Entity>('/staff-guide/' + id + '/acknowledge', { method: 'POST' }),
  staffGuideReaders: (id: number) => request<Entity[]>('/staff-guide/' + id + '/readers'),
  staffGuideHistory: (id: number) => request<Entity[]>('/staff-guide/' + id + '/history'),
  staffGuideRetire: (id: number) => request<Entity>('/staff-guide/' + id + '/retire', { method: 'POST' }),
  staffGuideUpload: (id: number, file: File) => {
    const body = new FormData();
    body.append('file', file);
    return request<Entity>('/staff-guide/' + id + '/attachments', { method: 'POST', body });
  },
  staffGuideRemoveFile: (id: number, fileId: number) => request<void>('/staff-guide/' + id + '/attachments/' + fileId, { method: 'DELETE' }),
  staffGuideDownloadFile: (fileId: number, filename: string) => download('/staff-guide/attachments/' + fileId + '/download', filename),
  projectWorkspace: (id: number) => request<Entity>(`/project-workspaces/${id}`),
  projectDiscussion: (id: number, data: Entity) => request<Entity>(`/project-workspaces/${id}/discussion`, { method: 'POST', body: JSON.stringify(data) }),
  projectVote: (id: number, commentId: number, voted: boolean) => request<Entity>(`/project-workspaces/${id}/discussion/${commentId}/vote`, { method: 'POST', body: JSON.stringify({ voted }) }),
  projectBudget: (id: number, data: Entity) => request<Entity>(`/project-workspaces/${id}/budget`, { method: 'PUT', body: JSON.stringify(data) }),
  projectPurchase: (id: number, data: Entity) => request<Entity>(`/project-workspaces/${id}/purchases`, { method: 'POST', body: JSON.stringify(data) }),
  editProjectPurchase: (id: number, itemId: number, data: Entity) => request<Entity>(`/project-workspaces/${id}/purchases/${itemId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  projectPurchaseStatus: (id: number, itemId: number, data: Entity) => request<Entity>(`/project-workspaces/${id}/purchases/${itemId}/status`, { method: 'POST', body: JSON.stringify(data) }),
  list: (resource: string, params: Record<string, any> = {}, options: { signal?: AbortSignal } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    return request<Entity[]>(`/${resource}${qs.toString() ? `?${qs}` : ''}`, { signal: options.signal });
  },
  page: (resource: string, params: Record<string, any> = {}, options: { signal?: AbortSignal } = {}) => {
    const qs = new URLSearchParams({ paginated: 'true' });
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    return request<CursorPage>(`/${resource}?${qs}`, { signal: options.signal });
  },
  listAll: async (resource: string, params: Record<string, any> = {}, options: { signal?: AbortSignal } = {}) => {
    const items: Entity[] = [];
    let cursor = '';
    do {
      const qs = new URLSearchParams({ paginated: 'true', limit: '100' });
      Object.entries({ ...params, cursor }).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const response = await request<CursorPage | Entity[]>(`/${resource}?${qs}`, { signal: options.signal });
      if (Array.isArray(response)) {
        items.push(...response);
        break;
      }
      const page = response;
      items.push(...page.items);
      cursor = page.has_more && page.next_cursor ? page.next_cursor : '';
    } while (cursor);
    return items;
  },
  get: (resource: string, id: number) => request<Entity>(`/${resource}/${id}`),
  createShiftNote: (actorId: number, data: Entity) => request<Entity>('/shift-notes', { method: 'POST', headers: { 'X-Shift-Actor': String(actorId) }, body: JSON.stringify(data) }),
  create: (resource: string, data: Entity) => request<Entity>(`/${resource}`, { method: 'POST', body: JSON.stringify(data) }),
  update: (resource: string, id: number, data: Entity) => request<Entity>(`/${resource}/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  status: (resource: string, id: number, status: string, note?: string) => request<Entity>(`/${resource}/${id}/status`, { method: 'POST', body: JSON.stringify({ status, note }) }),
  workflowAction: (resource: string, id: number, action: string, data: Entity = {}) => request<Entity>(`/workflow/${resource}/${id}/${action}`, { method: 'POST', body: JSON.stringify(data) }),
  archive: (resource: string, id: number) => request<Entity>(`/${resource}/${id}/archive`, { method: 'POST' }),
  comment: (resource: string, id: number, body: string, comment_type = 'General') => request<Entity>(`/${resource}/${id}/comments`, { method: 'POST', body: JSON.stringify({ body, comment_type }) }),
  login: (email: string, password: string) => request<Entity>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => request<Entity>('/auth/logout', { method: 'POST' }),
  appShortcuts: (signal: AbortSignal, account: number) => request<AppShortcut[]>('/auth/app-switcher', {
    signal, headers: { 'X-Operations-User': String(account) },
  }),
  me: () => request<Entity>('/auth/me'),
  users: () => request<Entity[]>('/users'),
  usersPage: (params: Record<string, any> = {}) => { const qs = new URLSearchParams(); Object.entries(params).forEach(([k,v]) => { if (v !== undefined && v !== null && v !== '') qs.set(k, String(v)); }); return request<CursorPage>(`/users/page?${qs}`); },
  health: () => request<Entity>('/health'),
  offsiteBackupStatus: () => request<Entity>('/recovery/offsite'),
  changePassword: (current_password: string, new_password: string) => request<Entity>('/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
  adminCreateUser: (data: Entity) => request<Entity>('/admin/users', { method: 'POST', body: JSON.stringify(data) }),
  adminResetUserPassword: (id: number, new_password: string) => request<Entity>(`/admin/users/${id}/reset-password`, { method: 'POST', body: JSON.stringify({ new_password }) }),
  adminUpdateUser: (id: number, data: Entity) => request<Entity>(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  adminUpdateMembership: (id: number, data: Entity) => request<Entity>(`/admin/user-departments/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  adminDeleteMembership: (id: number) => request<void>(`/admin/user-departments/${id}`, { method: 'DELETE' }),
  meta: () => request<Entity>('/meta'),
  departmentWorkspace: (departmentId: number) => request<Entity>(`/departments/${departmentId}/workspace`),
  reviewQueue: (params: Record<string, any> = {}) => { const qs = new URLSearchParams(); Object.entries(params).forEach(([k,v]) => { if (v !== undefined && v !== null && v !== '') qs.set(k, String(v)); }); return request<Entity>(`/review/queue${qs.toString() ? `?${qs}` : ''}`); },
  generateRoutine: (id: number) => request<Entity>(`/routines/${id}/generate-task`, { method: 'POST' }),
  dashboard: (params: Record<string, any> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') qs.set(k, String(v)); });
    return request<Entity>(`/dashboard${qs.toString() ? `?${qs}` : ''}`);
  },
  integrationOverview: () => request<Entity>('/integrations/overview'),
  history: (params: Record<string, any> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v) qs.set(k, String(v)); });
    return request<CursorPage>(`/history/search/all${qs.toString() ? `?${qs}` : ''}`);
  },
  versions: (postId: number) => request<Entity[]>(`/posts/${postId}/versions`),
  addVersion: (postId: number, form: FormData) => request<Entity>(`/posts/${postId}/versions`, { method: 'POST', body: form }),
  downloadAttachment: (attachmentId: number, filename: string) => download(`/attachments/${attachmentId}/download`, filename),
  downloadPostVersion: (postId: number, versionId: number, filename: string) => download(`/posts/${postId}/versions/${versionId}/download`, filename),
  roomMemory: (roomId: number) => request<Entity>(`/rooms/${roomId}/memory`),
  runArchive: () => request<Entity>('/auto-archive/run', { method: 'POST' }),
  submitRequestApproval: (id: number, data: Entity = {}) => request<Entity>(`/workflow/requests/${id}/submit-approval`, { method: 'POST', body: JSON.stringify(data) }),
  decideApproval: (id: number, status: string, data: Entity = {}) => request<Entity>(`/workflow/approvals/${id}/decide?status=${encodeURIComponent(status)}`, { method: 'POST', body: JSON.stringify(data) }),
  decideSubmission: (id: number, status: 'Accepted' | 'Rejected', data: Entity = {}) => request<Entity>(`/workflow/submissions/${id}/decide`, { method: 'POST', body: JSON.stringify({ status, ...data }) }),
  guestCreateFix: (id: number, data: Entity = {}) => request<Entity>(`/workflow/guests/${id}/create-fix`, { method: 'POST', body: JSON.stringify(data) }),
  workflowCreateTask: (resource: string, id: number, data: Entity = {}) => request<Entity>(`/workflow/${resource}/${id}/create-task`, { method: 'POST', body: JSON.stringify(data) }),
  externalCreateTask: (id: number, data: Entity = {}) => request<Entity>(`/integrations/review-items/${id}/create-task`, { method: 'POST', body: JSON.stringify(data) }),
  externalCreateApproval: (id: number, data: Entity = {}) => request<Entity>(`/integrations/review-items/${id}/create-approval`, { method: 'POST', body: JSON.stringify(data) }),
  externalMarkSeen: (id: number, data: Entity = {}) => request<Entity>(`/integrations/review-items/${id}/mark-seen`, { method: 'POST', body: JSON.stringify(data) }),
  externalReject: (id: number, data: Entity = {}) => request<Entity>(`/integrations/review-items/${id}/reject`, { method: 'POST', body: JSON.stringify(data) }),
  verifyFix: (id: number, data: Entity) => request<Entity>(`/workflow/fixes/${id}/verify`, { method: 'POST', body: JSON.stringify(data) }),
  reportBarProblem: (data: Entity) => request<Entity>('/bar/reports', { method: 'POST', body: JSON.stringify(data) }),
  assignBarReport: (id: number, assignedToId: number) => request<Entity>(`/bar/reports/${id}/task`, { method: 'POST', body: JSON.stringify({ assigned_to_id: assignedToId }) }),
  updateMarketingCampaignAreas: (id: number, marketing_areas: string[] | null) => request<Entity>(`/marketing/campaigns/${id}/areas`, { method: 'PATCH', body: JSON.stringify({ marketing_areas }) }),
  updateMarketingConceptAreas: (id: number, marketing_areas: string[] | null) => request<Entity>(`/marketing/concepts/${id}/areas`, { method: 'PATCH', body: JSON.stringify({ marketing_areas }) }),
  marketingCampaigns: () => allCursorPages('/marketing/campaigns'),
  createMarketingCampaign: (data: Entity) => request<Entity>('/marketing/campaigns', { method: 'POST', body: JSON.stringify(data) }),
  marketingConcepts: (campaignId?: number) => allCursorPages('/marketing/concepts', campaignId ? { campaign_id: campaignId } : {}),
  createMarketingConcept: (data: Entity) => request<Entity>('/marketing/concepts', { method: 'POST', body: JSON.stringify(data) }),
  marketingCalendar: (params: Record<string, any>) => allCursorPages('/marketing/calendar', params),
  marketingDeliverableAction: (id: number, action: string, data: Entity = {}) => request<Entity>(`/marketing/deliverables/${id}/transition/${action}`, { method: 'POST', body: JSON.stringify(data) }),
  rescheduleMarketingDeliverable: (id: number, scheduledAt: string | null) => request<Entity>(`/marketing/deliverables/${id}/reschedule`, { method: 'POST', body: JSON.stringify({ scheduled_at: scheduledAt }) }),
  notifications: (params: Record<string, any> = {}) => { const qs = new URLSearchParams(); Object.entries(params).forEach(([k,v]) => { if (v !== undefined && v !== null && v !== '') qs.set(k, String(v)); }); return request<CursorPage & { unread_count: number }>(`/notifications${qs.toString() ? `?${qs}` : ''}`); },
  readNotification: (id: number) => request<Entity>(`/notifications/${id}/read`, { method: 'POST' }),
  readAllNotifications: () => request<Entity>('/notifications/read-all', { method: 'POST' }),
  dismissNotification: (id: number) => request<Entity>(`/notifications/${id}/dismiss`, { method: 'POST' }),
  attach: (resource: string, id: number, form: FormData) => request<Entity>(`/${resource}/${id}/attachments`, { method: 'POST', body: form }),
};
