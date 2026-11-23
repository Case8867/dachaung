# Native mini-program visual redesign

The user approved implementation of the existing v11 design suite on 2026-11-23.
Baseline: `D:/Project/innovate/docs/miniapp/visual-redesign-2026-11-20/full-suite-v11`.

- [x] Inspect all 19 existing routes, data bindings and design references.
- [x] Run baseline tests: 27 passed.
- [x] Add shared typography, pale page palettes, icons and three-tab navigation.
- [x] Implement the approved homepage and edge-snapping assistant entry.
- [x] Restyle booking, directory, orders, health, family and guide pages in place.
- [x] Implement the sparse AI view, draft persistence, new conversations and history.
- [x] Verify behavior tests, WXML/WXSS compilation and available native runtime.

Keep existing APIs, authorization, async request guards and route names. Use real
data for all UI; do not substitute design-example names, QR codes or clinical data.
Keep original unrelated worktree changes. No framework migration or backend edits.

Verification: 38 tests passed; official compilers passed 23 WXML files and 24
WXSS files; JS/JSON checks passed for 37 scripts. Native simulator checks covered
home, booking entry, order navigation/filtering, profile navigation, assistant
tap/drag, replies, new conversations, history and composer placement. Physical
device keyboard, large-font settings and remaining page walkthroughs are pending.
See `docs/miniapp/visual-implementation-2026-11-23.md` for the delivery record.
