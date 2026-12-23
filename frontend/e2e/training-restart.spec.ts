import {expect,test} from '@playwright/test';

test('restart returns this login to orientation and keeps another learner untouched',async({page})=>{
  const user={id:99,name:'Restart learner',role:'staff',is_active:true,departments:[{id:41,name:'Front Desk',is_primary:true}],primary_department_id:41,capabilities:{}};
  await page.addInitScript(user=>{
    localStorage.setItem('cc_user',JSON.stringify(user));
    if(!localStorage.getItem('restart-test-seeded')){
      localStorage.setItem('restart-test-seeded','yes');
      localStorage.setItem('ho-ops-structured-course-v2:99',JSON.stringify({lessonId:'orientation',stage:'finished',question:0,passed:['orientation','staff-handover','staff-rooms','staff-my-work'],practiceRevision:2}));
      localStorage.setItem('ho-ops-structured-course-v2:991','{"other":true}');
    }
  },user);
  await page.route('**/api/**',route=>route.fulfill(route.request().url().includes('/training-transfer/')?{status:404,json:{detail:'Hosted preview'}}:{status:200,json:{items:[],counts:{},unread_count:0}}));
  await page.goto('/training');
  await page.getByText('Learning tools and trainer review',{exact:true}).click();
  await page.getByRole('button',{name:'Start over from the beginning',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Restart all my training',exact:true});
  await dialog.getByRole('button',{name:'Keep my progress',exact:true}).click();
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('ho-ops-structured-course-v2:99')!).stage)).toBe('finished');
  await page.getByRole('button',{name:'Start over from the beginning',exact:true}).click();
  await dialog.getByLabel('Type RESTART to confirm',{exact:true}).fill('RESTART');
  await dialog.getByRole('button',{name:'Restart my training',exact:true}).click();
  await expect(page.getByTestId('required-training-course')).toBeVisible();
  const saved=await page.evaluate(()=>({course:JSON.parse(localStorage.getItem('ho-ops-structured-course-v2:99')!),other:localStorage.getItem('ho-ops-structured-course-v2:991'),user:JSON.parse(localStorage.getItem('cc_user')!)}));
  expect(saved.course.passed).toEqual([]);expect(saved.course.lessonId).toBe('orientation');
  expect(saved.other).toBe('{"other":true}');expect(saved.user.id).toBe(99);
  // The reset remains available during the required first lesson as well.
  await page.getByTestId('required-training-course').getByRole('button',{name:'Start over from the beginning',exact:true}).click();
  await dialog.getByLabel('Type RESTART to confirm',{exact:true}).fill('NO');
  await expect(dialog.getByRole('button',{name:'Restart my training',exact:true})).toBeDisabled();
  await page.keyboard.press('Escape');await expect(dialog).not.toBeVisible();
  await expect(page.getByTestId('required-training-course')).toBeVisible();
});
