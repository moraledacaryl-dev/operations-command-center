import { test, expect } from '@playwright/test';
import type { Metric, ParentOverview } from '../components/ParentResortOverview';

const missing: Metric = {state: 'unavailable', value: null, observed_at: null};
const number: Metric = {state: 'verified', value: 5, observed_at: '2026-12-28T09:45:00+00:00'};
const sample: ParentOverview = {
  business_date: '2026-12-28',
  rooms: {total: missing, reported_in_house:{...number,state:'reported'}, registry:{mapped:{...number,value:2},complete:false,names:['Fictional room A','Fictional room B'],catalog_verified_at:'2026-12-28T09:30:00+00:00',booked:{...number,state:'reported',value:2},booked_names:['Fictional room A','Fictional room B']},available:missing, occupied: missing, arrivals: {...number,value:1}, departures: missing, reported_arrivals: {...number,state:'reported',value:3}, reported_departures: {...number,state:'reported',value:5}},
  pool: {admissions: {...number,state:'reported'}, chargeable: {...number,state:'reported'}, unclassified:{...number,value:1,state:'reported'}, security_categories:{adults:{...number,value:3,state:'reported'},kids:{...number,value:2,state:'reported'},other_chargeable:{...number,value:0,state:'reported'},included_guests:{...number,value:0,state:'reported'},complimentary:{...number,value:0,state:'reported'},reentries:{...number,value:1,state:'reported'},visitors:{...number,value:0,state:'reported'},unclassified:{...number,value:1,state:'reported'}}, window_coverage:{submitted:1,expected:2,complete:false,last_submitted_at:'2026-12-28T09:45:00+00:00'}, pending: missing, payments: {cash:{submitted:missing,verified:missing}, gcash:{submitted:missing,verified:missing}, bank:{submitted:missing,verified:missing}, other:{submitted:missing,verified:missing}}},
  chiller: {sales: missing, pending: missing}, ice_cream: {sales:missing,pending:missing},
};

test('viewer direct page entry, no staff navigation, revocation clears old data', async ({page}) => {
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id: 21, role: 'resort_viewer'})));
  let allowed = true;
  const markers: Array<string | undefined> = [];
  await page.route('**/api/parent-resort-overview', async route => {
    markers.push(route.request().headers()['x-parent-overview-open']);
    await route.fulfill({status: allowed ? 200 : 403, contentType:'application/json', body: JSON.stringify(allowed ? sample : {detail:'Denied'})});
  });
  await page.goto('/resort-overview');
  await expect(page.getByRole('heading', {name:'Resort overview'})).toBeVisible();
  await expect(page.getByRole('heading', {name:'Pool', exact:true})).toBeVisible();
  await expect(page.getByRole('list',{name:'Booked room names'})).toContainText('Fictional room A');
  await expect(page.getByText('Only synced reservations.', {exact:true})).toBeVisible();
  expect(markers[0]).toBe('true');
  await expect(page.getByText('1 of 2 windows submitted')).toBeVisible();
  await expect(page.getByText('Partial day, not a full-day total', {exact:false})).toBeVisible();
  await expect(page.getByRole('button', {name:'Sign out'})).toBeVisible();
  await expect(page.getByRole('link', {name:'Dashboard'})).toHaveCount(0);
  allowed = false;
  await page.evaluate(() => window.dispatchEvent(new StorageEvent('storage', {key:'cc_user'})));
  await expect(page.getByText('This account cannot view the resort overview.')).toBeVisible();
  await expect(page.getByRole('heading', {name:'Pool', exact:true})).toHaveCount(0);
  await expect(page.getByRole('list',{name:'Booked room names'})).toHaveCount(0);
  expect(markers.at(-1)).toBeUndefined();
});


