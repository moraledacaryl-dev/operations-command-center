import { test, expect } from '@playwright/test';
import type { ParentOverview, Metric } from '../components/ParentResortOverview';

const current = (value: number): Metric => ({ state: 'verified', value, observed_at: '2026-12-28T09:45:00+00:00' });
const unavailable: Metric = { state: 'unavailable', value: null, observed_at: null };
const count = (value: number): Metric => ({state:'reported', value, observed_at:'2026-12-28T09:45:00+00:00'});
const reported: Metric = { state: 'reported', value: 4, observed_at: '2026-12-28T09:45:00+00:00' };
const fixture: ParentOverview = {
  business_date: '2026-12-28',
  rooms: { total: current(12), occupied: unavailable, arrivals: unavailable, departures: unavailable, reported_arrivals: reported, reported_departures: unavailable },
  pool: { admissions: count(23), chargeable: count(20), unclassified: count(1),
    security_categories: {adults:count(12),kids:count(6),other_chargeable:count(2),
      included_guests:count(2),complimentary:count(1),reentries:count(4),visitors:count(2),unclassified:count(1)},
    window_coverage:{submitted:1,expected:2,complete:false,last_submitted_at:'2026-12-28T09:45:00+00:00'},
    payments: {
    cash: { submitted: current(175000), verified: current(150000), admissions:{submitted_adults:current(6),submitted_kids:current(3),verified_adults:current(5),verified_kids:current(2)} },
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
    for (const [label,value] of [['Adults','12'],['Kids','6'],['Total first entries','23']]) {
      await expect(page.locator('.pro-security-grid .pro-number').filter({has:page.getByText(label,{exact:true})})).toContainText(value);
    }
    for (const label of ['Other chargeable','Included guests','Complimentary','Re-entry','Visitors','Unclassified']) await expect(page.getByText(label,{exact:true})).toBeVisible();
    await expect(page.getByText('1 of 2 windows submitted')).toBeVisible();
    await expect(page.getByRole('row',{name:/Cash/}).filter({has:page.getByRole('rowheader',{name:'Cash',exact:true})})).toContainText('Adults 6 · Kids 3');
    await expect(page.getByRole('row', {name: /GCash/})).toContainText('₱0.00');
    await expect(page.getByRole('row', {name: /Bank/})).toBeVisible();
    await expect(page.getByText('Out of date', {exact: false})).toBeVisible();
    await expect(page.getByRole('button', {name:'Sign out'})).toBeVisible();
    await expect(page.getByRole('button')).toHaveText(['Refresh overview', 'Sign out']);
    await expect(page.getByRole('link')).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width);
    await page.screenshot({path:'test-results/ui-audit/parent-overview-fictional-' + size.width + '.png', fullPage:true});
  });
}


test('matched Chiller receipts are not presented as complete daily sales', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id:21,role:'resort_viewer'})));
  await page.route('**/api/parent-resort-overview', route => route.fulfill({
    status:200,contentType:'application/json',body:JSON.stringify({...fixture,chiller:{
      sales:current(5000),pending:unavailable,receipt_match_only:true,matched_receipts:current(2),
    }}),
  }));
  await page.goto('/resort-overview');
  const card=page.getByRole('region',{name:'Chiller sales'});
  await expect(card.getByText('Matched receipt sales')).toBeVisible();
  await expect(card.getByText('₱50.00')).toBeVisible();
  await expect(card.getByText('Matched receipts:')).toContainText('2');
  await expect(card.getByText('Not the full day’s total or bank balance.',{exact:false})).toBeVisible();
  await expect(card.getByText('Confirmed sales')).toHaveCount(0);
  await expect(card.getByText('Pending records:')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});


test('reviewed Ice Cream cash receipts stay separate from Chiller and Café totals', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id:21,role:'resort_viewer'})));
  await page.route('**/api/parent-resort-overview', route => route.fulfill({
    status:200,contentType:'application/json',body:JSON.stringify({...fixture,
      chiller:{sales:current(5000),pending:unavailable,receipt_match_only:true,matched_receipts:current(2)},
      ice_cream:{sales:current(7450),pending:unavailable,manual_cash_only:true,reviewed_receipts:current(2)},
    }),
  }));
  await page.goto('/resort-overview');
  const card=page.getByRole('region',{name:'Ice cream sales'});
  await expect(card.getByText('Reviewed cash receipts')).toBeVisible();
  await expect(card.getByText('₱74.50')).toBeVisible();
  await expect(card.getByText('Receipts reviewed:')).toContainText('2');
  await expect(card.getByText('Not total Ice Cream sales or the Café drawer balance.',{exact:false})).toBeVisible();
  await expect(card.getByText('Confirmed sales')).toHaveCount(0);
  await expect(card.getByText('Pending records:')).toHaveCount(0);
  await expect(page.getByRole('region',{name:'Chiller sales'}).getByText('₱50.00')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});


test('Chiller preserves matched cash/GCash separately without inventing zero', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.addInitScript(() => localStorage.setItem('cc_user', JSON.stringify({id:21,role:'resort_viewer'})));
  await page.route('**/api/parent-resort-overview', route => route.fulfill({
    status:200,contentType:'application/json',body:JSON.stringify({...fixture,chiller:{
      sales:current(0),pending:unavailable,receipt_match_only:true,matched_receipts:current(1),
      matched_tenders:{cash:{sales:current(0),matched_receipts:current(1)},
        gcash:{sales:unavailable,matched_receipts:unavailable}},
    }}),
  }));
  await page.goto('/resort-overview');
  const card=page.getByRole('region',{name:'Chiller sales'});
  const cash=card.locator('.pro-tender-grid .pro-number').filter({has:page.getByText('Cash',{exact:true})});
  const gcash=card.locator('.pro-tender-grid .pro-number').filter({has:page.getByText('GCash',{exact:true})});
  await expect(cash.getByText('₱0.00',{exact:true})).toBeVisible();
  await expect(cash.getByText('Matched receipts: 1')).toBeVisible();
  await expect(gcash.getByText('Not available')).toBeVisible();
  await expect(gcash.getByText('₱0.00')).toHaveCount(0);
  await expect(card.getByText('Not the full day’s total or bank balance.',{exact:false})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({path:'test-results/ui-audit/parent-chiller-tenders-mobile.png',fullPage:true});
});
