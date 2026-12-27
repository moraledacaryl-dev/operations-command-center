import { expect, test, type Page } from '@playwright/test';

test.skip(process.env.OPERATIONS_APP_SWITCHER_BROWSER_TEST !== 'true', 'Use the opt-in Operations pilot build.');

const user = { id: 7001, name: 'Fictional Alex', role: 'staff', departments: [], capabilities: {}, is_active: true };
const links = [
  { app: 'Operations', label: 'My work', href: '/my-work' },
  { app: 'POS', label: 'Kitchen tickets', href: 'https://pos.hiddenoasis.app/kitchen-board' },
  { app: 'POS', label: 'Café tickets', href: 'https://pos.hiddenoasis.app/kitchen?station=cafe' },
  { app: 'POS', label: 'Cashier', href: 'https://pos.hiddenoasis.app/pos' },
  { app: 'Inventory', label: 'Stock requests', href: 'https://inventory.hiddenoasis.app/stock-requests' },
  { app: 'Staff & Payroll', label: 'My schedule', href: 'https://staff.hiddenoasis.app/me#my-schedule' },
];

async function fixture(page: Page, temporary = false) {
  let signedIn = false;
  let employee = user;
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/login') {
      signedIn = true;
      const second = route.request().postDataJSON().email === 'fictional-second';
      employee = second ? { ...user, id: 7002, name: 'Fictional Sam' } : user;
      return route.fulfill({ json: { ...employee, must_change_password: temporary } });
    }
    if (path === '/api/auth/change-password') {
      temporary = false;
      signedIn = false;
      return route.fulfill({ json: { ok: true } });
    }
    if (path === '/api/auth/logout') {
      signedIn = false;
      return route.fulfill({ json: { ok: true } });
    }
    if (path === '/api/auth/app-switcher') {
      if (!signedIn) return route.fulfill({ status: 401, json: {} });
      if (employee.id !== user.id) return route.fulfill({ status: 403, json: {} });
      return route.fulfill({ json: links });
    }
    if (path === '/api/auth/me') return route.fulfill({ json: { ...employee, must_change_password: temporary } });
    return route.fulfill({ json: { items: [], groups: {}, departments: [], enabled: false, has_more: false } });
  });
  return () => { signedIn = false; };
}

async function signIn(page: Page, name = 'fictional-first') {
  await page.getByLabel('Username or email').fill(name);
  await page.getByLabel('Password', { exact: true }).fill('Fictional-Password-123!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
}

test('direct switcher link shows approved destinations and session expiry preserves the return', async ({ page }) => {
  const expire = await fixture(page);
  await page.goto('/apps');
  await expect(page).toHaveURL(/\/login\?next=%2Fapps$/);
  await signIn(page);
  await expect(page).toHaveURL(/\/apps$/);
  await expect(page.getByRole('link', { name: 'Kitchen tickets' })).toHaveAttribute('href', links[1].href);
  await expect(page.getByRole('link', { name: 'Café tickets' })).toHaveAttribute('href', links[2].href);
  await expect(page.getByRole('link', { name: 'Cashier' })).toHaveAttribute('href', links[3].href);
  await expect(page.getByRole('link', { name: 'Bookings' })).toHaveCount(0);
  if (process.env.APP_SWITCHER_SCREENSHOT_DIR) {
    for (const viewport of [{ width: 1920, height: 1080 }, { width: 1536, height: 864 }]) {
      await page.setViewportSize(viewport);
      await expect(page.getByRole('link', { name: 'My schedule', exact: true })).toBeInViewport();
      await page.screenshot({ path: `${process.env.APP_SWITCHER_SCREENSHOT_DIR}/apps-${viewport.width}.png` });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole('heading', { name: 'Apps', exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  }
  expire();
  await page.reload();
  await expect(page).toHaveURL(/\/login\?next=%2Fapps$/);
});

test('first-login password change keeps the switcher return', async ({ page }) => {
  await fixture(page, true);
  await page.goto('/apps');
  await signIn(page);
  await expect(page).toHaveURL(/\/change-password\?next=%2Fapps$/);
  await page.getByLabel('Temporary password', { exact: true }).fill('Fictional-Password-123!');
  await page.getByLabel('New password', { exact: true }).fill('Fictional-Password-456!');
  await page.getByLabel('Confirm new password', { exact: true }).fill('Fictional-Password-456!');
  await page.getByRole('button', { name: 'Save password' }).click();
  await expect(page).toHaveURL(/\/login\?password=changed&next=%2Fapps$/);
  await signIn(page);
  await expect(page.getByRole('link', { name: 'Kitchen tickets' })).toBeVisible();
});

test('logout and another employee cannot reuse the first employee’s links', async ({ page }) => {
  await fixture(page);
  await page.goto('/apps');
  await signIn(page);
  await expect(page.getByRole('link', { name: 'Cashier' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).first().click();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, 'fictional-second');
  await page.goto('/apps');
  await expect(page.getByText('Apps are unavailable for this account.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Cashier' })).toHaveCount(0);
});

test('standalone login ignores a path that is not on the return allowlist', async ({ page }) => {
  await fixture(page);
  await page.goto('/login?next=%2F%2Fexample.invalid%2Fapps');
  await signIn(page);
  await expect(page).toHaveURL(/\/$/);
});
