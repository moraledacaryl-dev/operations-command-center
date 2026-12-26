import { expect, test, type Page } from '@playwright/test';
import type { ReceptionSnapshot } from '../lib/reception';
import { availableTrainingLessons } from '../lib/interactive-training';

const user = {
  id: 41, name: 'Alex Rivera', role: 'staff', is_active: true,
  primary_department_id: 5, departments: [{ id: 5, name: 'Front Desk', is_primary: true }],
  capabilities: {},
};

async function fixture(page: Page) {
  let denied = false;
  let outage = false;
  let inventoryOutage = false;
  let logoutFails = true;
  let logoutCalls = 0;
  let snapshot: ReceptionSnapshot = {
    employee: { id: user.id, name: user.name, role: user.role },
    read_at: '2026-12-22T00:42:00Z',
    front_desk_id: 5,
    bookings: { last_update_at: '2026-12-22T00:31:00Z', stale: false, arrivals: 4, checkouts: 3 },
    housekeeping: { needs_cleaning: 2, cleaning: 1, for_inspection: 1, cleared: 3 },
    tasks: [{ id: 43, title: 'Check late arrival instructions' }, { id: 44, title: 'Confirm airport pickup' }],
    handover: { title: 'Early arrival requested', created_at: '2026-12-21T14:45:00Z' },
    can_receive: true,
  };
  const lessons = availableTrainingLessons(user.capabilities, user.departments);
  const training = { lessonId: lessons[0].id, stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons.map(lesson => lesson.id) };
  await page.addInitScript(({ staff, training }) => {
    if (location.pathname !== '/login' && localStorage.getItem('cc_user') === null) {
      localStorage.setItem('cc_user', JSON.stringify({ ...staff, name: 'Old local profile' }));
      localStorage.setItem('cc_department_id', '5');
      localStorage.setItem(`ho-ops-structured-course-v2:${staff.id}`, JSON.stringify(training));
    }
  }, { staff: user, training });
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/reception') return route.fulfill({
      status: denied ? 403 : outage ? 503 : 200,
      json: denied || outage ? { detail: 'Unavailable' } : snapshot,
    });
    if (path === '/api/auth/logout') {
      logoutCalls++;
      return route.fulfill({ status: logoutFails ? 503 : 200, json: { ok: !logoutFails } });
    }
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/auth/me') return route.fulfill({ json: user });
    if (path === '/api/expected-deliveries') return route.fulfill({
      status: inventoryOutage ? 503 : 200,
      json: inventoryOutage ? { detail: 'Unavailable' } : [{ id: 'fictional-parcel' }],
    });
    if (path === '/api/delivery-receiver-me') return route.fulfill({ json: { operations_user_id: user.id } });
    if (path === '/api/stock-requests/access') return route.fulfill({ json: { enabled: !inventoryOutage } });
    if (path === '/api/turnovers') return route.fulfill({ json: { rooms: [], can_schedule: true, can_clean: false, can_inspect: false } });
    if (path === '/api/my-work') return route.fulfill({
      json: { user, groups: { overdue: [], today: [], upcoming: [], waiting: [], recently_completed: [] } },
    });
    return route.fulfill({ json: { departments: user.departments, items: [], has_more: false, unread_count: 0 } });
  });
  return {
    loseInventory: () => { inventoryOutage = true; },
    deny: () => { denied = true; },
    fail: () => { outage = true; },
    restore: () => { outage = false; },
    stale: () => { snapshot = { ...snapshot, bookings: { ...snapshot.bookings, stale: true, arrivals: null, checkouts: null } }; },
    allowLogout: () => { logoutFails = false; },
    logoutCalls: () => logoutCalls,
  };
}

