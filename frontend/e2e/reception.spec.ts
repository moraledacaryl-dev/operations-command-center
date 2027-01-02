import { expect, test, type Page } from '@playwright/test';
import type { ReceptionSnapshot } from '../lib/reception';
import { receptionShortcuts } from '../lib/reception-shortcuts';
import { availableTrainingLessons } from '../lib/interactive-training';

const user = {
  id: 41, name: 'Alex Rivera', role: 'staff', is_active: true,
  primary_department_id: 5, departments: [{ id: 5, name: 'Front Desk', is_primary: true }],
  capabilities: {},
};

async function fixture(page: Page, owner = false) {
  let identity = owner ? {...user,role:"owner",name:"Fictional Owner"} : user;
  let denied = false;
  let outage = false;
  let inventoryOutage = false;
  let logoutFails = true;
  let logoutCalls = 0;
  let seen = false;
  let completed = false;
  let physicalCashRequests = 0;
  let failNextClosingCount = false;
  const closingRequestIds: string[] = [];
  let endRequests = 0;
  let loseNextEndResponse = false;
  let rejectNextEnd = false;
  const notice = {
    id: 9, title: 'Check the welcome area', message: 'Review the front desk checklist before arrivals.',
    status: 'Active', expires_at: '2099-12-22T16:00:00Z', urgent: true, due_on: null,
    checklist: ['Check the welcome sign'], link_url: 'https://example.test/instructions',
    video_url: 'https://example.test/video',
  };
  let snapshot: ReceptionSnapshot = {
    employee: { id: identity.id, name: identity.name, role: identity.role },
    physical_cash_review_available: owner,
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
  }, { staff: identity, training });
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/reception/cash-observations/review') {
      expect(owner).toBe(true);
      return route.fulfill({json:{items:[{id:91,kind:'opening',status:'recorded_not_reconciled',recorded_at:'2026-12-22T00:42:00Z',property_day:'2026-12-22',amount_php:'120.01',currency:'PHP',session_id:61,drawer_code:'FICTIONAL',drawer_label:'Fictional drawer',employee_name:'Fictional Reception',operations_user_id:8,staff_source_id:'1008',custody_released_at:null}],next_before_id:null}});
    }
    if (path === '/api/reception/work-session/61/cash-observations') {
      const payload = route.request().postDataJSON();
      expect(payload.expected_employee_id).toBe(user.id);
      expect(payload.amount_php).toBe(payload.kind === 'opening' ? '0.00' : '120.01');
      expect(payload.request_id).toMatch(/^[0-9a-f-]{36}$/);
      physicalCashRequests++;
      if (payload.kind === 'closing') {
        closingRequestIds.push(payload.request_id);
        if (failNextClosingCount) {
          failNextClosingCount = false;
          return route.fulfill({status:503,json:{detail:'Synthetic retry required'}});
        }
      }
      const record = {id: 90 + physicalCashRequests, kind: payload.kind, status: 'recorded_not_reconciled' as const,
        recorded_at: '2026-12-22T00:42:00Z', property_day: '2026-12-22'};
      snapshot = {...snapshot, physical_cash: {...snapshot.physical_cash!, [payload.kind]: record}};
      return route.fulfill({json:record});
    }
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
      endRequests++;
      const payload = route.request().postDataJSON();
      expect(payload.expected_employee_id).toBe(user.id);
      expect(payload.tasks_reviewed && payload.handover_reviewed).toBe(true);
      expect(payload.handover_note).toBe('Fictional handover');
      if (rejectNextEnd) {
        rejectNextEnd = false;
        return route.fulfill({status:503,json:{detail:'Fictional retry required'}});
      }
      const closed = {...snapshot.work_session!.active!, ended_at:'2026-12-22T08:42:00Z', handover_recorded:true};
      snapshot = {...snapshot,work_session:{active:null,last_session_id:61}};
      if (loseNextEndResponse) {
        loseNextEndResponse = false;
        return route.abort('failed');
      }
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
    if (path === '/api/auth/me') return route.fulfill({ json: identity });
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
    enablePhysicalCash: () => {
      snapshot = {...snapshot, work_session:{active:{id:61,started_at:'2026-12-22T00:42:00Z',ended_at:null,staff_id_linked:true,handover_recorded:false},last_session_id:61},
        physical_cash:{session_id:61, drawer_label:'Fictional drawer', available:true, opening:null, closing:null}};
    },
    replacePhysicalSession: () => {
      snapshot = {...snapshot, work_session:{active:{id:62,started_at:'2026-12-22T00:45:00Z',ended_at:null,staff_id_linked:true,handover_recorded:false},last_session_id:62},
        physical_cash:{session_id:62,drawer_label:'Fictional drawer',available:true,opening:null,closing:null}};
    },
    physicalCashRequests: () => physicalCashRequests,
    failClosingCountOnce: () => {failNextClosingCount = true;},
    closingRequestIds: () => [...closingRequestIds],
    endRequests: () => endRequests,
    loseEndResponse: () => { loseNextEndResponse = true; },
    rejectEndOnce: () => { rejectNextEnd = true; },
    switchEmployee: () => {
      identity = {...identity,id:42,name:'Fictional Other Reception Employee'};
      snapshot = {...snapshot,employee:{id:identity.id,name:identity.name,role:identity.role}};
      return identity;
    },
    revokeOwnerReview: () => { snapshot = {...snapshot,employee:{...snapshot.employee,role:'staff'},physical_cash_review_available:false}; },
    enableShift: () => { snapshot = {...snapshot,work_session:{active:null,last_session_id:null}}; },
    replaceShift: () => { snapshot = {...snapshot,work_session:{active:{id:62,started_at:'2026-12-22T00:45:00Z',ended_at:null,staff_id_linked:true,handover_recorded:false},last_session_id:62}}; },
    setRoomMirrorList: (list: ReceptionSnapshot["booking_mirror_list"]) => { snapshot = {...snapshot, booking_mirror_list: list}; },
    setSchedule: (schedule: ReceptionSnapshot["booking_schedule"]) => { snapshot = { ...snapshot, booking_schedule: schedule }; },
    scopeProperty: () => { snapshot = {...snapshot,bookings:{last_update_at:null,stale:false,arrivals:null,checkouts:null,property_scope_only:true}}; },
    setBookingEvidence: (evidence: ReceptionSnapshot["booking_source_evidence"]) => { snapshot = { ...snapshot, booking_source_evidence: evidence }; },
    setCash: (cash: ReceptionSnapshot["accounting_cash"]) => { snapshot = { ...snapshot, accounting_cash: cash }; },
    setSources: (pos: ReceptionSnapshot['pos_summary'], staffing: ReceptionSnapshot['staffing']) => { snapshot = {...snapshot, pos_summary: pos, staffing}; },
    setDrawerSummary: (summary: ReceptionSnapshot["accounting_drawer_summary"]) => { snapshot = { ...snapshot, accounting_drawer_summary: summary }; },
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
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Dashboard', exact: true }).click();
  await expect(page).toHaveURL(/\/reception$/);
  await page.getByRole('link', { name: 'Room readiness' }).click();
  await expect(page).toHaveURL(/\/housekeeping$/);
  await expect(page.getByRole('heading', { name: 'Room cleaning' })).toBeVisible();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Dashboard', exact: true }).click();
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
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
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

