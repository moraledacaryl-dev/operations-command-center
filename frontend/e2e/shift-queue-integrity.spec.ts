import { expect, test, type Page } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const staff = {
  id: 41, name: 'Fixture reviewer', role: 'staff', is_active: true, capabilities: {},
  primary_department_id: 5, departments: [{ id: 5, name: 'Front Desk', is_primary: true }],
};
const original = {
  id: 9, department_id: 5, created_by_id: 12, title: 'Fixture handover', note: 'Check valve',
  status: 'New', allowed_actions: ['acknowledge'], created_at: '2026-11-02T15:59:58Z',
  updated_at: '2026-11-02T15:59:59Z',
};

async function setup(page: Page) {
  const lessons = availableTrainingLessons(staff.capabilities, staff.departments);
  const training = { lessonId: lessons[0].id, stage: 'finished', question: 0, practiceRevision: 2,
    earlierPassed: [], passed: lessons.map(lesson => lesson.id) };
  await page.addInitScript(({ staff, training }) => {
    localStorage.setItem('cc_user', JSON.stringify(staff));
    localStorage.setItem('cc_department_id', '5');
    localStorage.setItem(`ho-ops-structured-course-v2:${staff.id}`, JSON.stringify(training));
  }, { staff, training });
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: staff });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/shift-notes/9') return route.fulfill({ json: original });
    return route.fulfill({ json: [] });
  });
}

for (const cursor of [null, 'repeated']) {
  test(`incomplete handovers (${cursor ?? 'missing'} cursor) require retry before showing empty`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await setup(page);
    let complete = false;
    let repeats = 0;
    await page.route('**/api/shift-notes?*', route => {
      const url = new URL(route.request().url());
      if (url.searchParams.get('cursor')) repeats++;
      if (repeats > 1) return route.abort();
      return route.fulfill({ json: { items: [], has_more: !complete, next_cursor: complete ? null : cursor } });
    });
    await page.goto('/shift');
    const empty = page.getByText('No handover notes in this view.');
    await expect(page.getByText(/Handover list is incomplete/)).toBeVisible();
    await expect(empty).toHaveCount(0);
    expect(repeats).toBe(cursor ? 1 : 0);
    complete = true;
    await page.getByRole('button', { name: 'Retry handover list' }).click();
    await expect(empty).toBeVisible();
  });
}

for (const outcome of ['changed', 'lost', 'confirmed']) {
  test(`Manila midnight acknowledgement with ${outcome} response`, async ({ page }) => {
    await page.setViewportSize({ width: 820, height: 1180 });
    await setup(page);
    const writes: unknown[] = [];
    const seen = { ...original, status: 'Seen', seen_by_id: staff.id, allowed_actions: [],
      seen_at: '2026-11-02T16:00:01Z', updated_at: '2026-11-02T16:00:01Z' };
    await page.route('**/api/shift-notes?*', route => {
      const next = new URL(route.request().url()).searchParams.get('cursor') === 'second';
      return route.fulfill({ json: { items: next ? [writes.length ? seen : original] : [{ id: 3, status: 'Done' }],
        has_more: !next, next_cursor: next ? null : 'second' } });
    });
    await page.route('**/api/workflow/shift-notes/9/acknowledge', route => {
      writes.push(route.request().postDataJSON());
      if (outcome === 'lost') return route.abort();
      return route.fulfill({ json: outcome === 'changed' ? { ...seen, note: 'Replacement' } : seen });
    });
    await page.goto('/shift');
    const card = page.locator('.ops-handover-card').filter({ hasText: original.title });
    await card.click();
    const acknowledge = page.getByRole('button', { name: 'Acknowledge', exact: true });
    await acknowledge.click();
    if (outcome === 'confirmed') {
      await expect(acknowledge).toHaveCount(0);
      await expect(card).toContainText('Seen');
      await expect(card).toContainText(original.note);
    } else {
      await expect(page.getByText(/Update not confirmed/)).toBeVisible();
      await expect(acknowledge).toBeDisabled();
      await expect(page.locator('section p').filter({ hasText: original.note })).toBeVisible();
    }
    expect(writes).toEqual([expect.objectContaining({
      expected_actor_id: staff.id, expected_updated_at: original.updated_at,
    })]);
  });
}
