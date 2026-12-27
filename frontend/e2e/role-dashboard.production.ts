import { expect, test, type Page } from '@playwright/test';
import type { ReceptionSnapshot } from '../lib/reception';
import fs from 'node:fs';

async function screenshot(page:Page,name:string) {
  const dir=process.env.ROLE_DASHBOARD_SCREENSHOTS;
  if(!dir)return;
  fs.mkdirSync(dir,{recursive:true});
  await page.evaluate(async()=>{await document.fonts.ready; await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));});
  await page.screenshot({path:`${dir}/${name}.png`,animations:'disabled'});
}

type Department = {id:number;name:string;is_primary:boolean};
const kitchen: Department = { id: 11, name: 'Kitchen', is_primary: true };
const cafe: Department = { id: 12, name: 'Café', is_primary: false };
const frontDesk: Department = { id: 13, name: 'Front Desk', is_primary: true };
const housekeeping: Department = { id: 14, name: 'Housekeeping', is_primary: true };
const bar: Department = { id: 15, name: 'Bar', is_primary: true };
const security: Department = { id: 16, name: 'Security', is_primary: true };
const maintenance: Department = { id: 17, name: 'Maintenance', is_primary: true };

type Options = {role?:string;name?:string;capabilities?:Record<string,boolean>;stock?:boolean;delivery?:boolean;mustChange?:boolean};
async function useNamedStaff(page: Page, departments: Department[], selected: number, options: Options = {}) {
  const user = { id: 91, name: options.name || 'Fictional Staff', role: options.role || 'staff', is_active: true,
    primary_department_id: departments[0]?.id, departments, capabilities: options.capabilities || {}, must_change_password: options.mustChange || false };
  const requested: number[] = [];
  const writes: string[] = [];
  await page.addInitScript(({user, selected}) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    if (localStorage.getItem('cc_department_id') === null) localStorage.setItem('cc_department_id', String(selected));
  }, {user, selected});
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() !== 'GET') { writes.push(path); return route.fulfill({status:403,json:{detail:'Synthetic fixture prohibits writes'}}); }
    const match = path.match(/^\/api\/departments\/(\d+)\/workspace$/);
    if (match) {
      const id = Number(match[1]);
      requested.push(id);
      const department = departments.find(d => d.id === id);
      if (!department) return route.fulfill({ status: 403, json: {detail: 'Access denied'} });
      return route.fulfill({json: {department, people: [], tasks: [], requests: [], projects: [], routines: [], shift: [], talk: [], docs: [], aggregate_counts: {}}});
    }
    if (path === '/api/auth/me') return route.fulfill({json: user});
    if (path === '/api/my-work') return route.fulfill({json: {user, groups: {overdue: [],today: [],upcoming: [],waiting: [],recently_completed: []}}});
    if (path === '/api/staff-supply-purchases') return route.fulfill({json:[]});
    if (path === '/api/stock-requests/access') return route.fulfill({json: {enabled:Boolean(options.stock)}});
    if (path === '/api/delivery-receiver-me') return route.fulfill(options.delivery ? {json:{operations_user_id:user.id}} : {status:403,json:{detail:'Access denied'}});
    if (path === '/api/notifications') return route.fulfill({json:{items: [],unread_count:0,has_more:false}});
    if (path === '/api/meta') return route.fulfill({json: {departments,users:[]}});
    if (path === '/api/reception') return route.fulfill({status:403,json:{detail:'Access denied'}});
    return route.fulfill({json:{items:[], departments, unread_count:0,has_more:false}});
  });
  return {requested,writes,user};
}

const menu = (page:Page) => page.getByRole('navigation',{name:'Main navigation'});
const dashboard = (page:Page) => menu(page).getByRole('link',{name:'Dashboard',exact:true});
const selector = (page:Page) => page.getByRole('combobox',{name:'Workspace',exact:true});
const expectNoOverflow = async (page:Page,width:number,height:number) => {
  await page.setViewportSize({width,height});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
};

