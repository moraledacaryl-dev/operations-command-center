import { expect, test } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';

const department = { id: 5, name: 'Front Desk', is_primary: true };
const user = {
  id: 83, name: 'Fictional Owner', role: 'owner', departments: [department], primary_department_id: 5,
  capabilities: { view_all_operations: true, manage_department: true },
};

test('owner publishes a scoped notice and can archive it from history', async ({ page }) => {
  const lessons = availableTrainingLessons(user.capabilities, user.departments);
  await page.addInitScript(({ user, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(user));
    localStorage.setItem('cc_department_id', '5');
    localStorage.setItem(`ho-ops-structured-course-v2:${user.id}`, JSON.stringify({
      lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons,
    }));
  }, { user, lessons: lessons.map(lesson => lesson.id) });

  let published = false;
  let archived = false;
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: user });
    if (path === '/api/owner-notices/audiences') return route.fulfill({ json: {
      departments: [department], employees: [{ id: 9, name: 'Fictional Reception' }], roles: ['staff'],
    } });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    if (path === '/api/owner-notices/inbox') return route.fulfill({ json: { items: [], unread: 0 } });
    if (path === '/api/owner-notices/manage' && request.method() === 'POST') {
      expect(request.postDataJSON()).toMatchObject({
        target_kind: 'department', department_id: 5, tracked_employee_ids: [9],
        track_recipients: false, expires_at: '2099-12-22T18:30:00+08:00',
        checklist: ['Check the welcome sign'], video_url: 'https://example.test/video', urgent: true,
      });
      published = true;
      return route.fulfill({ status: 201, json: { id: 17 } });
    }
    if (path === '/api/owner-notices/manage/17/archive') {
      archived = true;
      return route.fulfill({ json: { ok: true } });
    }
    if (path === '/api/owner-notices/manage') return route.fulfill({ json: {
      next_before_id: null, items: published ? [{
        id: 17, title: 'Front Desk reminder', message: 'Prepare for arrivals', status: archived ? 'Archived' : 'Active',
        target_label: 'Front Desk', expires_at: '2099-12-22T10:30:00Z', archived_at: archived ? '2026-12-22T10:30:00Z' : null,
        checklist: ['Check the welcome sign'], recipients: [{ user_id: 9, name: 'Fictional Reception', tracked: true, seen_at: null }],
      }] : [],
    } });
    return route.fulfill({ json: { departments: [department], items: [], unread_count: 0, has_more: false } });
  });

  await page.goto('/owner-notices');
  await page.getByLabel('Title', { exact: true }).fill('Front Desk reminder');
  await page.getByLabel('Message', { exact: true }).fill('Prepare for arrivals');
  await page.getByRole('combobox', { name: 'Recipients', exact: true }).selectOption('department');
  await page.getByRole('combobox', { name: 'Department', exact: true }).selectOption('5');
  await page.getByRole('combobox', { name: 'Acknowledgement tracking' }).selectOption('selected');
  await page.getByRole('group', { name: 'Employees to track' }).getByRole('checkbox').check();
  await page.getByLabel('Expiry in Manila time').fill('2099-12-22T18:30');
  await page.getByLabel('Video link (optional)').fill('https://example.test/video');
  await page.getByLabel('Checklist (one item per line)').fill('Check the welcome sign');
  await page.getByLabel('Urgent', { exact: true }).check();
  await page.getByRole('button', { name: 'Publish notice' }).click();
  await page.getByText(/Front Desk reminder.*Active/).click();
  await expect(page.getByText(/Fictional Reception.*Not yet acknowledged/)).toBeVisible();
  await page.getByRole('button', { name: 'Archive notice' }).click();
  await expect(page.getByText(/Front Desk reminder.*Archived/)).toBeVisible();
});
