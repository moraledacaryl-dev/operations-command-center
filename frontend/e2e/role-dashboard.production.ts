import { expect, test, type Page } from '@playwright/test';

const kitchen = { id: 11, name: 'Kitchen', is_primary: true };
const cafe = { id: 12, name: 'Café', is_primary: false };
const frontDesk = { id: 13, name: 'Front Desk', is_primary: true };
const housekeeping = { id: 14, name: 'Housekeeping', is_primary: true };

async function useNamedStaff(page: Page, departments: Array<{id:number;name:string;is_primary:boolean}>, selected: number, role = 'staff') {
  const user = { id: 91, name: 'Fictional Staff', role, is_active: true,
    primary_department_id: departments[0].id, departments, capabilities: {} };
  const requested: number[] = [];
  await page.addInitScript(({user, selected}) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    if (localStorage.getItem('cc_department_id') === null) localStorage.setItem('cc_department_id', String(selected));
  }, {user, selected});
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    const match = path.match(/^\/api\/departments\/(\d+)\/workspace$/);
    if (match) {
      const id = Number(match[1]);
      requested.push(id);
      const department = departments.find(d => d.id === id);
      if (!department) return route.fulfill({ status: 403, json: {detail: 'Access denied'} });
      return route.fulfill({json: {department, people: [], tasks: [], requests: [], projects: [], routines: [], shift: [], talk: [], docs: [], aggregate_counts: {}}});
    }
    if (path === '/api/auth/me') return route.fulfill({json: user});
    if (path === '/api/my-work') return route.fulfill({json: {user, groups: {overdue: [],today: [],upcoming: [],waiting: [],recently_completed: []}}});
    if (path === '/api/stock-requests/access') return route.fulfill({json: {enabled:false}});
    if (path === '/api/delivery-receiver-me') return route.fulfill({status:403,json:{detail:'Access denied'}});
    if (path === '/api/notifications') return route.fulfill({json:{items: [],unread_count:0,has_more:false}});
    if (path === '/api/meta') return route.fulfill({json: {departments}});
    return route.fulfill({json:{items:[], departments, unread_count:0,has_more:false}});
  });
  return requested;
}

test('Kitchen dashboard follows the named membership and rejects a stale unrelated selection', async ({page}) => {
  const requested = await useNamedStaff(page, [kitchen], 999);
  await page.goto('/account');
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  const dashboard=nav.getByRole('link',{name:'Dashboard',exact:true});
  await expect(dashboard).toHaveAttribute('href','/departments?dept=11');
  await expect(nav.getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
  await expect(nav.getByRole('link',{name:'Kitchen',exact:true})).toHaveCount(0);
  await dashboard.click();
  await expect(page).toHaveURL(/\/departments\?dept=11$/);
  await expect(page.getByRole('heading',{name:'Kitchen',exact:true})).toBeVisible();
  expect(requested.every(id=>id===11)).toBe(true);
  await expect(dashboard).toHaveAttribute('aria-current','page');
  for (const width of [1920, 1536]) {
    await page.setViewportSize({width,height:width===1920?1080:864});
    await expect(dashboard).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test('Kitchen and Café staff can switch only their authorized workspaces', async ({page}) => {
  const requested = await useNamedStaff(page, [kitchen,cafe], 11);
  await page.goto('/account');
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  const dashboard=nav.getByRole('link',{name:'Dashboard',exact:true});
  await expect(dashboard).toHaveAttribute('href','/departments?dept=11');
  const selector=page.getByLabel('Workspace',{exact:true});
  await expect(selector.locator('option')).toHaveCount(2);
  await selector.selectOption('12');
  await expect(page).toHaveURL(/\/departments\?dept=12$/);
  await expect(page.getByRole('heading',{name:'Café',exact:true})).toBeVisible();
  await expect(dashboard).toHaveAttribute('href','/departments?dept=12');
  expect(requested.every(id=>id===11||id===12)).toBe(true);
  await expect(nav.getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
});

test('Front Desk keeps the same full-screen Reception dashboard link', async ({page}) => {
  await useNamedStaff(page,[frontDesk],13);
  await page.goto('/account');
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  await expect(nav.getByRole('link',{name:'Dashboard',exact:true})).toHaveAttribute('href','/reception');
  await expect(nav.getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
});

test('Housekeeping has a department dashboard instead of Reception', async ({page}) => {
  await useNamedStaff(page,[housekeeping],14);
  await page.goto('/account');
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  await expect(nav.getByRole('link',{name:'Dashboard',exact:true})).toHaveAttribute('href','/departments?dept=14');
  await expect(nav.getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
});

test('Owner dashboard and explicit Front Desk route remain distinct', async ({page}) => {
  await useNamedStaff(page,[frontDesk],13,'owner');
  await page.goto('/account');
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  await expect(nav.getByRole('link',{name:'Dashboard',exact:true})).toHaveAttribute('href','/');
  await expect(nav.getByRole('link',{name:'Front Desk',exact:true})).toHaveAttribute('href','/reception');
});