const legacyBase = ['/', '/my-work', '/staff-supply-purchases', '/staff-guide', '/owner-notices',
  '/review', '/tasks', '/projects', '/requests', '/fixes', '/guests', '/rooms', '/shift',
  '/departments', '/approvals', '/notifications', '/history'];
const legacyApps = ['https://staff.hiddenoasis.app','https://pos.hiddenoasis.app','https://accounting.hiddenoasis.app'];
async function expectMenuRoutes(page:Page,expected:string[]) {
  await expect.poll(async()=>{
    const appSources=await menu(page).locator('a[href]').evaluateAll(links => links.map(node=>node.getAttribute('href')!));
    return [...new Set(appSources)].sort();
  },{timeout:10000}).toEqual([...new Set([...expected,...legacyApps])].sort());
}

test('Kitchen retains Today and all existing routes even with an unassigned stale selection', async ({page}) => {
  const data = await useNamedStaff(page, [kitchen], 999);
  await page.goto('/account');
  await expect(dashboard(page)).toHaveAttribute('href','/departments?dept=11');
  await expect(menu(page).getByRole('link',{name:'Today',exact:true})).toHaveAttribute('href','/');
  await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
  await expectMenuRoutes(page,[...legacyBase,'/departments?dept=11']);
  await dashboard(page).click();
  await expect(page).toHaveURL(/\/departments\?dept=11$/);
  await expect(page.getByRole('heading',{name:'Kitchen',exact:true})).toBeVisible();
  expect(data.requested.every(id=>id===11)).toBe(true);
  await expect(dashboard(page)).toHaveAttribute('aria-current','page');
  await menu(page).getByRole('link',{name:'Today',exact:true}).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(dashboard(page)).toHaveAttribute('href','/departments?dept=11');
  expect(data.writes).toEqual([]);
});

test('Kitchen and Café dual-role users switch only their authorized workspaces', async ({page}) => {
  const data=await useNamedStaff(page, [kitchen,cafe], 11,{stock:true});
  await page.goto('/departments?dept=11');
  await expect(dashboard(page)).toHaveAttribute('href','/departments?dept=11');
  await expect(selector(page)).toBeVisible();
  await expect(selector(page).locator('option')).toHaveCount(2);
  await expect(selector(page).locator('option')).toHaveText(['Kitchen','Café']);
  await expectMenuRoutes(page,[...legacyBase,'/departments?dept=11','/departments?dept=12','/stock-requests']);
  await selector(page).focus();
  await expect(selector(page)).toBeFocused();
  await selector(page).selectOption('12');
  await expect(page).toHaveURL(/\/departments\?dept=12$/);
  await expect(page.getByRole('heading',{name:'Café',exact:true})).toBeVisible();
  await expect(dashboard(page)).toHaveAttribute('href','/departments?dept=12');
  await expectMenuRoutes(page,[...legacyBase,'/departments?dept=11','/departments?dept=12','/stock-requests']);
  expect(data.requested.every(id=>id===11||id===12)).toBe(true);
  expect(data.writes).toEqual([]);
  await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
});

test('Front Desk retains the full-screen Dashboard, Today, delivery and canonical Inventory request', async ({page}) => {
  await useNamedStaff(page,[frontDesk],13,{stock:true,delivery:true});
  await page.goto('/account');
  await expect(dashboard(page)).toHaveAttribute('href','/reception');
  await expect(menu(page).getByRole('link',{name:'Today',exact:true})).toHaveAttribute('href','/');
  await expect(menu(page).getByRole('link',{name:'Request stock',exact:true})).toHaveAttribute('href','/stock-requests');
  await expect(menu(page).getByRole('link',{name:'Expected deliveries',exact:true})).toHaveAttribute('href','/expected-deliveries');
  await expectMenuRoutes(page,[...legacyBase,'/reception','/housekeeping','/stock-requests','/expected-deliveries']);
});

