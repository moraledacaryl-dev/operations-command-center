import {test,expect} from '@playwright/test';

test('owner People and Access shows separate parent last overview open and login', async ({page}) => {
  await page.addInitScript(() => localStorage.setItem('cc_user',JSON.stringify({
    id:24,role:'owner',name:'Fictional Owner',departments:[],capabilities:{manage_accounts:true,view_all_operations:true},
  })));
  await page.route('**/api/users/page?*',route => route.fulfill({status:200,contentType:'application/json',
    body:JSON.stringify({items:[{id:21,role:'resort_viewer',name:'Fictional Viewer',email:'fictional',is_active:true,departments:[],last_login_at:'2026-12-28T09:10:00Z'}],next_cursor:null})}));
  await page.route('**/api/meta',route => route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({departments:[],users:[]})}));
  await page.route('**/api/parent-resort-overview/owner/viewers',route => route.fulfill({status:200,contentType:'application/json',
    body:JSON.stringify({viewers:[{user_id:21,name:'Fictional Viewer',last_login_at:'2026-12-28T09:10:00Z',last_overview_opened_at:'2026-12-28T09:45:00Z'}]})}));
  await page.goto('/admin/users');
  const card=page.locator('.person-card').filter({hasText:'Fictional Viewer'});
  await expect(card.getByText('Last login:',{exact:false})).toBeVisible();
  await expect(card.getByText('Last overview opened:',{exact:false})).toBeVisible();
});
