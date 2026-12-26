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
  let seen = false;
  let completed = false;
  const notice = {
    id: 9, title: 'Check the welcome area', message: 'Review the front desk checklist before arrivals.',
    status: 'Active', expires_at: '2099-12-22T16:00:00Z', urgent: true, due_on: null,
    checklist: ['Check the welcome sign'], link_url: 'https://example.test/instructions',
    video_url: 'https://example.test/video',
  };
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
    if (path === '/api/reception/work-session/start') {
      const payload = route.request().postDataJSON();
      expect(payload.expected_employee_id).toBe(user.id);
      expect(payload.handover_reviewed && payload.priorities_reviewed).toBe(true);
      expect(payload.previous_session_id).toBe(null);
      const active = {id: 61, started_at: '2026-12-22T00:42:00Z', ended_at:null, staff_id_linked:true, handover_recorded:false};
      snapshot = { ...snapshot, work_session: {active, last_session_id:61} };
      return route.fulfill({json:active});
    }
    if (path === '/api/reception/work-session/61/end') {
      const payload = route.request().postDataJSON();
      expect(payload.expected_employee_id).toBe(user.id);
      expect(payload.tasks_reviewed && payload.handover_reviewed).toBe(true);
      expect(payload.handover_note).toBe('Fictional handover');
      const closed = {...snapshot.work_session!.active!, ended_at:'2026-12-22T08:42:00Z', handover_recorded:true};
      snapshot = {...snapshot,work_session:{active:null,last_session_id:61}};
      return route.fulfill({json:closed});
    }
    if (path === '/api/reception') return route.fulfill({
      status: denied ? 403 : outage ? 503 : 200,
      json: denied || outage ? { detail: 'Unavailable' } : snapshot,
    });
    if (path === '/api/owner-notices/inbox') return route.fulfill({ json: {
      unread: seen ? 0 : 1,
      items: [{ ...notice, seen_at: seen ? '2026-12-22T00:42:00Z' : null, completed_at: completed ? '2026-12-22T00:43:00Z' : null }],
    } });
    if (path === '/api/owner-notices/9/seen') {
      seen = true;
      return route.fulfill({ json: { ok: true } });
    }
    if (path === '/api/owner-notices/9/complete') {
      expect(route.request().postDataJSON()).toEqual({ checked: [0] });
      completed = true;
      return route.fulfill({ json: { ok: true } });
    }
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
    enableShift: () => { snapshot = {...snapshot,work_session:{active:null,last_session_id:null}}; },
    setCash: (cash: ReceptionSnapshot["accounting_cash"]) => { snapshot = { ...snapshot, accounting_cash: cash }; },
    setSources: (pos: ReceptionSnapshot['pos_summary'], staffing: ReceptionSnapshot['staffing']) => { snapshot = {...snapshot, pos_summary: pos, staffing}; },
    setPendingBreakfast: (pending: ReceptionSnapshot['pending_breakfast']) => { snapshot = {...snapshot, pending_breakfast: pending}; },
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
  await expect(page.getByRole('button', { name: /From the Owner.*1 unread/ })).toBeVisible();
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
  await expect(page.getByRole('heading', { name: 'Room cleaning' })).toBeVisible();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Reception', exact: true }).click();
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


test('owner notices stay visible after optional Seen and track checklist separately', async ({ page }) => {
  await fixture(page);
  await page.goto('/reception');
  const shortcut = page.getByRole('button', { name: /From the Owner/ });
  await expect(shortcut).toContainText('1 unread');
  await shortcut.click();
  const inbox = page.getByRole('dialog', { name: 'From the Owner' });
  await expect(inbox.getByRole('heading', { name: 'Check the welcome area' })).toBeVisible();
  await expect(inbox.getByRole('link', { name: 'Open video' })).toHaveAttribute('href', 'https://example.test/video');
  await expect(inbox.getByRole('link', { name: 'Open link' })).toHaveAttribute('target', '_blank');
  await inbox.getByRole('button', { name: 'Mark seen' }).click();
  await expect(inbox.getByText('Seen', { exact: true })).toBeVisible();
  await expect(inbox.getByRole('button', { name: 'Complete checklist' })).toBeDisabled();
  await inbox.getByRole('checkbox', { name: 'Check the welcome sign' }).check();
  await inbox.getByRole('button', { name: 'Complete checklist' }).click();
  await expect(inbox.getByText(/Checklist completed/)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shortcut).toBeFocused();
  await expect(shortcut).toContainText('0 unread');
  await expect(shortcut).toContainText('Check the welcome area');
});

