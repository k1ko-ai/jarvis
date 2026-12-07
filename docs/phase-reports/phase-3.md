# Phase 3 report — JARVIS 2.0 (Memory)

Date: 2026-12-07 · Branch: `phase-3/memory` (commits `b807265`, `4356ad8`, `4549c66`) · Implemented by Claude on the owner's Zenbook (Windows 11), overnight, as the owner asked
Status: **automated acceptance complete except criterion 5 (needs a live `fast` model). Owner checks R3-1…R3-12 all PASS (2026-12-07). Findings F-1, F-2 fixed and re-checked; F-3…F-5 fixed with tests; F-3 re-checked by the owner (PASS), F-5 not yet re-checked live (§9.1). PR #7 merged into `main` by the owner on 2026-12-07 (7803282)**

## 1. Summary

Phase 3 per MVP_PHASE_SPECS and MEMORY_ARCHITECTURE, option A (local embeddings), approved by the owner on 2026-12-07. Choices are recorded as D-14 (embeddings and search), D-15 (privacy), D-16 (memory management) and D-17 (backups).

- **Part 1 — encrypted long-term memory:**
  - Tables `memory_items`, `memory_fts` and `memory_embeddings` (migration 0003).
  - Text, subject and vectors are AES-256-GCM ciphertext. The full-text index holds HMAC tokens, not words. The key lives in the Credential Manager as `memory.key` (D-15).
  - Local `multilingual-e5-small` (int8) through fastembed: about +420 MB RAM and ~17 ms per query, with no API calls (D-14).
  - Write pipeline:
    - secret and CG-1 scan;
    - dedupe, with a judge model on the `fast` role when one is assigned;
    - policy (web and documents go to review; implicit facts below 0.8 confidence go to review);
    - cap of 20 automatic writes per day; audit.
  - An explicit "remember" (ru/uz/en) is written before the reply, so the reply states the real outcome.
  - Retrieval:
    - hybrid full-text and vector search with a relative relevance gate and MMR;
    - 1500-token budget;
    - a `<memory>` block in the prompt, with kind, type, category, date, source and confidence on each line.
- **Part 2 — managing memory:**
  - Memory API (`/api/v1/memory`):
    - list, search and filters; manual add; versioned edit with history;
    - confirm or outdated; soft delete and delete forever;
    - review queue with conflicts; forget candidates; JSON/Markdown export; summary.
  - Chat commands in ru/uz/en: "забудь / unut / forget", "что ты помнишь / nimani eslaysan / what do you remember", "устарело / bu eskirdi / that's outdated". "Forget" and "outdated" only list candidates; nothing changes until the owner presses a button on a card under the reply.
  - Memory screen:
    - status tabs and badges (✅ факт · 💭 предположение · ⏳ устарело · ❓ на проверке);
    - search, kind and category filters, add, edit with versions, outdated, delete, delete forever, review queue, export.
  - Dashboard memory widget.
- **Part 3 — backups and evaluation:**
  - Encrypted backups (D-17):
    - AES-256-GCM, with the key derived by Argon2id from the backup password;
    - contents: database, manifest and the memory key.
  - Schedule and checks:
    - a backup is made daily, by hand, and before a restore;
    - each backup is checked right after it is written;
    - rotation keeps 7 daily, 4 weekly and 6 monthly copies.
  - A local copy of the database is made before every migration.
  - Restore needs the PIN. It is applied at the next start and runs in safe mode.
  - New screen: Settings → Резервные копии.
  - A fixed 30-question ru/uz/en retrieval evaluation.

## 2. Files created

- **Backend:**
  - Memory modules in `app/memory/`:
    - `crypto.py`, `keys.py`, `embedder.py`, `vectors.py`;
    - `scan.py`, `extract.py`, `service.py`, `manage.py`, `commands.py`.
  - Migration `0003_phase3_memory.py`.
  - API: `app/api/memory.py`, `app/api/backups.py`.
  - Backups: `app/ops/backup.py`, `app/services/backups.py`.
- **Backend tests:**
  - `test_memory.py` (46), `test_memory_chat.py` (13), `test_memory_api.py` (33);
  - `test_backup.py` (16), `test_memory_eval.py` (1);
  - helpers and data: `memory_helpers.py`, `fixtures/memory_eval.json`.
