# Interactive staff training: rollout and acceptance

The Training button launches visual walkthroughs inside authenticated Operations pages **only when the frontend was explicitly built with NEXT_PUBLIC_TRAINING_MODE=true**. Normal production builds do not show the launcher. It shows a popup, highlights the relevant control, and draws an arrow. The user can navigate Back, Next, All lessons, or Exit.

## What it does, and does not do

The overlay does not automatically save, approve, submit, verify, publish, or delete records. Staff can advance steps without performing the action. A Tour viewed marker **is not a staff certification**. Markers are stored locally in the browser for each user and do not transfer between devices.

Role visibility depends on the actual capability payload. Staff get orientation and read-only modules; supervisors/leads with manage_department get department-workflow modules; managers with make_decisions see Review; users with manage_accounts see People & Access. Only marketing members with department-management access can access the advanced Marketing tutorial.

## Safeguards

- Never type and submit fictional training data in production. Open the form and cancel instead.
- Hands-on exercises require a distinct **training database**, upload directory, user credentials, and disabled external integrations. This PR does not create the training website or its database.
- Any training environment should be plainly labeled TRAINING — FICTIONAL DATA. The pre-existing demo banner flag is only a visual label, not data isolation.
- Use individual fictional employee accounts corresponding to each permission tier.
- Use the supervisor-led assessment and sign-off process from the existing training manuals before marking an employee operationally qualified.

## Acceptance checks

1. Staff login: library shows only read-only lessons. No task-creation, approvals or administration lessons.
2. Orientation: popup and arrow point to the workspace header; advancing to My Work navigates correctly; Escape exits.
3. Supervisor: task tour navigates to Tasks; New task opens its form; Cancel closes it with **no POST**.
4. Supervisor: request tour opens and cancels New request without saving.
5. Manager: Review tutorial visible, account administration tutorial hidden.
6. Administrator: People & Access tutorial visible.
7. Login page: Training button is absent.
8. Mobile at 390 px: lesson library is readable and scrollable; popup fits; arrows track controls.
9. Scrolled/zoomed UI: overlays remain aligned, focused controls remain clickable.
10. Review Playwright screenshots captured by the Verify workflow.

## Suggested local verification commands

Run in the frontend directory:

    npm ci
    npm run lint
    npm run typecheck
    npm run build
    npx playwright test e2e/interactive-training.spec.ts

Review the GitHub Actions Verify browser job and its ui-audit-screenshots artifact. It includes staff library, spotlight arrow, mobile library, manager library, and task-form screenshots. Do not deploy to production until browser/visual QA and the separate isolated training environment have been accepted.

### Private stock request lesson update
Base draft d0c69ca1287859284537c982b6ea394992eabdd9. Named staff request stock using their assigned Inventory account and store; no prices, purchasing approval or stock posting. Owner reviews independently in Inventory. The proposed Operations–Inventory same-login bridge is not part of this lesson: its separate PRs remain disabled pending deployment and authorization. Existing media approval stays unchanged; new clips remain unpublished.

### Inventory request catalogue scope — owner review only
Verified Inventory release `0a7ddc591be4120d3cd6e65fe6cf2d52ef690725` (protected deployment 51647421181). Existing staff:1 remains the same lesson key; Reception request sample is new reception:2. Use named Inventory login. Reception can request any approved supplied item at the assigned store. Other departments see only approved items tagged to their team at the assigned store, including explicitly shared tags. The actual catalogue is currently empty pending owner review of 171 observations; two existing Reception grants are retained, and other departments need confirmed team/store assignments. Do not imply that sample item choices are live. Request only: no supplier price, purchase authorization, payment or count. If no item appears, ask the manager to add/classify the item. Operations login alone is not a verified Inventory login. Owner review only; no staff media assignment or approval changed.

**INV-REQUEST / connected Operations shot list (recapture once owner approves):** Start on Request stock using fictional Front Desk assigned Central Store. Show approved soap, flour and shared tissue; unapproved item absent. Send 500 g flour request, read “Request sent. Your manager will check it. Stock has not changed.” Switch to fictional Housekeeping team/store; show soap and shared tissue, no kitchen-only flour; choose five soap units. Show empty catalogue guidance: ask manager to add/classify, do not invent item or price. Show owner’s separate request review, not PO/receipt/payment. Watch before practice; questions after watching; no staff publishing until owner approves the new cuts.
