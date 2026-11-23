# Phone Account Frontend Integration

Date: 2026-11-23

## Scope

Updated the existing native WeChat mini-program frontend and
`D:/Project/innovate/docs/miniapp/backend-integration.md` (version 1.1).
No backend code, deployment, upload or release was changed.

- My account now shows a sign-in/register entry when signed out and the cached
  server account summary when signed in. The workbench and direct role switch
  were removed. Startup restores a role from a session, not a standalone role flag.
- A new login page offers user/companion identity selection, SMS or password
  login, phone verification and custom password registration, password recovery,
  password visibility controls and resend countdowns.
- Registration does not automatically log in. Production companion registration
  requires a backend review before login. Confirmation passwords stay local.
- Internal return routes are allowlisted and checked against the signed-in role.
  Old responses cannot save a local session after hiding/unloading the page;
  returning to the page restores usable buttons.
- Session replacement/logout clears account, verified-phone display and the old
  session's assistant cache. A logout 401 also clears local state; other logout
  errors retain the session so the user can retry.

## Backend Boundary

The frontend calls four new anonymous POST routes, relative to `/api/v1`:
`/auth/sms-code`, `/auth/register`, `/auth/login`, `/auth/password/reset`.
They are not implemented in the existing backend by this change. The integration
document specifies payloads, results, SMS challenge isolation, password storage,
review states, existing WeChat account compatibility and acceptance cases.

The original `/auth/wechat` client wrapper remains reserved; the login page does
not call it. Existing business endpoints and WeChat phone authorization remain.

Configuration stays in `demo` mode. Demo accounts/passwords live only in runtime
memory; verification code `123456` is explicitly shown as a demonstration with no
real SMS. Credentials are not written to device storage. Demo companion approval
is for preview only. API failures never fall back to demo authentication.

## Verification

Executed after the final behavior and visual changes:

```powershell
node --test --test-isolation=none tests/*.test.js
python tools/check-project.py --compiler-dir 'D:/Develop Tool/微信web开发者工具/resources/app.asar.unpacked/node_modules/wcc-exec'
./tools/check-wxml.ps1
```

- 62 tests passed, zero failures.
- Official compilers passed 24 WXML and 25 WXSS files.
- JavaScript/JSON checks passed for 41 scripts; page structure checks passed for
  all 20 pages.
- All 140 static page icon/image references and both password visibility icon
  states resolve to local assets.
- Documentation checks passed: 20 pages, 48 endpoints (41 active, 2 supporting,
  5 reserved), 26 parseable JSON examples and 22 existing source links.
- WeChat Developer Tools Stable 2.02.2608080 displayed the signed-out My account
  entry, identity choice, user SMS/password forms and companion SMS form. Login
  method switching and the final underline/icon appearance were observed in the
  native simulator. Automated page tests cover registration, pending review,
  successful login, return routing, duplicate sending and late responses.

Not verified: real SMS delivery, production credential verification, backend
review configuration, physical iOS/Android keyboards and large-font settings,
or a complete manual walkthrough of registration and password recovery on a
physical device. No real account was created or password reset externally.