test('panel shortcuts follow verified configuration', async ({ page }) => {
  await fixture(page);
  await page.goto('/reception');
  await expect(page.getByRole('heading', { name: 'Rooms & Guests', exact: true })).toBeVisible();
  const cases = [
    ['Rooms & Guests', 'Open Accounting', process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED, process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_URL],
    ['Daily Transactions', 'Open Accounting', process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED, process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_URL],
    ['Breakfast', 'Open POS', process.env.NEXT_PUBLIC_RECEPTION_POS_LINK_ENABLED, process.env.NEXT_PUBLIC_POS_APP_URL],
    ['Live Departments', 'Open POS', process.env.NEXT_PUBLIC_RECEPTION_POS_LINK_ENABLED, process.env.NEXT_PUBLIC_POS_APP_URL],
    ['Staff On Duty', 'Open Staff & Payroll', process.env.NEXT_PUBLIC_RECEPTION_STAFF_LINK_ENABLED, process.env.NEXT_PUBLIC_STAFF_PAYROLL_APP_URL],
    ] as const;
    for (const [card, name, enabled, url] of cases) {
      const section = page.locator('section').filter({ has: page.getByRole('heading', { name: card, exact: true }) });
      const link = section.getByRole('link', { name });
      if (enabled === 'true' && url) {
        await expect(link).toHaveAttribute('href', url);
        await expect(link).toHaveAttribute('target', '_blank');
        await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      } else {
        await expect(link).toHaveCount(0);
      }
    }
  });

test('Accounting booking figures are explicitly partial reports', async ({ page }) => {
  await fixture(page);
  await page.goto('/reception');
  await expect(page.getByText('Recent Accounting reports for today · not a full schedule')).toBeVisible();
  await expect(page.getByText('Reported arrivals')).toBeVisible();
  await expect(page.getByText('Reported checkouts')).toBeVisible();
  await expect(page.getByText(/Last Accounting report received/)).toBeVisible();
});

test('restricted cash shows only fresh data and clears on unavailable or failure', async ({ page }) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const fresh = { business_date: '2026-12-22', currency: 'PHP', opening_ledger: '100.00', counted_cash: '120.00', variance: '20.00', fetched_at: '2026-12-22T00:42:00Z' };
  data.setCash(fresh);
  await page.goto('/reception');
  const card = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Daily Transactions', exact: true }) });
  await expect(card.getByText('PHP 100.00')).toBeVisible();
  await expect(card.getByText('PHP 120.00 / 20.00')).toBeVisible();
  await expect(card.getByText(/One closed cash reconciliation/)).toBeVisible();
  await expect(card.getByText('Cash and online collections').locator('..')).toContainText('Unavailable');
  data.setCash(null);
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(card.getByText('PHP 100.00')).toHaveCount(0);
  await expect(card.getByText('Opening ledger balance').locator('..')).toContainText('Unavailable');
  data.setCash(fresh);
  await page.getByRole("button", { name: "Refresh Operations" }).click();
  await expect(card.getByText("PHP 100.00")).toBeVisible();
  data.setCash({ ...fresh, fetched_at: '2026-12-22T00:39:00Z' });
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(card.getByText('PHP 120.00 / 20.00')).toHaveCount(0);
  data.setCash(fresh);
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(card.getByText('PHP 100.00')).toBeVisible();
  data.fail();
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(page.getByRole('heading', { name: 'Reception data is unavailable' })).toBeVisible();
  await expect(page.getByText('PHP 100.00')).toHaveCount(0);
});


test('named work session records opening then closes and signs out, without confirming cash', async ({page}) => {
  const data = await fixture(page);
  data.enableShift();
  data.allowLogout();
  await page.goto('/reception');
  await page.getByRole('button', {name:'Start Shift'}).click();
  const confirmOpening = page.getByRole('button', {name:'Confirm opening'});
  await expect(confirmOpening).toBeDisabled();
  await page.getByRole('checkbox', {name:'Reviewed the prior handover'}).check();
  await page.getByRole('checkbox', {name:'Reviewed today’s arrivals and priorities'}).check();
  await expect(page.getByText(/does not clock payroll or confirm Accounting cash/)).toBeVisible();
  await confirmOpening.click();
  await expect(page.getByText('✓ Operations opened')).toBeVisible();
  await expect(page.getByRole('button', {name:'Start Shift'})).toHaveCount(0);
  await page.getByRole('button', {name:'End Shift'}).click();
  await page.getByRole('checkbox', {name:'Reviewed today’s tasks'}).check();
  await page.getByRole('checkbox', {name:'Reviewed the handover for the next staff member'}).check();
  await page.getByLabel('Handover note (optional)').fill('Fictional handover');
  await page.getByRole('button', {name:'Close work session and sign out'}).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(data.logoutCalls()).toBe(1);
});


