import { test, expect } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const department = { id: 8, name: 'Housekeeping', is_primary: true };
const owner = { id: 83, name: 'Fictional Owner', role: 'owner', departments: [department],
  primary_department_id: 8, capabilities: { view_all_operations: true, manage_department: true } };
const staff = { ...owner, id: 19, name: 'Fictional Housekeeper', role: 'staff',
  capabilities: { view_all_operations: false, manage_department: false } };

for (const viewport of [{ width: 1536, height: 864 }, { width: 820, height: 1180 }]) {
  test(`Today links to the successful source and owner inbox at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const lessons = availableTrainingLessons(owner.capabilities, owner.departments).map(lesson => lesson.id);
    await page.addInitScript(({ user, lessons }) => {
      localStorage.setItem('cc_user', JSON.stringify(user));
      localStorage.setItem('cc_department_id', '8');
      localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
        lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
      }));
    }, { user: owner, lessons });
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      if (path === '/api/auth/me') return route.fulfill({ json: owner });
      if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
      if (path === '/api/dashboard') return route.fulfill({ status: 503, json: { detail: 'Fictional outage' } });
      if (path === '/api/my-work') return route.fulfill({ json: { groups: { overdue: [{ id: 4, title: 'Fictional overdue task' }] } } });
      return route.fulfill({ json: { items: [], departments: [department], unread_count: 0, has_more: false } });
    });
    await page.goto('/');
    await expect(page.getByText('1 assigned task past due')).toBeVisible();
    await expect(page.getByRole('link', { name: 'View needs attention', exact: true })).toHaveAttribute('href', '/my-work');
    await expect(page.getByText('Fictional overdue task')).toBeVisible();
    await expect(page.getByRole('link', { name: 'From the Owner: open notices' })).toHaveAttribute('href', '/owner-notices');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

test('department dashboard exposes the canonical owner inbox without new writes', async ({ page }) => {
  const lessons = availableTrainingLessons(staff.capabilities, staff.departments).map(lesson => lesson.id);
  await page.addInitScript(({ user, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('cc_department_id', '8');
    localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
      lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
    }));
  }, { user: staff, lessons });
  let writes = 0;
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!['GET', 'HEAD'].includes(request.method())) writes += 1;
    if (path === '/api/auth/me') return route.fulfill({ json: staff });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/departments/8/workspace') return route.fulfill({ json: {
      department, people: [], tasks: [], projects: [], requests: [], routines: [], docs: [], shift: [],
    } });
    if (path === '/api/owner-notices/inbox') return route.fulfill({ json: { items: [], unread: 0 } });
    return route.fulfill({ json: { items: [], departments: [department], unread_count: 0, has_more: false } });
  });
  await page.goto('/departments?dept=8');
  await expect(page.getByRole('link', { name: 'From the Owner: open notices' })).toBeVisible();
  await page.getByRole('link', { name: 'From the Owner: open notices' }).click();
  await expect(page).toHaveURL(/\/owner-notices$/);
  await expect(page.getByRole('heading', { name: 'My inbox' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Publish a notice' })).toHaveCount(0);
  expect(writes).toBe(0);
});