test('Reception workflow switches are independent, exact and fail closed', () => {
  const off = { breakfast: undefined, tickets: undefined, accounting: undefined };
  expect(receptionShortcuts({})).toEqual(off);
  expect(receptionShortcuts({ breakfast: 'TRUE', tickets: '1', accounting: 'yes' })).toEqual(off);
  expect(receptionShortcuts({ breakfast: 'true' })).toEqual({ ...off, breakfast: 'https://pos.hiddenoasis.app/breakfast' });
  expect(receptionShortcuts({ tickets: 'true' })).toEqual({ ...off, tickets: 'https://pos.hiddenoasis.app/kitchen?view=active' });
  expect(receptionShortcuts({ accounting: 'true' })).toEqual({ ...off, accounting: 'https://accounting.hiddenoasis.app/reception-transactions' });
});

for (const owner of [false, true]) test(`panel shortcuts follow verified configuration (${owner ? 'owner' : 'Front Desk'})`, async ({ page }) => {
  await fixture(page, owner);
  await page.goto('/reception');
  await expect(page.getByRole('heading', { name: 'Rooms & Guests', exact: true })).toBeVisible();
  const cases = [
    ['Rooms & Guests', 'Open Beds24', process.env.NEXT_PUBLIC_RECEPTION_BEDS24_LINK_ENABLED, 'https://beds24.com/control2.php'],
    ['Daily Transactions', 'Open Accounting', process.env.NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED, 'https://accounting.hiddenoasis.app/reception-transactions'],
    ['Breakfast', 'Open POS', process.env.NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED, 'https://pos.hiddenoasis.app/breakfast'],
    ['Live Departments', 'Open POS', process.env.NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED, 'https://pos.hiddenoasis.app/kitchen?view=active'],
    ['Staff On Duty', 'Open Staff & Payroll', process.env.NEXT_PUBLIC_RECEPTION_STAFF_LINK_ENABLED, process.env.NEXT_PUBLIC_STAFF_PAYROLL_APP_URL],
    ] as const;
    for (const [card, name, enabled, url] of cases) {
      const section = page.locator('section').filter({ has: page.getByRole('heading', { name: card, exact: true }) });
      const link = section.getByRole('link', { name });
      if (enabled === 'true' && url) {
        await expect(link).toHaveAttribute('href', url);
        await expect(link).toHaveAttribute('target', '_blank');
        await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
        // Never visit live apps in CI. Assert new-page navigation through
        // a fictional response only for the three shortcuts in this change.
        if (card === 'Breakfast' || card === 'Daily Transactions' || card === 'Live Departments') {
          await page.context().route(url, route => route.fulfill({ contentType: 'text/html', body: '<h1>Fictional destination</h1>' }));
          const [destination] = await Promise.all([page.context().waitForEvent('page'), link.click()]);
          await expect(destination).toHaveURL(url);
          await expect(page).toHaveURL(/\/reception$/);
          await destination.close();
          await page.context().unroute(url);
        }
      } else {
        await expect(link).toHaveCount(0);
      }
    }
  });

