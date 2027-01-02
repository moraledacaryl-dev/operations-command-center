import { expect, test } from '@playwright/test';
import { courseGuideFor } from '../lib/training-course';
import { PRACTICE_PLANS } from '../lib/training-practice-plans';
import { verifyWorkflowStep, workflowInstructions } from '../lib/training-workflows';
import type { TrainingWorkflowSession } from '../lib/training-workflows';

const owner = '9701';
function state(kind: TrainingWorkflowSession['kind'], step: number, recordId?: number, relatedRecordId?: number): TrainingWorkflowSession {
  const prefix = {
    'guest-ac': 'TRN-GUEST-', 'shared-no-owner': 'TRN-TASK-',
    'shift-unresolved': 'TRN-SHIFT-', 'mt-light-fault': 'TRN-FIX-',
    'manager-evidence': 'TRN-REQ-', 'fd-broken-shower': 'TRN-LINK-',
  }[kind];
  return { kind, ownerId: owner, reference: prefix + 'ABC12345',
    createdAt: '2026-10-28T00:00:00.000Z', step, recordId, relatedRecordId };
}

test('cannot pass linked handoff with a same-title maintenance ticket that lacks reciprocal guest id', () => {
  const session = state('fd-broken-shower', 1, 501);
  const guest = { id: 501, title: 'Shower broken TRN-LINK-ABC12345', status: 'Follow', linked_fix_id: 702 };
  const unrelatedFix = { id: 702, title: guest.title, linked_guest_note_id: 999, status: 'Open' };
  expect(verifyWorkflowStep(session, [], guest, unrelatedFix).passed).toBe(false);
  const rightFix = { ...unrelatedFix, linked_guest_note_id: 501 };
  expect(verifyWorkflowStep(session, [], guest, rightFix)).toMatchObject({
    passed: true, recordId: 501, relatedRecordId: 702,
  });
});

test('cannot substitute another work order after the original handoff was verified', () => {
  const guest = { id: 501, title: 'Shower issue TRN-LINK-ABC12345', status: 'Follow', linked_fix_id: 703 };
  const replacement = { id: 703, title: guest.title, linked_guest_note_id: 501, status: 'Working' };
  expect(verifyWorkflowStep(state('fd-broken-shower', 2, 501, 702), [], guest, replacement).passed).toBe(false);
});

test('linked Fix verification must atomically complete the Guest Matter', () => {
  const guest = { id: 501, title: 'Shower issue TRN-LINK-ABC12345', linked_fix_id: 702, status: 'Done' };
  const fix = { id: 702, title: guest.title, linked_guest_note_id: 501, status: 'Verified' };
  expect(verifyWorkflowStep(state('fd-broken-shower', 4, 501, 702), [], guest, fix).passed).toBe(true);
  expect(verifyWorkflowStep(state('fd-broken-shower', 4, 501, 702), [], { ...guest, status: 'Follow' }, fix).passed).toBe(false);
  expect(verifyWorkflowStep(state('fd-broken-shower', 3, 501, 702), [], { ...guest, status: 'Follow' }, { ...fix, status: 'Done' }).passed).toBe(true);
});

test('cannot pass equipment request with unassigned cost and no quote status, or mistake review for approval', () => {
  const session = state('manager-evidence', 0);
  const inadequate = { id: 901, title: 'New kitchen machine TRN-REQ-ABC12345',
    request_type: 'Equipment', urgency: 'Urgent', reason: 'Kitchen wants equipment urgently.' };
  expect(verifyWorkflowStep(session, [inadequate]).passed).toBe(false);
  const complete = { ...inadequate,
    reason: 'Urgently necessary for safe service; estimated cost PHP 12000; supplier quotation pending, no quotation attached.' };
  expect(verifyWorkflowStep(session, [complete]).passed).toBe(true);
  const reviewSession = state('manager-evidence', 1, 901);
  const submitted = { ...complete, status: 'Review', department_id: 41 };
  const approval = { id: 951, source_type: 'ops_need', source_id: 901, department_id: 41, status: 'Pending' };
  expect(verifyWorkflowStep(reviewSession, [], { ...complete, status: 'Approved' }, null, [approval]).passed).toBe(false);
  expect(verifyWorkflowStep(reviewSession, [], submitted).passed).toBe(false);
  expect(verifyWorkflowStep(reviewSession, [], submitted, null, [
    { ...approval, department_id: 42 },
  ]).passed).toBe(false);
  expect(verifyWorkflowStep(reviewSession, [], submitted, null, [
    { ...approval, source_id: 902 },
  ]).passed).toBe(false);
  expect(verifyWorkflowStep(reviewSession, [], submitted, null, [approval])).toMatchObject({
    passed: true, relatedRecordId: 951,
  });
});

