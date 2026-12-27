import type { Entity } from './api';

const USER_KEY = 'cc_user';
const DEPT_KEY = 'cc_department_id';
export const DEPARTMENT_CHANGE_EVENT = 'cc:department-change';

export function getStoredUser(): Entity | null {
  if (typeof window === 'undefined') return null;
  const raw = window.localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    const user = JSON.parse(raw);
    if (user && typeof user === 'object' && 'token' in user) {
      delete user.token;
      window.localStorage.setItem(USER_KEY, JSON.stringify(user));
    }
    return user;
  } catch {
    return null;
  }
}

export function setStoredUser(user: Entity) {
  const safeUser = { ...user };
  delete safeUser.token;
  window.localStorage.setItem(USER_KEY, JSON.stringify(safeUser));
  const primary = safeUser.primary_department_id || safeUser.departments?.[0]?.id;
  if (primary) window.localStorage.setItem(DEPT_KEY, String(primary));
}

export function clearStoredUser() {
  window.localStorage.removeItem(USER_KEY);
  window.localStorage.removeItem(DEPT_KEY);
}

export function getCurrentDepartmentId(user?: Entity | null): number | null {
  if (typeof window === 'undefined') return null;
  const stored = window.localStorage.getItem(DEPT_KEY);
  if (stored) return Number(stored);
  const primary = user?.primary_department_id || user?.departments?.[0]?.id;
  return primary ? Number(primary) : null;
}

export function setCurrentDepartmentId(id: number) {
  window.localStorage.setItem(DEPT_KEY, String(id));
  window.dispatchEvent(new CustomEvent(DEPARTMENT_CHANGE_EVENT, { detail: { departmentId: id } }));
}

export function landingPathForUser(user: Entity): string {
  const departments = Array.isArray(user.departments) ? user.departments : [];
  if (['owner', 'admin', 'manager'].includes(String(user.role).toLowerCase())) return '/';
  const primary = departments.find((department: Entity) => Number(department.id) === Number(user.primary_department_id))
    || departments.find((department: Entity) => department.is_primary === true)
    || departments[0];
  if (primary?.name === 'Front Desk' && canOpenReception(user)) return '/reception';
  if (primary) return `/departments?dept=${primary.id}`;
  return '/';
}

export function canOpenReception(user: Entity): boolean {
  return ['owner', 'admin', 'manager'].includes(String(user.role).toLowerCase()) ||
    (Array.isArray(user.departments) && user.departments.some((department: Entity) => department.name === 'Front Desk'));
}

// Dashboard navigation follows existing Operations membership, not a role name
// from POS or an arbitrary department ID saved on the workstation. This does
// not grant access; the existing workspace and Reception endpoints authorize.
export function dashboardPathForUser(user: Entity, selectedDepartmentId: number | null): string {
  if (['owner', 'admin', 'manager'].includes(String(user.role).toLowerCase())) return '/';
  const departments = Array.isArray(user.departments) ? user.departments : [];
  const selected = Number.isSafeInteger(selectedDepartmentId) && selectedDepartmentId! > 0
    ? departments.find((department: Entity) => Number(department.id) === selectedDepartmentId) : undefined;
  if (!selected) return landingPathForUser(user);
  if (selected.name === 'Front Desk' && canOpenReception(user)) return '/reception';
  return `/departments?dept=${Number(selected.id)}`;
}