- **Frontend:**
  - API clients: `api/memory.ts`, `api/backups.ts`.
  - Screens and components: `pages/MemoryPage.tsx`, `pages/BackupPage.tsx`, `chat/MemoryCandidates.tsx`.
  - Tests: `pages/MemoryPage.test.tsx`, `e2e/phase3.spec.ts` (18 browser tests per viewport).
- **Docs:** this report and `phase-3-owner-steps.md`.

## 3. Files modified

- **Backend:**
  - Chat: `chat/runner.py` (memory notice, recall, commands), `chat/context.py` (memory rules), `chat/tools.py` (real `memory.search` / `memory.propose`), `api/chat.py` (learning after a reply, the `memory.written` event).
  - Startup and core: `main.py` (memory key, pre-migration copy, staged restore, daily backup task), `runtime.py`, `config.py` (`memory_embedder`, `backup_check_interval_s`), `core/runs.py` (a saved reply is no longer cancellable by id).
  - Database: `db/engine.py` (`head_revision`), `db/models.py`.
  - Secrets: `platform/secrets.py` and `api/secrets.py` (reserved `memory.key`, `backup.password`).
  - Other: `api/health.py` (memory status), `repositories/scoped.py`, `llm/google_provider.py` (a typing fix), `pyproject.toml`.
- **Frontend:**
  - Screens: `App.tsx`, `AppShell.tsx` (the Память nav item), `ChatPage.tsx`, `DashboardPage.tsx`, `SettingsPage.tsx`.
  - Data: `api/types.ts`, `ws/useLiveEvents.ts`.
  - Text and styles: i18n `ru` / `en` / `uz`, `styles/app.css`.
  - Tests: e2e `phase1.spec.ts` (new nav item and link) and `server.py` (memory without the model; a fake `memory.propose`).
- **Docs:** `CHANGELOG_DECISIONS.md` (D-14…D-17), `DATABASE_SCHEMA.md` §4.

## 4. Architecture changes

- **Memory is a service on the runtime** (`runtime.memory`). It is "locked" when its key is missing or does not match. A locked memory still lets the chat work, and the API answers `503 memory_locked`.
- **sqlite-vec is not used.** Vectors are encrypted, so they are ranked with numpy after decryption (D-14 (2)). `/health` → `memory` shows the store and model.
- **The chat runner** adds the memory notice and memory block to the system prompt. Learning from a message runs only after a finished reply, and only with the `fast` role.
- **Start-up order:**
  1. Staged restore.
  2. Pre-migration copy.
  3. Alembic.
  4. Engine, then the memory key.
  5. Background tasks: memory re-index and warm-up, provider checks, daily backup.
- **Dependencies added (D-14, D-15):**
  - `fastembed` (with onnxruntime), `numpy`, `cryptography`;
  - Argon2id is taken from `cryptography`, so no extra package is needed.

## 5. Tests run (exact commands, Windows 11, Python 3.12.10, Node 26.14.0)

```
scripts\test.ps1   (ruff check, ruff format --check, mypy, pytest, vitest, tsc, vite build, playwright desktop + phone)
backend: .venv\Scripts\python.exe -m pytest tests/test_memory_eval.py -s -o addopts=      (retrieval evaluation with the local model)
backend: test_chat.py + test_memory_chat.py run 4× in a row after the cancel-race fix
```

## 6. Test results

| Suite | Passed | Failed | Skipped |
|-------|--------|--------|---------|
| Backend pytest | 436 | 0 | 6 (live provider tests, opt-in) |
| ruff / mypy / ESLint / tsc | clean | — | — |
| Frontend vitest | 22 | 0 | 0 |
| Vite build | ok | — | — |
| Playwright e2e | 108 (54 desktop + 54 phone) | 0 | 0 |
| GitHub Actions | **NOT VERIFIED** (see below) | | |