for (const department of [housekeeping,bar,security,maintenance,cafe]) {
  test(`${department.name} retains its existing menu routes and does not gain Reception`, async ({page}) => {
    await useNamedStaff(page,[department],department.id,{stock:department.name==='Housekeeping'||department.name==='Bar'});
    await page.goto('/account');
    await expect(dashboard(page)).toHaveAttribute('href',`/departments?dept=${department.id}`);
    await expect(menu(page).getByRole('link',{name:'Today',exact:true})).toHaveAttribute('href','/');
    await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
    const expected=[...legacyBase,`/departments?dept=${department.id}`];
    if (department.name==='Housekeeping') expected.push('/housekeeping','/stock-requests');
    if (department.name==='Bar') expected.push('/bar','/stock-requests');
    if (department.name==='Bar'||department.name==='Housekeeping') await expect(menu(page).getByRole('link',{name:'Request stock',exact:true})).toBeVisible();
    await expectMenuRoutes(page,expected);
  });
}

test('Owner preserves all existing authorized Administration, Marketing, and Front Desk routes', async ({page}) => {
  await useNamedStaff(page,[frontDesk],13,{role:'owner',capabilities:{view_all_operations:true,manage_accounts:true,manage_approvals:true,view_system_health:true}});
  await page.goto('/account');
  await expect(dashboard(page)).toHaveAttribute('href','/');
  await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveAttribute('href','/reception');
  await expectMenuRoutes(page,[...legacyBase,'/reception','/housekeeping','/bar','/posts','/posts/editor',
    '/admin/appearance','/admin/delivery-access','/admin/users','/admin/approve','/admin/health']);
});

test('Manager retains existing department and owner-restricted capability boundaries', async ({page}) => {
  await useNamedStaff(page,[kitchen],11,{role:'manager',capabilities:{view_all_operations:true,manage_approvals:true}});
  await page.goto('/account');
  await expect(dashboard(page)).toHaveAttribute('href','/');
  await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveAttribute('href','/reception');
  await expectMenuRoutes(page,[...legacyBase,'/reception','/housekeeping','/bar','/departments?dept=11','/posts','/posts/editor','/admin/approve']);
});

test('No department leaves the existing Today dashboard and no assigned role grant', async ({page}) => {
  await useNamedStaff(page,[],999);
  await page.goto('/account');
  await expect(dashboard(page)).toHaveAttribute('href','/');
  await expect(menu(page).getByRole('link',{name:'Front Desk',exact:true})).toHaveCount(0);
  await expectMenuRoutes(page,legacyBase);
});

