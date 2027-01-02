import { test, expect } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const department = { id: 8, name: 'Housekeeping', is_primary: true };
const owner = { id: 83, name: 'Fictional Owner', role: 'owner', departments: [department],
  primary_department_id: 8, capabilities: { view_all_operations: true, manage_department: true } };

test('Today keeps partial successful summaries distinct from a verified empty overview', async ({ page }) => {
  const lessons = availableTrainingLessons(owner.capabilities, owner.departments).map(lesson => lesson.id);
  await page.addInitScript(({ user, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('cc_department_id', '8');
    localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
      lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
    }));
  }, { user: owner, lessons });
  let mode = 'partial';
  let writes = 0;
  await page.route('**/api/**', async route => {
    if (!['GET', 'HEAD'].includes(route.request().method())) writes += 1;
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: owner });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/dashboard') {
      if (mode === 'partial') return route.fulfill({ json: { counts: { approve: '0', fixes: 2 } } });
      if (mode === 'null') return route.fulfill({ body: 'null', contentType: 'application/json' });
      return route.fulfill({ json: { counts: { approve: 0, fixes: 0 }, approvals: [], previous_shift: [] } });
    }
    if (path === '/api/my-work') {
      if (mode === 'partial') return route.fulfill({ json: {
        groups: { overdue: [], today: [{ id: 12, title: 'Fictional current task' }],
          waiting: null, upcoming: [{ id: 12, title: 'Fictional current task' }] },
      } });
      if (mode === 'null') return route.fulfill({ body: 'null', contentType: 'application/json' });
      return route.fulfill({ json: { groups: { overdue: [], today: [], waiting: [], upcoming: [] } } });
    }
    return route.fulfill({ json: { items: [], departments: [department], unread_count: 0, has_more: false } });
  });
  await page.goto('/');
  const reviewStat = page.locator('.ops-stat').filter({ hasText: 'Waiting for review' });
  const overdueStat = page.locator('.ops-stat').filter({ hasText: 'My overdue tasks' });
  await expect(page.getByText('Some updates are unavailable.')).toBeVisible();
  await expect(reviewStat).toContainText('Unavailable');
  await expect(reviewStat.locator('strong')).toHaveText('—');
  await expect(overdueStat.locator('strong')).toHaveText('0');
  await expect(page.getByText('2 open maintenance items')).toBeVisible();
  await expect(page.getByText('Fictional current task')).toHaveCount(1);
  await expect(page.getByText('No decisions waiting')).toHaveCount(0);

  mode = 'null';
  await page.getByRole('button', { name: 'Refresh overview' }).click();
  await expect(page.locator('.today-workspace')).toHaveAttribute('aria-busy', 'false');
  await expect(overdueStat.locator('strong')).toHaveText('—');
  await expect(page.getByText('No items need attention.')).toHaveCount(0);
  await expect(page.getByText('No assigned tasks')).toHaveCount(0);
  await expect(page.getByText('No decisions waiting')).toHaveCount(0);

  mode = 'empty';
  await page.getByRole('button', { name: 'Refresh overview' }).click();
  await expect(page.getByText('No items need attention.')).toBeVisible();
  await expect(reviewStat.locator('strong')).toHaveText('0');
  await expect(overdueStat.locator('strong')).toHaveText('0');
  await expect(page.getByText('No assigned tasks')).toBeVisible();
  await expect(page.getByText('No decisions waiting')).toBeVisible();
  expect(writes).toBe(0);
});