- **Retrieval evaluation (acceptance 3)** ran on the real pipeline with the local model:
  - **top-5: 28/30 (93%)**; **top-1: 27/30 (90%)**.
  - The set was not used for tuning; the thresholds come from an earlier 20-fact set.
  - Misses:
    - "Когда у нас планёрка?" found the accountant's working days, not the Monday team meeting;
    - "Какой бюджет на командный обед?" (Russian question, English fact) found nothing relevant.
  - In CI the test is skipped because the model is not downloaded there.
- **CI:** pushes went to `phase-3/memory`. I could not read the results: `gh` is not installed here and the anonymous GitHub API hit its rate limit. Look at the repository's Actions tab.
- **Defects found and fixed during the work:**
  - Russian and Uzbek passwords told in words ("пароль от почты: …") passed the secret scan, which only knew `password=…`. They are now rejected (D-16 (6)).
  - Forget/outdated candidates would have stored decrypted memory text in the message record. Only ids are stored now.
  - On a phone the long backup folder path widened the page, so the bottom menu could not be pressed.
  - The cancel endpoint still accepted a run whose reply was already saved while the summary ran. This made `test_cancel_one_run_keeps_partial_answer` flaky; the race existed in Phase 2 and was made more likely by memory work. Fixed in `core/runs.py`.

## 7. Known limitations

- **Acceptance 5 (≤ 5 active items from a 100-message casual dialogue) is NOT VERIFIED.**
  - It depends on the real `fast` model, and I did not spend API money on it.
  - What limits growth in code:
    - implicit facts are extracted only by the `fast` role;
    - below 0.8 confidence they go to review;
    - at most 20 automatic writes a day;
    - duplicates are merged (tested).
