# SDD ledger — plan: docs/superpowers/plans/2026-11-16-unified-user-binding.md

## Setup

- Worktree: `C:\Users\zhuho\.codex\worktrees\unified-user-finish\wechat-miniprogram`
- Base: `14c391f` (`authorize bookings through confirmed bindings`), detached at the user's requested temporary worktree.
- Baseline: `node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/server.test.js tests/ui.test.js tests/bindings-ui.test.js` — 36 passed, 0 failed. Node emitted its SQLite ExperimentalWarning.
- The plan marks Tasks 1–4 complete. Existing commits: Task 1 `19e41d0`, Task 2 `1962adf`, Task 3 `55e1dd9`, Task 4 `14c391f`.

## Preflight Scan

### Shared Files and Interfaces

| Tasks | Shared file or interface | Finding |
|---|---|---|
| 1 and 2 | `server/service.js`, `server/providers.js`, account/provider contracts | Account persistence and WeChat provider setup precede binding routes and reuse the injected provider boundary. No conflict found. |
| 1 and 3 | `POST /account/phone` and WeChat `getPhoneNumber` code contract | Task 1 verifies and stores the code-derived phone; Task 3 sends only that code through API/store. The client must not receive the raw phone. No conflict found. |
| 1 and 4 | User role and stable account ID contracts | Role normalization keeps existing IDs; patient authorization resolves users from those IDs. No conflict found. |
| 1 and 5 | `elder`/`family` compatibility contract | Task 1 normalizes legacy server accounts; Task 5 must migrate local demo storage without restoring role distinctions. No conflict found. |
| 2 and 3 | Binding route contract consumed by `utils/api.js` and `utils/store.js` | The service routes and client actions use the same directional request model. No conflict found. |
| 2 and 4 | `server/service.js`, authorized patient list | The same active outgoing binding that appears in the patient list must authorize order creation. No conflict found. |
| 3 and 4 | `miniprogram/utils/store.js` | Binding operations and patient selection share the store; the unified user role must preserve both flows. No conflict found. |
| 3 and 5 | `miniprogram/app.json`, `miniprogram/utils/api.js`, `miniprogram/utils/store.js` | Task 5 removes record grants and sharing routes while preserving binding routes introduced by Task 3. No conflict found. |
| 4 and 5 | `miniprogram/utils/store.js`, unified user behavior | Task 5 removes elder/family role branches without changing the directed booking authorization implemented by Task 4. No conflict found. |
| 5 and 6 | `README.md` and final product/runtime documentation | Task 6 updates the user-facing project summary and test report after Task 5 sets the final identity, privacy, and product wording. No conflict found. |

### Per-Task Consistency

| Task | Internal consistency check |
|---|---|
| 1 | Account schema, role migration, verified phone provider, and server tests align. |
| 2 | Binding state transitions, one-use invite flow, and service/provider tests align. |
| 3 | Binding center actions, API/store methods, routes, and UI tests align. |
| 4 | Authorized patient list, server order validation, client selection, and regression tests align. |
| 5 | Unified role UI, removal of grant APIs/routes, brand/docs updates, and UI/API tests align. |
| 6 | Full tests, project/WXML/smoke checks, stale-copy scan, diff review, and documentation align. |

### Rulings

- Ruling: use the already approved candidate “安程医伴” in product strings and document that availability still requires WeChat platform verification — this is the name in the accepted plan; without access to the WeChat public-platform naming check, choosing a different candidate would not prove registration availability either — if the candidate is registered, the product will need another code-wide rename before release.
- Ruling: do not automate WeChat public-platform login or account creation; the official site shows a QR login page and no authenticated session is available — report availability as unverified — if the user expected an official availability result, it remains pending a user-authorized login/check.
- Ruling: create the Task 5 brief manually from its canonical Chinese plan section because `scripts/task-brief` only matches English headings (`Task N`) and returned “task 5 not found” for the plan's `任务 5` heading — keep the source plan unchanged and verify the brief against the plan — if the extraction omits a requirement, the task review will catch a scope gap.

## Progress

- Task 1: complete (existing commit `19e41d0`; marked complete in plan).
- Task 2: complete (existing commit `1962adf`; marked complete in plan).
- Task 3: complete (existing commit `55e1dd9`; marked complete in plan).
- Task 4: complete (existing commit `14c391f`; marked complete in plan).
- Task 5: complete (implementation and report committed in this worktree).
- Task 5: fix round 1/5 (2 addressed, 0 open; local demo records/reminders isolated by role and grants placeholder removed; commits `cc7fdd5..498ba91`).
- Task 5: complete (commits `14c391f..498ba91`, review clean).
- Task 6: complete (full validation passed; README, test report, plan and closeout report committed).