test('Accounting booking figures are explicitly partial reports', async ({ page }) => {
  await fixture(page);
  await page.goto('/reception');
  await expect(page.getByText('Partial Accounting reports · not a full schedule')).toBeVisible();
  await expect(page.getByText('Reported arrivals')).toBeVisible();
  await expect(page.getByText('Reported checkouts')).toBeVisible();
  await expect(page.getByText(/Last report/)).toBeVisible();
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


test('named work session records opening then closes with explicit signout, without confirming cash', async ({page}) => {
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
  await page.getByRole('button', {name:'Confirm closing'}).click();
  await expect(page.getByText('Work session closed. Sign out before leaving.')).toBeVisible();
  expect(data.logoutCalls()).toBe(0);
  await page.getByRole('button', {name:'Sign out',exact:true}).click();
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
  expect(data.logoutCalls()).toBe(1);
});



for (const committed of [true, false]) test(`shift close ${committed ? 'lost acknowledgement' : 'failed before commit'} requires readback before another write`, async ({page}) => {
  const data = await fixture(page);
  data.enableShift();
  await page.setViewportSize({width:820,height:1024});
  await page.goto('/reception');
  await page.getByRole('button', {name:'Start Shift'}).click();
  await page.getByRole('checkbox', {name:'Reviewed the prior handover'}).check();
  await page.getByRole('checkbox', {name:'Reviewed today’s arrivals and priorities'}).check();
  await page.getByRole('button', {name:'Confirm opening'}).click();
  await expect(page.getByText('✓ Operations opened')).toBeVisible();
  await page.getByRole('button', {name:'End Shift'}).click();
  await page.getByRole('checkbox', {name:'Reviewed today’s tasks'}).check();
  await page.getByRole('checkbox', {name:'Reviewed the handover for the next staff member'}).check();
  await page.getByLabel('Handover note (optional)').fill('Fictional handover');
  if (committed) data.loseEndResponse(); else data.rejectEndOnce();
  const closing = page.getByRole('button', {name:'Confirm closing'});
  await closing.click();
  await expect(page.getByRole('alert').filter({hasText:'Could not confirm the work session'})).toBeVisible();
  await expect(closing).toBeDisabled();
  expect(data.endRequests()).toBe(1);
  await page.getByRole('button', {name:'Check work session'}).click();
  if (!committed) {
    await expect(page.getByLabel('Handover note (optional)')).toHaveValue('Fictional handover');
    await expect(closing).toBeEnabled();
    expect(data.endRequests()).toBe(1);
    await closing.click();
  }
  await expect(page.getByText('Work session closed. Sign out before leaving.')).toBeVisible();
  expect(data.endRequests()).toBe(committed ? 1 : 2);
  expect(data.logoutCalls()).toBe(0);
});

test('stale shift drawer cannot close a new work session after refresh', async ({page}) => {
  const data = await fixture(page);
  data.enableShift();
  await page.clock.install({time:new Date('2026-12-22T00:42:00Z')});
  await page.goto('/reception');
  await page.getByRole('button', {name:'Start Shift'}).click();
  await page.getByRole('checkbox', {name:'Reviewed the prior handover'}).check();
  await page.getByRole('checkbox', {name:'Reviewed today’s arrivals and priorities'}).check();
  await page.getByRole('button', {name:'Confirm opening'}).click();
  await expect(page.getByText('✓ Operations opened')).toBeVisible();
  await page.getByRole('button', {name:'End Shift'}).click();
  await page.getByRole('checkbox', {name:'Reviewed today’s tasks'}).check();
  await page.getByRole('checkbox', {name:'Reviewed the handover for the next staff member'}).check();
  data.replaceShift();
  await Promise.all([page.waitForResponse(r => new URL(r.url()).pathname === '/api/reception' && r.ok()), page.clock.fastForward(60_000)]);
  await expect(page.getByText(/Started.*8:45/)).toBeVisible();
  await page.getByRole('button', {name:'Confirm closing'}).click();
  await expect(page.getByRole('alert').filter({hasText:'The work session changed'})).toBeVisible();
  expect(data.logoutCalls()).toBe(0);
});

test('booking source evidence is partial and never a complete booking or guest manifest', async ({ page }) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  data.setBookingEvidence({
    coverage: 'partial_mirror_evidence', complete_manifest_verified: false, source_heartbeat_at: null,
    latest_linked_successful_mirror_at: '2026-12-22T00:31:00Z',
    latest_mapped_error_attempt_at: '2026-12-22T00:35:00Z',
    fetched_at: '2026-12-22T00:41:59Z',
  });
  await page.setViewportSize({ width: 1536, height: 864 });
  await page.goto('/reception');
  await expect(page.getByText(/Last linked booking sync:/)).toBeVisible();
  await expect(page.getByText(/mapped sync error was recorded/)).toBeVisible();
  await expect(page.getByText(/Full schedule and live source status unverified/)).toBeVisible();
  await expect(page.getByText('In-house guests', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1536);
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(864);
  data.setBookingEvidence(null);
  await page.getByRole('button', { name: 'Refresh Operations' }).click();
  await expect(page.getByText(/Last linked booking sync:/)).toHaveCount(0);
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

test('drawer summary shows current drawer movements and never implies sales, online totals or a physical count', async ({ page }) => {
  const data = await fixture(page);
  await page.setViewportSize({ width: 1536, height: 864 });
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const fresh: NonNullable<ReceptionSnapshot['accounting_drawer_summary']> = {
    business_date: '2026-12-22', currency: 'PHP', opening_ledger: '120.0000',
    money_in: '67.0000', money_out: '12.0000', transfer_in: '3.0000', transfer_out: '8.0000',
    expected_cash: '170.0000', reconciliation_status: 'missing',
    counted_cash: null, variance: null, source_updated_at: null,
    fetched_at: '2026-12-22T00:42:00Z', retrieved_at: '2026-12-22T00:42:00Z',
  };
  data.setDrawerSummary(fresh);
  await page.goto('/reception');
  const card = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Daily Transactions', exact: true }) });
  await expect(card.getByText('₱120.00 / ₱170.00')).toBeVisible();
  await expect(card.getByText('₱67.00 / ₱12.00')).toBeVisible();
  await expect(card.getByText('₱3.00 / ₱8.00')).toBeVisible();
  await expect(card.getByText('Counted cash / variance').locator('..')).toContainText('Not counted');
  await expect(card.getByText(/not sales. Online & physical opening unavailable/)).toBeVisible();
  // Verify the extra detail still fits the 125%-scaled workstation.
  const box = await card.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.y + box!.height).toBeLessThanOrEqual(864);
  expect(await card.evaluate(element => element.scrollHeight <= element.clientHeight + 1)).toBe(true);

  data.setDrawerSummary({...fresh, reconciliation_status:'closed', counted_cash:'0.0000',
    variance:'-170.0000', source_updated_at:fresh.fetched_at});
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('₱0.00 / −₱170.00')).toBeVisible();
  expect(await card.evaluate(element => element.scrollHeight <= element.clientHeight + 1)).toBe(true);
  data.setDrawerSummary({...fresh, reconciliation_status:'ambiguous'});
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('Counted cash / variance').locator('..')).toContainText('Unavailable');
  data.setDrawerSummary({...fresh, fetched_at:'2026-12-22T00:38:00Z'});
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('₱120.00 / ₱170.00')).toHaveCount(0);
  data.setDrawerSummary({...fresh, business_date:'2026-12-21'});
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('₱120.00 / ₱170.00')).toHaveCount(0);
  data.setDrawerSummary(fresh);
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('₱120.00 / ₱170.00')).toBeVisible();
  data.setDrawerSummary(null);
  await page.getByRole('button', {name:'Refresh Operations'}).click();
  await expect(card.getByText('₱120.00 / ₱170.00')).toHaveCount(0);
});