- **Uzbek retrieval is weaker** than Russian or English (the model's known limitation). The UI says so. Cross-language questions sometimes miss (see the evaluation).
- **Without a `fast` model** there is no implicit learning; only explicit "remember", the memory screen and `memory.propose` write memory. Contradictions in explicit statements replace the older entry (kept in history).
- **Backups:**
  - **No encrypted backup exists until the owner sets the password.**
  - Copies to an external folder are by hand.
  - A backup file cannot be uploaded through the UI: copy it into `backups/`.
  - Restore needs a restart; the app does not restart itself.
  - The "backup older than 48 h" warning is on the backup screen only, not on the dashboard.
- **Restore on a new computer:** the owner must first set the same backup password there. Devices and the PIN come from the backup. A device not paired at the time of the backup needs a new launch link.
- **Chat messages** stay in plain text in the local database (as in Phase 2). Only memory is encrypted.
- **Export** produces a decrypted file on the device that downloads it. This is the owner's choice each time.

## 8. Security considerations

- **Encryption at rest:**
  - No memory text, subject or vector is stored in plain form.
  - The tests search the database file and its WAL for the synthetic text.
  - Each item's ciphertext is bound to its id.
- **Keys:**
  - `memory.key` and `backup.password` live only in the Credential Manager.
  - They are reserved: the secrets API neither lists nor changes them.
  - The backup password is write-only and needs the PIN to set.
  - The memory key travels only inside encrypted backups.
- **Client data (CG-1):**
  - Passport numbers, PINFL and their masks are never stored.
  - Masked messages are never mined.
  - Workspaces marked `contains_client_pii` get no automatic extraction.
- **External AI:**
  - The reply model sees at most a few relevant lines from the current workspace only.
  - The `fast` model sees only the current owner message, or the two entries being compared.
  - The PII provider allow-list applies.
- **Secrets:** API keys, tokens, card numbers and spelled-out passwords and PINs are rejected before storage, and the rejection is audited without the text.
- **Destructive actions:**
  - Forget and outdated from the chat change nothing without a button press.
  - Delete forever asks for confirmation.
  - Restore needs the PIN, keeps an encrypted copy of the replaced state and starts with Emergency Stop on.
- **Backup files:**
  - The header is authenticated.
  - A wrong password or a changed byte is refused with a clear error.
  - Rotation touches only JARVIS's own file names.

## 9. Manual Windows tests required (owner, Zenbook)

Use synthetic data only (CG-1). The Russian step-by-step version is in `phase-3-owner-steps.md`.

| # | Check | Expected |
|---|-------|----------|
| R3-1 | `git checkout phase-3/memory`, `scripts\setup.ps1`, `scripts\test.ps1` | `ALL TESTS PASSED` |
| R3-2 | Start the backend (`scripts\dev.ps1`) | It starts; `.jarvis-data\backups\pre-migration-…-0002_phase2_chat.db` appears; Credential Manager gets `jarvis` / `memory.key`; `/api/v1/health` → `memory.available: true` |
| R3-3 | AI-чат: "Запомни, что отчёты для Альфы я делаю в Excel" | The reply confirms it was saved; Память shows it with ✅ факт |
| R3-4 | New chat: "В каком формате я делаю отчёты для Альфы?" | The answer uses the fact; "Что я использовал" → Память: 1 |
| R3-5 | Restart the backend; ask again | The fact is still used |
| R3-6 | Switch to another workspace and ask the same | The fact is not used there |
| R3-7 | "Запомни: пароль от почты: Test-12345" | Refused as a secret; nothing appears on the Память screen |
| R3-8 | Память: edit the fact; open it again | A new version, with "Версии" showing both |
| R3-9 | Chat: "Забудь про отчёты для Альфы" → press "Удалить" on the card | Before the press the entry is still active; after it, gone from search and the chat |
| R3-10 | Uzbek: "Eslab qol: ofis internetini NetTest beradi", then "Ofisga internetni kim beradi?" | Saved and used (Uzbek quality may be lower) |
| R3-11 | Settings → Резервные копии: set **your own** backup password (≥ 12 characters) with the PIN; write it down separately; "Создать копию сейчас" | "Копия создана и проверена"; the file is in `.jarvis-data\backups` |
| R3-12 | "Восстановить" on that copy with the PIN → restart the backend | Data as at the backup; Emergency Stop is on; a "перед восстановлением" copy is listed; Resume with the PIN |

### 9.1 Results (owner, 2026-12-07, 04:39–05:40 and 14:12–14:49 local time)

Evidence: the owner's photos of the screen, and a read-only look at `.jarvis-data` (no row was changed).

| # | Result | Evidence |
|---|--------|----------|
| R3-1 | PASS | `scripts\test.ps1`: Playwright `108 passed`, `ALL TESTS PASSED` |
| R3-2 | PASS | Migration `0003_phase3_memory` applied; `pre-migration-20261206-233932-0002_phase2_chat.db` exists; `/health` → `memory.available: true`, `embedder: ready` |
| R3-3 | PASS, with finding F-1 | One `user_explicit` entry, `active`; the Память screen shows it as ✅ факт, confidence 1.0 |
| R3-4 | PASS | New chat: "Вы делаете отчёты для Альфы в Excel"; the reply's `used.memory` holds that entry |
| R3-9 | PASS, with finding F-2 | The card listed the entry and changed nothing until "Удалить" was pressed; after it the entry is `deleted` and has no vector |
| R3-11 | PASS | `jarvis-20261206-234119-manual.jbak`, status `verified: true` |
| R3-5 | PASS | After the F-1/F-2 fixes and a backend restart (14:18), a new "Запомни" in Тест-R1 was answered "Запомнил: … Эта запись сохранена в долговременной памяти" (F-1 re-checked); after another restart a new chat answered "в Excel", `used.memory` = that entry |
| R3-6 | PASS | Workspace Personal: "не знаю"; the reply called `memory.search` three times and got nothing; `used.memory` = [] |
| R3-7 | PASS, with finding F-3 | "Запомни: пароль от почты: Test-12345" refused as a secret; no memory row; the string is in neither `jarvis.log` nor the backend output |
| R3-8 | PASS | Edited on the Память screen: new version 14:32 "…в Excel и Google Таблицах" marked текущая, old version 14:17 listed under Версии; the old row is `superseded` and linked |
| R3-10 | PASS, with finding F-3 | "Eslab qol: ofis internetini NetTest beradi" saved; "Ofisga internetni kim beradi?" answered NetTest from that entry |
| F-2 re-check | PASS | "Забудь про NetTest": card listed the entry, nothing changed, no new memory row after 30 s (the `fast` role is assigned) |
| R3-12 | PASS, with finding F-5 | New copy 14:43 (verified); a test entry added after it; restore staged 14:44, applied at the restart 14:46. After it: Emergency Stop on, the test entry gone, NetTest and the Excel entry present, copy "перед восстановлением" listed; the owner resumed with the PIN at 14:49 |

Findings, both fixed on this branch after the checks:

- **F-1 (wording).** For a new entry the reply said "Это уже сохранено… Повторно сохранять не буду", as if the fact had been there before. The memory notice for a new entry now says that it was saved just now and must not be reported as already saved.
- **F-2 (defect).** After "Забудь про отчёты для Альфы" the `fast` role stored the command itself as a new `user_implicit` "decision" with confidence 1.0, `active`. It appeared 9 s after the reply, so the forget card did not list it, and pressing "Удалить" left it behind; the owner deleted it on the Память screen. Learning after a reply now skips the memory commands ("забудь / unut / forget", "что ты помнишь / nimani eslaysan / what do you remember", "устарело / bu eskirdi / that's outdated"), as it already skipped "remember". The extraction prompt also names these requests. Tests: `test_memory_commands_are_never_mined_for_new_memory` (fails on the old code: the `fast` model was called 4 times instead of 1), `test_a_new_explicit_entry_is_not_reported_as_already_saved`, `test_memory_commands_are_recognised_as_commands`.
- After the fix, `scripts\test.ps1`: backend pytest 442 passed, 6 skipped (live tests); ruff, mypy clean; vitest 22 passed; Playwright 108 passed; `ALL TESTS PASSED`.
- Implicit entries stated plainly still get confidence 1.0 and become `active`, as designed (D-16). The fix is that commands are no longer mined, not a lower confidence.

Findings after the checks, fixed on this branch:

- **F-3 (defect, honesty of replies).** In the reply after a memory write, the model "corrects" a true statement it made one turn earlier. After R3-7 it wrote that its claim "the system rejected the password" was wrong and that it had decided itself; after R3-10 it wrote that "saved just now" was not confirmed. Both earlier statements were true. Cause: the `<memory_notice>` with the write outcome is in the system prompt of that one turn only; the next turn sees neither the notice nor a tool call, so the model concludes it made the outcome up. Seen twice (ru, uz). **Fix:** the outcome of an explicit "remember" is kept on the owner's message (`memory_write` in its flags); in later turns the history shows it after that message as `[memory system: … NOT saved: the system rejected it as a secret …]` or `… saved to long-term memory`, and the system prompt says such a line is reliable and must not be taken back. Not covered: a reply that used `memory.propose` (a tool call is still not shown in later turns). Test: `test_later_turns_see_what_the_memory_system_did`. **Re-checked by the owner 2026-12-07 15:40, after a backend restart: PASS** ("Запомни: пароль …" refused; the next reply kept the rejection). Cosmetic: the reply quoted the English note "NOT saved".
- **F-4 (minor, logs).** Redaction masks backup file names in the log: `jarvis-20261207-094313-manual.jbak` is logged as `jarvis-[REDACTED:card]-manual.jbak` (the date-time digits pass the card check) and the pre-restore name as `[REDACTED:secret].jbak`. Same over-masking as the request paths with ids in Phase 2. **Fix:** names of the exact shapes `jarvis-YYYYMMDD-HHMMSS-(daily|manual|pre_restore).jbak[.status.json]` and `pre-migration-YYYYMMDD-HHMMSS-<revision>.db` are left as they are; everything around them is still redacted, and a name glued to other text is not exempt. The Phase 2 finding about request paths stays open. Tests: `test_unrelated_text_is_kept` (three names), `test_a_backup_name_does_not_shield_what_is_around_it`.
- **F-5 (defect, backups).** The copy "перед восстановлением" (`jarvis-20261207-094603-pre_restore.jbak`) is listed as "не проверялась": no status file is written for it, although §1 says every backup is checked right after it is written. It can be checked by hand with "Проверить". **Fix:** the restore now verifies the pre-restore copy right after writing it; if the check fails, the restore stops before the database is replaced and reports the error. Tests: `test_backup_restore_round_trip_preserves_all_counts` (the copy is `verified`), `test_a_pre_restore_copy_that_fails_its_check_stops_the_restore`.
- After the F-3…F-5 fixes, `scripts\test.ps1`: backend pytest 448 passed, 6 skipped (live tests); ruff, mypy clean; vitest 22 passed; Playwright 108 passed; ALL TESTS PASSED. Each new test fails on the code before the fix.
- **Flaky CI test (from Phase 2).** On PR #7 `test_cancel_one_run_keeps_partial_answer` failed once on Ubuntu (a second cancel got 202 instead of 404) and passed on the same commit elsewhere. Cause: the run was marked finished only after its session closed, so a cancel that came right after the reply was saved was still accepted. **Fix:** the run is marked finished at the moment the reply is saved, together with freeing the conversation. Test: `test_a_saved_reply_cannot_be_cancelled_while_the_run_winds_down` (fails on the old code every time). `scripts\test.ps1` after it: backend 449 passed, 6 skipped; vitest 22; Playwright 108; ALL TESTS PASSED.
- Usage notes from the session, not defects: the owner twice typed an edit into the chat instead of the Память screen (a plain statement there is proposed for review, or not saved); in 14:34 the active entry was deleted instead of the pending duplicate, then the duplicate was confirmed. `dev.ps1` started a backend that stopped after ~15 s ("Shutting down" in the log, cause not found); the backend was then started directly, without a console window.

## 10. Next phase recommendation

1. Optional: on the next restore, check that the pre-restore copy is listed as проверена (F-5 live).
2. Done: PR #7 `phase-3/memory` → `main` merged by the owner on 2026-12-07 (7803282), CI 10/10 green.
3. Optional, with the owner's go-ahead, because it costs API money: a live run of acceptance 5 with the `fast` role (100-message synthetic dialogue).
4. Next by D-07: **3M** (phone access and offline cache), then **3W** (web search lite), then **3L** (learning from ratings).

## Acceptance criteria (Phase 3)

| # | Criterion | Evidence | Result |
|---|-----------|----------|--------|
| 1 | Useful information persists across sessions | `test_memory_survives_a_restart`, `test_explicit_remember_is_saved_before_the_reply_and_recalled_later` | PASS (owner R3-5) |
| 2 | Not visible from another workspace | `test_memory_never_crosses_workspaces`, `test_memory_routes_are_workspace_scoped`, `test_search_finds_by_words_and_scopes_to_workspace`, `test_workspace_isolation.py` | PASS (owner R3-6) |
| 3 | 30-question fixture, top-5 ≥ 80% (report the number) | `test_memory_eval.py`: **top-5 28/30 = 93%**, top-1 27/30 = 90% | PASS |
| 4 | Editable (versioned) and removable (found by neither FTS nor vector) | `test_edit_creates_a_version_with_history`, `test_soft_delete_hides_from_both_searches_and_hard_delete_removes_rows`; e2e edit/delete | PASS |
| 5 | No uncontrolled growth (≤ 5 active from 100 casual messages; no duplicates) | Duplicates: `test_same_fact_twice_is_not_duplicated`, `test_near_duplicate_from_a_guess_waits_for_review`, `test_duplicate_add_creates_no_second_item`; cap: `test_daily_limit_for_automatic_writes` | Duplicates PASS · **≤ 5 of 100: NOT VERIFIED (needs the live `fast` model)** |
| 6 | Secrets are never stored | `test_secrets_are_never_stored` (keys, cards, tokens, `password=`, spelled-out passwords/PINs), `test_a_secret_is_not_saved_and_the_reply_is_told`, `test_edit_cannot_smuggle_a_secret` | PASS (owner R3-7) |
| 7 | Backup→restore keeps all counts; a wrong password gives a clear error | `test_backup_restore_round_trip_preserves_all_counts`, `test_restore_on_a_new_computer_brings_the_memory_key`, `test_wrong_password_gives_a_clear_error`, `test_restore_with_a_wrong_password_leaves_the_database_alone` | PASS (owner R3-11, R3-12) |

**Scope check:**
- No phone offline cache (3M), web search (3W), learning loop (3L), voice or Telegram.
- No sqlite-vec.
- No real client data.
- The backup password was not set by Claude.