test('six cards fit at 100% and 125% with real Operations links and return navigation', async ({ page }) => {
  await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('/reception');
  await expect(page.getByRole('heading', { name: 'Reception Command Center' })).toBeVisible();
  await expect(page.getByText('Alex Rivera')).toBeVisible();
  await expect(page.getByText('Old local profile')).toHaveCount(0);
  await expect(page.getByText('8:42 AM', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Request stock' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Expected deliveries' })).toHaveAttribute('href', '/expected-deliveries');
  await expect(page.getByRole('link', { name: 'Request stock' })).toHaveAttribute('href', '/stock-requests');
  for (const [width, height, scale] of [[1920, 1080, 100], [1536, 864, 125]]) {
    await page.setViewportSize({ width, height });
    const size = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight,
    }));
    expect(size.width).toBeLessThanOrEqual(width);
    expect(size.height).toBeLessThanOrEqual(height);
    if (process.env.RECEPTION_SCREENSHOTS) {
      await page.screenshot({ path: `${process.env.RECEPTION_SCREENSHOTS}/reception-${scale}.png` });
    }
  }
  await page.getByRole('link', { name: 'Open My Work' }).click();
  await expect(page).toHaveURL(/\/my-work$/);
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Reception', exact: true }).click();
  await expect(page).toHaveURL(/\/reception$/);
  await page.getByRole('link', { name: 'Room readiness' }).click();
  await expect(page).toHaveURL(/\/housekeeping$/);
  await page.goBack();
  await expect(page.getByRole('heading', { name: 'Reception Command Center' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test('stale booking data and an Inventory outage preserve independent Operations views', async ({ page }) => {
  const data = await fixture(page);
  data.loseInventory();
  data.stale();
  await page.goto('/reception');
  await expect(page.getByText(/Older reports/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Live Departments' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Request stock' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Expected deliveries' })).toBeVisible();
  await expect(page.getByText('Confirm airport pickup')).toBeVisible();
  data.fail();
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(page.getByRole('heading', { name: 'Reception data is unavailable' })).toBeVisible();
  await expect(page.getByText('Alex Rivera')).toHaveCount(0);
  data.restore();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('Alex Rivera')).toBeVisible();
});

test('shift drawers offer existing routes and leave unverified actions unavailable', async ({ page }) => {
  await fixture(page);
  await page.goto('/reception');
  const start = page.getByRole('button', { name: 'Start Shift' });
  await start.click();
  let dialog = page.getByRole('dialog', { name: 'Open your shift' });
  await expect(dialog.getByRole('link', { name: 'Review prior handover' })).toHaveAttribute('href', '/shift');
  await page.keyboard.press('Escape');
  await expect(start).toBeFocused();
  await page.getByRole('button', { name: 'End Shift' }).click();
  dialog = page.getByRole('dialog', { name: 'Close your shift' });
  await expect(dialog.getByText('Count closing cash')).toBeVisible();
  await expect(dialog.getByText('Explain and review any variance')).toBeVisible();
  await expect(dialog.getByRole('link', { name: 'Review unresolved tasks' })).toHaveAttribute('href', '/my-work');
});

test('denied access renders no staff or property data', async ({ page }) => {
  const data = await fixture(page);
  data.deny();
  await page.goto('/reception');
  await expect(page.getByRole('heading', { name: 'You don’t have access to Reception' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Rooms & Guests' })).toHaveCount(0);
  await expect(page.getByText('Alex Rivera')).toHaveCount(0);
});

test('sign-out prevents overlapping requests and can retry after an outage', async ({ page }) => {
  const data = await fixture(page);
  await page.goto('/reception');
  const button = page.getByRole('button', { name: 'Sign out' });
  await button.evaluate(node => { node.click(); node.click(); });
  await expect(page.getByRole('alert').filter({ hasText: 'Sign-out failed' })).toBeVisible();
  expect(data.logoutCalls()).toBe(1);
  data.allowLogout();
  await button.click();
  await expect(page).toHaveURL(/\/login$/);
  expect(data.logoutCalls()).toBe(2);
  expect(await page.evaluate(() => localStorage.getItem('cc_user'))).toBeNull();
});
