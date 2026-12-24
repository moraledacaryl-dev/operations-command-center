import { expect, test } from '@playwright/test';

for (const [orientation, viewport] of [['portrait',{width:768,height:1024}],['landscape',{width:1024,height:768}]] as const) {
  test('Inventory role practice checks sample facts without writes on tablet '+orientation, async ({page})=>{
    await page.setViewportSize(viewport);
    const writes: string[]=[];
    await page.addInitScript(()=>{
      localStorage.setItem('cc_user',JSON.stringify({id:7111,name:'Fictional Inventory trainee',email:'counter@training.invalid',role:'staff',is_active:true,departments:[{id:41,name:'Kitchen',is_primary:true}],primary_department_id:41,capabilities:{}}));
      localStorage.setItem('cc_department_id','41');
    });
    await page.route('**/api/**', async route=>{
      if(route.request().method()!=='GET') writes.push(route.request().method());
      await route.fulfill({json:{items:[],counts:{},unread_count:0}});
    });
    await page.goto('/training/inventory-practice');
    await expect(page.getByRole('heading',{name:'Inventory practice',exact:true})).toBeVisible();
    await page.getByLabel('Egg count (pieces)',{exact:true}).fill('0');
    await page.getByLabel('Flour count (grams)',{exact:true}).fill('0');
    await page.getByRole('button',{name:'Check my work'}).click();
    await expect(page.getByText('Try again. An unchecked shelf is unknown, not zero.')).toBeVisible();
    await page.getByLabel('Flour count (grams)',{exact:true}).fill('');
    await page.getByRole('button',{name:'Check my work'}).click();
    await expect(page.getByRole('button',{name:'Next exercise'})).toBeVisible();
    await page.getByRole('button',{name:'Next exercise'}).click();
    await expect(page.getByRole('heading',{name:'Count sealed and opened packs separately'})).toBeVisible();
    await page.getByLabel('Choose your assigned role').selectOption('manager');
    await page.getByLabel('Which version can you preview?').selectOption('Version 3');
    await page.getByLabel('What happens to the unavailable stock match?').selectOption('Leave unresolved');
    await page.getByLabel('Does opening or previewing the draft post stock?').selectOption('No');
    await page.getByRole('button',{name:'Check my work'}).click();
    await expect(page.getByText('Practice passed. Show your result to your trainer.')).toBeVisible();
    expect(writes).toEqual([]);
  });
}