test('A denied direct Reception link returns to Kitchen without revealing guest data', async ({page}) => {
  const data=await useNamedStaff(page,[kitchen],11);
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/departments\?dept=11$/);
  await expect(page.getByRole('heading',{name:'Kitchen',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Rooms & Guests',exact:true})).toHaveCount(0);
  expect(data.requested.every(id=>id===11)).toBe(true);
});

test('First password change still prevents opening Reception and retains the deep-link intent', async ({page}) => {
  await useNamedStaff(page,[frontDesk],13,{mustChange:true});
  await page.goto('/reception');
  await expect(page).toHaveURL(/\/change-password\?next=%2Freception$/);
  await expect(page.getByRole('heading',{name:'Rooms & Guests',exact:true})).toHaveCount(0);
});

test('Workspace switch cancel preserves unsaved supply purchase input and the active role',async({page})=>{
  const data=await useNamedStaff(page,[kitchen,cafe],11);
  await page.goto('/staff-supply-purchases');
  const description=page.getByLabel('Items purchased and quantity');
  const amount=page.getByLabel('Actual total (PHP)');
  const receipt=page.getByLabel('Receipt / payment evidence reference');
  await description.fill('Fictional supply 3 pieces');
  await amount.fill('9999999.99');
  await receipt.fill('FICTIONAL-RECEIPT');
  let message='';
  page.once('dialog',async d=>{message=d.message();await d.dismiss()});
  await selector(page).selectOption('12');
  expect(message).toContain('Unsaved changes');
  await expect(selector(page)).toHaveValue('11');
  await expect(page).toHaveURL(/\/staff-supply-purchases$/);
  await expect(description).toHaveValue('Fictional supply 3 pieces');
  await expect(amount).toHaveValue('9999999.99');
  await expect(receipt).toHaveValue('FICTIONAL-RECEIPT');
  expect(data.writes).toEqual([]);
  page.once('dialog',d=>d.accept());
  await selector(page).selectOption('12');
  await expect(page).toHaveURL(/\/departments\?dept=12$/);
  await expect(dashboard(page)).toHaveAttribute('href','/departments?dept=12');
  expect(data.writes).toEqual([]);
});

test('Workspace switch cancel retains a task that has not been submitted',async({page})=>{
  const data=await useNamedStaff(page,[kitchen,cafe],11,{capabilities:{manage_department:true}});
  await page.goto('/tasks');
  await page.getByTestId('create-task').click();
  await page.getByLabel('Task title',{exact:true}).fill('Fictional unsaved task');
  let dismissed=false;
  page.once('dialog',async d=>{dismissed=true;await d.dismiss()});
  await selector(page).selectOption('12');
  expect(dismissed).toBe(true);
  await expect(page).toHaveURL(/\/tasks$/);
  await expect(page.getByLabel('Task title',{exact:true})).toHaveValue('Fictional unsaved task');
  await expect(selector(page)).toHaveValue('11');
  expect(data.writes).toEqual([]);
});

test('Long named identity and department fit both desktop scales, tablet and mobile navigation',async({page})=>{
  const longDept={...kitchen,name:'Fictional Extremely Long Department Name With An UnbrokenLabelForViewportRegressionTesting'};
  const longName='Fictional Employee With Several Long Family Names For Layout Verification';
  await useNamedStaff(page,[longDept,cafe],11,{name:longName});
  await page.goto('/departments?dept=11');
  await expect(page.getByRole('heading',{name:longDept.name,exact:true})).toBeVisible();
  const sidebar=page.locator('#mobile-sidebar');
  const assertNavLabelContained=async(locator:ReturnType<Page['locator']>,width:number)=>{
    await expect(locator).toBeVisible();
    await expect.poll(()=>locator.evaluate((node,viewport)=>{
      const label=node.querySelector('.ops-nav-copy') || node;
      const bounds=node.getBoundingClientRect();
      const range=document.createRange(); range.selectNodeContents(label);
      const rects=Array.from(range.getClientRects());
      return rects.length>0 && rects.every(r=>r.left>=Math.max(0,bounds.left)-1 && r.right<=Math.min(viewport,bounds.right)+1 && r.width>0);
    },width)).toBe(true);
  };
  for(const [width,height] of [[1920,1080],[1536,864],[1024,768]]) {
    await expectNoOverflow(page,width,height);
    await expect.poll(()=>sidebar.evaluate(el=>Math.round(el.getBoundingClientRect().left))).toBe(0);
    await expect(selector(page)).toHaveAttribute('title',longDept.name);
    for(const name of ['Dashboard','Today','My Work']) await assertNavLabelContained(menu(page).getByRole('link',{name,exact:true}),width);
    await screenshot(page,`role-workspace-${width}x${height}`);
  }
  for(const [width,height] of [[768,1024],[390,844]]) {
    await expectNoOverflow(page,width,height);
    // A hidden sidebar can still have a partial rectangle during its slide
    // transition. Do not capture or certify until the entire rail is offscreen.
    await expect.poll(()=>sidebar.evaluate(el=>{const r=el.getBoundingClientRect();return r.right<=1&&getComputedStyle(el).visibility==='hidden';})).toBe(true);
    const quick=page.getByRole('navigation',{name:'Quick navigation'});
    for(const name of ['Dashboard','My Work']) await assertNavLabelContained(quick.getByRole('link',{name,exact:true}),width);
    await screenshot(page,`role-workspace-${width}x${height}`);
    const more=quick.getByRole('button',{name:'Open all navigation'});
    await more.focus(); await more.press('Enter');
    // Test real transition completion before capturing or looking at text.
    await expect.poll(()=>sidebar.evaluate((el,viewport)=>{const r=el.getBoundingClientRect();return Math.abs(r.left)<=1&&r.right<=viewport+1&&getComputedStyle(el).visibility==='visible';},width)).toBe(true);
    for(const name of ['Dashboard','Today','My Work']) await assertNavLabelContained(menu(page).getByRole('link',{name,exact:true}),width);
    await expect(selector(page)).toBeVisible();
    await expect(selector(page)).toHaveAttribute('title',longDept.name);
    await expect(selector(page).locator('option:checked')).toHaveText(longDept.name);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await screenshot(page,`role-mobile-menu-${width}x${height}`);
    await page.keyboard.press('Escape');
    await expect.poll(()=>sidebar.evaluate(el=>el.getBoundingClientRect().right<=1&&getComputedStyle(el).visibility==='hidden')).toBe(true);
  }
});

test('Reception stress: long guest and room names, precise peso, unavailable values, verified links, safe refresh',async({page})=>{
  const employeeName='Fictional Reception Employee With Several Very Long Family Names and Middle Names';
  const guestName='Fictional Long Guest Name With Several Family Names UnbrokenGuestNameForViewportRegression';
  const roomName='Fictional Long Room Assignment UnbrokenRoomLabelForViewportRegression';
  await useNamedStaff(page,[frontDesk],13,{name:employeeName});
  await page.clock.setFixedTime(new Date('2026-12-22T00:42:00Z'));
  const stamp='2026-12-22T00:41:58Z';
  let snapshot:ReceptionSnapshot={
    employee:{id:91,name:employeeName,role:'staff'},
    read_at:stamp,front_desk_id:13,
    bookings:{last_update_at:stamp,stale:false,arrivals:1,checkouts:1},
    housekeeping:{needs_cleaning:2,cleaning:1,for_inspection:1,cleared:3},
    tasks:[{id:43,title:'Fictional task with a very long title for viewport testing and no actual data'}],
    handover:{title:'Fictional handover',created_at:'2026-12-21T14:45:00Z'},
    can_receive:false,
    booking_mirror_list:{coverage:'partial_booking_mirror',complete_manifest_verified:false,business_date:'2026-12-22',fetched_at:stamp,rows:[
      {guest_name:guestName,room_name:roomName,unit_name:null,arrival:'2026-12-22',departure:'2026-12-23',schedule:'arrival',guest_count:2,mirrored_at:stamp,mirrored_balance_php:null,accounting_booking_ref:'FICTIONAL-BOOKING',accounting_status:'checked_in',accounting_folio_balance_php:'9999999.99',beds24_booking_id:'987654321'},
      {guest_name:'Fictional fallback guest with a long name',room_name:null,unit_name:null,arrival:'2026-12-21',departure:'2026-12-22',schedule:'checkout',guest_count:null,mirrored_at:stamp,mirrored_balance_php:null,accounting_folio_balance_php:null,beds24_booking_id:'987654321&bad=1'},
    ]},
    accounting_drawer_summary:{business_date:'2026-12-22',currency:'PHP',opening_ledger:'9999999.9900',money_in:'2000000.0000',money_out:'1000000.0000',transfer_in:'0.0000',transfer_out:'0.0000',expected_cash:'10999999.9900',reconciliation_status:'closed',counted_cash:'1000000.0000',variance:'-9999999.9900',source_updated_at:null,fetched_at:stamp,retrieved_at:stamp},
  };
  await page.route('**/api/reception',route=>route.fulfill({json:snapshot}));
  await page.route('**/api/owner-notices/inbox',route=>route.fulfill({json:{unread:1,items:[{id:9,title:'Fictional owner notice with a long title',message:'Fictional message',status:'Active',expires_at:'2099-12-22T16:00:00Z',urgent:false,due_on:null,checklist:[],seen_at:null,completed_at:null}]}}));
  await page.setViewportSize({width:1920,height:1080});
  await page.goto('/reception');
  await expect(page.getByText(employeeName,{exact:true})).toBeVisible();
  // Production baseline keeps all three source shortcuts off; the separate
  // shortcut-browser workflow verifies exact enabled URLs with fictional fixtures.
  for (const [heading, label] of [['Breakfast','Open POS'],['Live Departments','Open POS'],['Daily Transactions','Open Accounting']]) {
    const panel=page.locator('section').filter({has:page.getByRole('heading',{name:heading,exact:true})});
    await expect(panel.getByRole('link',{name:label,exact:true})).toHaveCount(0);
  }
  await expect(page.getByText('₱9,999,999.99 / ₱10,999,999.99',{exact:true})).toBeVisible();
  await expect(page.getByText('₱1,000,000.00 / −₱9,999,999.99',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:/From the Owner.*1 unread/})).toBeVisible();
  for(const [width,height] of [[1920,1080],[1536,864]]) {
    await expectNoOverflow(page,width,height);
    const sizes=await page.evaluate(()=>{const names=['Rooms & Guests','My Shift','Breakfast','Daily Transactions','Live Departments','Staff On Duty'];const cards=Array.from(document.querySelectorAll('section')).filter(s=>names.includes(s.querySelector('h2')?.textContent?.trim()||''));return {height:document.documentElement.scrollHeight,cards:cards.map(s=>({name:s.querySelector('h2')?.textContent,overflow:s.scrollHeight-s.clientHeight,bottom:s.getBoundingClientRect().bottom}))}});
    expect(sizes.height,JSON.stringify(sizes)).toBeLessThanOrEqual(height);
    expect(sizes.cards).toHaveLength(6);
    for(const card of sizes.cards){expect(card.overflow,card.name).toBeLessThanOrEqual(1);expect(card.bottom,card.name).toBeLessThanOrEqual(height);}
    const cash = page.locator('section').filter({has:page.getByRole('heading',{name:'Daily Transactions',exact:true})});
    for (const amount of ['₱9,999,999.99 / ₱10,999,999.99','₱1,000,000.00 / −₱9,999,999.99']) {
      const full = cash.getByText(amount,{exact:true});
      await expect(full).toBeVisible();
      const readable = await full.evaluate(value=>{
        const row=value.closest('dd') ?? value;
        const range=document.createRange();range.selectNodeContents(value);
        const bounds=row.getBoundingClientRect();
        return Array.from(range.getClientRects()).every(rect=>rect.left>=bounds.left-1&&rect.right<=bounds.right+1&&rect.bottom<=bounds.bottom+1)&&getComputedStyle(row).textOverflow!=='ellipsis';
      });
      expect(readable,amount+' at '+width+'×'+height).toBe(true);
    }
    await screenshot(page,`reception-stress-${width}x${height}`);
    await page.getByRole('button',{name:'View known rooms & guests (2)'}).click();
    const booking=page.getByRole('link',{name:`Open Beds24 booking for ${guestName}`});
    await expect(booking).toHaveAttribute('href','https://beds24.com/control2.php?ajax=bookedit&id=987654321&tab=1');
    await expect(booking).toHaveAttribute('rel','noopener noreferrer');
    await expect(page.getByRole('link',{name:'Find booking in Beds24 (new tab)'})).toHaveAttribute('href','https://beds24.com/control3.php?pagetype=bookingslist');
    await expect(page.getByRole('heading',{name:roomName,exact:true})).toBeVisible();
    await expect(page.getByText('Accounting folio balance: ₱9,999,999.99',{exact:true})).toBeVisible();
    await expect(page.getByText('Accounting folio balance unavailable',{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    const drawer=page.getByRole('dialog',{name:"Today's known room bookings"});
    const dimensions=await drawer.evaluate(node=>({scroll:node.scrollWidth,width:node.clientWidth}));
    expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width+1);
    await screenshot(page,`reception-booking-drawer-${width}x${height}`);
    await page.getByRole('button',{name:'Close details',exact:true}).click();
  }
  snapshot={...snapshot,booking_mirror_list:null,accounting_drawer_summary:null,bookings:{last_update_at:null,stale:true,arrivals:null,checkouts:null}};
  await page.getByRole('button',{name:/Refresh/}).click();
  await expect(page.getByRole('button',{name:'View known rooms & guests (2)'})).toHaveCount(0);
  await expect(page.getByText('₱9,999,999.99 / ₱10,999,999.99',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Rooms & Guests',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Daily Transactions',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(1536);
});