for (const viewport of [{width:390,height:844},{width:1536,height:864}]) {
  test('all requested cards remain visible without enabling unconfigured sources at '+viewport.width, async ({page}) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('cc_user',JSON.stringify({id:21,role:'resort_viewer'})));
    let enabled = false;
    await page.route('**/api/parent-resort-overview',route => route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({
      ...sample, sections:{pool:enabled,chiller:false,ice_cream:false},
      pool:{...sample.pool,admissions:missing,chargeable:missing,security_categories:null,window_coverage:null,pending:missing},
    })}));
    await page.goto('/resort-overview');
    const rooms = page.getByRole('region',{name:'Rooms',exact:true});
    await expect(rooms.getByRole('heading',{name:'Rooms',exact:true})).toBeVisible();
    await expect(rooms.getByText("Synced bookings only",{exact:true})).toBeVisible();
    await expect(rooms.locator('strong')).toHaveText('2');
    await expect(rooms.getByRole('list',{name:'Booked room names'})).toContainText('Fictional room B');
    await expect(rooms.getByText('Only synced reservations.',{exact:true})).toBeVisible();
    await expect(rooms.getByText('Last updated',{exact:false})).toBeVisible();
    await expect(rooms.getByText(/Reported|Arrivals|Departures|Occupied|Available rooms|Total rooms|Confirmed/i)).toHaveCount(0);
    for(const name of ['Pool','Chiller','Ice cream']) await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
    await expect(page.getByText('Source not connected yet.',{exact:true})).toHaveCount(3);
    await page.screenshot({path:'test-results/ui-audit/parent-all-sections-fictional-'+viewport.width+'.png',fullPage:true});
    enabled=true;
    await page.reload();
    const pool=page.getByRole('region',{name:'Pool admissions and payments'});
    await expect(pool).toBeVisible();
    await expect(pool.getByText('Not available',{exact:true}).first()).toBeVisible();
    await expect(page.getByRole('heading',{name:'Chiller',exact:true})).toBeVisible();
    await expect(page.getByRole('heading',{name:'Ice cream',exact:true})).toBeVisible();
    await expect(page.getByText('Source not connected yet.',{exact:true})).toHaveCount(2);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
  });
}

test('partial Pool reports stay distinct from independent verification and the certified register', async ({page}) => {
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id:21,role:'resort_viewer'})));
  const reported: Metric = {...number, state:'reported', value:1};
  const payment = {
    submitted:{...reported,value:45000}, verified:{...number,value:30000},
    admissions:{submitted_adults:{...reported,value:3},submitted_kids:{...reported,value:0},
      verified_adults:{...number,value:2},verified_kids:{...number,value:0}},
  };
  let closed = false;
  await page.route('**/api/parent-resort-overview', route => route.fulfill({json:{
    ...sample, pool:{...sample.pool, pending:closed ? {...number,value:0} : reported,
      payments:closed ? {...sample.pool.payments,cash:{submitted:payment.submitted,verified:{...number,value:45000}}}
        : {...sample.pool.payments,cash:payment}},
  }}));
  await page.goto('/resort-overview');
  const pool = page.getByRole('region',{name:'Pool admissions and payments',exact:true});
  await expect(pool.getByText('Receipts so far')).toBeVisible();
  await expect(pool.getByRole('row',{name:/^Cash/})).toContainText('₱450.00');
  await expect(pool.getByRole('row',{name:/^Cash/})).toContainText('₱300.00');
  await expect(pool.getByRole('row',{name:/^GCash/})).not.toContainText('₱');
  await expect(pool.getByText('Register reconciled')).toHaveCount(0);
  for (const [width,height] of [[1920,1080],[1536,864],[820,1180],[390,844]]) {
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    expect(await pool.locator('table').evaluate(t=>t.getBoundingClientRect().right)).toBeLessThanOrEqual(width);
    await page.screenshot({path:'test-results/ui-audit/pool-reports-fictional-'+width+'.png',fullPage:true});
  }
  closed = true;
  await page.reload();
  await expect(pool.getByText('Register reconciled')).toBeVisible();
  await expect(pool.getByText('Receipts so far')).toHaveCount(0);
});

test('booked rooms fail closed for missing, zero, stale, inconsistent evidence and show a previous-day Manila sync explicitly', async ({page}) => {
  await page.addInitScript(() => localStorage.setItem('cc_user',JSON.stringify({id:21,role:'resort_viewer'})));
  const registry = sample.rooms.registry!;
  const variants: ParentOverview['rooms'][] = [
    {...sample.rooms, registry:null},
    {...sample.rooms, registry:{...registry,booked:missing,booked_names:null}},
    {...sample.rooms, registry:{...registry,booked:{...registry.booked!,state:'stale'},booked_names:registry.booked_names}},
    {...sample.rooms, registry:{...registry,booked:{...registry.booked!,value:0},booked_names:[]}},
    {...sample.rooms, registry:{...registry,booked_names:['Fictional room A']}},
    {...sample.rooms, registry:{...registry,booked_names:['Fictional room A','Fictional room A']}},
    {...sample.rooms, registry:{...registry,booked_names:['Fictional room A','Unmapped room']}},
  ];
  let index = 0;
  await page.route('**/api/parent-resort-overview',route=>route.fulfill({json:{
    ...sample, rooms: variants[index] ?? {...sample.rooms,registry:{...registry,booked:{...registry.booked!,observed_at:'2026-12-27T12:00:00+00:00'}}},
  }}));
  for (index = 0; index < variants.length; index++) {
    await page.goto('/resort-overview');
    const rooms = page.getByRole('region',{name:'Rooms',exact:true});
    await expect(rooms.locator('strong')).toHaveText('Unavailable');
    await expect(rooms.getByRole('list',{name:'Booked room names'})).toHaveCount(0);
    await expect(rooms.getByText('Booking details unavailable.',{exact:true})).toBeVisible();
    await expect(page.getByRole('heading',{name:'Pool',exact:true})).toBeVisible();
  }
  await page.goto('/resort-overview');
  const rooms = page.getByRole('region',{name:'Rooms',exact:true});
  await expect(rooms.locator('strong')).toHaveText('2');
  await expect(rooms.getByText(/Last updated.*Dec.*27.*2026/)).toBeVisible();
});

