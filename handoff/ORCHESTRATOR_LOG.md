# Orchestrator log

Rule from the user: every phase and every retry gets a NEW session; never send a second task to an
old one. If the orchestrator's context grows long, compact or hand over to a new session.

| Phase | Status | Commit | Notes |
|-------|--------|--------|-------|
| 0 | merged, tagged `phase-0-done` | f63e548 | see `phase-0.md` |
| 1 | merged, tagged `phase-1-done` | 9ee1bb0 | see `phase-1.md`; gate: lint, 70 tests, CLI hash check |
| 2 | merged, tagged `phase-2-done` | 5cef534 | gate: lint, 93 tests, offscreen launch; no hands-on GUI check |
| 3 | merged, tagged `phase-3-done` | 1b51ec3 | gate: lint, tests, 12 node tests; real toolbar popup and Firefox untested |
| 4 | merged, tagged `phase-4-done` | 53c8f05 | gate: lint, 166 tests, 20 node tests, ping in temp HOME; real browser install untested |
| 5 | merged, tagged `phase-5-done` | 7a69d7d | gate: lint, 242 tests, 21 node tests; no real site or desktop browser |
| 6 | merged, tagged `phase-6-done` | 0f1bab7 | gate on branch: lint, 288 tests, 26 node, e2e, headless Firefox; on main: all but Firefox. Remaining: real-desktop and real-website test |

User instruction (2026-12-01): "Continue and do not stop": run through Phase 6, gating and merging each.

User permission (2026-12-01): after all phases are finished, the screen may be used to test on the real desktop. Main browser: Firefox.
User permission (2026-12-01): "just download whatever you need" (testing tools). Report name, source and size of each download.

Real-desktop test (2026-12-01, user approved): running in a new session `grabbit-desktop-test` (local_2c2a54ba-89d4-4e0b-95be-e070212e6331), shared checkout; result expected in `handoff/desktop-test.md`.

Desktop test finished: all tried items passed (`handoff/desktop-test.md`). Coordinator rechecked
the downloaded files (ffprobe, full decode, hashes, zip test) and job rows; the on-screen items
rest on that session's report. Definition of done: all five ticked.

Popup noise fix (new session `grabbit-cut-noisy-popup`, 03af964): gate on branch lint, 288 pytest, 32 node, e2e; merged. Then `data_collection_permissions` added and Firefox minimum raised to 140 (lint, 288 pytest, 32 node, headless Firefox, e2e). Rebuilt, reinstalled; upload zip in `dist/`. Mozilla signing is the user's step.

Add-on ID changed to `grabbit-6e104b886eaf@grabbit.local`: Mozilla rejected the old one as a duplicate. Reinstall (host manifest must match), then upload the new zip.
