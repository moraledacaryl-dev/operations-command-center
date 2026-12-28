import { expect, test } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const dept = { id: 8, name: 'Housekeeping', is_primary: true };
const staff = { id: 19, name: 'Fictional Housekeeper', role: 'staff', departments: [dept],
  primary_department_id: 8, capabilities: { view_all_operations: false, manage_department: false } };
const task = { id: 41, title: 'Fictional room readiness task', department_id: 8, department_name: dept.name,
  assigned_to_id: staff.id, status: 'To Do', priority: 'High', allowed_actions: ['start'] };

test('My Work opens the canonical assigned task and acts only through its permitted workflow', async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1180 });
  const lessons = availableTrainingLessons(staff.capabilities, staff.departments).map(lesson => lesson.id);
  await page.addInitScript(({ user, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('cc_department_id', '8');
    localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
      lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
    }));
  }, { user: staff, lessons });
  const writes: string[] = [];
  let detailReads = 0;
  let deniedReads = 0;
  let current = { ...task };
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'POST') writes.push(path);
    if (path === '/api/auth/me') return route.fulfill({ json: staff });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/my-work') return route.fulfill({ json: { user: staff, groups: { today: [current] } } });
    if (path === '/api/tasks') return route.fulfill({ json: { items: [current], has_more: false } });
    if (path === '/api/tasks/41') { detailReads += 1; return route.fulfill({ json: current }); }
    if (path === '/api/tasks/999') { deniedReads += 1; return route.fulfill({ status: 403, json: { detail: 'No access to this department' } }); }
    if (path === '/api/workflow/tasks/41/start') {
      current = { ...current, status: 'Doing', allowed_actions: ['submit-review'] };
      return route.fulfill({ json: current });
    }
    return route.fulfill({ json: { items: [], departments: [dept], unread_count: 0, has_more: false } });
  });
  await page.goto('/my-work');
  await page.getByRole('button', { name: /Fictional room readiness task/ }).click();
  await page.getByRole('link', { name: 'Open task workflow' }).click();
  await expect(page).toHaveURL(/\/tasks\?task=41$/);
  await expect(page.getByRole('button', { name: 'Start work' })).toBeVisible();
  expect(detailReads).toBe(1);
  expect(writes).toEqual([]);
  await page.getByRole('button', { name: 'Start work' }).click();
  await expect(page.getByRole('button', { name: 'Submit for review' })).toBeVisible();
  expect(writes).toEqual(['/api/workflow/tasks/41/start']);

  await page.goto('/tasks?task=999');
  await expect(page.getByRole('alert').filter({ hasText: 'No access to this department' })).toBeVisible();
  expect(deniedReads).toBe(1);
  await expect(page.getByRole('button', { name: 'Start work' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Submit for review' })).toHaveCount(0);
  expect(writes).toEqual(['/api/workflow/tasks/41/start']);

  await page.goto('/tasks?task=1e2');
  await expect(page.getByRole('alert').filter({ hasText: 'This task link is invalid' })).toBeVisible();
  expect(detailReads).toBe(1);
});
