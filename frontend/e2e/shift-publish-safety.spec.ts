import { test, expect } from '@playwright/test';
import { availableTrainingLessons } from '../lib/interactive-training';
import type { Page } from '@playwright/test';

const first = { id: 41, name: 'Front Desk', is_primary: true };
const second = { id: 42, name: 'Housekeeping', is_primary: false };
const actor = { id: 9101, name: 'Fictional Manager', role: 'manager', primary_department_id: first.id,
  departments: [first, second], capabilities: { manage_department: true, make_decisions: true, view_all_operations: true } };
const original = { id: 91, department_id: first.id, title: 'Fictional first department note', shift: 'AM', category: 'Other', note: 'Source detail', status: 'New', allowed_actions: ['acknowledge'] };

async function setup(page: Page) {
  const lessons = availableTrainingLessons(actor.capabilities, actor.departments).map(lesson => lesson.id);
  await page.addInitScript(({ actor, lessons }) => {
    localStorage.setItem('cc_user', JSON.stringify(actor));
    localStorage.setItem('cc_department_id', '41');
    localStorage.setItem(`ho-ops-structured-course-v2:${actor.id}`, JSON.stringify({ lessonId: lessons[0], stage: 'finished', question: 0, practiceRevision: 2, earlierPassed: [], passed: lessons }));
  }, { actor, lessons });
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: actor });
    if (path === '/api/training-transfer/profile') return route.fulfill({ status: 404, json: {} });
    return route.fulfill({ json: { items: [], departments: [first, second], unread_count: 0, has_more: false } });
  });
}

test('failed department list is unavailable rather than falsely empty and can be retried', async ({ page }) => {
  await setup(page);
  let failure = true;
  await page.route('**/api/shift-notes?**', route => {
    const dept = new URL(route.request().url()).searchParams.get('department_id');
    if (dept === '41') return route.fulfill({ json: [original] });
    if (failure) return route.fulfill({ status: 503, json: {detail: 'Fictional outage'} });
    return route.fulfill({ json: [{ ...original, id: 92, department_id: 42, title: 'Fictional housekeeping note' }] });
  });
  await page.goto('/shift');
  await expect(page.getByRole('button', { name: /Fictional first department note/ })).toBeVisible();
  await page.evaluate(() => {
    localStorage.setItem('cc_department_id', '42');
    window.dispatchEvent(new CustomEvent('cc:department-change', { detail: {departmentId: 42} }));
  });
  await expect(page.getByRole('button', { name: 'Retry handover list' })).toBeVisible();
  await expect(page.getByText('No handover notes in this view.')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Fictional first department note/ })).toHaveCount(0);
  failure = false;
  await page.getByRole('button', { name: 'Retry handover list' }).click();
  await expect(page.getByRole('button', { name: /Fictional housekeeping note/ })).toBeVisible();
});

test('lost publication response never silently repeats the named draft', async ({ page }) => {
  await setup(page);
  const saved: Record<string, any>[] = [];
  let actorHeader: string | undefined;
  let writes = 0;
  await page.route('**/api/shift-notes?**', route => route.fulfill({ json: saved }));
  await page.route('**/api/shift-notes', route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: saved });
    writes++;
    actorHeader = route.request().headers()['x-shift-actor'];
    saved.push({ ...route.request().postDataJSON(), id: 92, submitted_by_id: actor.id });
    // The exact note committed, but response was lost. No second POST permitted.
    return route.abort('failed');
  });
  await page.goto('/shift');
  await page.getByTestId('create-shift').click();
  const form = page.getByTestId('create-shift-form');
  await form.getByLabel('Title', {exact:true}).fill('Fictional publication');
  await form.getByLabel('Handover detail').fill('Fictional handover context');
  await form.getByRole('button', {name:'Publish handover'}).click();
  await expect(page.getByText('Publication not confirmed. Check saved handovers before starting another note.')).toBeVisible();
  await expect(form.getByRole('button', {name:'Publish handover'})).toBeDisabled();
  await expect(form.getByRole('button', {name:'Start fresh draft'})).toBeDisabled();
  expect(actorHeader).toBe(String(actor.id));
  expect(writes).toBe(1);
  await form.getByRole('button', {name:'Check saved handovers'}).click();
  await expect(page.getByRole('button', {name:/Fictional publication/})).toBeVisible();
  await expect(form.getByRole('button', {name:'Start fresh draft'})).toBeEnabled();
  await form.getByRole('button', {name:'Start fresh draft'}).click();
  await expect(form.getByLabel('Title', {exact:true})).toHaveValue('');
  expect(writes).toBe(1);
});
