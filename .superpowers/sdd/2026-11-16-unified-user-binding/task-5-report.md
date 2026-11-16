# Task 5 Report: Unified User UI, Private Records, and Product Name

## Result

Implemented Task 5 on baseline `14c391f` in the assigned worktree. Ordinary accounts now normalize to `user`; `guide` remains distinct. The existing binding API and sample business records are retained. Record sharing UI, route, and client grant methods are removed. Documentation identifies record access as owner-only and says the WeChat public-platform availability of “安程医伴” still needs manual name verification.

## TDD Evidence

RED command:

```powershell
node --test tests/ui.test.js tests/api.test.js
```

Expected RED result: 3 failures and 7 passes. The three new assertions failed for the intended missing behavior:

- `legacy local roles migrate to user while guide remains distinct`: actual stored role was `elder`, expected `user`.
- `record grant methods are not exposed by the client API`: actual `createGrant` export was present (`true`), expected absent (`false`).
- `user-facing pages do not expose record sharing or local-demo annotations`: page templates still contained local-demo annotations and a record-sharing entry.

The command exited non-zero as expected. No production implementation was changed before this RED run.

GREEN / focused command:

```powershell
node --test tests/ui.test.js tests/api.test.js tests/store.test.js tests/upgrade.test.js
```

Result: **23 passed, 0 failed**. This includes the new role migration, shared-page copy/route assertion, and API export assertion, plus store and upgrade regressions.

Additional checks:

```powershell
python tools/check-project.py
./tools/check-wxml.ps1
git diff --check
```

Results: JavaScript/JSON check passed for 37 scripts; WXML structure passed for 19 templates; `git diff --check` passed after cleanup.

## Changes

- App startup migrates stored `elder` and `family` values to `user`, retains `guide`, and writes the normalized value back. The development role selector now offers only `user` and `guide`.
- Home and Me use unified user copy. Login accepts only `user` and `guide`; logout resets to `user`.
- Removed local-demo, demo identity, and synthetic-data hints from user-facing WXML and removed demo suffixes from operation toasts. Kept the underlying sample order, record, reminder, directory, guide, and income fixtures intact.
- Removed record-share button and handler, share page route and files, record grant API/store methods, and legacy family API/store client methods. Removed the obsolete server `/family` read route. Binding routes and provider page target remain.
- Record page copy states that records and reminders are private to the account; record detail has no share action. Server record endpoints remain unconfigured and expose no sharing behavior.
- Updated app/home titles and AI system prompt to “安程医伴”; README, API contract, server README, miniapp progress, and change design describe roles, binding permissions, record privacy, required `PHONE_LOOKUP_SECRET`, and manual platform name verification.

## File List

- `.superpowers/sdd/2026-11-16-unified-user-binding/task-5-report.md` (added)
- `.superpowers/sdd/2026-11-16-unified-user-binding/progress.md` (Task 5 status updated)
- `README.md`
- `docs/api-contract.md`
- `docs/miniapp/change-design.md`
- `docs/miniapp/progress.md`
- `miniprogram/app.js`
- `miniprogram/app.json`
- `miniprogram/pages/chat/index.wxml`
- `miniprogram/pages/detail/index.js`
- `miniprogram/pages/detail/index.wxml`
- `miniprogram/pages/directory/index.wxml`
- `miniprogram/pages/form/index.js`
- `miniprogram/pages/form/index.wxml`
- `miniprogram/pages/guide-profile/index.wxml`
- `miniprogram/pages/guide-reviews/index.wxml`
- `miniprogram/pages/home/index.js`
- `miniprogram/pages/home/index.json`
- `miniprogram/pages/home/index.wxml`
- `miniprogram/pages/income/index.wxml`
- `miniprogram/pages/location/index.wxml`
- `miniprogram/pages/me/index.js`
- `miniprogram/pages/me/index.wxml`
- `miniprogram/pages/messages/index.wxml`
- `miniprogram/pages/orders/index.js`
- `miniprogram/pages/orders/index.wxml`
- `miniprogram/pages/record-detail/index.js`
- `miniprogram/pages/record-detail/index.wxml`
- `miniprogram/pages/records/index.js`
- `miniprogram/pages/records/index.wxml`
- `miniprogram/pages/reminders/index.wxml`
- `miniprogram/pages/review/index.js`
- `miniprogram/pages/review/index.wxml`
- `miniprogram/pages/service/index.js`
- `miniprogram/pages/service/index.wxml`
- `miniprogram/pages/share/index.js` (deleted)
- `miniprogram/pages/share/index.json` (deleted)
- `miniprogram/pages/share/index.wxml` (deleted)
- `miniprogram/pages/share/index.wxss` (deleted)
- `miniprogram/pages/square/index.wxml`
- `miniprogram/utils/api.js`
- `miniprogram/utils/location.js`
- `miniprogram/utils/store.js`
- `server/README.md`
- `server/providers.js`
- `server/service.js`
- `tests/api.test.js`
- `tests/ui.test.js`

## Self-Review and Open Items

- Confirmed no user-facing WXML contains `本机模拟` or `仅本机`; home and Me no longer branch on elder/family identities. Share route, page files, and grant client exports are absent.
- Binding API remains intact. Server patient/order authorization remains binding-based; this task only removed the unused legacy family list route. Records continue to return an owner-scoped empty list or an unconfigured-service error; no sharing authorization was added.
- No credentials, phone numbers, or changes to sample business records were introduced.
- The WeChat public-platform name check has not been performed. “安程医伴” remains a candidate requiring manual verification before release.
- WXML structural validation passed, but this task did not run the WeChat developer tool simulator or real-device verification.
