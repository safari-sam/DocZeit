# STEP 7 progress

Initial inspection: the workspace has no `.git` directory, so `git log -3 --stat`
and `git diff HEAD~1 --stat` could not run. Existing source and tests were inspected
directly. On the final verification pass, a `.git` directory existed on `master`, but
it still had no commits and the project files were untracked. There was no commit
history to review; verification used the current source, tests and live services.

## Requirements

| Requirement | Status | Inspection notes |
|---|---|---|
| Server-enforced MFA/physician roles and 403 review restrictions | done | Role guards cover confirm, edit/reject, approve, transfer, queue and workstation access; MFA restriction tests pass. |
| Shared login/logout/me sessions, inactivity expiry and warning | done | Scanner and workstation use the shared cookie; 30-minute idle expiry and 1-minute warning are wired in. |
| Demo accounts and Practitioner resources in HAPI | done | Live HAPI seeding verified: one Practitioner for each of the three demo users. |
| Six seeded patients and active encounters | done | Live directory confirmed six patients with active encounters, case numbers and wards; all supported searches and mismatched-encounter refusal passed. |
| FHIR-backed search by name, birth date, patient/case number | done | `/patients/search` and selection revalidation use FHIR; all supported search keys are tested. |
| Case requires selected patient and encounter; case-scoped identity | done | API enforces both IDs; patient banner and identity flow consume the patient stored on the case. |
| Login screen and helper | done | Mounted shared login with demo account helper and PINs. |
| Home tiles, drafts, queue, transfers and mobile navigation | done | Role-aware dashboard, counts, case lists, resume/receipt links and mobile navigation are implemented. |
| Patient search, selection confirmation and capture flow | done | `/scan/patient` lists patient cards and requires explicit confirmation before case creation. |
| MFA read-only extraction preview and physician submission | done | MFA sees source items/flags/identity read-only and can submit to `awaiting_review`. |
| Physician queue and concurrent-review read-only behavior | done | Queue is oldest-first, claim locking is enforced, and competing physicians get a read-only route. |
| Draft resume and transfer receipts | done | Drafts resume to the relevant step; transfer lists show approver, ID, resources and receipt link. |
| Status transitions and acting-user audit | done | Invalid transitions return 409; creator, submitter, reviewer, approver and actions are audited. |
| Provenance enterer/verifier and workstation display | done | FHIR Provenance contains both agents and the workstation displays both Practitioner names. |
| Focused STEP 7 tests | done | Added backend role/search/status/provenance/seed coverage and frontend login/selection/preview/queue tests. |

## Baseline validation

- Backend: **94 passed, 1 failed, 1 skipped, 33 errors**. The errors include
  `legacy_capture_account did not yield a value` for test modules outside its
  allowlist. The failure is `test_transfer_idempotent_and_deletes_uploads`:
  the old expectation of 401 conflicts with the shared physician session and the
  request reaches FHIR, returning 502 in this environment.
- Frontend tests: **19 passed**.
- Frontend production build: failed with TypeScript errors in `Auth.tsx`,
  `Done.tsx`, `IdentityBanner.tsx`, and `main.tsx` (case creation arguments and
  outdated global context types). The first build attempt was run at the workspace
  root and could not find `package.json`; the subsequent build from `web/` produced
  the TypeScript failures above.

## Final verification and fixes

- Preserved the case-scoped outlet context through the physician route guard, so
  the real nested item editor and summary routes receive the selected patient and
  acting practitioner.
- Prevented session restoration from redirecting before it completes or overwriting
  a newer sign-in; activity responses cannot revive a signed-out session.
- Kept case layout identity stable across session activity updates so unsaved editor
  fields are not discarded by a remount.
- Added 20-second active-review polling to renew the two-minute ownership lease and
  detect ownership changes. Polling does not renew the 30-minute idle session.
- Added five-second refresh to an already-open review queue.
- Fixed full-name searches against live HAPI using repeated name components, including
  both given/family and comma-separated family/given input.
- Lifted mobile capture action bars above bottom navigation and added transfer time
  to the Recent transfers list. MFA-owned approved drafts resume in read-only preview,
  not the physician-only summary; the preview reports their approved state correctly.
- Updated the earlier transfer/workstation smoke scripts and the opt-in HAPI test
  for shared login and explicit patient selection. The integration test now seeds
  the complete directory instead of overwriting Erika's encounter without its ward.
- Added `scripts/check_multiuser.py`, a real-service acceptance check that prints
  only IDs, statuses and counts. README documents the complete role-based flow.

Validation:

- Backend: **137 passed, 1 skipped**, including the full suite inside the deployed
  Docker image. The opt-in integration was also run separately and passed.
- Frontend: **32 passed**; production build **passed** (`tsc -b && vite build`).
- Opt-in HAPI integration: **1 passed** with the shared physician login, conditional
  idempotency and FHIR-only receiving reads after clearing capture memory.
- Live multi-user acceptance: **passed**, with independent MFA / first physician /
  second physician HTTP-only sessions through the web proxy on port 5173.
- Live seeding: six patients with active encounters/wards and all three Practitioners.
- Real Azure clean-letter processing matched Erika; processing the same letter for
  Max produced `block:identity_mismatch`, and physician approval was refused.
- MFA confirm/edit/reject/identity-confirm/approve/transfer and queue/workstation
  access returned 403; submitting entered the queue; a competing physician could
  read the case but could not claim or edit it while owned.
- Official validator: **0 errors, 38 warnings** (offline terminology/narrative/dosage
  warnings remain visible; no validation bypass or mock extraction was used).
- HAPI accepted **16 resources** for **8 clinical items**. Repeat transfer returned the
  same acknowledgment. Source PDF, both provenance agents, audit actors, source
  quotes/pages and creator/approver transfer-list visibility were checked.
- Example accepted transfer: `c8e7e004-e771-54ef-8ab4-e1ba8812c72c`, case
  `CASE-26-372B0AA0`. Later manual demos can create new cases normally.

Physical phone camera / HTTPS tunnel and visual browser layout remain manual checks;
no physical-phone or pixel-level browser verification is claimed.