test('fully populated named Reception dashboard fits both workstation scales without clipping', async ({page}) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  data.enablePhysicalCash();
  data.setSchedule({coverage:'validated_paginated_scheduled_booking_groups',business_date:'2026-12-22',timezone:'Asia/Manila',source_read_started_at:'2026-12-22T00:41:58Z',source_read_finished_at:'2026-12-22T00:41:59Z',fetched_at:'2026-12-22T00:41:59Z',scheduled_arrival_booking_groups:8,scheduled_checkout_booking_groups:3,scheduled_overnight_booking_groups:10,actual_arrival_booking_groups:null,actual_checkout_booking_groups:null,actual_in_house_guest_count:null});
  data.setPendingBreakfast({business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',scope:'eligible_unreserved_planned_slots_only',days:[
    {state:'available',service_date:'2026-12-22',pending_planned_slots:3,drink_choices:{brewed_coffee:1,sikwate:2}},
    {state:'available',service_date:'2026-12-23',pending_planned_slots:0,drink_choices:{brewed_coffee:0,sikwate:0}},
  ]});
  data.setBookingEvidence({
    coverage:'partial_mirror_evidence', complete_manifest_verified:false, source_heartbeat_at:null,
    latest_linked_successful_mirror_at:'2026-12-22T00:31:00Z', latest_mapped_error_attempt_at:'2026-12-22T00:35:00Z',
    fetched_at:'2026-12-22T00:41:59Z',
  });
  data.setDrawerSummary({
    business_date:'2026-12-22', currency:'PHP', opening_ledger:'100000.0000', money_in:'20000.0000', money_out:'5000.0000',
    transfer_in:'3000.0000', transfer_out:'8000.0000', expected_cash:'110000.0000', reconciliation_status:'missing',
    counted_cash:null, variance:null, source_updated_at:null,
    fetched_at:'2026-12-22T00:41:59Z', retrieved_at:'2026-12-22T00:41:59Z',
  });
  const station = {active_lines:15,active_orders:8,line_statuses:{queued:5,acknowledged:2,in_progress:3,ready:5}};
  const identity = {display_name:'Fictional Long Employee Name',department:'Kitchen',position:'Cook'};
  data.setSources({
    business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',
    stations:{kitchen:station,cafe:station,bar:station,unclassified:station},
    breakfast_drinks:{state:'available',station:'cafe',active_tasks:12,task_statuses:{queued:5,in_progress:4,ready:3}},
  },{
    business_date:'2026-12-22',observed_at:'2026-12-22T00:41:59Z',
    schedule:{state:'published',scheduled_now_count:1,shifts_today:[{...identity,scheduled_start:'2026-12-22T00:00:00Z',scheduled_end:'2026-12-22T08:00:00Z',scheduled_now:true}]},
    attendance:{state:'records_available',recorded_people:1,physical_presence_verified:false,records:[{...identity,recorded_in:'2026-12-22T00:00:00Z',recorded_out:null,record_state:'open_record'}]},
  });
  await page.setViewportSize({width:1920,height:1080});
  await page.goto('/reception');
  await expect(page.getByText('Opening cash count pending')).toBeVisible();
  await expect(page.getByRole('button',{name:'Claim drawer and count opening cash'})).toBeVisible();
  await expect(page.getByRole('button',{name:'View department tickets'})).toBeVisible();
  await expect(page.getByRole('button',{name:'View breakfast choices'})).toBeVisible();
  await expect(page.getByText('Beds24 scheduled booking groups today')).toBeVisible();
  await expect(page.getByRole('button',{name:'View published schedule'})).toBeVisible();
  for (const [width,height] of [[1920,1080],[1536,864]]) {
    await page.setViewportSize({width,height});
    const layout = await page.evaluate(() => {
      const headings = ['Rooms & Guests','My Shift','Breakfast','Daily Transactions','Live Departments','Staff On Duty'];
      const cards = Array.from(document.querySelectorAll('section')).filter(s => headings.includes(s.querySelector('h2')?.textContent?.trim() ?? ''));
      return {width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,
        cards:cards.map(s=>({title:s.querySelector('h2')?.textContent,overflow:s.scrollHeight-s.clientHeight,bottom:s.getBoundingClientRect().bottom}))};
    });
    expect(layout.width).toBeLessThanOrEqual(width);
    expect(layout.height).toBeLessThanOrEqual(height);
    expect(layout.cards).toHaveLength(6);
    for (const card of layout.cards) {
      expect(card.overflow,card.title).toBeLessThanOrEqual(1);
      expect(card.bottom,card.title).toBeLessThanOrEqual(height);
    }
    if (process.env.RECEPTION_SCREENSHOTS) await page.screenshot({path:`${process.env.RECEPTION_SCREENSHOTS}/reception-all-${width}.png`});
  }
  data.setSchedule(null);
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByText(/Last linked booking sync:/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(864);
  const fallbackCard = page.locator('section').filter({has:page.getByRole('heading',{name:'Rooms & Guests',exact:true})});
  expect(await fallbackCard.evaluate(s=>s.scrollHeight-s.clientHeight)).toBeLessThanOrEqual(1);
  data.scopeProperty();
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(fallbackCard.getByText('Property sync · not a full schedule')).toBeVisible();
  await expect(fallbackCard.getByText(/Unscoped counts hidden/)).toBeVisible();
  await expect(fallbackCard.getByText(/Last linked booking sync:/)).toBeVisible();
  expect(await fallbackCard.evaluate(s=>s.scrollHeight-s.clientHeight)).toBeLessThanOrEqual(1);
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


test('scheduled booking groups fit desktop and fall back to explicitly partial reports', async ({ page }) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const schedule: NonNullable<ReceptionSnapshot['booking_schedule']> = {
    coverage: 'validated_paginated_scheduled_booking_groups', business_date: '2026-12-22', timezone: 'Asia/Manila',
    source_read_started_at: '2026-12-22T00:41:58Z', source_read_finished_at: '2026-12-22T00:41:59Z',
    fetched_at: '2026-12-22T00:41:59Z', scheduled_arrival_booking_groups: 8,
    scheduled_checkout_booking_groups: 0, scheduled_overnight_booking_groups: 10,
    actual_arrival_booking_groups: null, actual_checkout_booking_groups: null, actual_in_house_guest_count: null,
  };
  const evidence: NonNullable<ReceptionSnapshot['booking_source_evidence']> = {
    coverage: 'partial_mirror_evidence', complete_manifest_verified: false, source_heartbeat_at: null,
    latest_linked_successful_mirror_at: '2026-12-22T00:31:00Z',
    latest_mapped_error_attempt_at: '2026-12-22T00:35:00Z', fetched_at: '2026-12-22T00:41:59Z',
  };
  data.setSchedule(schedule);
  data.setBookingEvidence(evidence);
  data.setCash({business_date: '2026-12-22', currency: 'PHP', opening_ledger: '100.00', counted_cash: '120.00',
    variance: '20.00', fetched_at: '2026-12-22T00:41:59Z'});
  data.enableShift();
  await page.setViewportSize({ width: 1536, height: 864 });
  await page.goto('/reception');
  await expect(page.getByText('Beds24 scheduled booking groups today')).toBeVisible();
  await expect(page.getByText('Scheduled arrivals', {exact:true})).toBeVisible();
  await expect(page.getByText('Overnight groups', {exact:true})).toBeVisible();
  await expect(page.getByText('Actual checkouts and in-house guests unverified.', {exact:false})).toBeVisible();
  await expect(page.getByText('Reported arrivals', {exact:true})).toHaveCount(0);
  await expect(page.getByText(/Last linked booking sync:/)).toHaveCount(0);
  const fit = () => page.evaluate(() => ({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight}));
  expect(await fit()).toEqual({width:1536,height:864});
  data.setSchedule({...schedule, business_date:'2026-12-21'});
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByText('Partial Accounting reports · not a full schedule')).toBeVisible();
  await expect(page.getByText(/Last linked booking sync:/)).toBeVisible();
  await expect(page.getByText('Overnight groups',{exact:true})).toHaveCount(0);
  expect(await fit()).toEqual({width:1536,height:864});
  data.setSchedule({...schedule, source_read_finished_at:'2026-12-22T00:38:00Z'});
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByText('Reported arrivals',{exact:true})).toBeVisible();
  data.setSchedule(schedule);
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByText('Scheduled arrivals',{exact:true})).toBeVisible();
});