for (const [orientation, viewport] of [['portrait',{width:768,height:1024}],['landscape',{width:1024,height:768}]] as const) {
  test('free practice uses sample stock only and resets independently on tablet '+orientation, async ({page}) => {
    await page.setViewportSize(viewport);
    const writes: string[] = [];
    await page.addInitScript(() => {
      localStorage.setItem('cc_user',JSON.stringify({id:7111,name:'Fictional Inventory trainee',email:'counter@training.invalid',role:'staff',is_active:true,departments:[{id:41,name:'Kitchen',is_primary:true}],primary_department_id:41,capabilities:{}}));
      localStorage.setItem('cc_department_id','41');
    });
    await page.route('**/api/**', async route => {
      if (route.request().method() !== 'GET') writes.push(route.request().method());
      await route.fulfill({json:{items:[],counts:{},unread_count:0}});
    });
    await page.goto('/training/inventory-practice');
    await page.evaluate(() => localStorage.setItem('training-test-lesson-draft', 'keep this'));
    await page.getByRole('link',{name:'Free Practice',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Inventory Free Practice',exact:true})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
    await expect(page.getByRole('button',{name:'Check my work'})).toHaveCount(0);
    await page.getByLabel('Eggs (pieces)',{exact:true}).fill('0');
    await page.getByRole('button',{name:'Save my counts',exact:true}).click();
    await expect(page.getByText('1 of 3 items saved')).toBeVisible();
    await expect(page.getByRole('button',{name:'Submit saved count'})).toBeDisabled();
    await page.getByLabel('Flour (g)',{exact:true}).fill('900');
    await page.getByText('Count cream cartons and opened stock',{exact:true}).click();
    await page.getByLabel('Sealed 500 mL cartons').fill('2');
    await page.getByLabel('Measured opened amount (mL)').fill('120');
    await expect(page.getByText('Total: 1,120 mL',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Use total'}).click();
    await expect(page.getByLabel('All-purpose cream (mL)',{exact:true})).toHaveValue('1120');
    await page.getByRole('button',{name:'Save my counts',exact:true}).click();
    await page.getByRole('button',{name:'Submit saved count',exact:true}).click();
    await expect(page.getByText('Count submitted for review',{exact:true})).toBeVisible();
    await expect(page.getByText('3,000 mL',{exact:true})).toBeVisible();

    await page.getByRole('button',{name:'Receiving',exact:true}).click();
    await page.getByLabel('Accepted cartons', {exact:true}).fill('4');
    await page.getByLabel('Rejected cartons', {exact:true}).fill('3');
    await expect(page.getByRole('button',{name:'Record sample receipt'})).toBeDisabled();
    await page.getByLabel('Rejected cartons', {exact:true}).fill('1');
    await expect(page.getByText('Missing: 1 cartons.',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Record sample receipt'}).click();
    await expect(page.getByText('5,000 mL',{exact:true})).toBeVisible();
    await expect(page.getByRole('button',{name:'Record sample receipt'})).toBeDisabled();

    await page.getByRole('button',{name:'Kitchen reference',exact:true}).click();
    await page.getByRole('button',{name:'Ingredient',exact:true}).click();
    await page.getByLabel('Scale by ingredient').selectOption('0');
    await page.getByLabel('Amount on hand').fill('2');
    await page.getByLabel('Unit',{exact:true}).selectOption('L');
    await expect(page.getByText('Estimated servings: 20',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Record Batch Prep'}).click();
    await expect(page.getByLabel('Actual flour used (g)')).toHaveValue('1000');
    await page.getByLabel('Keep proportions').uncheck();
    await page.getByLabel('Actual salt used (g)').fill('34');
    await expect(page.getByLabel('Actual cream used (mL)')).toHaveValue('2000');
    await page.getByLabel('Batch label on the packs').fill('DEMO-PREP-21');
    await page.getByLabel('Usable portions packed',{exact:true}).fill('19');
    await page.getByRole('button',{name:'Save actual prep'}).click();
    await expect(page.getByText('Actual prep draft saved',{exact:true})).toBeVisible();
    await expect(page.getByText(/DEMO-PREP-21.*34 g Salt.*19 usable portions/)).toBeVisible();
    await expect(page.getByText('5,000 mL',{exact:true})).toBeVisible();

    await page.getByRole('button',{name:'Batch Prep',exact:true}).click();
    await page.getByRole('button',{name:'Servings',exact:true}).click();
    await page.getByLabel('Servings to make').fill('4');
    await page.getByRole('button',{name:'Record Batch Prep'}).click();
    await expect(page.getByLabel('Actual cream used (mL)')).toHaveValue('400');
    await page.getByLabel('Actual flour used (g)').fill('300');
    await expect(page.getByLabel('Actual cream used (mL)')).toHaveValue('600');
    await page.getByLabel('Batch label on the packs').fill('DEMO-PREP-21');
    await page.getByLabel('Usable portions packed').fill('6');
    await page.getByRole('button',{name:'Save actual prep'}).click();
    await expect(page.getByText('This batch already has a report. Check Practice activity.')).toBeVisible();
    await expect(page.getByText('Actual prep draft saved',{exact:true})).toHaveCount(1);
    await page.getByRole('button',{name:'Cancel',exact:true}).click();

    await page.getByRole('button',{name:'Reset practice',exact:true}).click();
    await page.getByRole('button',{name:'Keep practicing',exact:true}).click();
    await expect(page.getByText('Actual prep draft saved',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Reset practice',exact:true}).click();
    await page.getByRole('button',{name:'Reset sample data',exact:true}).click();
    await expect(page.getByText('No sample activity yet.',{exact:true})).toBeVisible();
    await expect(page.getByLabel('Eggs (pieces)',{exact:true})).toHaveValue('');
    await expect(page.getByText('3,000 mL',{exact:true})).toBeVisible();
    await expect(page.getByRole('link',{name:'Inventory lessons',exact:true})).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem('training-test-lesson-draft'))).toBe('keep this');
    expect(writes).toEqual([]);
  });
}

test('Named stock request and independent owner review use sample records only',async({page})=>{
  const writes:string[]=[];
  await page.setViewportSize({width:1024,height:768});
  await page.addInitScript(()=>{
    localStorage.setItem('cc_user',JSON.stringify({id:7111,name:'Fictional Inventory trainee',email:'counter@training.invalid',role:'staff',is_active:true,departments:[{id:41,name:'Housekeeping',is_primary:true}],primary_department_id:41,capabilities:{}}));
    localStorage.setItem('cc_department_id','41');
  });
  await page.route('**/api/**',async route=>{
    if(route.request().method()!=='GET')writes.push(route.request().method());
    await route.fulfill({json:{items:[],counts:{},unread_count:0}});
  });
  await page.goto('/training/inventory-practice');
  await expect(page.getByRole('heading',{name:'Inventory practice',exact:true})).toBeVisible();
  await page.getByLabel('Choose your assigned role').selectOption('staff');
  await page.getByLabel('Choose lesson').selectOption('1');
  await expect(page.getByText('Video not published.',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'Start trainer-led sample practice'}).click();
  await page.getByRole('button',{name:'Request stock',exact:true}).click();
  await page.getByLabel('Store',{exact:true}).selectOption('Housekeeping Store');
  await page.getByLabel('Item',{exact:true}).selectOption('Sample soap · pcs');
  await page.getByLabel('Quantity (pcs)',{exact:true}).fill('5');
  await expect(page.getByLabel('Note (optional)')).toHaveValue('');
  await page.getByRole('button',{name:'Send request'}).click();
  await page.getByRole('button',{name:'Check saved sample work'}).click();
  await expect(page.getByText('Sample request sent. Your manager will check it.',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'Return to lesson'}).click();
  await page.getByLabel('Choose your assigned role').selectOption('owner');
  await page.getByLabel('Choose lesson').selectOption('4');
  await page.getByRole('button',{name:'Start trainer-led sample practice'}).click();
  await page.getByRole('button',{name:'Check staff request'}).click();
  await page.getByLabel('Store',{exact:true}).selectOption('Housekeeping Store');
  await page.getByLabel('Requested quantity (pcs)').fill('5');
  await page.getByLabel('Who reviews?').selectOption('Authorized independent approver');
  await page.getByRole('button',{name:'Approve request'}).click();
  await page.getByRole('button',{name:'Check saved sample work'}).click();
  await expect(page.getByText('Sample request reviewed.',{exact:false})).toBeVisible();
  expect(writes).toEqual([]);
});

test('stock request practice shows scoped sample supplies and never writes live data', async ({page})=>{
  const writes: string[]=[];
  await page.addInitScript(()=>{
    localStorage.setItem('cc_user',JSON.stringify({id:7111,name:'Fictional Inventory trainee',email:'counter@training.invalid',role:'staff',is_active:true,departments:[{id:41,name:'Housekeeping',is_primary:true}],primary_department_id:41,capabilities:{}}));
    localStorage.setItem('cc_department_id','41');
  });
  await page.route('**/api/**', async route=>{
    if(route.request().method()!=='GET')writes.push(route.request().method());
    await route.fulfill({json:{items:[],counts:{},unread_count:0}});
  });
  await page.goto('/training/inventory-practice');
  await page.getByLabel('Choose your assigned role').selectOption('staff');
  await page.getByLabel('Choose lesson').selectOption('1');
  await page.getByRole('button',{name:'Start trainer-led sample practice'}).click();
  await page.getByRole('button',{name:'Request stock',exact:true}).click();
  await expect(page.getByLabel('Item').locator('option')).toHaveText(['Select','Sample soap · pcs','Sample tissue · pcs']);
  await page.getByLabel('Store').selectOption('Housekeeping Store');
  await page.getByLabel('Item').selectOption('Sample soap · pcs');
  await page.getByLabel('Quantity (pcs)').fill('5');
  await page.getByRole('button',{name:'Send request'}).click();
  await page.getByRole('button',{name:'Check saved sample work'}).click();
  await expect(page.getByText('Sample request sent. Your manager will check it.',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'Return to lesson'}).click();
  await page.getByLabel('Choose your assigned role').selectOption('reception');
  await page.getByLabel('Choose lesson').selectOption('2');
  await page.getByRole('button',{name:'Start trainer-led sample practice'}).click();
  await page.getByRole('button',{name:'Request stock',exact:true}).click();
  await expect(page.getByLabel('Item').locator('option')).toHaveText(['Select','Sample soap · pcs','Sample flour · g','Sample tissue · pcs']);
  await page.getByLabel('Store').selectOption('Central Store');
  await page.getByLabel('Item').selectOption('Sample flour · g');
  await page.getByLabel('Quantity (g)').fill('500');
  await page.getByRole('button',{name:'Send request'}).click();
  await page.getByRole('button',{name:'Check saved sample work'}).click();
  await expect(page.getByText('Sample request sent. Your manager will check it.',{exact:false})).toBeVisible();
  expect(writes).toEqual([]);
});
