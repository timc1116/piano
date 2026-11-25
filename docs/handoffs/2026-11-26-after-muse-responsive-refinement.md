# Muse responsive layout refinement handoff

## Current state

The Start screen and Recording Review have responsive layout refinements over the shared Muse styling and English UI. Project/user/model content remains verbatim, fixed interface captions default to English, and no music-processing behavior or feature callback was intentionally changed.

The Home screen uses two columns for local-material import and project/installation settings, with a shorter open-project action label and screen-safe positioning. Recording Review uses a compact summary/drop/version/playback area. Long control groups on note editing, edit-range protection, meter, account, and climax-arrangement pages are split into rows.

## Changed files

- `piano_assistant/review_ui.py`
- `piano_assistant/ui_theme.py`
- `piano_assistant/ui_language.py`
- `piano_assistant/climax_ui.py`
- `tests/test_home_ui.py`

## Verification

- Home + climax UI files: 12 passed.
- UI language/layout file: 7 passed.
- Sample-drop, piano-roll, and beat-review files: 39 passed.
- Added Home geometry test passes.
- `python -m compileall -q piano_assistant` and `git diff --check` pass.
- The six files in one pytest process produced two timing failures (provider-start wait of 5 seconds and climax-job wait of 10 seconds); each failing test passed individually. Tk/ttk teardown diagnostics also appear.
- Computer Use could not capture the running Tk window. Desktop visual acceptance has not occurred.

## Next step

Restart Muse only when safe with respect to the user's open project state, then visually inspect the Home screen and Recording Review at the user's display size. The existing app window was visible to the accessibility service only as an off-screen frame, and its screenshot was unavailable. Collect concrete feedback before further visual changes. Do not alter musical processing behavior as part of this acceptance step.

## Background documentation

- `MEMORY.md`
- `HANDOFF.md`
- `docs/iterations/v0.6-muse-ui-redesign.md`
- `docs/iterations/v0.6-ui-english.md`
