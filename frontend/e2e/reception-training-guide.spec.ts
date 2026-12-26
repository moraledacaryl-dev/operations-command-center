import { expect, test, type Page } from '@playwright/test';

async function practiceIdentity(page: Page, department: string) {
  const user = {id:7139,role:'staff',name:'Fictional Staff',email:'reception-practice@training.invalid',is_active:true,
    departments:[{id:41,name:department,is_primary:true}],primary_department_id:41,
    capabilities:{manage_department:false,make_decisions:false}};
  await page.addInitScript(user=>{
    localStorage.setItem('cc_user',JSON.stringify(user));
    localStorage.setItem('cc_department_id','41');
  },user);
  await page.route('**/api/**',route=>route.fulfill({json:{counts:{},items:[],unread_count:0}}));
  await page.goto('/training');
  await expect(page.getByTestId('scenario-training')).toBeVisible();
  const coach=page.getByText('Welcome! Start your first lesson',{exact:true});
  if (await coach.isVisible()) {
    const close=page.getByRole('button',{name:'Hide lesson arrows',exact:true});
    if (await close.count()===1) await close.click();
  }
}

test('Front Desk quick lesson teaches only verified Reception panels, and does not change training progress', async ({page}) => {
  await practiceIdentity(page,'Front Desk');
  const guide=page.getByTestId('reception-training-guide');
  await expect(guide.locator('details')).not.toHaveAttribute('open');
  await guide.getByText('Reception Command Center: quick lesson').click();
  await expect(guide.getByText('Unavailable does not mean zero.')).toBeVisible();
  await expect(guide).toContainText('The new breakfast, physical cash and Start/End Shift recording are not active yet');
  await expect(guide.getByRole('link',{name:'Open the practice dashboard →'})).toHaveAttribute('href','/reception');
  const video=guide.locator('video');
  await expect(video).toHaveAttribute('controls','');
  await expect(video.locator('source')).toHaveAttribute('src','/training/reception/quick-tutorial.webm');
  await expect.poll(()=>video.evaluate(e=>(e as HTMLVideoElement).readyState)).toBeGreaterThan(0);
  expect(await video.evaluate(e=>(e as HTMLVideoElement).duration)).toBeGreaterThan(60);
  expect(await video.evaluate(e=>(e as HTMLVideoElement).paused)).toBe(true);
  await expect(guide.locator('img')).toHaveCount(3);
  await expect.poll(()=>guide.locator('img').evaluateAll(els=>els.every(x=>(x as HTMLImageElement).naturalWidth>0))).toBe(true);
  await guide.getByLabel('The booking-sync time',{exact:true}).check();
  await expect(guide.getByRole('status')).toContainText('Try again.');
  await guide.getByLabel('Beds24',{exact:true}).check();
  await expect(guide.getByRole('status')).toContainText('Correct.');
  await expect(page.getByRole('button',{name:'Save my results (CSV)'})).toBeDisabled();
  for (const [width,height] of [[1536,864],[768,1024]]) {
    await page.setViewportSize({width,height});
    expect(await guide.evaluate(e=>e.scrollWidth-e.clientWidth)).toBeLessThanOrEqual(1);
    if (process.env.RECEPTION_TRAINING_PREVIEW) await guide.screenshot({path:process.env.RECEPTION_TRAINING_PREVIEW+'/reception-lesson-'+width+'.png'});
  }
});

test('Other departments retain existing training without a Reception-only supplement', async ({page}) => {
  await practiceIdentity(page,'Kitchen');
  await expect(page.getByTestId('reception-training-guide')).toHaveCount(0);
  await expect(page.getByTestId('training-start-here')).toBeVisible();
});
