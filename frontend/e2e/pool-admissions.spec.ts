import { expect, test, type Page } from '@playwright/test';
const security = {id:91,name:'Fictional guard',role:'staff',is_active:true,primary_department_id:4,departments:[{id:4,name:'Security',is_primary:true}],capabilities:{}};
const owner = {...security,id:92,name:'Fictional owner',role:'owner'};
const key = '2026-12-28:day';
const counts = () => ({chargeable_adult:0,chargeable_child:0,other_chargeable:0,included_guest:0,complimentary:0,reentry:0,non_chargeable_visitor:0,unknown:0});

async function fixture(page:Page, isOwner=false, role:'staff'|'lead'|'supervisor'='staff', side:'security'|'reception'='security') {
  const user = isOwner ? owner : {...security,role, name:side==='security'?'Fictional guard':'Fictional receptionist',
    departments:[{id:4,name:side==='security'?'Security':'Front Desk',is_primary:true}]};
  await page.addInitScript(person => {
    if (!localStorage.getItem('cc_user')) localStorage.setItem('cc_user',JSON.stringify(person));
  }, user);
  const tally = counts();
  let revision = 0, fail = true;
  const calls:string[] = [];
  const seen = new Set<string>();
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    if(url.pathname === '/api/auth/me') return route.fulfill({json:user});
    if(url.pathname === '/api/pool-admissions') {
      expect(url.searchParams.get('expected_account_id')).toBe(String(user.id));
      if(isOwner) return route.fulfill({json:{name:user.name,account_id:user.id,role:'owner',business_date:'2026-12-28'}});
      return route.fulfill({json:{name:user.name,account_id:user.id,role:side,windows:[{
        window:key,business_date:'2026-12-28',side,revision,submitted:false,counts:tally,
        can_count:true,can_submit:false,starts_at:'2026-12-28T00:00:00Z',ends_at:'2026-12-28T12:00:00Z',
      }]}});
    }
    if(url.pathname === '/api/pool-admissions/review') {
      expect(isOwner).toBe(true);
      return route.fulfill({json:{name:user.name,business_date:'2026-12-28',windows:[{
        window:key,status:'review_required',business_date:'2026-12-28',independent:true,
        security_submitted:true,reception_submitted:true,security_revision:2,reception_revision:2,
        security_original:{...counts(),chargeable_adult:4},reception_original:{...counts(),chargeable_adult:2},
        security_corrected:{...counts(),chargeable_adult:4},reception_corrected:{...counts(),chargeable_adult:2},
        count_difference:{...counts(),chargeable_adult:2},payment_unavailable_reason:'No verified pool receipt source.',
        payment_evidence:null,security_minus_paid:null,reception_minus_paid:null,history:[],
      }]}});
    }
    if(url.pathname.endsWith('/events')){
      const payload=route.request().postDataJSON();
      expect(payload.expected_account_id).toBe(user.id);
      expect(payload.category).toBe('chargeable_adult');
      calls.push(payload.request_id);
      if(!seen.has(payload.request_id)){seen.add(payload.request_id);tally.chargeable_adult+=payload.delta;revision++;}
      if(fail){fail=false;return route.abort();}
      return route.fulfill({json:{counts:tally,revision}});
    }
    return route.fulfill({json:{items:[],departments:user.departments,groups:{},counts:{}}});
  });
  return calls;
}

test('staff sees one blind counter and an uncertain write retries the original UUID',async({page})=>{
  const calls=await fixture(page);
  await page.setViewportSize({width:1536,height:864});
  await page.goto('/pool-admissions');
  await expect(page.getByRole('heading',{name:'Pool Count'})).toBeVisible();
  const adults=page.getByRole('button',{name:/^Adult\s/});
  await expect(adults).toBeEnabled();
  await expect(page.getByText(/Payments unavailable|Confirmed net cash|Owner review/)).toHaveCount(0);
  await page.getByRole('spinbutton',{name:'Group size'}).fill('3');
  await adults.click();
  await expect(page.getByRole('button',{name:'Retry same entry'})).toBeVisible();
  await page.getByRole('button',{name:'Retry same entry'}).click();
  await expect(adults).toContainText('3');
  expect(calls).toHaveLength(2);
  expect(calls[0]).toBe(calls[1]);
  await page.evaluate(()=>{
    const replacement={id:93, name:'Different staff', role:'staff'};
    localStorage.setItem('cc_user',JSON.stringify(replacement));
    window.dispatchEvent(new StorageEvent('storage',{key:'cc_user',newValue:JSON.stringify(replacement)}));
  });
  await expect(page.getByText('Account changed. Reopen Pool Count under your own login.')).toBeVisible();
  await expect(adults).toHaveCount(0);
  expect(calls).toHaveLength(2);
});

test('owner comparison reports payment evidence unavailable, not zero, and fits phone',async({page})=>{
  await fixture(page,true);
  await page.setViewportSize({width:390,height:844});
  await page.goto('/pool-admissions');
  await expect(page.getByText('Payments unavailable:',{exact:false})).toBeVisible();
  const adult=page.getByRole('row').filter({has:page.getByRole('rowheader',{name:'Adult',exact:true})}).first();
  await expect(adult).toContainText('4');
  await expect(adult).toContainText('2');
  await expect(adult).toContainText('—');
  await expect(page.getByText('Confirmed net cash',{exact:false})).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});


for (const [role, side] of [['lead','security'], ['lead','reception'], ['supervisor','reception']] as const) {
  test(`reviewed ${role} in ${side} opens the same blind staff entry`, async({page})=>{
    await fixture(page,false,role,side);
    await page.goto('/pool-admissions');
    await expect(page.getByRole('heading',{name:'Pool Count'})).toBeVisible();
    await expect(page.getByRole('button',{name:/^Adult\s/})).toBeEnabled();
    await expect(page.getByRole('region',{name:'Independent count'})).toHaveCount(1);
    await expect(page.getByText(side==='security'?'Count each actual first entry; classify re-entry separately.':'Count admissions issued at Reception; enter payments in the existing payment form once.')).toBeVisible();
    await expect(page.getByText(/Payments unavailable|Confirmed net cash|Owner review/)).toHaveCount(0);
  });
}
