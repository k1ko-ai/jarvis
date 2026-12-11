# Backlog: tasks for later

Small tasks found along the way that do not belong to the current phase. Each one is done only
with the owner's go-ahead, on its own branch or as part of a later phase.

| # | Found | Task | Why later | State |
|---|-------|------|-----------|-------|
| B-1 | 2026-12-07, Phase 3M part 1 | **Update `i18next`** (frontend). `npm audit`: one moderate advisory, "i18next deepExtend recurses into inherited built-ins, allowing corruption of shared built-in objects (DoS)", affects versions below 26.3.4; the project uses `^25.10.10`. The fix is a new major version (27.x, also `react-i18next` to match): check the release notes for breaking changes, update, then run `scripts\test.ps1` (the i18n test checks that ru/uz/en cover every key). | Present before Phase 3M; a major update is out of scope for part 1. Translations are built into the app, not loaded from outside, so the risk is low. | Open |
