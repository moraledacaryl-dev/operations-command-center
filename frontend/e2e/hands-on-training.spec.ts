import { expect, test } from '@playwright/test';

type FictionalRole = 'staff' | 'manager';

async function signInToFictionalWorkspace(page: import('@playwright/test').Page, role: FictionalRole) {
  const user = {
    id: role === 'staff' ? 7101 : 7102,
    name: role === 'staff' ? 'Fictional Reception Trainee' : 'Fictional Training Manager',
    email: role + '@training.invalid',
    role,
    is_active: true,
    departments: [{ id: 41, name: 'Front Desk', is_primary: true }],
    primary_department_id: 41,
    capabilities: {
      manage_department: role === 'manager',
      make_decisions: role === 'manager',
      view_all_operations: role === 'manager',
    },
  };
  await page.addInitScript(storedUser => {
    localStorage.setItem('cc_user', JSON.stringify(storedUser));
    // These established tests inspect fictional operational records, not first-login teaching.
    localStorage.setItem('ho-ops-structured-course-v2:' + String(storedUser.id), JSON.stringify({
      lessonId:'orientation', stage:'finished', question:0, passed:'orientation staff-handover staff-rooms staff-my-work team-tasks guest-matters maintenance requests shift-writing projects marketing management-review accounts'.split(' '),
    }));
    localStorage.setItem('cc_department_id', '41');
  }, user);
  await page.route('**/api/**', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ counts: {}, items: [], unread_count: 0 }),
  }));
  await page.goto('/training');
  await expect(page.getByTestId('scenario-training')).toBeVisible();
  await expect(page.getByTestId('training-build-version')).toContainText('Training build:');
}

test('first open goes to role login without a cached fictional account', async ({ page }) => {
  await page.goto('/training');
  await expect(page).toHaveURL(/\/login\?next=%2Ftraining|\/login\?next=\/training/);
  await expect(page.getByRole('heading', { name: 'Sign in to Operations' })).toBeVisible();
});

test('reception must click choices, type a case note and correct mistakes before progress is recorded', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'staff');
  await expect(page.getByRole('heading', { name: 'Practice common work situations' })).toBeVisible();
  await expect(page.getByTestId('scenario-guest-ac')).toBeVisible();
  await expect(page.getByTestId('scenario-manager-evidence')).toHaveCount(0);

  await page.getByTestId('scenario-priority').selectOption('Routine');
  await page.getByTestId('scenario-department').selectOption('Front Desk');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await expect(page.locator('.practice-notice')).toContainText('Check the situation again and change your answer.');
  await expect(page.getByTestId('priority-feedback')).toContainText('The guest has waited 30 minutes. Nobody has called back to explain what the staff will do.');
  await expect(page.getByTestId('scenario-document')).toHaveCount(0);

  await page.getByTestId('scenario-priority').selectOption('High');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await expect(page.getByTestId('scenario-document')).toBeVisible();
  await expect(page.getByTestId('priority-debrief')).toContainText('High:');

  await page.getByTestId('scenario-decision').selectOption('Document and monitor');
  await page.getByTestId('scenario-note').fill('The next shift will follow up on this item, but nobody has been assigned a reference.');
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toHaveCount(0);
  await expect(page.locator('.practice-notice')).toContainText('Check the highlighted answers, make the changes, and try again.');

  await page.getByTestId('scenario-decision').selectOption('Assign and follow up');
  await page.getByTestId('scenario-note').fill(
    'DEMO-HANDOVER-014: Front Desk must contact the fictional guest, take ownership and update the next shift on status.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toContainText('Practice finished');
  // Two triage checks and two documentation submissions are exactly four attempts.
  await expect(page.getByTestId('scenario-complete')).toContainText('Tries: 4');
  await expect(page.locator('.practice-progress strong')).toHaveText(/^1 \/ \d+$/);

  await page.reload();
  await expect(page.locator('.practice-progress strong')).toHaveText(/^1 \/ \d+$/);
  await expect(page.getByTestId('scenario-shift-unresolved')).toContainText('Completed');
  await page.getByTestId('scenario-guest-ac').click();
  await expect(page.getByTestId('scenario-triage')).toBeVisible();
});

