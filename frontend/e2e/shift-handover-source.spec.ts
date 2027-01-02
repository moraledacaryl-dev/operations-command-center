import { expect, test, Page } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const dept = { id: 8, name: 'Housekeeping', is_primary: true };
const lead = { id: 19, name: 'Fictional Housekeeper Lead', role: 'lead', departments: [dept],
  primary_department_id: 8, capabilities: { view_all_operations: false, manage_department: true } };
const staff = { ...lead, id: 20, role: 'staff', capabilities: { view_all_operations: false, manage_department: false } };

async function fixture(page: Page, user = lead, confirmAcknowledgement = false) {
  const lessons = availableTrainingLessons(user.capabilities, user.departments).map(lesson => lesson.id);
  await page.addInitScript(({ user, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('cc_department_id', '8');
    localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
      lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
    }));
  }, { user, lessons });
  let current = { id: 41, title: 'Fictional handover', note: 'Check clean towels for next shift.', shift: 'AM',
    category: 'Supply', urgency: 'Normal', department_id: dept.id, status: 'New',
    updated_at: '2026-12-29T01:00:00Z', created_at: '2026-12-29T00:30:00Z',
    allowed_actions: user.capabilities.manage_department ? ['acknowledge', 'follow-up-new'] : [] };
  let reads = 0;
  const writes: { path: string; body: any }[] = [];
  let deniedReads = 0;
  await page.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === '/api/dashboard') return route.fulfill({ json: { counts: {}, previous_shift: [current] } });
    if (path === '/api/my-work') return route.fulfill({ json: { groups: {} } });
    if (path === '/api/auth/me') return route.fulfill({ json: user });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/departments/8/workspace') return route.fulfill({ json: {
      department: dept, people: [], tasks: [], projects: [], requests: [], routines: [], docs: [], shift: [current], talk: [],
    } });
    if (path === '/api/shift-notes') return route.fulfill({ json: { items: [current], has_more: false } });
    if (path === '/api/shift-notes/41') { reads++; return route.fulfill({ json: current }); }
    if (path === '/api/shift-notes/999') { deniedReads++; return route.fulfill({ status: 403, json: { detail: 'No access to this department' } }); }
    if (request.method() === 'POST' && path.startsWith('/api/workflow/shift-notes/')) {
      writes.push({ path, body: request.postDataJSON() });
      if (path.endsWith('/acknowledge')) {
        current = { ...current, status: 'Seen', updated_at: '2026-12-29T01:01:00Z', allowed_actions: ['follow-up-seen'] };
        if (confirmAcknowledgement) return route.fulfill({ json: { ...current, seen_by_id: user.id, seen_at: current.updated_at } });
        // The state committed but the response was lost. The UI must not retry it.
        return route.abort('failed');
      }
      return route.fulfill({ status: 409, json: { detail: 'The handover changed. Refresh its details.' } });
    }
    return route.fulfill({ json: { items: [], departments: [dept], unread_count: 0, has_more: false } });
  });
  return { writes, reads: () => reads, deniedReads: () => deniedReads };
}

test('department handover opens the exact record, binds actor and version, and recovers without retry', async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 864 });
  const data = await fixture(page);
  await page.goto('/departments?dept=8');
  await expect(page.getByRole('link', { name: 'From the Owner: open notices' })).toBeVisible();
  const link = page.getByRole('link', { name: /Fictional handover/ });
  await expect(link).toHaveAttribute('href', '/shift?note=41');
  await link.click();
  await expect(page).toHaveURL(/\/shift\?note=41$/);
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByRole('button', { name: 'Acknowledge' })).toBeVisible();
  expect(data.reads()).toBe(1);
  expect(data.writes).toEqual([]);
  await drawer.getByRole('button', { name: 'Acknowledge' }).click();
  await expect(drawer.getByText('Update not confirmed. Refresh this handover before trying again.')).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Acknowledge' })).toBeDisabled();
  expect(data.writes).toEqual([{ path: '/api/workflow/shift-notes/41/acknowledge',
    body: { note: null, expected_actor_id: 19, expected_updated_at: '2026-12-29T01:00:00Z' } }]);
  await drawer.getByRole('button', { name: 'Refresh handover' }).click();
  await expect(drawer.getByRole('button', { name: 'Carry forward' })).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Acknowledge' })).toHaveCount(0);
  expect(data.reads()).toBe(2); expect(data.writes).toHaveLength(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.evaluate((next) => {
    localStorage.setItem('cc_user', JSON.stringify(next));
    window.dispatchEvent(new StorageEvent('storage', { key: 'cc_user' }));
  }, { ...lead, id: 22 });
  await expect(drawer.getByRole('button', { name: 'Carry forward' })).toHaveCount(0);
  expect(data.writes).toHaveLength(1);
});

