# Native mini-program visual implementation

Date: 2026-11-23

Implemented the approved v11 design directly in the existing native WeChat
mini-program. Design source:
`D:/Project/innovate/docs/miniapp/visual-redesign-2026-11-20/full-suite-v11`.

## Scope

All 19 existing pages retain their route names: home, form, orders, detail,
directory, records, record-detail, reminders, family, me, messages, chat, square,
service, guide-profile, income, guide-reviews, review and location.

- Home uses the stronger jade background, four larger multicolor service icons,
  a pale booking action and a prominent visit time.
- Inner pages use near-white blue, apricot, lavender and gold gradients, restrained
  headings, thin separators and clearer module spacing. Primary content uses 18px
  text, with larger service times and important information.
- Shared components provide local PNG icons, restyled choice fields and three
  navigation tabs: home, orders and profile.
- The assistant opens as a normal page. Its floating button can be dragged,
  snaps to the nearest edge on release and persists its position. Placement
  avoids nearby main controls and the home assistant/family entry areas.
- The AI page has smaller suggested questions, open reply text, pale user bubbles
  and a multiline composer. Drafts, new conversations and up to 12 local history
  entries are supported. Failed requests retain the question for retry.
- Human companion chat remains a separate page, reachable from profile and
  applicable order actions.

The existing API/store modules, authentication and business permissions remain in
use. City/hospital selection, booking steps, order actions, records, reminders,
family binding and companion workflows use the existing business operations.
No backend, framework or real AI provider migration was introduced.

`miniprogram/config.js` remains in its original `demo` mode. Simulator AI replies
therefore verify the existing demonstration behavior, not a deployed AI service.
UI data comes from existing stores and service responses; no design-example QR
codes or clinical documents were substituted for unavailable data.

## Verification

Executed successfully after the final component change:

```powershell
node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/ui.test.js tests/bindings-ui.test.js tests/redesign.test.js
python tools/check-project.py --compiler-dir 'D:/Develop Tool/微信web开发者工具/resources/app.asar.unpacked/node_modules/wcc-exec'
./tools/check-wxml.ps1
git diff --check
```

Results: 38 tests passed, zero failures. Official WXML compilation passed 23
files; WXSS compilation passed 24 files. JS/JSON checks passed for 37 scripts,
and page WXML structure checks passed for all 19 pages. The whitespace check
passed with existing line-ending conversion warnings.

The added behavior tests cover navigation, floating-button edge snapping and
control avoidance, drag/tap distinction, conversation history and drafts,
request failure recovery, order filters and account-change response isolation.

WeChat Developer Tools Stable 2.02.2608080 ran the modified project. Observed and
tested in the native simulator: home and booking entry, profile navigation, order
tab and empty-state filtering, floating assistant tap and drag-to-edge behavior,
AI suggested question/reply, new conversation, history restoration, and composer
placement near the bottom safe area. No red runtime errors were observed during
those walkthroughs. Every page was compiled, but not every page action was
manually exercised in the simulator.

Physical iOS/Android keyboard behavior, large-font settings, multiple screen sizes,
production API integration and real upload/binding flows still require device and
service testing. No real reservations, cancellations or external chat messages
were submitted for this visual verification.

## Maintenance

- Shared styles: `miniprogram/app.wxss`.
- AI entry: `miniprogram/components/assistant-entry/`.
- AI page: `miniprogram/pages/messages/`.
- Main navigation: `miniprogram/custom-tab-bar/`.
- Local UI assets: `miniprogram/assets/ui/`, including the Lucide license.
- Asset regeneration: `tools/build-ui-assets.cjs`; pass the existing reference
  renderer directory containing `render-miniapp-reference-v2.cjs` and
  `lucide-icons/`. Generated PNGs have no runtime package dependency.

Pre-existing unrelated working-tree modifications and deletions were preserved.
This change has not been committed, uploaded or published.