test('manager has management decision scenarios while staff cannot see them', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'manager');
  await expect(page.getByTestId('scenario-manager-evidence')).toBeVisible();
  await expect(page.getByTestId('scenario-manager-guest-recovery')).toBeVisible();
  await expect(page.getByTestId('scenario-kitchen-allergy')).toBeVisible();
  await page.getByTestId('scenario-manager-evidence').click();
  await expect(page.getByRole('heading', { name: 'Approval request without supporting evidence' })).toBeVisible();
  await expect(page.getByText('DEMO-REQ-088').first()).toBeVisible();
});


test('large role-aware catalog can be searched by issue and difficulty', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'staff');
  await expect(page.getByTestId('scenario-shared-wrong-room')).toBeVisible();
  await expect(page.getByTestId('scenario-fd-payment-unverified')).toBeVisible();
  await expect(page.getByTestId('scenario-kt-raw-contact')).toHaveCount(0);
  await expect(page.getByTestId('scenario-mgr-approval-delegation')).toHaveCount(0);
  await page.getByTestId('scenario-search').fill('wrong room');
  await expect(page.getByTestId('scenario-shared-wrong-room')).toBeVisible();
  await expect(page.getByTestId('scenario-fd-payment-unverified')).toHaveCount(0);
  await page.getByTestId('scenario-search').clear();
  await page.locator('#practice-level-filter').selectOption('5');
  await expect(page.getByTestId('scenario-fd-repeat-failure')).toBeVisible();
  await expect(page.getByTestId('scenario-shared-wrong-room')).toHaveCount(0);
});

test('complex incident must include concrete response, accountable owner and verification', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'staff');
  await page.getByTestId('scenario-shared-wrong-room').click();
  await page.getByTestId('scenario-priority').selectOption('High');
  await page.getByTestId('scenario-department').selectOption('Front Desk');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await page.getByTestId('scenario-decision').selectOption('Return for changes');
  await page.getByTestId('scenario-note').fill('DEMO-SHARED-WRONG-ROOM: There is an issue; someone will take care of it eventually. Please just follow up.');
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toHaveCount(0);
  await expect(page.getByText('Name a fictional role responsible for the next step', { exact: false })).toBeVisible();
  await expect(page.getByText('Your note does not clearly explain')).toBeVisible();
  await page.getByTestId('scenario-owner').fill('On-duty Front Desk lead');
  await page.getByTestId('scenario-follow-up').fill('The lead confirms the correct room on the booking record and updates the receiving shift.');
  await page.getByTestId('scenario-note').fill(
    'DEMO-SHARED-WRONG-ROOM: Verify whether Perch 1 or Grandeur is correct by checking the source report, correct the record, and notify the receiving shift.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toBeVisible();
  await expect(page.locator('.practice-progress strong')).toHaveText(/^1 \/ \d+$/);
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Save my results (CSV)' }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain('training-progress.csv');
});

test('repeating a completed case retains prior corrections and hints in its exported results', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'staff');
  await page.getByTestId('scenario-shift-unresolved').click();
  await page.getByRole('button', { name: 'Need a hint?' }).click();
  await page.getByTestId('scenario-priority').selectOption('Routine');
  await page.getByTestId('scenario-department').selectOption('Front Desk');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await expect(page.locator('.practice-notice')).toContainText('Check the situation again and change your answer.');

  const correctSubmission = async () => {
    await page.getByTestId('scenario-priority').selectOption('High');
    await page.getByTestId('scenario-department').selectOption('Front Desk');
    await page.getByRole('button', { name: 'Check my choices' }).click();
    await expect(page.getByTestId('scenario-document')).toBeVisible();
    await page.getByTestId('scenario-decision').selectOption('Assign and follow up');
    await page.getByTestId('scenario-note').fill(
      'DEMO-HANDOVER-014: Front Desk lead must confirm the unresolved guest concern, assign an owner, contact the fictional guest and update the receiving shift.',
    );
    await page.getByRole('button', { name: 'Check my note' }).click();
    await expect(page.getByTestId('scenario-complete')).toBeVisible();
  };

  await correctSubmission();
  await page.getByRole('button', { name: 'Repeat this situation' }).click();
  await correctSubmission();

  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Save my results (CSV)' }).click();
  const download = await downloadPromise;
  const { readFile } = await import('node:fs/promises');
  const csv = await readFile((await download.path())!, 'utf8');
  const row = csv.split(/\r?\n/).find(line => line.startsWith('"scenario","shift-unresolved",'));
  expect(row).toBeTruthy();
  // First run: two triage submissions + one handover; repeat: one of each.
  // No repeat can erase the earlier hint or mistake or restore "unassisted".
  expect(row).toContain(',"5","1","1","false",');
});