test('task requires a saved real assignee, not merely High priority and title', () => {
  const session = state('shared-no-owner', 0);
  const orphan = { id: 601, title: 'Follow up TRN-TASK-ABC12345', priority: 'High', assigned_to_id: null };
  expect(verifyWorkflowStep(session, [orphan]).passed).toBe(false);
  expect(verifyWorkflowStep(session, [{ ...orphan, assigned_to_id: 77 }]).passed).toBe(true);
});

test('saved-work exercises tell learners the urgency their practice requires', () => {
  for (const [kind, expected] of [
    ['guest-ac', 'Urgency to High'], ['fd-broken-shower', 'Urgency to High'],
    ['mt-light-fault', 'Urgency to High'], ['manager-evidence', 'Priority to Urgent'],
    ['shift-unresolved', 'Priority to Urgent'], ['shared-no-owner', 'High priority'],
  ] as const) {
    expect(workflowInstructions(state(kind, 0)).join(' '), kind).toContain(expected);
  }
});

test('guest exercise does not accept instructions to withhold inspection and guest updates', () => {
  const session = state('guest-ac', 0);
  const row = { id: 501, title: 'Fictional AC TRN-GUEST-ABC12345', urgency: 'High', issue_type: 'Room',
    note: 'The AC is not broken. Do not ask Maintenance to inspect and do not update the guest.' };
  expect(verifyWorkflowStep(session, [row]).passed).toBe(false);
  expect(verifyWorkflowStep(session, [{ ...row,
    note: 'The AC is not cooling. Ask Maintenance to inspect and update the guest.' }]).passed).toBe(true);
});


test('handover lessons teach released read-only role, status and uncertain-result recovery without duplicate publication', () => {
  for (const department of ['Front Desk', 'Security', 'Kitchen', 'Café', 'Housekeeping', 'Bar']) {
    const guide = courseGuideFor('staff-handover', department, department === 'Front Desk')!;
    expect(guide.explanation).toContain('Seen means someone acknowledged it');
    expect(guide.explanation).toContain('Read-only handover');
    expect(guide.explanation).toContain('Retry handover list');
    expect(guide.explanation).toContain('An unavailable list is not proof');
    expect(guide.remember).toContain('ask the responsible lead to check History');
    expect(guide.remember).toContain('cannot verify a POS payment, an Inventory count or an Accounting receipt');
  }
  expect(PRACTICE_PLANS['shift-writing'].help).toContain('Check saved handovers');
  expect(PRACTICE_PLANS['shift-writing'].safety).toContain('Refresh handover');
  const publish = workflowInstructions(state('shift-unresolved', 0)).join(' ');
  expect(publish).toContain('Publish handover once');
  expect(publish).toContain('Check saved handovers');
  expect(publish).toContain('do not publish another copy');
  const carry = workflowInstructions(state('shift-unresolved', 1, 901)).join(' ');
  expect(carry).toContain('Refresh handover');
  expect(carry).toContain('do not repeat the action');
  expect(carry).toContain('Do not choose Resolve for unfinished work');
});

test('the handover saved-work check requires the original Follow, not Seen or Done', () => {
  const session = state('shift-unresolved', 1, 901);
  const row = { id: 901, title: 'Fictional unresolved issue TRN-SHIFT-ABC12345', status: 'Follow' };
  expect(verifyWorkflowStep(session, [], row)).toMatchObject({ passed: true, recordId: 901 });
  for (const status of ['New', 'Seen', 'Done']) {
    expect(verifyWorkflowStep(session, [], { ...row, status }).passed).toBe(false);
  }
  expect(verifyWorkflowStep(session, [], { ...row, id: 999 }).passed).toBe(false);
});

test('handover feedback offers only the action available on the original note', () => {
  const session = state('shift-unresolved', 1, 901);
  const check = (status: string, allowed_actions?: string[]) =>
    verifyWorkflowStep(session, [], { id: 901, title: session.reference, status, allowed_actions });

  const closed = check('Done', ['reopen']);
  expect(closed.passed).toBe(false);
  expect(closed.error).toContain('Leave it closed');
  expect(closed.error).not.toContain('Carry forward');
  expect(check('Unknown').error).toContain('Refresh handover');
  for (const [status, action] of [['New', 'follow-up-new'], ['Seen', 'follow-up-seen']]) {
    for (const actions of [undefined, [], ['acknowledge'], [status === 'New' ? 'follow-up-seen' : 'follow-up-new']]) {
      const blocked = check(status, actions);
      expect(blocked.passed).toBe(false);
      expect(blocked.error).toContain('stop and ask your lead');
      expect(blocked.error).not.toContain('use Carry forward');
    }
    const pending = check(status, [action]);
    expect(pending.passed).toBe(false);
    expect(pending.error).toContain('use Carry forward');
  }
  expect(check('Follow', []).passed).toBe(true);
});