test('mobile staff sees only scoped read-only handover and invalid links do not fetch records', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const data = await fixture(page, staff);
  await page.goto('/shift?note=41');
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByText('Read-only handover')).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Acknowledge' })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.goto('/shift?note=999');
  await expect(page.getByRole('alert').filter({ hasText: 'No access to this department' })).toBeVisible();
  expect(data.deniedReads()).toBe(1);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.goto('/shift?note=1e2');
  await expect(page.getByRole('alert').filter({ hasText: 'This handover link is invalid' })).toBeVisible();
  expect(data.writes).toEqual([]);
});

test('Today retains acknowledged work on tablet and holds an unchanged carry-forward response', async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1024 });
  const data = await fixture(page);
  await page.goto('/shift?note=41');
  await page.getByRole('button', { name: 'Acknowledge' }).click();
  await expect(page.getByText(/Update not confirmed/)).toBeVisible();
  await page.goto('/');
  const row = page.getByRole('link', { name: /Fictional handover/ });
  await expect(row).toHaveAttribute('href', '/shift?note=41');
  await expect(row).toContainText('Seen · still open');
  await expect(row).toContainText('9:01');
  await expect(page.getByText('No items need attention.')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await row.click();
  const drawer = page.getByRole('dialog');
  let attempts = 0;
  await page.route('**/api/workflow/shift-notes/41/follow-up-seen', route => {
    attempts++;
    expect(route.request().postDataJSON()).toEqual({ expected_actor_id: 19, expected_updated_at: '2026-12-29T01:01:00Z', note: null });
    return route.fulfill({ json: { id: 41, department_id: 8, status: 'Follow', updated_at: '2026-12-29T01:01:00Z' } });
  });
  const carry = drawer.getByRole('button', { name: 'Carry forward' });
  await carry.click();
  await expect(carry).toBeDisabled();
  await expect(drawer.getByText(/Update not confirmed/)).toBeVisible();
  await drawer.getByRole('button', { name: 'Refresh handover' }).click();
  await expect(carry).toBeEnabled();
  expect(attempts).toBe(1);
  expect(data.writes).toHaveLength(1);
});

test('missing handovers never look clear on mobile and refresh restores the read-only link', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const data = await fixture(page, staff);
  await page.route('**/api/dashboard*', route => route.fulfill({ json: { counts: {} } }), { times: 1 });
  await page.goto('/');
  const handover = page.locator('section.today-list').filter({ has: page.getByRole('heading', { name: 'Shift handover', exact: true }) });
  await expect(handover.getByText(/Couldn’t load this section/)).toBeVisible();
  await expect(handover.getByText('No handover notes')).toHaveCount(0);
  await page.getByRole('button', { name: 'Refresh overview' }).click();
  const link = page.getByRole('link', { name: /Fictional handover/ });
  await expect(link).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await link.click();
  await expect(page.getByText('Read-only handover')).toBeVisible();
  expect(data.writes).toEqual([]);
});

test('an attributed acknowledgement closes the drawer and leaves the note open on Today', async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 864 });
  const data = await fixture(page, lead, true);
  await page.goto('/shift?note=41');
  await page.getByRole('button', { name: 'Acknowledge' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.goto('/');
  await expect(page.getByRole('link', { name: /Fictional handover/ })).toContainText('Seen · still open');
  expect(data.writes).toHaveLength(1);
});