test('physical counts use exact session and never claim Accounting reconciliation', async ({page}) => {
  const data = await fixture(page);
  data.enablePhysicalCash();
  await page.setViewportSize({width:1536,height:864});
  await page.goto('/reception');
  await page.getByRole('button',{name:'Claim drawer and count opening cash'}).click();
  await page.getByLabel('Actual cash counted (PHP)').fill('0.00');
  await expect(page.getByText(/Do not enter this count again in Accounting/)).toBeVisible();
  await page.getByRole('button',{name:'Record actual count'}).click();
  await expect(page.getByText(/Opening recorded · Closing not recorded/)).toBeVisible();
  await page.getByRole('button',{name:'End Shift'}).click();
  await page.getByRole('checkbox',{name:'Reviewed today’s tasks'}).check();
  await page.getByRole('checkbox',{name:'Reviewed the handover for the next staff member'}).check();
  await expect(page.getByRole('button',{name:'Confirm closing'})).toBeDisabled();
  await page.getByRole('button',{name:'Go to closing cash'}).click();
  await page.getByRole('button',{name:'Record closing cash'}).click();
  await page.getByLabel('Actual cash counted (PHP)').fill('120.01');
  await page.getByRole('button',{name:'Record actual count'}).click();
  await expect(page.getByText(/Opening recorded · Closing recorded/)).toBeVisible();
  await expect(page.getByText('Actual cash only. Not reconciled in Accounting.')).toBeVisible();
  await expect(page.getByText('120.01',{exact:true})).toHaveCount(0);
  expect(data.physicalCashRequests()).toBe(2);
  const size = await page.evaluate(() => ({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight}));
  expect(size.width).toBeLessThanOrEqual(1536);
  expect(size.height).toBeLessThanOrEqual(864);
});

