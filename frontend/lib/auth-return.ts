import { appSwitcherEnabled } from './app-switcher';

// Only explicitly supported local workspaces can survive sign-in.
export const RECEPTION_RETURN = '/reception';
export const APPS_RETURN = '/apps';

export function workspaceReturn(value: string | null | undefined): string | null {
  if (value === RECEPTION_RETURN || (appSwitcherEnabled && value === APPS_RETURN)) return value;
  return null;
}

export function workspaceReturnFromLocation(path: string, search = ''): string | null {
  if (path === '/login' || path === '/change-password') {
    return workspaceReturn(new URLSearchParams(search).get('next'));
  }
  return workspaceReturn(path);
}

export function loginPath(next?: string | null, passwordChanged = false): string {
  const params = new URLSearchParams();
  if (passwordChanged) params.set('password', 'changed');
  const requested = workspaceReturn(next);
  if (requested) params.set('next', requested);
  return params.size ? '/login?' + params.toString() : '/login';
}

export function passwordChangePath(next?: string | null): string {
  const requested = workspaceReturn(next);
  return requested ? '/change-password?' + new URLSearchParams({ next: requested }).toString() : '/change-password';
}
