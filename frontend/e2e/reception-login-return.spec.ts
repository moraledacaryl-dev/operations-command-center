import { expect, test, type Page } from '@playwright/test';
import { landingPathForUser } from '../lib/session';
import { receptionReturn, loginPath, passwordChangePath } from '../lib/auth-return';
import { availableTrainingLessons } from '../lib/interactive-training';

const liveMode = process.env.RECEPTION_LOGIN_LIVE_TEST === 'true';
const frontDesk={id:81,name:'Fictional Front Desk',role:'staff',primary_department_id:5,departments:[{id:5,name:'Front Desk',is_primary:true}],capabilities:{},is_active:true};
const cafe={...frontDesk,id:82,name:'Fictional Café',primary_department_id:6,departments:[{id:6,name:'Café',is_primary:true}]};
const manager={...frontDesk,id:83,role:'manager',primary_department_id:9,departments:[{id:9,name:'Management',is_primary:true}]};

test('only canonical Reception return and the named primary Front Desk role change the default workspace', () => {
  expect(landingPathForUser(frontDesk)).toBe('/reception');
  expect(landingPathForUser(cafe)).toBe('/departments?dept=6');
  expect(landingPathForUser(manager)).toBe('/');
  expect(landingPathForUser({...cafe,departments:[frontDesk.departments[0],cafe.departments[0]]})).toBe('/departments?dept=6');
  for (const untrusted of ['//evil.test','https://evil.test','/reception?x=1','/%2Freception','/reception/','/admin']) {
    expect(receptionReturn(untrusted)).toBeNull();
    expect(loginPath(untrusted)).toBe('/login');
  }
  expect(passwordChangePath('/reception')).toBe('/change-password?next=%2Freception');
  expect(loginPath('/reception',true)).toBe('/login?password=changed&next=%2Freception');
});

async function authFixture(page:Page, person:typeof frontDesk, initiallyTemporary=false) {
  let temporary=initiallyTemporary;
  let expire=false;
  const lessons=availableTrainingLessons(person.capabilities,person.departments);
  if (lessons.length) await page.addInitScript(({id,lessons})=>{
    localStorage.setItem(`ho-ops-structured-course-v2:${id}`, JSON.stringify({
      lessonId:lessons[0].id,stage:'finished',question:0,practiceRevision:2,earlierPassed:[],passed:lessons.map(l=>l.id),
    }));
  },{id:person.id,lessons});
  await page.route('**/api/**',route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/auth/login'||path==='/api/auth/me') return route.fulfill({json:{...person,must_change_password:temporary}});
    if(path==='/api/auth/change-password'){temporary=false;return route.fulfill({json:{ok:true}});}
    if(path==='/api/auth/logout')return route.fulfill({json:{ok:true}});
    if(path==='/api/reception'){
      if(expire){expire=false;return route.fulfill({status:401,json:{detail:'Session expired'}});}
      return route.fulfill({json:{
        employee:{id:person.id,name:person.name,role:person.role},read_at:new Date().toISOString(),front_desk_id:5,
        bookings:{last_update_at:null,stale:false,arrivals:null,checkouts:null},housekeeping:null,tasks:[],handover:null,can_receive:false,
      }});
    }
    if(path==='/api/owner-notices/inbox') return route.fulfill({json:{items:[],unread:0}});
    if(path==='/api/stock-requests/access') return route.fulfill({json:{enabled:false}});
    return route.fulfill({json:{departments:person.departments,items:[],groups:{},counts:{},has_more:false,unread_count:0}});
  });
  return { expire:()=>{expire=true;} };
}
async function submitLogin(page:Page) {
  await page.getByLabel('Username or email').fill('fictional-reception-login');
  await page.getByLabel('Password',{exact:true}).fill('Fictional-Pass-123!');
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
}

test('Reception shortcut returns authorized Front Desk to the same tab on login and expiry',async({page})=>{
  const source=await authFixture(page,frontDesk);
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
  const pages=page.context().pages().length;
  await submitLogin(page);
  await expect(page).toHaveURL(/\/reception$/);
  await expect(page.getByRole('heading',{name:'Reception Command Center'})).toBeVisible();
  expect(page.context().pages().length).toBe(pages);
  source.expire();
  await page.getByRole('button',{name:'Refresh Operations'}).click();
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
  await submitLogin(page);
  await expect(page).toHaveURL(/\/reception$/);
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
});

test('different department using Reception shortcut lands in its own workspace, not Reception',async({page})=>{
  await authFixture(page,cafe);
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/login\?next=%2Freception$/);
  await submitLogin(page);
  await expect(page).toHaveURL(liveMode ? /\/departments\?dept=6$/ : /\/$/);
  await expect(page.getByRole('heading',{name:'Reception Command Center'})).toHaveCount(0);
});

test('generic live sign-in defaults to primary Front Desk but training defaults to training home',async({page})=>{
  await authFixture(page,frontDesk);
  await page.goto('/login');
  await submitLogin(page);
  await expect(page).toHaveURL(liveMode ? /\/reception$/ : /\/$/);
});

test('first-login password change preserves Reception destination and requires new sign-in',async({page})=>{
  test.skip(!liveMode,'Live-build password change only; isolated training intentionally bypasses this.');
  await authFixture(page,frontDesk,true);
  await page.goto('/reception');
  await submitLogin(page);
  await expect(page).toHaveURL(/\/change-password\?next=%2Freception$/);
  await page.getByLabel('Temporary password',{exact:true}).fill('Fictional-Temp-123!');
  await page.getByLabel('New password',{exact:true}).fill('Fictional-New-456!');
  await page.getByLabel('Confirm new password',{exact:true}).fill('Fictional-New-456!');
  await page.getByRole('button',{name:'Save password'}).click();
  await expect(page).toHaveURL(/\/login\?password=changed&next=%2Freception$/);
  await submitLogin(page);
  await expect(page).toHaveURL(/\/reception$/);
});

test('an already signed-in Café employee opening the Reception link returns to their own department',async({page})=>{
  await authFixture(page,cafe);
  await page.addInitScript(user=>localStorage.setItem('cc_user',JSON.stringify(user)),cafe);
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/departments\?dept=6$/);
  await expect(page.getByRole('heading',{name:'Reception Command Center'})).toHaveCount(0);
});

test('training ignores a cached temporary-password flag for a Café profile on Reception shortcut',async({page})=>{
  test.skip(liveMode,'Live accounts must change their temporary password.');
  await authFixture(page,cafe,true);
  await page.addInitScript(user=>localStorage.setItem('cc_user',JSON.stringify({...user,must_change_password:true})),cafe);
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/departments\?dept=6$/);
  await expect(page.getByRole('heading',{name:'Reception Command Center'})).toHaveCount(0);
});
