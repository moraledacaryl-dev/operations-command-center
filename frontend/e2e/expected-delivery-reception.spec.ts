import {expect,test,type Page} from '@playwright/test';
import {availableTrainingLessons} from '../lib/interactive-training';
const user={id:41,name:'Synthetic Reception',role:'staff',is_active:true,email:'reception@example.test',primary_department_id:1,departments:[{id:1,name:'Front Desk',is_primary:true}],capabilities:{}};
async function setup(page:Page,authorized:boolean){
 let receipt:Record<string,unknown>|null=null;
 // This workflow starts after the fictional named Reception role has completed its real assigned curriculum.
 // Required-course.spec.ts independently verifies new/incomplete trainee gating; do not alter the application.
 const lessons=availableTrainingLessons(user.capabilities,user.departments);
 const completed={lessonId:lessons[0].id,stage:'finished',question:0,practiceRevision:2,earlierPassed:[],passed:lessons.map(lesson=>lesson.id)};
 await page.addInitScript(({u,progress})=>{localStorage.setItem('cc_user',JSON.stringify(u));localStorage.setItem('cc_department_id','1');localStorage.setItem('ho-ops-structured-course-v2:'+String(u.id),JSON.stringify(progress))},{u:user,progress:completed});
 await page.route('**/api/**',async route=>{
  const path=new URL(route.request().url()).pathname;
  let data:unknown=[];let status=200;
  if(path==='/api/auth/me')data=user;
  else if(path==='/api/meta')data={departments:user.departments,users:[user]};
  else if(path==='/api/dashboard')data={counts:{approve:0,fixes:0},approvals:[],previous_shift:[]};
  else if(path==='/api/my-work')data={groups:{overdue:[],today:[],upcoming:[],waiting:[]}};
  else if(path==='/api/notifications')data={items:[],unread_count:0,has_more:false,next_cursor:null};
  else if(path==='/api/delivery-receiver-me'){status=authorized?200:403;data=authorized?{operations_user_id:41}:{detail:'Not authorized'};}
  else if(path==='/api/expected-deliveries') {status=authorized?200:403;data=authorized?[{receiver_context:'41:7',id:'delivery-1',revision:1,destination:'Housekeeping',status:'expected',lines:[{id:'line-1',item_name:'Soap',unit:'PC',expected_quantity:'3.0000',remaining_quantity:'3.0000'}]}]:{detail:'Not authorized'};}
  else if(path==='/api/expected-deliveries/delivery-1/receipt') {receipt=route.request().postDataJSON();status=201;data={receipt_id:'received-1',status:'receipt_recorded',parcel_reference:'parcel-1'};}
  else if(path.endsWith('/page'))data={items:[],has_more:false,next_cursor:null};
  await route.fulfill({status,json:data});
 });
 return ()=>receipt;
}

test('assigned Reception delivery from Today, exact actual quantity, mobile and tablet',async({page})=>{
 const sent=await setup(page,true);await page.setViewportSize({width:1024,height:768});await page.goto('/');
 await expect(page.getByTestId('required-training-course')).toHaveCount(0);
 await page.getByRole('navigation',{name:'Main navigation'}).getByRole('link',{name:'Expected deliveries'}).click();
 await expect(page.locator('.ops-breadcrumb')).toContainText('Expected deliveries');
 await page.getByRole('button',{name:'Check delivery'}).click();await expect(page.getByText('Soap · Expected: 3 pcs')).toBeVisible();
 await expect(page.locator('body')).not.toContainText(/Unit cost|Payment evidence|Payment reference/);
 for(const width of [1024,768,390,320]){await page.setViewportSize({width,height:900});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2)).toBe(true);}
 await page.getByLabel('Parcel / delivery reference').fill('parcel-1');await page.getByLabel('Accepted',{exact:true}).fill('2');await page.getByLabel('Rejected',{exact:true}).fill('1');await page.getByLabel('Reason for rejection').fill('Damaged');await page.getByRole('button',{name:'Confirm received'}).click();
 await expect(page.getByText('Confirmed. Accepted items have been recorded.',{exact:true})).toBeVisible();expect(sent()).toMatchObject({revision:1,parcel_reference:'parcel-1',lines:[{line_id:'line-1',accepted:'2',rejected:'1',rejection_reason:'Damaged'}]});expect(sent()).not.toHaveProperty('receiver_id');expect(sent()).not.toHaveProperty('unit_cost');
});
test('non-granted Reception does not get delivery navigation',async({page})=>{await setup(page,false);await page.goto('/');await expect(page.getByRole('heading',{name:'Today'})).toBeVisible();await expect(page.getByTestId('required-training-course')).toHaveCount(0);await expect(page.getByRole('navigation',{name:'Main navigation'}).getByRole('link',{name:'Expected deliveries'})).toHaveCount(0);await page.goto('/expected-deliveries');await expect(page.getByText('Not authorized',{exact:true})).toBeVisible();});

for(const cod of [false,true]){
 test((cod?'COD':'Parcel')+' retries the same named submission after reload',async({page})=>{
  await setup(page,true);
  const calls:{actor:string,body:Record<string,unknown>}[]=[];
  await page.route('**/api/expected-deliveries',route=>route.fulfill({json:[{
   receiver_context:'41:7',id:'delivery-1',revision:1,destination:'Housekeeping',status:'expected',
   lines:[{id:'line-1',item_name:'Soap',unit:'PC',expected_quantity:'3',remaining_quantity:'3'}],
   ...(cod?{cod_amount_due:'25',cod_payment_reported:false}:{})
  }]}));
  await page.route('**/api/expected-deliveries/delivery-1/*',async route=>{
   calls.push({actor:route.request().headers()['x-delivery-actor'],body:route.request().postDataJSON()});
   await route.fulfill(calls.length===1?{status:503,json:{detail:'Unknown'}}:{status:201,json:{status:'recorded'}});
  });
  async function submit(value:string){
   if(cod){
    await page.getByRole('button',{name:'Record COD payment'}).click();
    await page.getByLabel('Actual amount paid').fill('25');
    await page.getByLabel('Receipt / payment evidence').fill(value);
    await page.getByRole('button',{name:'Record actual payment'}).click();
   }else{
    await page.getByRole('button',{name:'Check delivery'}).click();
    await page.getByLabel('Parcel / delivery reference').fill(value);
    await page.getByLabel('Accepted',{exact:true}).fill('2');
    await page.getByRole('button',{name:'Confirm received'}).click();
   }
  }
  await page.goto('/expected-deliveries');
  await submit('fictional-proof');
  await expect(page.locator('.delivery-desk [role=alert]')).toBeVisible();
  expect(await page.evaluate(()=>JSON.stringify(sessionStorage))).not.toContain('fictional-proof');
  await page.reload();
  await submit('changed-proof');
  await expect(page.getByText(/Retry with the original values/)).toBeVisible();
  expect(calls).toHaveLength(1);
  await page.reload();
  await submit('fictional-proof');
  await expect(page.locator('.delivery-desk [role=status]')).toBeVisible();
  expect(calls).toHaveLength(2);
  expect(calls[0].actor).toBe('41:7');
  expect(calls[0].body.idempotency_key).toBeTruthy();
  expect(calls[1]).toEqual(calls[0]);
 });
}
