// Preserve only this explicitly supported local workspace across sign-in.
// Do not accept arbitrary URLs, query strings, or an unverified user role.
export const RECEPTION_RETURN = '/reception';
export function receptionReturn(value: string | null | undefined): string | null {
  return value === RECEPTION_RETURN ? RECEPTION_RETURN : null;
}
export function receptionReturnFromLocation(path: string, search = ''): string | null {
  if (path === RECEPTION_RETURN) return RECEPTION_RETURN;
  if (path === '/login' || path === '/change-password') {
    return receptionReturn(new URLSearchParams(search).get('next'));
  }
  return null;
}
export function loginPath(next?: string | null, passwordChanged = false): string {
  const params = new URLSearchParams();
  if (passwordChanged) params.set('password', 'changed');
  if (receptionReturn(next)) params.set('next', RECEPTION_RETURN);
  return params.size ? '/login?' + params.toString() : '/login';
}
export function passwordChangePath(next?: string | null): string {
  return receptionReturn(next) ? '/change-password?' + new URLSearchParams({next: RECEPTION_RETURN}).toString() : '/change-password';
}
