import { test, expect } from '@playwright/test';
import type { Metric, ParentOverview } from '../components/ParentResortOverview';

const missing: Metric = {state: 'unavailable', value: null, observed_at: null};
const number: Metric = {state: 'verified', value: 5, observed_at: '2026-12-28T09:45:00+00:00'};
const sample: ParentOverview = {
  business_date: '2026-12-28',
  rooms: {total: missing, registry:{mapped:{...number,value:2},complete:false,names:['Fictional room A','Fictional room B'],catalog_verified_at:'2026-12-28T09:30:00+00:00'}, occupied: missing, arrivals: missing, departures: missing, reported_arrivals: number, reported_departures: missing},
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
  await expect(page.getByText('Verified mapped rooms',{exact:true})).toBeVisible();
  await expect(page.getByRole('list',{name:'Verified room names'})).toContainText('Fictional room A');
  await expect(page.getByText('Verified mapped subset only', {exact:false})).toBeVisible();
  expect(markers[0]).toBe('true');
  await expect(page.getByText('1 of 2 windows submitted')).toBeVisible();
  await expect(page.getByText('Partial day, not a full-day total', {exact:false})).toBeVisible();
  await expect(page.getByRole('button', {name:'Sign out'})).toBeVisible();
  await expect(page.getByRole('link', {name:'Dashboard'})).toHaveCount(0);
  allowed = false;
  await page.evaluate(() => window.dispatchEvent(new StorageEvent('storage', {key:'cc_user'})));
  await expect(page.getByText('This account cannot view the resort overview.')).toBeVisible();
  await expect(page.getByRole('heading', {name:'Pool', exact:true})).toHaveCount(0);
  await expect(page.getByRole('list',{name:'Verified room names'})).toHaveCount(0);
  expect(markers.at(-1)).toBeUndefined();
});