// Staff can count cash without re-entering the shift draft; all data and
// network writes in this scenario are fictional and intercepted by fixture().
for (const [width,height] of [[1536,864],[390,844]]) {
  test(`closing cash return keeps same-session checklist and preserves retry at ${width}px`, async ({page}) => {
    const data = await fixture(page);
    data.enablePhysicalCash();
    data.failClosingCountOnce();
    await page.setViewportSize({width,height});
    await page.goto('/reception');
    await page.getByRole('button',{name:'Claim drawer and count opening cash'}).click();
    await page.getByLabel('Actual cash counted (PHP)').fill('0.00');
    await page.getByRole('button',{name:'Record actual count'}).click();
    await expect(page.getByText(/Opening recorded · Closing not recorded/)).toBeVisible();
    await page.getByRole('button',{name:'End Shift'}).click();
    await page.getByRole('checkbox',{name:'Reviewed today’s tasks'}).check();
    await page.getByRole('checkbox',{name:'Reviewed the handover for the next staff member'}).check();
    await page.getByLabel('Handover note (optional)').fill('Fictional handover');
    await expect(page.getByRole('button',{name:'Confirm closing'})).toBeDisabled();
    await page.getByRole('button',{name:'Go to closing cash'}).click();
    await page.getByRole('button',{name:'Record closing cash'}).click();
    await page.getByLabel('Actual cash counted (PHP)').fill('120.01');
    await page.getByRole('button',{name:'Record actual count'}).click();
    await expect(page.getByRole('alert').filter({hasText:'Could not confirm recording'})).toBeVisible();
    await page.getByRole('button',{name:'Record actual count'}).click();
    await expect(page.getByText(/Opening recorded · Closing recorded/)).toBeVisible();
    expect(data.closingRequestIds()).toHaveLength(2);
    expect(data.closingRequestIds()[0]).toBe(data.closingRequestIds()[1]);
    await page.getByRole('button',{name:'End Shift'}).click();
    const dialog = page.getByRole('dialog',{name:'Close your shift'});
    await expect(dialog.getByRole('checkbox',{name:'Reviewed today’s tasks'})).toBeChecked();
    await expect(dialog.getByRole('checkbox',{name:'Reviewed the handover for the next staff member'})).toBeChecked();
    await expect(dialog.getByLabel('Handover note (optional)')).toHaveValue('Fictional handover');
    await expect(dialog.getByRole('button',{name:'Confirm closing'})).toBeEnabled();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await dialog.getByRole('button',{name:'Confirm closing'}).click();
    await expect(page.getByText('Work session closed. Sign out before leaving.')).toBeVisible();
    expect(data.endRequests()).toBe(1);
    expect(data.logoutCalls()).toBe(0);
  });
}

for (const reset of ['manual dismissal','replacement session','replacement employee']) {
  test(`suspended closing cash draft is discarded after ${reset}`,async({page})=>{
    const data=await fixture(page);
    data.enablePhysicalCash();
    await page.goto('/reception');
    await page.getByRole('button',{name:'Claim drawer and count opening cash'}).click();
    await page.getByLabel('Actual cash counted (PHP)').fill('0.00');
    await page.getByRole('button',{name:'Record actual count'}).click();
    await expect(page.getByText(/Opening recorded · Closing not recorded/)).toBeVisible();
    await page.getByRole('button',{name:'End Shift'}).click();
    await page.getByRole('checkbox',{name:'Reviewed today’s tasks'}).check();
    await page.getByLabel('Handover note (optional)').fill('Fictional private draft');
    await page.getByRole('button',{name:'Go to closing cash'}).click();
    if (reset === 'manual dismissal') {
      await page.getByRole('button',{name:'End Shift'}).click();
      await expect(page.getByLabel('Handover note (optional)')).toHaveValue('Fictional private draft');
      await page.keyboard.press('Escape');
    } else if (reset === 'replacement session') {
      data.replacePhysicalSession();
      await page.getByRole('button',{name:'Refresh Operations'}).click();
      await expect(page.getByText(/Started.*8:45/)).toBeVisible();
    } else {
      const identity=data.switchEmployee();
      await page.evaluate(next=>{
        localStorage.setItem('cc_user',JSON.stringify(next));
        window.dispatchEvent(new StorageEvent('storage',{key:'cc_user',newValue:JSON.stringify(next)}));
      },identity);
      await expect(page.getByText('Fictional Other Reception Employee',{exact:true})).toBeVisible();
    }
    await page.getByRole('button',{name:'End Shift'}).click();
    await expect(page.getByRole('checkbox',{name:'Reviewed today’s tasks'})).not.toBeChecked();
    await expect(page.getByRole('checkbox',{name:'Reviewed the handover for the next staff member'})).not.toBeChecked();
    await expect(page.getByLabel('Handover note (optional)')).toHaveValue('');
    await expect(page.getByRole('button',{name:'Confirm closing'})).toBeDisabled();
    expect(data.endRequests()).toBe(0);
    expect(data.logoutCalls()).toBe(0);
  });
}