test('original shift handover rejects filler even after correct priority and routing', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'staff');
  await page.getByTestId('scenario-shift-unresolved').click();
  await page.getByTestId('scenario-priority').selectOption('High');
  await page.getByTestId('scenario-department').selectOption('Front Desk');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await page.getByTestId('scenario-decision').selectOption('Assign and follow up');
  await page.getByTestId('scenario-note').fill(
    'DEMO-HANDOVER-014: This fictional note is sufficiently long but contains only generic statements about the property.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toHaveCount(0);
  await expect(page.getByText('Your note does not clearly explain')).toBeVisible();
  await page.getByTestId('scenario-note').fill(
    'DEMO-HANDOVER-014: Front Desk assigns an on-duty owner to the pending request and will update the fictional guest before the next handover.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toBeVisible();
});

test('critical kitchen drill rejects explicit instructions not to stop or notify', async ({ page }) => {
  await signInToFictionalWorkspace(page, 'manager');
  await page.getByTestId('scenario-kt-raw-contact').click();
  await page.getByTestId('scenario-priority').selectOption('Critical');
  await page.getByTestId('scenario-department').selectOption('Kitchen');
  await page.getByRole('button', { name: 'Check my choices' }).click();
  await page.getByTestId('scenario-decision').selectOption('Escalate immediately');
  await page.getByTestId('scenario-owner').fill('On-duty Kitchen lead');
  await page.getByTestId('scenario-follow-up').fill(
    'The kitchen lead will check affected food and verify sanitization before further guest service.',
  );
  await page.getByTestId('scenario-note').fill(
    'DEMO-KT-RAW-CONTACT: Do not stop serving this plate. Do not notify the kitchen lead; the item is fine and can proceed with food service immediately.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toHaveCount(0);
  await expect(page.getByText('Your note does not clearly explain')).toBeVisible();
  await page.getByTestId('scenario-note').fill(
    'DEMO-KT-RAW-CONTACT: Stop plating and hold the contaminated food from service. Sanitize safely under protocol and notify the kitchen lead.',
  );
  await page.getByRole('button', { name: 'Check my note' }).click();
  await expect(page.getByTestId('scenario-complete')).toBeVisible();
});

test('staff can find practice for each assigned team', async ({ page }) => {
  const member = { id: 7150, name: 'Practice team member', role: 'staff', is_active: true,
    departments: [{ id: 41, name: 'Café' }, { id: 42, name: 'Kitchen' }], primary_department_id: 41, capabilities: {} };
  await page.addInitScript(user => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('ho-ops-structured-course-v2:' + user.id, JSON.stringify({ lessonId:'orientation',stage:'finished',question:0,passed:['orientation','staff-handover','staff-rooms','staff-my-work'] }));
    localStorage.setItem('ho-ops-scenario-practice-v1:' + user.id + ':guide-intro-v2', 'seen');
  }, member);
  await page.route('**/api/**', route => route.fulfill({ status:200, json:{items:[],unread_count:0} }));
  await page.goto('/training');
  await page.getByText('Learning tools and trainer review', { exact: true }).click();
  await expect(page.getByRole('button', { name: 'Practice Café' })).toBeVisible();
  await page.getByRole('button', { name: 'Practice Kitchen' }).click();
  await expect(page.locator('#practice-department-filter')).toHaveValue('Kitchen');
  await expect(page.getByLabel('Active training exercise')).toContainText('Kitchen');
});