test('actual source summaries remain separate, scoped and expire on unavailable response', async ({page}) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const station = {active_lines: 2, active_orders: 1, line_statuses: {queued:1, acknowledged:0, in_progress:1, ready:0}};
  const pos: NonNullable<ReceptionSnapshot['pos_summary']> = {
    business_date: '2026-12-22', observed_at: '2026-12-22T00:41:59Z',
    stations: {kitchen: station, cafe: station, bar: station, unclassified: station},
    breakfast_drinks: {state: 'disabled'},
  };
  const identity = {display_name:'Fictional Employee', department:'Kitchen',position:'Cook'};
  const staff: NonNullable<ReceptionSnapshot['staffing']> = {
    business_date:'2026-12-22', observed_at:'2026-12-22T00:41:59Z',
    schedule:{state:'published', scheduled_now_count:1, shifts_today:[
      {...identity,scheduled_start:'2026-12-22T00:00:00Z',scheduled_end:'2026-12-22T09:00:00Z',scheduled_now:true}
    ]},
    attendance:{state:'records_available',recorded_people:1,physical_presence_verified:false,records:[
      {...identity,recorded_in:'2026-12-22T00:00:00Z',recorded_out:null,record_state:'open_record'}
    ]},
  };
  data.setSources(pos,staff);
  await page.setViewportSize({width:1536,height:864});
  await page.goto('/reception');
  await expect(page.getByRole('button',{name:'View department tickets'})).toHaveText('1 / 1 / 1 orders');
  await page.getByRole('button',{name:'View department tickets'}).click();
  await expect(page.getByText('Kitchen: 1 active orders')).toBeVisible();
  await expect(page.getByText('Drink task counts unavailable.')).toBeVisible();
  await expect(page.getByText('Drink tasks are not the guest breakfast allowance or tomorrow’s choices.')).toBeVisible();
  await page.getByRole('button',{name:'Close details',exact:true}).click();
  await page.getByRole('button',{name:'View published schedule'}).click();
  await expect(page.getByText('Fictional Employee · Scheduled now')).toBeVisible();
  await expect(page.getByText(/Physical presence and live clock-ins are not verified/)).toBeVisible();
  await expect(page.getByText('No recorded end. Presence unverified.')).toBeVisible();
  await page.getByRole('button',{name:'Close details',exact:true}).click();
  data.setSources({...pos,observed_at:'2026-12-22T00:38:00Z'},staff);
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByRole('button',{name:'View department tickets'})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'View published schedule'})).toBeVisible();
  data.setSources(pos,null);
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByRole('button',{name:'View department tickets'})).toBeVisible();
  await expect(page.getByRole('button',{name:'View published schedule'})).toHaveCount(0);
});


test('pending breakfast choices fit desktop and do not imply guest allowance or served status', async ({page}) => {
  const data=await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const pending: NonNullable<ReceptionSnapshot['pending_breakfast']> = {
    business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',
    scope:'eligible_unreserved_planned_slots_only',
    days:[
      {state:'available',service_date:'2026-12-22',pending_planned_slots:3,drink_choices:{brewed_coffee:1,sikwate:2}},
      {state:'available',service_date:'2026-12-23',pending_planned_slots:0,drink_choices:{brewed_coffee:0,sikwate:0}},
    ],
  };
  data.setPendingBreakfast(pending);
  const station = {active_lines: 1,active_orders: 1,line_statuses:{queued:1,acknowledged:0,in_progress:0,ready:0}};
  data.setSources({business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',
    stations:{kitchen:station,cafe:station,bar:station,unclassified:station},breakfast_drinks:{state:'disabled'}},
    {business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',
      schedule:{state:'published',scheduled_now_count:1,shifts_today:[{display_name:'Fictional Staff',department:'Kitchen',position:'Cook',scheduled_start:'2026-12-22T00:00:00Z',scheduled_end:'2026-12-22T08:00:00Z',scheduled_now:true}]},
      attendance:{state:'unverified',recorded_people:null,physical_presence_verified:false,records:null}});
  await page.setViewportSize({width:1920,height:1080});
  await page.goto('/reception');
  const card=page.locator('section').filter({has:page.getByRole('heading',{name:'Breakfast',exact:true})});
  await expect(card.getByText('3 pending', {exact:true})).toBeVisible();
  await expect(card.getByText('0 pending', {exact:true})).toBeVisible();
  await expect(card.getByText(/Guest allowance and service status are unavailable/)).toBeVisible();
  for(const [width,height] of [[1920,1080],[1536,864]]){
    await page.setViewportSize({width,height});
    const size=await page.evaluate(()=>({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight}));
    expect(size.width).toBeLessThanOrEqual(width);
    expect(size.height).toBeLessThanOrEqual(height);
  }
  await card.getByRole('button',{name:'View breakfast choices'}).click();
  await expect(page.getByText('Brewed coffee: 1 · Sikwate: 2')).toBeVisible();
  await expect(page.getByText(/It does not mean no guests or no breakfasts/)).toBeVisible();
  await page.getByRole('button',{name:'Close details',exact:true}).click();
  data.setPendingBreakfast({...pending,days:[{state:'unavailable',service_date:'2026-12-22'},pending.days[1]]});
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(card.getByText('3 pending')).toHaveCount(0);
  await expect(card.getByText('0 pending',{exact:true})).toBeVisible();
  data.setPendingBreakfast({...pending,observed_at:'2026-12-22T00:38:00Z'});
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(card.getByRole('button',{name:'View breakfast choices'})).toHaveCount(0);
  await expect(card.getByText('0 pending')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'View department tickets'})).toBeVisible();
});