test('stale physical count drawer cannot record into a replacement session', async ({page}) => {
  const data = await fixture(page);
  data.enablePhysicalCash();
  await page.goto('/reception');
  await page.getByRole('button',{name:'Claim drawer and count opening cash'}).click();
  await page.getByLabel('Actual cash counted (PHP)').fill('0.00');
  data.replacePhysicalSession();
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(page.getByRole('dialog',{name:'Opening cash count'})).toHaveCount(0);
  expect(data.physicalCashRequests()).toBe(0);
});


test('owner alone reviews named physical cash observations and loses view on access change', async ({page}) => {
  const data = await fixture(page, true);
  await page.goto('/reception');
  await page.getByRole('button',{name:'Review physical counts'}).click();
  const review = page.getByRole('dialog',{name:'Owner physical cash review'});
  await expect(review.getByText('Opening · PHP 120.01')).toBeVisible();
  await expect(review.getByText('Fictional Reception · Staff ID 1008')).toBeVisible();
  await expect(review.getByText(/Recorded, not reconciled/)).toBeVisible();
  data.revokeOwnerReview();
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(review).toHaveCount(0);
  await expect(page.getByText('Opening · PHP 120.01')).toHaveCount(0);
});


test('known rooms and guests render from the partial Accounting mirror and disappear on stale read', async ({ page }) => {
  const data = await fixture(page);
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  data.setRoomMirrorList({
    coverage:'partial_booking_mirror', complete_manifest_verified:false,
    business_date:'2026-12-22', fetched_at:'2026-12-22T00:41:58Z',
    rows:[{guest_name:'Fictional Guest',room_name:'Garden Suite',unit_name:'Room 5',
      arrival:'2026-12-22',departure:'2026-12-23',schedule:'arrival',
      guest_count:2,mirrored_at:'2026-12-21T04:00:00Z',mirrored_balance_php:null,
      accounting_booking_ref:'BOOK-123',accounting_status:'checked_in',accounting_folio_balance_php:'750.00',beds24_booking_id:'987654321'},
      {guest_name:'Fictional Checkout',room_name:'Garden Suite',unit_name:null,
      arrival:'2026-12-21',departure:'2026-12-22',schedule:'checkout',
      guest_count:1,mirrored_at:'2026-12-21T04:00:00Z',mirrored_balance_php:'250.00',beds24_booking_id:'987654321&bad=1'},
      {guest_name:'Fictional Overnight',room_name:null,unit_name:null,
      arrival:'2026-12-21',departure:'2026-12-23',schedule:'overnight',
      guest_count:1,mirrored_at:'2026-12-21T04:00:00Z',mirrored_balance_php:null}],
  });
  await page.setViewportSize({width:1536,height:864});
  await page.goto('/reception');
  await expect(page.getByText('Known Accounting bookings · partial schedule')).toBeVisible();
  await expect(page.getByText('Known scheduled arrivals')).toBeVisible();
  await expect(page.getByText('Known scheduled checkouts')).toBeVisible();
  await expect(page.getByText('Known overnight groups')).toBeVisible();
  for (const label of ['Known scheduled arrivals','Known scheduled checkouts','Known overnight groups']) {
    await expect(page.getByText(label, {exact:true}).locator('..').locator('dd')).toHaveText('1');
  }
  for (const [width,height] of [[1920,1080],[1536,864]]) {
    await page.setViewportSize({width,height});
    const layout = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      height: document.documentElement.scrollHeight,
    }));
    expect(layout.width).toBeLessThanOrEqual(width);
    expect(layout.height).toBeLessThanOrEqual(height);
  }
  await expect(page.getByText('Actual arrivals, departures and in-house guests unverified.', {exact:false})).toBeVisible();
  await expect(page.getByText('Reported arrivals',{exact:true})).toHaveCount(0);
  await page.getByRole('button', {name:'View known rooms & guests (3)'}).click();
  await expect(page.getByRole('heading',{name:'Room 5'})).toBeVisible();
  await expect(page.getByText('Fictional Guest')).toBeVisible();
  const bookingLink = page.getByRole('link',{name:'Open Beds24 booking for Fictional Guest'});
  await expect(bookingLink).toHaveAttribute('href','https://beds24.com/control2.php?ajax=bookedit&id=987654321&tab=1');
  await expect(bookingLink).toHaveAttribute('target','_blank');
  await expect(bookingLink).toHaveAttribute('rel','noopener noreferrer');
  await expect(page.getByRole('link',{name:'Open Beds24 booking for Fictional Checkout'})).toHaveCount(0);
  await expect(page.getByRole('link',{name:'Find booking in Beds24 (new tab)'})).toHaveCount(2);
  await expect(page.getByRole('link',{name:'Find booking in Beds24 (new tab)'}).first()).toHaveAttribute('href','https://beds24.com/control3.php?pagetype=bookingslist');
  await expect(page.getByText(/partial booking schedule, not live occupancy/)).toBeVisible();
  await expect(page.getByText(/Mirror balance unavailable/)).toHaveCount(1);
  await expect(page.getByText('Accounting folio balance: ₱750.00')).toBeVisible();
  await expect(page.getByText(/BOOK-123 · Accounting status: checked in/)).toBeVisible();
  await expect(page.getByText(/Beds24 mirror balance: ₱250.00/)).toBeVisible();
  await expect(page.getByRole('heading',{name:'Garden Suite',exact:true})).toBeVisible();
  await expect(page.getByText(/check Beds24 if a physical assignment has not been verified/)).toBeVisible();
  await expect(page.getByText('unit not confirmed',{exact:false})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Room assignment unavailable'})).toBeVisible();
  data.setRoomMirrorList(null);
  await page.getByRole('button',{name:'Close details',exact:true}).click();
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page.getByRole('button',{name:/View known rooms/})).toHaveCount(0);
  await expect(page.getByText('Fictional Guest')).toHaveCount(0);
  await expect(page.getByText('Known Accounting bookings · partial schedule')).toHaveCount(0);
  await expect(page.getByText('Reported arrivals',{exact:true})).toBeVisible();
});

