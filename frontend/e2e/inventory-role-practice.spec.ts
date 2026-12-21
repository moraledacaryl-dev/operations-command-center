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
