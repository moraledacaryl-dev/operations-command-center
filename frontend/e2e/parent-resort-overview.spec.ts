import { test, expect } from '@playwright/test';
import type { ParentOverview, Metric } from '../components/ParentResortOverview';

const current = (value: number): Metric => ({ state: 'verified', value, observed_at: '2026-12-28T09:45:00+00:00' });
const unavailable: Metric = { state: 'unavailable', value: null, observed_at: null };
const reported: Metric = { state: 'reported', value: 4, observed_at: '2026-12-28T09:45:00+00:00' };
const fixture: ParentOverview = {
  business_date: '2026-12-28',
  rooms: { total: current(12), occupied: unavailable, arrivals: unavailable, departures: unavailable, reported_arrivals: reported, reported_departures: unavailable },
  pool: { admissions: current(23), payments: {
    cash: { submitted: current(175000), verified: current(150000) },
    gcash: { submitted: current(50000), verified: current(0) },
    bank: { submitted: current(20000), verified: current(20000) },
    other: { submitted: unavailable, verified: unavailable },
  }, pending: current(2) },
  chiller: { sales: current(12000), pending: current(0) },
  ice_cream: { sales: { state: 'stale', value: null, observed_at: '2026-12-28T09:35:00+00:00' }, pending: unavailable },
};

for (const size of [{width: 1536, height: 864}, {width: 768, height: 1024}, {width: 390, height: 844}]) {
  test('fictional read-only parent overview fits ' + size.width, async ({page}) => {
    await page.setViewportSize(size);
    await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id:21, role:'resort_viewer'})));
    await page.route('**/api/parent-resort-overview', route => route.fulfill({status:200, contentType:'application/json', body:JSON.stringify(fixture)}));
    await page.goto('/resort-overview');
    await expect(page.getByRole('heading', {name: 'Resort overview'})).toBeVisible();
    await expect(page.getByRole('heading', {name:'Pool', exact:true})).toBeVisible();
    await expect(page.getByRole('row', {name: /GCash/})).toContainText('₱0.00');
    await expect(page.getByRole('row', {name: /Bank/})).toBeVisible();
    await expect(page.getByText('Out of date', {exact: false})).toBeVisible();
    await expect(page.getByRole('button', {name:'Sign out'})).toBeVisible();
    await expect(page.getByRole('button')).toHaveCount(1);
    await expect(page.getByRole('link')).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width);
    await page.screenshot({path:'test-results/ui-audit/parent-overview-fictional-' + size.width + '.png', fullPage:true});
  });
}