test('tablet keeps the focused Beds24 booking through a list refresh without retargeting a removed guest', async ({ page }) => {
  const data = await fixture(page);
  await page.setViewportSize({ width: 820, height: 1024 });
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const showBookings = (ids: string[]) => data.setRoomMirrorList({
    coverage: 'partial_booking_mirror', complete_manifest_verified: false,
    business_date: '2026-12-22', fetched_at: '2026-12-22T00:41:58Z',
    rows: ids.map(id => ({
      guest_name: 'Practice guest ' + id, room_name: 'Sample suite', unit_name: null,
      arrival: '2026-12-22', departure: '2026-12-23', schedule: 'arrival',
      guest_count: 1, mirrored_at: '2026-12-22T00:41:00Z', mirrored_balance_php: null,
      accounting_booking_ref: 'BOOK-' + id, accounting_status: 'confirmed',
      accounting_folio_balance_php: null, beds24_booking_id: id,
    })),
  });
  const guest = (id: string) => page.getByRole('link', { name: 'Open Beds24 booking for Practice guest ' + id });
  showBookings(['101', '102', '103']);
  await page.goto('/reception');
  await page.getByRole('button', { name: 'View known rooms & guests (3)' }).click();
  await page.keyboard.press('Tab');
  await expect(guest('101')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(guest('102')).toBeFocused();

  // Reception re-reads the list on return from another tab.
  showBookings(['102', '103']);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(guest('101')).toHaveCount(0);
  await expect(guest('102')).toBeFocused();
  await expect(guest('102')).toHaveAttribute('href', 'https://beds24.com/control2.php?ajax=bookedit&id=102&tab=1');
  await expect(guest('102')).toBeInViewport();
  // Intercept the new tab locally. Never contact the provider in this test.
  await page.context().route('https://beds24.com/**', route => route.fulfill({ contentType: 'text/plain', body: 'Practice detail' }));
  const opened = page.context().waitForEvent('page');
  await page.keyboard.press('Enter');
  const detail = await opened;
  await expect(detail).toHaveURL('https://beds24.com/control2.php?ajax=bookedit&id=102&tab=1');
  await expect(detail.getByText('Practice detail')).toBeVisible();
  await detail.close();
  await page.bringToFront();
  await expect(guest('102')).toBeFocused();
  showBookings(['103']);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(guest('102')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Close details', exact: true })).toBeFocused();
  await expect(guest('103')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'View known rooms & guests (1)' })).toBeFocused();
});

test('pending stock request links to the exact Inventory continuation without another submission',async({page})=>{
  await fixture(page);
  const ref='86abcfaa-f36c-4dd2-8e8b-fd740687e021';
  const body={location_id:'fixture-store',item_id:'fixture-pen',quantity:'2',note:'Low stock',grant_revision:1};
  await page.addInitScript(({key,original})=>sessionStorage.setItem('ho-ops-stock-request:41',JSON.stringify({key,body:original})),{key:ref,original:body});
  let creates=0;
  await page.route('**/api/stock-requests/catalog*',route=>route.fulfill({json:{locations:[{id:'fixture-store',name:'Reception store',grant_revision:1}],location_id:'fixture-store',items:[{id:'fixture-pen',name:'Pen',unit:'PC',precision:0}]}}));
  await page.route('**/api/stock-requests/resume-link*',route=>{
    expect(route.request().headers()['x-stock-request-actor']).toBe('41');
    expect(new URL(route.request().url()).searchParams.get('client_reference')).toBe(ref);
    return route.fulfill({json:{url:'https://inventory.hiddenoasis.app/stock-requests/resume?ref='+ref}});
  });
  await page.route('**/api/stock-requests',route=>{
    if(route.request().method()==='POST')creates++;
    return route.fulfill({json:[]});
  });
  await page.goto('/stock-requests');
  const link=page.getByRole('link',{name:'Check this same request in Inventory'});
  await expect(link).toHaveAttribute('href','https://inventory.hiddenoasis.app/stock-requests/resume?ref='+ref);
  await expect(page.getByRole('button',{name:'Retry request'})).toBeVisible();
  expect(creates).toBe(0);
});