test('authoritative same-day six-room proof, genuine zero and stale Last updated via actual viewer route', async ({page}) => {
  await page.addInitScript(() => localStorage.setItem('cc_user',JSON.stringify({id:21,role:'resort_viewer'})));
  const names=['Fictional A','Fictional B','Fictional C','Fictional D','Fictional E','Fictional F','Fictional G','Fictional H'];
  let state=0;
  await page.route('**/api/parent-resort-overview',route=>route.fulfill({json:{
    ...sample,rooms:{...sample.rooms,registry:{
      ...sample.rooms.registry!,mapped:{...number,value:8},complete:true,names,
      booked:state===2?{...number,state:'stale',value:null}:{...number,state:'verified',value:state===0?6:0},
      booked_names:state===2?null:state===0?names.slice(0,6):[],
    }},
  }}));
  await page.goto('/resort-overview');
  const rooms=page.getByRole('region',{name:'Rooms',exact:true});
  await expect(rooms.getByText("Today's booked rooms",{exact:true})).toBeVisible();
  await expect(rooms.locator('strong')).toHaveText('6');
  await expect(rooms.getByRole('list',{name:'Booked room names'}).locator('li')).toHaveCount(6);
  await expect(rooms.getByText('Only synced reservations.',{exact:true})).toHaveCount(0);
  state=1; await page.reload();
  await expect(rooms.locator('strong')).toHaveText('0');
  await expect(rooms.getByRole('list',{name:'Booked room names'})).toHaveCount(0);
  state=2; await page.reload();
  await expect(rooms.locator('strong')).toHaveText('Unavailable');
  await expect(rooms.getByText('Last updated',{exact:false})).toBeVisible();
  await expect(rooms.getByText('Booking details unavailable.',{exact:true})).toBeVisible();
  for(const name of ['Pool','Chiller','Ice cream']) await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
});

test('a parent can retry a failed refresh without another open event or stale room names', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({ id: 21, role: 'resort_viewer' })));
  const opens: (string | undefined)[] = [];
  let status = 503;
  await page.route('**/api/parent-resort-overview', route => {
    opens.push(route.request().headers()['x-parent-overview-open']);
    return route.fulfill({ status, json: status !== 200 ? {} : {
      ...sample, rooms: { ...sample.rooms, registry: {
        ...sample.rooms.registry!, mapped: { ...number, value: 1 }, complete: true, names: ['Fictional Bay'],
        booked: { ...number, value: 1 }, booked_names: ['Fictional Bay'],
      } },
    } });
  });
  await page.goto('/resort-overview');
  await expect(page.getByText(/Overview unavailable/)).toBeVisible();
  const retry = page.getByRole('button', { name: 'Try again', exact: true });
  await expect(retry).toBeVisible({ timeout: 2000 });
  status = 200;
  await retry.click();
  await expect(page.getByText('Fictional Bay')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  status = 503;
  await page.getByRole('button', { name: 'Refresh overview' }).click();
  await expect(retry).toBeVisible();
  await expect(page.getByText('Fictional Bay')).toHaveCount(0);
  status = 403;
  await retry.click();
  await expect(page.getByText(/This account cannot view/)).toBeVisible();
  await expect(retry).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Refresh overview' })).toHaveCount(0);
  expect(opens).toEqual(['true', undefined, undefined, undefined]);
});

test('a stalled tablet refresh times out before the next poll and can recover', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.clock.install();
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({ id: 21, role: 'resort_viewer' })));
  let requests = 0;
  await page.route('**/api/parent-resort-overview', route => {
    requests++;
    if (requests === 2) return;
    return route.fulfill({ json: sample });
  });
  await page.goto('/resort-overview');
  const refresh = page.getByRole('button', { name: 'Refresh overview' });
  await refresh.click();
  await expect.poll(() => requests).toBe(2);
  await page.clock.fastForward(16_000);
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(refresh).toBeVisible();
  expect(requests).toBe(3);
});
